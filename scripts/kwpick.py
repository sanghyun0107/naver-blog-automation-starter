# -*- coding: utf-8 -*-
"""kwpick.py - 제목에 쓸 키워드를 하나 고른다. 애매한 말 없이 판정까지 낸다.

    python scripts/kwpick.py 청보리밥 솥밥맛집 화성맛집
    python scripts/kwpick.py 청보리밥 솥밥맛집 --기록 소반애-청보리밥      # 이번주제안.md 에 판정표 추가
    python scripts/kwpick.py 청보리밥 --json

무엇을 재나 (전부 자동 · 사람이 넣는 숫자 없음)
  1. 월 검색량 · 광고 경쟁도   - 네이버 검색광고 키워드도구 API
  2. 상위 노출 글의 나이 분포  - 블로그 탭 검색 결과 (rivalscan)
       · 중앙나이가 길다  = 새 글이 잘 안 올라온다 = **들어갈 자리가 있다**
       · 중앙나이가 짧다  = 매일 새 글이 쏟아진다 = 써도 며칠이면 밀린다
  3. 최근 7일 글 비중          - 회전 속도

누적 문서수(황금지수)는 왜 없나
  네이버 오픈API 는 2026-09 기준 신규 등록이 막혔고,
  블로그 검색 ajax 의 totalCount 는 **1,000 에서 잘린다** (2026-09-25 실측).
  그래서 누적 문서수 대신 **상위 글의 나이 분포**로 경쟁을 잰다. 같은 숫자가 아니다.
  정확한 문서수를 아는 경우엔 scripts/goldkw.py 에 `키워드:문서수` 로 넣으면 황금지수가 나온다.

판정 기준 (rules/글감선정.md · 2026-09-25 실측 반영)
  제목감 : 검색량 300 이상 + 중앙나이 45일 이상 + 최근7일 비중 35% 미만
  보조   : 그 사이. 본문·태그로 쓴다
  버림   : 중앙나이 20일 이하이거나 최근7일 비중 50% 이상 (써도 밀린다)
           또는 검색량 100 미만 (상호명은 예외 — 본문·태그로 쓴다)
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
sys.path.insert(0, str(ROOT / "scripts"))

import naver_api      # noqa: E402
import rivalscan      # noqa: E402

PROPOSAL = ROOT / "학습" / "이번주제안.md"


def judge(vol, comp, median, fresh7, samples):
    """한 키워드의 판정과 이유. (판정, 이유, 정렬점수)"""
    if median is None or samples < 5:
        return "확인실패", "상위 글 날짜를 못 읽었다. 다시 돌려본다", -1

    r7 = fresh7 / samples if samples else 0

    if median <= 20 or r7 >= 0.50:
        return "버림", "상위가 %d일짜리 새 글 판이다. 써도 며칠이면 밀린다" % median, 0
    if vol < 100:
        return "버림", "월 %d회. 제목에 쓸 검색량이 아니다 (상호명이면 본문·태그로)" % vol, 1
    if vol >= 300 and median >= 45 and r7 < 0.35:
        why = "월 %s회인데 상위 글 중앙나이가 %d일. 발행량 대비 검색이 많다" % ("{:,}".format(vol), median)
        if comp == "높음":
            why += " (광고 경쟁은 높다)"
        return "제목감", why, 100 + min(median, 400) / 4 + min(vol, 50000) / 1000
    return "보조", "월 %s회 · 중앙나이 %d일. 제목보다 본문·태그가 맞다" % ("{:,}".format(vol), median), 50


def run(keywords, headless=True):
    vols = naver_api.search_volume(keywords)
    scans = {r["keyword"]: r for r in rivalscan.scan(keywords, headless=headless)}
    rows = []
    for kw in keywords:
        v = vols.get(kw, {})
        s = scans.get(kw, {})
        vol = v.get("total", 0)
        comp = v.get("comp", "-")
        median = s.get("median_age")
        samples = s.get("samples", 0)
        fresh7 = s.get("fresh_7d", 0)
        verdict, why, score = judge(vol, comp, median, fresh7, samples)
        rows.append({
            "키워드": kw, "월검색량": vol, "광고경쟁": comp,
            "중앙나이": median, "최근7일": fresh7, "표본": samples,
            "블로그수": s.get("blogs", 0),
            "판정": verdict, "이유": why, "_score": score,
        })
    rows.sort(key=lambda r: -r["_score"])
    return rows


def table(rows):
    out = []
    out.append("키워드              월검색량   광고경쟁   중앙나이  최근7일   판정     이유")
    out.append("-" * 118)
    for r in rows:
        out.append("%-18s %9s   %-6s %7s %8s   %-7s %s" % (
            r["키워드"][:18],
            "{:,}".format(r["월검색량"]),
            r["광고경쟁"],
            ("%d일" % r["중앙나이"]) if r["중앙나이"] is not None else "-",
            ("%d/%d" % (r["최근7일"], r["표본"])) if r["표본"] else "-",
            r["판정"], r["이유"]))
    return "\n".join(out)


def record(rows, slug, timing="상시"):
    """이번주제안.md 에 판정표를 붙인다. 관문 2(글감 판정 기록)가 이걸 본다."""
    today = dt.date.today().isoformat()
    lines = ["", "## %s 판정 — %s [%s]" % (today, slug, timing), "",
             "| 키워드 | 월검색량 | 광고경쟁 | 상위글 중앙나이 | 최근7일 | 타이밍 | 판정 | 이유 |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append("| %s | %s | %s | %s | %s | %s | **%s** | %s |" % (
            r["키워드"], "{:,}".format(r["월검색량"]), r["광고경쟁"],
            ("%d일" % r["중앙나이"]) if r["중앙나이"] is not None else "-",
            ("%d/%d" % (r["최근7일"], r["표본"])) if r["표본"] else "-",
            timing, r["판정"], r["이유"]))
    top = [r for r in rows if r["판정"] == "제목감"]
    lines += ["", "**제목 키워드**: %s" % (top[0]["키워드"] if top else "없음 — 제목감이 안 나왔다"),
              "", "측정: `python scripts/kwpick.py " + " ".join(r["키워드"] for r in rows) + "`",
              "누적 문서수는 미확인 (오픈API 차단 · 블로그 ajax totalCount 는 1,000 에서 잘림). "
              "상위 글 나이 분포로 대체 판정했다.", ""]
    with PROPOSAL.open("a", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return PROPOSAL


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("keywords", nargs="+")
    ap.add_argument("--기록", "--record", dest="record", default="",
                    help="이번주제안.md 에 판정표를 붙인다 (원고 슬러그)")
    ap.add_argument("--타이밍", "--timing", dest="timing", default="상시",
                    choices=["지금", "상시"], help="시즌이 걸린 글이면 지금")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--show", action="store_true", help="창을 띄워서 확인")
    args = ap.parse_args()

    naver_api.load_env()
    rows = run(args.keywords, headless=not args.show)

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return

    print("")
    print(table(rows))
    print("")
    top = [r for r in rows if r["판정"] == "제목감"]
    if top:
        print("  >> 제목 키워드: %s" % top[0]["키워드"])
        if len(top) > 1:
            print("     같이 쓸 만한 것: %s" % ", ".join(r["키워드"] for r in top[1:3]))
    else:
        print("  >> 제목감이 없다. 더 좁은 키워드(지역+메뉴, 상황+업종)로 다시 돌린다.")
    sub = [r["키워드"] for r in rows if r["판정"] == "보조"]
    if sub:
        print("     본문·태그로: %s" % ", ".join(sub[:5]))
    print("")
    if args.record:
        p = record(rows, args.record, args.timing)
        print("  판정 기록: %s" % p)
        print("")


if __name__ == "__main__":
    main()
