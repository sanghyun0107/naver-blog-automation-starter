# -*- coding: utf-8 -*-
"""kwtool.py - 검색량만 빠르게 본다 (문서수 조회 없음)

    python scripts/kwtool.py 도고온천 무주리조트 스키장 온천여행
"""
import argparse
import json
import sys

from naver_api import related_keywords, search_volume

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("keywords", nargs="+")
    ap.add_argument("--연관", "--related", dest="related", action="store_true",
                    help="씨앗 키워드로 연관 키워드를 캐온다 (키워드도구와 같은 일)")
    ap.add_argument("--top", type=int, default=40, help="연관 모드에서 보여줄 개수")
    ap.add_argument("--min", type=int, default=0, help="이 검색량 미만은 버린다")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.related:
        rows = [r for r in related_keywords(args.keywords, limit=1000)
                if r["total"] >= args.min][:args.top]
        if args.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2)); return
        print("")
        print("씨앗: %s" % " · ".join(args.keywords))
        print("")
        print("%-30s %10s %10s %10s %8s" % ("연관 키워드", "합계", "PC", "모바일", "경쟁"))
        print("-" * 74)
        for r in rows:
            print("%-30s %10s %10s %10s %8s" % (
                r["keyword"][:30], format(r["total"], ","),
                format(r["pc"], ","), format(r["mobile"], ","), r["comp"]))
        print("")
        print("  %d개. 이 중 내 체급에 맞는 것을 골라 문서수를 확인한다." % len(rows))
        print("  문서수는 키워드마스터에서 보고 `python scripts/kwscore.py 키워드:검색량:문서수` 로 판정.")
        print("")
        return

    vols = search_volume(args.keywords)
    rows = sorted(
        ({"keyword": k, **vols.get(k, {})} for k in args.keywords),
        key=lambda r: r.get("total", 0),
        reverse=True,
    )

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return

    print("")
    print("%-22s %10s %10s %10s %8s %6s" % ("키워드", "합계", "PC", "모바일", "경쟁", "PC비중"))
    print("-" * 76)
    for r in rows:
        tot = r.get("total", 0)
        pcr = ("%d%%" % round(r.get("pc", 0) * 100.0 / tot)) if tot else "-"
        print(
            "%-22s %10s %10s %10s %8s %6s"
            % (
                r["keyword"],
                format(tot, ","),
                format(r.get("pc", 0), ","),
                format(r.get("mobile", 0), ","),
                r.get("comp", "-"),
                pcr,
            )
        )
    print("")


if __name__ == "__main__":
    main()
