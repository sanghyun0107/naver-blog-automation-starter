# -*- coding: utf-8 -*-
"""kwscore.py - 황금지수 계산·판정·기록. 숫자는 사람이 넣는다.

네이버 오픈API·검색광고API 는 2026-09 기준 **신규 등록이 막혀 있다**.
(개발자센터에서 '검색'·'데이터랩(검색어트렌드)' 를 고르면
 "신규로 등록할 수 없는 API가 선택되었습니다" 로 거부된다)

그래서 숫자 두 개는 눈으로 보고 넣는다. 계산·판정·기록은 이 도구가 한다.
영상의 발표자도 원래는 이렇게 손으로 비교하다가 API 로 옮긴 것이다.

숫자 보는 곳 (무료)
  · 키워드마스터   https://whereispost.com/keyword/
  · 블랙키위       https://blackkiwi.net
  · 네이버 검색광고 키워드도구  https://manage.searchad.naver.com → 도구 → 키워드 도구

    # 키워드:한달검색량:이미있는글
    python scripts/kwscore.py 도고온천:11920:85185 리뷰이벤트:14640:28006

    # 이번주제안.md 에 판정 표로 바로 붙이기
    python scripts/kwscore.py 리뷰이벤트:14640:28006 --기록

황금지수 = 한 달 검색량 / 이미 있는 글
  황금지수와 문서수가 충돌하면 **문서수를 따른다** (rules/글감선정.md)

실측 기준 (영상에서 실제로 고른 값)
  · 선택된 것: 14,640 / 28,006 = 0.52
  · 탈락한 것: 0.053 / 0.033 / 0.013 / 0.002
  · 문서수 130개 키워드는 1위, 26,790개는 300위 밖 -> 30,000 이하를 우선 후보로
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
PROPOSAL = ROOT / "학습" / "이번주제안.md"


def parse(s):
    """키워드:검색량:문서수"""
    parts = [p.strip() for p in s.split(":")]
    if len(parts) < 3:
        raise SystemExit(
            "형식: 키워드:한달검색량:이미있는글\n  예) 도고온천:11920:85185\n  받은 값: %s" % s)
    kw = parts[0]
    try:
        vol = int(parts[1].replace(",", ""))
        docs = int(parts[2].replace(",", ""))
    except ValueError:
        raise SystemExit("숫자가 아닙니다: %s" % s)
    if docs <= 0:
        raise SystemExit("'이미 있는 글' 은 1 이상이어야 합니다: %s" % s)
    return kw, vol, docs


def judge(vol, docs, gold):
    """제안일 뿐이다. 최종 선택은 근거 확인(관문 5) 뒤에."""
    if docs > 100000:
        return "경쟁과다", "내 체급으로 들어갈 자리가 없다"
    if docs <= 3000 and gold >= 1.0:
        return "최우선", "글이 적고 검색이 많다. 바로 쓴다"
    if docs <= 30000 and gold >= 0.5:
        return "후보", "쓸 만하다"
    if vol < 500:
        return "보류", "검색량이 너무 적다"
    return "보류", "비율이 낮다. 더 좁은 말로 쪼갠다"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("items", nargs="+", help="키워드:한달검색량:이미있는글")
    ap.add_argument("--기록", action="store_true", help="학습/이번주제안.md 에 표로 추가")
    ap.add_argument("--post-type", default="탐색", help="기록할 때 글 종류")
    ap.add_argument("--timing", default="상시", help="지금 | 상시 | 대기 (관문 4가 이 값을 본다)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    rows = []
    for s in args.items:
        kw, vol, docs = parse(s)
        gold = round(vol / docs, 3)
        verdict, why = judge(vol, docs, gold)
        rows.append({"keyword": kw, "volume": vol, "docs": docs,
                     "gold": gold, "verdict": verdict, "why": why})
    rows.sort(key=lambda r: -r["gold"])

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return

    print("")
    print("%-22s %12s %14s %10s  %-8s %s" % ("검색어", "한 달 검색", "이미 있는 글", "황금지수", "판정", "이유"))
    print("-" * 96)
    for r in rows:
        print("%-22s %12s %14s %10s  %-8s %s" % (
            r["keyword"], format(r["volume"], ","), format(r["docs"], ","),
            r["gold"], r["verdict"], r["why"]))
    print("")

    if not args.기록:
        print("  --기록 을 붙이면 학습/이번주제안.md 에 판정 표로 들어간다.")
        print("")
        return

    lines = ["", "<!-- %s 추가 -->" % dt.date.today().isoformat(), ""]
    lines.append("| 키워드 | post_type | 월검색량 | 문서수 | 황금지수 | 타이밍 | 근거 | 판정 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for r in rows:
        lines.append("| %s | %s | %s | %s | %s | %s | (조사 장부에 기록) | %s |" % (
            r["keyword"], args.post_type, format(r["volume"], ","),
            format(r["docs"], ","), r["gold"], args.timing, r["verdict"]))
    lines.append("")

    PROPOSAL.parent.mkdir(parents=True, exist_ok=True)
    with PROPOSAL.open("a", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("  학습/이번주제안.md 에 %d줄 추가했다." % len(rows))
    print("  타이밍을 '%s' 로 적었다. 관문 4는 지금·상시·승인을 통과시킨다." % args.timing)
    print("")


if __name__ == "__main__":
    main()
