# -*- coding: utf-8 -*-
"""thread_factcheck.py - 초안의 숫자가 소재에 그대로 있는지 대조 (AI 없이)

    python scripts/thread_factcheck.py --episode-file <소재.txt> --text "<초안>"
    python scripts/thread_factcheck.py --episode-file <소재.txt> --file <초안.txt>

초안에 나온 숫자(금액·건수·%·날짜·배수)를 하나씩 꺼내 소재 글에 같은 숫자가 있는지 본다.
소재에 없는 숫자는 FAIL — 작가가 지어냈거나, 직접 계산해 새 숫자를 만든 것이다.
(2026-10-26 실측: 스레드 팀이 소재 숫자를 다른 조사 값으로 바꿔 넣었다)

종료 코드 = FAIL 개수 (0 이면 통과).
"""
import argparse
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers(text):
    """'8,458만' → '8458', '3.4' → '3.4'. 한 자리 숫자도 센다."""
    return [m.group(0).replace(",", "") for m in NUM.finditer(text)]


def check(episode, draft):
    have = set(numbers(episode))
    fails = []
    for n in dict.fromkeys(numbers(draft)):
        if n not in have:
            fails.append(n)
    return fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode-file", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--text")
    g.add_argument("--file")
    a = ap.parse_args()
    episode = Path(a.episode_file).read_text(encoding="utf-8")
    draft = a.text if a.text is not None else Path(a.file).read_text(encoding="utf-8")
    fails = check(episode, draft)
    for n in fails:
        print("FAIL 소재에 없는 숫자: %s" % n)
    print("숫자 %d개 대조 · 결과: %s" % (len(set(numbers(draft))), "통과" if not fails else "FAIL %d개" % len(fails)))
    sys.exit(len(fails))


if __name__ == "__main__":
    main()
