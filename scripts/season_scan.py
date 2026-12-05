# -*- coding: utf-8 -*-
"""season_scan.py - 시즌 타이밍 판정 (작년 곡선이 쓸 시점을 정한다)

    python scripts/season_scan.py 도고온천 무주리조트 스키장

가정: 한 해의 여행 흐름은 크게 다르지 않다.
판정 기준:
  지금(선점)  작년 곡선이 이 시점부터 오른다 (다음 2개월 평균 / 이번 달 >= 1.15)
  대기        아직 이르다. 후보로만 남긴다
  지남        작년 곡선상 이미 꼭대기를 지났다 (계곡 = 7월 초 꼭대기, 9월 끝)

전년동월비도 함께 본다. 올해 이번 달 / 작년 같은 달.

실패 사례(발표): "계곡"은 7월 초 꼭대기인데 8월 중순에 썼다 -> 이미 내려오는 중이었다.
글은 검색이 오르기 전에 올라가 있어야 한다.
"""
import argparse
import datetime as dt
import json
import sys

from naver_api import search_trend

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

SPARK = "▁▂▃▄▅▆▇█"


def spark(values):
    if not values:
        return ""
    lo, hi = min(values), max(values)
    rng = (hi - lo) or 1.0
    return "".join(SPARK[min(7, int((v - lo) / rng * 7.99))] for v in values)


def judge(series, today):
    """series: [(YYYY-MM-DD, ratio)] 월단위 24개월."""
    by = {p[:7]: r for p, r in series}
    cur_m = today.strftime("%Y-%m")
    last_year = today.replace(year=today.year - 1)
    ly_m = last_year.strftime("%Y-%m")

    def nxt(base, n):
        y, m = int(base[:4]), int(base[5:7])
        m += n
        y += (m - 1) // 12
        m = (m - 1) % 12 + 1
        return "%04d-%02d" % (y, m)

    ly_now = by.get(ly_m, 0.0)
    ly_next = [by.get(nxt(ly_m, i), 0.0) for i in (1, 2)]
    ly_prev = [by.get(nxt(ly_m, -i), 0.0) for i in (1, 2)]

    rise = (sum(ly_next) / 2.0 / ly_now) if ly_now else 0.0
    fell = (ly_now / (sum(ly_prev) / 2.0)) if sum(ly_prev) else 0.0

    yoy = (by.get(cur_m, 0.0) / ly_now) if ly_now else 0.0

    if ly_now == 0:
        verdict = "데이터부족"
    elif rise >= 1.15:
        verdict = "지금(선점)"
    elif fell < 0.85 and rise < 1.0:
        verdict = "지남"
    else:
        verdict = "대기"

    ly_year = [by.get("%04d-%02d" % (last_year.year, m), 0.0) for m in range(1, 13)]
    peak_m = (ly_year.index(max(ly_year)) + 1) if any(ly_year) else 0

    return {
        "verdict": verdict,
        "rise": round(rise, 2),
        "yoy": round(yoy, 2),
        "peak_month": peak_m,
        "last_year_curve": ly_year,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("keywords", nargs="+")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    today = dt.date.today()
    start = (today.replace(day=1) - dt.timedelta(days=760)).strftime("%Y-%m-%d")
    end = today.strftime("%Y-%m-%d")

    rows = []
    for k in args.keywords:
        try:
            series = search_trend(k, start, end, "month")
        except Exception as e:
            print("  [트렌드 조회 실패] %s: %s" % (k, e))
            continue
        r = judge(series, today)
        r["keyword"] = k
        rows.append(r)

    order = {"지금(선점)": 0, "대기": 1, "지남": 2, "데이터부족": 3}
    rows.sort(key=lambda r: (order.get(r["verdict"], 9), -r["rise"]))

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return

    print("")
    print("기준일 %s  (작년 같은 달 곡선으로 판정)" % end)
    print("")
    print("%-20s %-12s %8s %10s %8s  %s" % ("키워드", "판정", "상승배수", "전년동월비", "작년피크", "작년 1~12월"))
    print("-" * 92)
    for r in rows:
        print(
            "%-20s %-12s %8s %10s %8s  %s"
            % (
                r["keyword"],
                r["verdict"],
                "%.2fx" % r["rise"],
                "%.2fx" % r["yoy"],
                "%d월" % r["peak_month"] if r["peak_month"] else "-",
                spark(r["last_year_curve"]),
            )
        )
    print("")
    print("  지금(선점) = 작년 곡선이 이 시점부터 오른다 -> 지금 쓴다")
    print("  대기       = 아직 이르다 -> 후보로만 남긴다")
    print("  지남       = 꼭대기를 지났다 -> 내년으로")
    print("")


if __name__ == "__main__":
    main()
