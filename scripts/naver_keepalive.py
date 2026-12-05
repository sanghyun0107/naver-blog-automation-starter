# -*- coding: utf-8 -*-
"""naver_keepalive.py - 네이버 로그인이 풀리지 않게 주기적으로 한 번씩 들른다.

    python scripts/naver_keepalive.py            # 확인 + 쿠키 백업 갱신
    python scripts/naver_keepalive.py --조용히    # 로그인이 살아 있으면 아무것도 출력하지 않는다

하는 일
  1. 자동화용 크롬 프로필로 네이버에 들른다 (창 없이)
  2. 살아 있으면 쿠키 백업(session.json)을 새 값으로 다시 뜬다
  3. 풀려 있으면 텔레그램으로 "로그인 필요" 를 보낸다 (하루 한 번만)

★ 비밀번호를 다루지 않는다. 풀린 로그인을 대신 살리지 못한다 (CLAUDE.md 0장 6).
  이 스크립트가 할 수 있는 건 **안 풀리게 자주 들르는 것**과 **풀리면 바로 알리는 것**이다.
  로그인할 때 「로그인 상태 유지」를 체크해야 프로필에 로그인이 남는다.

종료 코드: 0 = 로그인 살아 있음 / 2 = 로그인 필요
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import naver_session  # noqa: E402
from naver_stats import profile_dir  # noqa: E402

MARK = ROOT / "data" / "keepalive.json"
# 로그인하지 않으면 로그인 화면으로 튕기는 주소
PROBE = "https://nid.naver.com/user2/help/myInfo"


def notify(text):
    try:
        subprocess.run([sys.executable, str(ROOT / "scripts" / "notify.py"), text],
                       cwd=str(ROOT), capture_output=True, timeout=60)
    except Exception:
        pass


def check():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            profile_dir(), headless=True,
            args=["--disable-blink-features=AutomationControlled"])
        try:
            # 백업이 있으면 먼저 넣는다. 없어도 프로필 자체가 로그인돼 있을 수 있다
            naver_session.load(ctx)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(PROBE, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(2500)
            ok = "nidlogin" not in (page.url or "") and "nid.naver.com/nidlogin" not in (page.url or "")
            if ok:
                # 블로그에도 한 번 들러 세션을 굴린다
                page.goto("https://blog.naver.com", wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(1500)
                saved, missing = naver_session.save(ctx)
                return True, ("백업 갱신" if saved else "백업 못 뜸 (%s 없음)" % ",".join(missing))
            return False, "로그인 화면으로 튕김"
        finally:
            ctx.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--조용히", "--quiet", dest="quiet", action="store_true")
    args = ap.parse_args()

    st = {}
    if MARK.exists():
        try:
            st = json.loads(MARK.read_text(encoding="utf-8"))
        except Exception:
            st = {}
    now = dt.datetime.now()

    try:
        ok, why = check()
    except Exception as e:
        # 인터넷이 끊긴 것 등은 로그인 문제가 아니다. 알림 없이 넘어간다
        print("  [확인 실패] %s" % e)
        return 1

    st["checked_at"] = now.isoformat(timespec="seconds")
    st["ok"] = ok
    if ok:
        st["last_ok"] = st["checked_at"]
        if not args.quiet:
            print("  네이버 로그인 살아 있음 · %s" % why)
    else:
        print("  네이버 로그인 필요 · %s" % why)
        last = st.get("alerted_on", "")
        if last != now.date().isoformat():
            notify("네이버 로그인이 풀렸습니다. 임시저장이 멈춥니다.\n"
                   "컴퓨터에서 한 번만 로그인해 주세요 (「로그인 상태 유지」 체크):\n"
                   "  python scripts/naver_stats.py --login")
            st["alerted_on"] = now.date().isoformat()
    MARK.parent.mkdir(parents=True, exist_ok=True)
    MARK.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
