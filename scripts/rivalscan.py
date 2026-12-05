# -*- coding: utf-8 -*-
"""rivalscan.py - 진입 난이도 측정. 상위 노출 글이 얼마나 새 글인지 본다.

왜 이걸 보나
  누적 문서수(= 이미 있는 글)는 네이버 오픈API 가 필요한데 2026-09 기준 신규 등록이 막혔다.
  게다가 누적 문서수는 10년치 합계라 **지금 경쟁**을 정확히 보여주지 않는다.

  대신 **상위 노출 글의 나이 분포**를 본다. 이건 공개 검색 결과에서 그대로 읽힌다.
    · 상위가 전부 오늘·어제 글  -> 매일 새 글이 쏟아진다. 써도 금방 밀린다
    · 상위에 몇 달 된 글이 섞임  -> 새 글이 적다. 들어갈 자리가 있다

    python scripts/rivalscan.py 리뷰이벤트 네이버플레이스순위 배달앱리뷰
    python scripts/rivalscan.py 리뷰이벤트 --show      # 창을 띄워서 확인
    python scripts/rivalscan.py 리뷰이벤트 --json

검색량(자동)과 함께 보면 판단이 선다:
    python scripts/kwtool.py 리뷰이벤트          # 한 달 검색량
    python scripts/rivalscan.py 리뷰이벤트       # 진입 난이도

주의: 이건 누적 문서수의 **대체 지표**다. 같은 숫자가 아니다.
정확한 문서수가 필요하면 키워드마스터에서 보고 goldkw.py 에 넣는다.
"""
import argparse
import datetime as dt
import json
import os
import re
import statistics
import sys
import urllib.parse
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
SEARCH = "https://search.naver.com/search.naver?ssc=tab.blog.all&sm=tab_jum&query=%s"

DATE_TOKEN = re.compile(
    r"(\d{4})\.(\d{1,2})\.(\d{1,2})\.?"      # 2026.06.13.
    r"|(\d+)\s*일\s*전"
    r"|(\d+)\s*시간\s*전"
    r"|(\d+)\s*분\s*전"
    r"|(\d+)\s*주\s*전"
    r"|(\d+)\s*개월\s*전"
    r"|(어제)|(오늘)"
)


def load_env():
    envp = ROOT / ".env"
    if not envp.exists():
        return
    for line in envp.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def profile_dir():
    p = os.environ.get("NAVER_PROFILE_DIR", "")
    if not p:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        p = str(Path(base) / "naver-blog-auto" / "profile")
    Path(p).mkdir(parents=True, exist_ok=True)
    return p


def to_days(m, today):
    y, mo, d, days, hours, mins, weeks, months, yest, tod = m.groups()
    if y:
        try:
            return (today - dt.date(int(y), int(mo), int(d))).days
        except ValueError:
            return None
    if days:
        return int(days)
    if hours or mins:
        return 0
    if weeks:
        return int(weeks) * 7
    if months:
        return int(months) * 30
    if yest:
        return 1
    if tod:
        return 0
    return None


def verdict(ages, n_urls):
    """상위 결과가 얼마나 새 글인지로 진입 난이도를 잡는다."""
    if not ages:
        return "확인실패", "발행일을 못 읽었다"
    fresh1 = sum(1 for a in ages if a <= 1)
    fresh7 = sum(1 for a in ages if a <= 7)
    med = statistics.median(ages)
    r1 = fresh1 / len(ages)
    r7 = fresh7 / len(ages)

    if r1 >= 0.5:
        return "매우높음", "상위 절반이 하루 안 글. 써도 금방 밀린다"
    if r7 >= 0.7:
        return "높음", "상위 대부분이 일주일 안 글. 꾸준히 밀어야 버틴다"
    if med >= 180:
        return "낮음", "상위 글이 오래됐다. 새 글이 들어갈 자리가 있다"
    if med >= 60:
        return "중간", "새 글이 가끔 올라온다. 노려볼 만하다"
    return "중간", "새 글이 꾸준히 올라온다"


def scan(keywords, headless=True, depth=3):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit("pip install playwright && python -m playwright install chromium")

    today = dt.date.today()
    results = []
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            profile_dir(), headless=headless, viewport={"width": 1400, "height": 1100})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        for kw in keywords:
            try:
                page.goto(SEARCH % urllib.parse.quote(kw), wait_until="domcontentloaded")
                page.wait_for_timeout(2500)
                for _ in range(depth):
                    page.mouse.wheel(0, 4000)
                    page.wait_for_timeout(1000)
                body = page.inner_text("body")

                ages = []
                for m in DATE_TOKEN.finditer(body):
                    a = to_days(m, today)
                    if a is not None and 0 <= a <= 3650:
                        ages.append(a)

                urls = set()
                for a in page.query_selector_all("a[href*='blog.naver.com']"):
                    h = a.get_attribute("href") or ""
                    mm = re.match(r"https?://blog\.naver\.com/([^/?]+)/(\d+)", h)
                    if mm:
                        urls.add(mm.group(0))

                blogs = set(re.match(r"https?://blog\.naver\.com/([^/?]+)/", u).group(1)
                            for u in urls)

                v, why = verdict(ages, len(urls))
                results.append({
                    "keyword": kw,
                    "samples": len(ages),
                    "posts": len(urls),
                    "blogs": len(blogs),
                    "fresh_1d": sum(1 for x in ages if x <= 1),
                    "fresh_7d": sum(1 for x in ages if x <= 7),
                    "fresh_30d": sum(1 for x in ages if x <= 30),
                    "median_age": int(statistics.median(ages)) if ages else None,
                    "verdict": v, "why": why,
                })
            except Exception as e:
                results.append({"keyword": kw, "samples": 0, "posts": 0, "blogs": 0,
                                "fresh_1d": 0, "fresh_7d": 0, "fresh_30d": 0,
                                "median_age": None, "verdict": "확인실패", "why": str(e)[:60]})
        ctx.close()
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("keywords", nargs="+")
    ap.add_argument("--show", action="store_true", help="브라우저 창을 띄운다")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    load_env()
    rows = scan(args.keywords, headless=not args.show)
    order = {"낮음": 0, "중간": 1, "높음": 2, "매우높음": 3, "확인실패": 9}
    rows.sort(key=lambda r: order.get(r["verdict"], 9))

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return

    print("")
    print("%-22s %7s %7s %8s %8s %10s  %-9s %s"
          % ("검색어", "표본", "블로그", "1일내", "7일내", "중앙나이", "진입난이도", "해석"))
    print("-" * 108)
    for r in rows:
        print("%-22s %7s %7s %8s %8s %10s  %-9s %s" % (
            r["keyword"], r["samples"], r["blogs"], r["fresh_1d"], r["fresh_7d"],
            ("%d일" % r["median_age"]) if r["median_age"] is not None else "-",
            r["verdict"], r["why"]))
    print("")
    print("  · 1일내·7일내 = 상위 결과 중 그 기간에 올라온 글 수")
    print("  · 중앙나이   = 상위 글들의 나이 중앙값. 클수록 새 글이 적다는 뜻")
    print("  · 누적 문서수의 대체 지표다. 같은 숫자가 아니다")
    print("")
    print("  검색량과 같이 보기:  python scripts/kwtool.py %s" % " ".join(args.keywords[:3]))
    print("")


if __name__ == "__main__":
    main()
