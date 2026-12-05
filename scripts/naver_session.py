# -*- coding: utf-8 -*-
"""네이버 로그인 세션을 파일로 떠 두고 다시 넣는다.

왜 필요한가
-----------
네이버의 로그인 쿠키(NID_AUT / NID_SES)는 **세션 쿠키**다.
만료 시각이 없는 쿠키는 크롬이 디스크에 남기지 않는다.
그래서 크롬 프로필만으로는 창을 닫는 순간 로그인이 풀린다.

여기서는 로그인 직후 쿠키를 JSON 으로 떠 두고,
다음 실행 때 컨텍스트에 다시 넣어 준다.

무엇을 저장하나
--------------
**쿠키만 저장한다. 아이디·비밀번호는 다루지도 저장하지도 않는다.**
(CLAUDE.md 0장 6번)

이 파일은 로그인한 것과 같은 값이다. 다루는 방식:
- 프로젝트 폴더 **밖**(%LOCALAPPDATA%)에 둔다. 실수로 같이 올라가지 않도록
- OneDrive 안이면 멈춘다 (클라우드 동기화 방지)
- 만든 뒤 권한을 본인만 읽도록 좁힌다 (Windows: icacls)
"""
import json
import os
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

# 네이버 로그인에 필요한 쿠키
NEEDED = ("NID_AUT", "NID_SES")


def state_path():
    p = os.environ.get("NAVER_STATE_FILE", "")
    if not p:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        p = str(Path(base) / "naver-blog-auto" / "session.json")
    if "onedrive" in p.lower():
        raise SystemExit(
            "[안전장치] 세션 파일 경로가 OneDrive 안입니다: %s\n"
            "  로그인 쿠키가 클라우드로 동기화되지 않도록 .env 의 NAVER_STATE_FILE 을 "
            "%%LOCALAPPDATA%% 아래로 바꾸세요." % p
        )
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    return Path(p)


def _lock_down(path):
    """본인 계정만 읽을 수 있게 좁힌다. 실패해도 진행은 막지 않는다."""
    try:
        user = os.environ.get("USERNAME") or ""
        if not user:
            return
        subprocess.run(["icacls", str(path), "/inheritance:r"],
                       capture_output=True, timeout=15)
        subprocess.run(["icacls", str(path), "/grant:r", "%s:(R,W)" % user],
                       capture_output=True, timeout=15)
    except Exception:
        pass


def save(ctx):
    """로그인된 컨텍스트의 쿠키를 파일로 뜬다."""
    cookies = [c for c in ctx.cookies() if "naver" in (c.get("domain") or "")]
    names = set(c["name"] for c in cookies)
    missing = [n for n in NEEDED if n not in names]
    if missing:
        return None, missing
    p = state_path()
    p.write_text(json.dumps({"cookies": cookies}, ensure_ascii=False), encoding="utf-8")
    _lock_down(p)
    return p, []


def load(ctx):
    """저장해 둔 쿠키를 컨텍스트에 넣는다. 넣었으면 True."""
    p = state_path()
    if not p.exists():
        return False
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        cookies = data.get("cookies") or []
        if not cookies:
            return False
        ctx.add_cookies(cookies)
        return True
    except Exception:
        return False


def clear():
    p = state_path()
    if p.exists():
        p.unlink()
        return True
    return False


def logged_in(page):
    """지금 이 페이지가 로그인 상태인지. 리다이렉트로 판정한다."""
    return "nid.naver.com" not in (page.url or "")
