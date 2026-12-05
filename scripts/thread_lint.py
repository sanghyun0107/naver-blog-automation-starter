# -*- coding: utf-8 -*-
"""thread_lint.py - 스레드 초안 코드 검사 (AI 없이, 돈 안 드는 검사)

    python scripts/thread_lint.py --text "초안 글"
    python scripts/thread_lint.py --file vault/40-posts/2-draft/<슬러그>/스레드.md

보는 것
  · 글자 수 본문 120~400 (공백 포함, 스레드 한 게시물 한도 500)
  · 금지어 (절박함을 부르는 말, 인사말)
  · 이모지 · 해시태그 · 링크
  · 톤 카드 샘플(내 옛 글)과 문장 겹침 — 옛 문장을 그대로 다시 쓰지 않게
  · 줄 잘게 쪼개기 — [[내이름]] 말투가 아닌 남의 리듬

끝에 FAIL 개수로 종료 코드를 낸다 (0 이면 통과).
"""
import argparse
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
TONE_CARD = ROOT / "rules" / "스레드-톤카드.md"

LEN_OK = (120, 400)      # 목표 (2026-10-25: 내용이 좋으면 400자까지)
LEN_HARD = (100, 500)    # 이 밖이면 FAIL (500 = 스레드 한 게시물 한도)

BANNED = [
    "비용 0원", "0원으로", "무료로", "돈 안 쓰고", "30분이면", "살려드립니다", "매출 2배",
    "손님이 없다면", "망하기 전에", "지금 안 하면 늦습니다", "여러분", "안녕하세요",
]

EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿️]")
HASHTAG = re.compile(r"(^|\s)#[^\s#]+")
LINK = re.compile(r"https?://|www\.", re.I)


def words(text):
    return re.findall(r"[0-9A-Za-z가-힣%]+", text)


def ngrams(ws, n):
    return {" ".join(ws[i:i + n]) for i in range(len(ws) - n + 1)}


def sample_texts():
    """톤 카드의 코드 블록(내 실제 글)만 뽑는다."""
    if not TONE_CARD.exists():
        return []
    raw = TONE_CARD.read_text(encoding="utf-8")
    return re.findall(r"```\n(.*?)```", raw, re.S)


def lint(text):
    fails, warns = [], []
    body = text.strip()
    n = len(body)

    if n < LEN_HARD[0] or n > LEN_HARD[1]:
        fails.append(f"글자 수 {n}자 — 100~500자 사이여야 해요 (500자 넘으면 댓글로 이어 쓰기)")
    elif n < LEN_OK[0] or n > LEN_OK[1]:
        warns.append(f"글자 수 {n}자 — 목표 120~400자에서 조금 벗어났어요")

    for b in BANNED:
        if b in body:
            fails.append(f"금지어 '{b}'")
    if EMOJI.search(body):
        fails.append("이모지가 있어요")
    if HASHTAG.search(body):
        fails.append("해시태그가 있어요")
    if LINK.search(body):
        fails.append("본문에 링크가 있어요 (링크는 첫 댓글에)")

    ws = words(body)
    for s in sample_texts():
        sw = words(s)
        hit4 = ngrams(ws, 4) & ngrams(sw, 4)
        hit3 = ngrams(ws, 3) & ngrams(sw, 3)
        if hit4:
            fails.append("옛 글 문장과 4어절 이상 겹침: " + " / ".join(sorted(hit4)[:3]))
        elif hit3:
            warns.append("옛 글과 3어절 겹침: " + " / ".join(sorted(hit3)[:3]))

    lines = [l for l in body.splitlines() if l.strip()]
    if len(lines) >= 4:
        avg = sum(len(l.strip()) for l in lines) / len(lines)
        if avg < 12:
            warns.append(f"줄 평균 {avg:.0f}자 — 줄을 너무 잘게 쪼갰어요 ([[내이름]] 말투는 한 줄에 한 문장)")

    return n, fails, warns


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--text")
    g.add_argument("--file")
    a = ap.parse_args()
    text = a.text if a.text is not None else Path(a.file).read_text(encoding="utf-8")

    n, fails, warns = lint(text)
    print(f"글자 수: {n}자")
    for f in fails:
        print("FAIL", f)
    for w in warns:
        print("WARN", w)
    print("결과:", "통과" if not fails else f"FAIL {len(fails)}개")
    sys.exit(len(fails))


if __name__ == "__main__":
    main()
