# -*- coding: utf-8 -*-
"""claude_keepalive.py - 클로드 코드(CLI) 로그인이 풀리지 않게 주기적으로 한 번씩 깨운다.

    python scripts/claude_keepalive.py            # 확인하고 결과 출력
    python scripts/claude_keepalive.py --조용히    # 살아 있으면 아무것도 출력하지 않는다

왜 필요한가 (2026-11-24)
  텔레그램으로 소재를 던지면 브리지가 `claude.exe` 를 불러 /자동 을 돌린다.
  그 CLI 의 OAuth 세션이 2026-11-17 에 만료됐는데 아무도 몰랐다.
  11/17 · 11/21 · 11/24 네 번이 전부 같은 줄만 남기고 죽었다:
      Failed to authenticate: OAuth session expired and could not be refreshed

하는 일
  1. `claude -p` 로 아주 짧은 프롬프트를 한 번 돌린다. CLI 가 켜질 때 토큰을 새로 받는다
  2. 살아 있으면 마지막 확인 시각만 기록한다
  3. 풀려 있으면 텔레그램으로 "로그인 필요" 를 보낸다 (하루 한 번만)

★ 비밀번호를 다루지 않는다. 풀린 로그인을 대신 살리지 못한다 (CLAUDE.md 0장 6).
  할 수 있는 건 **안 풀리게 자주 깨우는 것**과 **풀리면 그날 바로 알리는 것** 둘뿐이다.
  토큰 수명은 앤트로픽이 정한다. 영원히 안 풀리게 만들 수는 없다.

종료 코드: 0 = 살아 있음 / 2 = 로그인 필요 / 3 = 확인 실패(CLI 없음·시간초과)
"""
import argparse
import datetime as dt
import json
import shutil
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

MARK = ROOT / "data" / "keepalive-claude.json"

# 이 말이 출력에 있으면 로그인이 풀린 것이다
AUTH_SIGNS = [
    "Failed to authenticate",
    "OAuth session expired",
    "could not be refreshed",
    "Invalid API key",
    "Please run /login",
    "not logged in",
]


def notify(text):
    try:
        from notify import send
        send(text)
    except Exception as e:
        print("  [알림 실패] %s" % e)


def load_mark():
    try:
        return json.loads(MARK.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_mark(d):
    try:
        MARK.parent.mkdir(parents=True, exist_ok=True)
        MARK.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print("  [기록 실패] %s" % e)


def find_claude(given):
    if given:
        return given
    for p in (Path.home() / ".local/bin/claude.exe", Path.home() / ".local/bin/claude"):
        if p.exists():
            return str(p)
    return shutil.which("claude") or "claude"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--조용히", "--quiet", dest="조용히", action="store_true",
                    help="살아 있으면 아무것도 출력하지 않는다")
    ap.add_argument("--claude", default="", help="claude 실행 파일 경로")
    args = ap.parse_args()

    claude_bin = find_claude(args.claude)
    now = dt.datetime.now()
    mark = load_mark()

    try:
        p = subprocess.run(
            [claude_bin, "-p", "ok", "--disallowedTools", "Bash", "Write", "Edit"],
            cwd=str(ROOT), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=180,
        )
    except FileNotFoundError:
        print("  claude CLI 를 찾을 수 없습니다: %s" % claude_bin)
        return 3
    except subprocess.TimeoutExpired:
        print("  3분이 넘어 중단했습니다. 컴퓨터에서 직접 확인해 주세요.")
        return 3

    out = ((p.stdout or "") + (p.stderr or "")).strip()
    bad = any(s.lower() in out.lower() for s in AUTH_SIGNS)

    if p.returncode == 0 and not bad:
        mark["last_ok"] = now.isoformat(timespec="seconds")
        mark.pop("notified_on", None)
        save_mark(mark)
        if not args.조용히:
            last = mark["last_ok"]
            print("  클로드 코드 로그인 살아 있습니다. (확인 %s)" % last)
        return 0

    # 풀렸다 — 로그인 창을 **대신 열어 준다** (2026-11-24 사용자 지시)
    #   "피클 AI로 쓰면 그냥 한 번에 로그인 풀림 없이 쓰는데 왜 이렇게 복잡하냐"
    # 창을 찾아 헤매는 게 복잡함의 절반이었다. 창은 내가 띄우고, 대표님은 숫자 1만 누른다.
    # ★ 로그인 자체는 하지 않는다. 비밀번호를 다루지 않는다 (CLAUDE.md 0장 6).
    opened = False
    try:
        subprocess.Popen(
            ["powershell.exe", "-NoExit", "-Command", "claude /login"],
            cwd=str(ROOT),
            creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
        )
        opened = True
    except Exception as e:
        print("  [로그인 창 열기 실패] %s" % e)

    # 풀렸다 — 하루 한 번만 알린다
    today = now.strftime("%Y-%m-%d")
    mark["last_fail"] = now.isoformat(timespec="seconds")
    if opened:
        how = ("컴퓨터 화면에 까만 창을 하나 띄워 뒀습니다." + chr(10) +
               "(안 보이면 작업표시줄의 파란 PowerShell 아이콘)" + chr(10) * 2 +
               "1. 숫자 1 을 누르세요 (Claude account with subscription)" + chr(10) +
               "2. 브라우저가 열리면 로그인" + chr(10) +
               "3. 끝나면 그 창에 /exit")
    else:
        how = ("컴퓨터에서 터미널을 열고:" + chr(10) +
               "  claude /login" + chr(10) +
               "숫자 1 → 브라우저 로그인 → /exit")

    msg = (
        "[클로드 코드 로그인 필요]" + chr(10) +
        "텔레그램으로 소재를 던져도 글이 안 써집니다." + chr(10) * 2 +
        how + chr(10) * 2 +
        ("마지막으로 살아 있던 때: %s" % mark.get("last_ok", "기록 없음"))
    )
    if mark.get("notified_on") != today:
        notify(msg)
        mark["notified_on"] = today
    save_mark(mark)

    print("  로그인이 풀렸습니다.")
    print("  " + (out[:300] if out else "(출력 없음)"))
    print("")
    print("  고치는 법: 터미널에서 claude 를 열고 /login")
    return 2


if __name__ == "__main__":
    sys.exit(main())
