# -*- coding: utf-8 -*-
"""goldkw.py - 검색량 대비 발행 경쟁을 한 화면에서 본다.

    python scripts/goldkw.py 리뷰이벤트 외식업마케팅 네이버플레이스순위

세 가지를 같이 본다.
  1) 한 달 검색량   - 네이버 검색광고 API 로 **자동**
  2) 진입 난이도     - 상위 노출 글의 나이 분포로 **자동** (rivalscan)
  3) 이미 있는 글    - 누적 문서수. 오픈API 가 필요한데 **2026-09 기준 신규 등록 차단**
                      아는 값이 있으면 `키워드:문서수` 로 넣으면 황금지수까지 계산한다

    # 문서수를 아는 경우
    python scripts/goldkw.py 도고온천:85185 리뷰이벤트:28006

    # 씨앗에서 연관 키워드부터 캐기
    python scripts/kwtool.py <씨앗> --연관

문서수 보는 곳 (무료): 키워드마스터 https://whereispost.com/keyword/ · 블랙키위 https://blackkiwi.net

황금지수 = 한 달 검색량 / 이미 있는 글. 황금지수와 문서수가 충돌하면 **문서수를 따른다**.

실측 기준
  · 문서수 130개 키워드는 1위, 26,790개 키워드는 300위 밖 -> 문서수 30,000 이하를 우선 후보로
  · 영상에서 실제로 고른 키워드는 황금지수 0.52 (14,640 / 28,006) 였다.
    같이 검토한 것들: 0.053 / 0.033 / 0.013 / 0.002 -> 전부 탈락
  · 파워블로그가 아니면 큰 검색어가 아니라 **틈새**를 친다
"""
import argparse
import json
import sys

from naver_api import search_volume
from rivalscan import scan as rival_scan

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")


def parse(s):
    """'키워드' 또는 '키워드:문서수'"""
    if ":" in s:
        kw, _, docs = s.rpartition(":")
        try:
            return kw.strip(), int(docs.replace(",", "").strip())
        except ValueError:
            return s.strip(), None
    return s.strip(), None


def grade(volume, docs, gold, rival):
    """문서수를 알면 황금지수로, 모르면 진입 난이도로 판정한다."""
    if docs:
        if docs > 100000:
            return "경쟁과다", "누적 문서가 너무 많다"
        if docs <= 3000 and gold >= 1.0:
            return "최우선", "글이 적고 검색이 많다"
        if docs <= 30000 and gold >= 0.5:
            return "후보", "쓸 만하다"
        if volume < 500:
            return "보류", "검색량이 너무 적다"
        return "보류", "비율이 낮다. 더 좁은 말로 쪼갠다"

    # 문서수를 모를 때: 검색량 x 진입 난이도
    if volume < 300:
        return "보류", "검색량이 너무 적다"
    if rival == "매우높음":
        return "보류", "상위가 매일 갈린다. 밀린다"
    if rival == "높음":
        return "보류" if volume < 3000 else "후보", "새 글이 많다. 꾸준히 밀어야 한다"
    if rival == "낮음":
        return "최우선", "새 글이 적다. 들어갈 자리가 있다"
    if rival == "중간":
        return "후보", "노려볼 만하다"
    return "확인필요", "난이도를 못 읽었다"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("items", nargs="+", help="키워드 또는 키워드:문서수")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--빠르게", "--fast", dest="fast", action="store_true",
                    help="진입 난이도 조사를 건너뛴다 (검색량만)")
    args = ap.parse_args()

    pairs = [parse(x) for x in args.items]
    kws = [k for k, _ in pairs]

    vols = search_volume(kws)
    rivals = {}
    if not args.fast:
        for r in rival_scan(kws):
            rivals[r["keyword"]] = r

    rows = []
    for kw, docs in pairs:
        v = vols.get(kw, {})
        vol = v.get("total", 0)
        rv = rivals.get(kw, {})
        rival = rv.get("verdict", "-")
        gold = round(vol / docs, 3) if docs else None
        verdict, why = grade(vol, docs, gold, rival)
        rows.append({"keyword": kw, "volume": vol, "comp": v.get("comp", "-"),
                     "docs": docs, "gold": gold,
                     "rival": rival, "median_age": rv.get("median_age"),
                     "fresh_7d": rv.get("fresh_7d"),
                     "verdict": verdict, "why": why})

    rank = {"최우선": 0, "후보": 1, "보류": 2, "경쟁과다": 3, "확인필요": 9}
    rows.sort(key=lambda r: (rank.get(r["verdict"], 9), -r["volume"]))

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return

    print("")
    print("%-20s %11s %6s %12s %8s %9s %8s  %-8s %s" % (
        "검색어", "한 달 검색", "광고경쟁", "이미 있는 글", "황금지수",
        "진입난이도", "중앙나이", "판정", "이유"))
    print("-" * 120)
    for r in rows:
        print("%-20s %11s %6s %12s %8s %9s %8s  %-8s %s" % (
            r["keyword"], format(r["volume"], ","), r["comp"],
            format(r["docs"], ",") if r["docs"] else "(미입력)",
            r["gold"] if r["gold"] is not None else "-",
            r["rival"],
            ("%d일" % r["median_age"]) if r["median_age"] is not None else "-",
            r["verdict"], r["why"]))
    print("")
    missing = [r["keyword"] for r in rows if not r["docs"]]
    if missing:
        print("  누적 문서수는 오픈API 차단으로 자동 조회가 안 된다.")
        print("  정확히 보려면 https://whereispost.com/keyword/ 에서 확인 후:")
        print("    python scripts/goldkw.py %s" % " ".join("%s:숫자" % k for k in missing[:3]))
        print("  그게 없어도 '진입 난이도' 로 판정은 나온다.")
    else:
        print("  기록: python scripts/kwscore.py <키워드:검색량:문서수> --기록")
    print("")


if __name__ == "__main__":
    main()
