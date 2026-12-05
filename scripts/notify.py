# -*- coding: utf-8 -*-
"""notify.py - 텔레그램으로 알림 보내기

폰으로 던지는 방식: 글이 준비되면 폰으로 알림이 온다. 제목·검수 결과·막힌 것만 요약해서.

    python scripts/notify.py "무인 회차 완료 - 초안 1편 저장했어요"
    python scripts/notify.py --file 학습/주간브리핑-2026-09-14.md
    echo "본문" | python scripts/notify.py -

다른 스크립트에서:
    from notify import send
    send("검수 통과. ERROR 0 · WARN 1")
"""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.telegram.org/bot%s/%s"


def load_env():
    envp = ROOT / ".env"
    if not envp.exists():
        return
    for line in envp.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def send(text, chat_id=None, silent=False):
    """텔레그램 메시지 전송. 설정이 없으면 조용히 넘어간다(스케줄 작업이 죽지 않게)."""
    load_env()
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat = chat_id or os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat:
        if not silent:
            print("[텔레그램 미설정] .env 의 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 를 채우세요.")
        return False

    # 텔레그램 한 메시지 상한은 4096자
    chunks = [text[i:i + 3800] for i in range(0, len(text), 3800)] or [""]
    ok = True
    for c in chunks:
        data = urllib.parse.urlencode({
            "chat_id": chat,
            "text": c,
            "disable_web_page_preview": "true",
        }).encode("utf-8")
        try:
            req = urllib.request.Request(API % (token, "sendMessage"), data=data)
            with urllib.request.urlopen(req, timeout=20) as r:
                res = json.loads(r.read().decode("utf-8"))
                ok = ok and bool(res.get("ok"))
        except Exception as e:
            if not silent:
                print("[전송 실패] %s" % e)
            return False
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="?", help="보낼 문장. '-' 이면 표준입력")
    ap.add_argument("--file", help="파일 내용을 보낸다")
    ap.add_argument("--chat")
    args = ap.parse_args()

    if args.file:
        body = (ROOT / args.file).read_text(encoding="utf-8") if not os.path.isabs(args.file) \
            else Path(args.file).read_text(encoding="utf-8")
    elif args.text == "-":
        body = sys.stdin.read()
    elif args.text:
        body = args.text
    else:
        ap.error("보낼 내용이 없다")

    print("전송 %s" % ("완료" if send(body, args.chat) else "실패"))


if __name__ == "__main__":
    main()
