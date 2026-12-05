# -*- coding: utf-8 -*-
"""serpspec.py - 상위노출 글의 '규격'을 잰다. 내 글을 거기에 맞추기 위한 기준값.

    python scripts/serpspec.py 분당룸식당
    python scripts/serpspec.py 분당룸식당 --개수 10
    python scripts/serpspec.py 분당룸식당 --원고 <원고경로>    # 내 글과 대조까지

왜 필요한가
  "본문에 키워드를 3~5회 넣어라" 같은 고정 숫자는 의미가 없다.
  **지금 1페이지에 올라와 있는 글들이 몇 번 썼는지**가 기준이다 (2026-10-09 사용자 지시).
  사진 개수도 같다. 상위 글이 평균 30장이면 비슷하게 가야 한다.

재는 것 (각 상위 글마다)
  · 제목에 키워드가 있나
  · 본문에 키워드가 몇 번 나오나
  · 사진이 몇 장인가
  · 본문 글자 수 (공백 제외)

주의: 네이버 검색 결과는 사람/시점마다 다르다. 이 값은 '잰 시각의 1페이지'다.
"""
import argparse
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


def profile_dir():
    p = os.environ.get("NAVER_PROFILE_DIR", "")
    if not p:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        p = str(Path(base) / "naver-blog-auto" / "profile")
    Path(p).mkdir(parents=True, exist_ok=True)
    return p


def collect(keyword, want, headless=True):
    from playwright.sync_api import sync_playwright
    rows = []
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            profile_dir(), headless=headless, viewport={"width": 1400, "height": 1100})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(SEARCH % urllib.parse.quote(keyword), wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        for _ in range(3):
            page.mouse.wheel(0, 4000)
            page.wait_for_timeout(900)
        urls, seen = [], set()
        for a in page.query_selector_all("a[href*='blog.naver.com']"):
            h = a.get_attribute("href") or ""
            m = re.match(r"https?://(?:m\.)?blog\.naver\.com/([^/?]+)/(\d+)", h)
            if m and m.group(0) not in seen:
                seen.add(m.group(0))
                urls.append("https://m.blog.naver.com/%s/%s" % (m.group(1), m.group(2)))
            if len(urls) >= want:
                break

        for u in urls:
            try:
                page.goto(u, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(2200)
                for _ in range(4):
                    page.mouse.wheel(0, 6000)
                    page.wait_for_timeout(500)
                title = (page.title() or "").split(" : ")[0]
                body = ""
                for sel in (".se-main-container", "#postViewArea", ".post_ct"):
                    el = page.query_selector(sel)
                    if el:
                        body = el.inner_text()
                        break
                if not body:
                    body = page.inner_text("body")
                imgs = page.query_selector_all(
                    ".se-main-container img, #postViewArea img, .post_ct img")
                imgs = [i for i in imgs
                        if (i.get_attribute("src") or "").find("blogpfthumb") < 0]
                plain = re.sub(r"\s", "", body)
                # 상위 글들은 '분당 룸식당' 처럼 띄어 쓴다. 공백을 무시하고 센다 (2026-10-09 실측)
                flat_body = plain
                flat_title = re.sub(r"\s", "", title)
                flat_kw = re.sub(r"\s", "", keyword)
                rows.append({
                    "url": u,
                    "title": title[:48],
                    "제목키워드": flat_kw in flat_title,
                    "본문반복": flat_body.count(flat_kw),
                    "사진": len(imgs),
                    "글자수": len(plain),
                })
            except Exception as e:
                rows.append({"url": u, "title": "(읽기 실패)", "제목키워드": False,
                             "본문반복": 0, "사진": 0, "글자수": 0, "err": str(e)[:40]})
        ctx.close()
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("keyword")
    ap.add_argument("--개수", "--n", dest="n", type=int, default=8)
    ap.add_argument("--원고", "--draft", dest="draft", default="")
    ap.add_argument("--show", action="store_true")
    args = ap.parse_args()

    rows = collect(args.keyword, args.n, headless=not args.show)
    ok = [r for r in rows if r["글자수"] > 200]
    if not ok:
        raise SystemExit("상위 글을 읽지 못했습니다. --show 로 창을 띄워 확인하세요.")

    print("")
    print("# '%s' 1페이지 규격 (%d편 측정)" % (args.keyword, len(ok)))
    print("")
    print("제목키워드  본문반복  사진   글자수   제목")
    print("-" * 104)
    for r in ok:
        print("   %s      %4d   %4d  %6d   %s" % (
            "O" if r["제목키워드"] else "-", r["본문반복"], r["사진"], r["글자수"], r["title"]))

    def med(k):
        return int(statistics.median([r[k] for r in ok]))

    print("-" * 104)
    print("중앙값         %4d   %4d  %6d" % (med("본문반복"), med("사진"), med("글자수")))
    print("제목에 키워드를 넣은 글: %d / %d편" % (sum(1 for r in ok if r["제목키워드"]), len(ok)))
    print("")
    print("## 맞춰야 할 기준")
    print("  본문 키워드 반복 : %d회 (범위 %d~%d)" % (
        med("본문반복"), min(r["본문반복"] for r in ok), max(r["본문반복"] for r in ok)))
    print("  사진             : %d장 (범위 %d~%d)" % (
        med("사진"), min(r["사진"] for r in ok), max(r["사진"] for r in ok)))
    print("  글자 수          : %d자" % med("글자수"))

    if args.draft:
        t = Path(args.draft).read_text(encoding="utf-8")
        b = re.sub(r"<!--.*?-->", "", t.split("---", 2)[2], flags=re.S)
        mine_kw = re.sub(r"\s", "", b).count(re.sub(r"\s", "", args.keyword))
        mine_img = len(re.findall(r"ZZSLOT\d+ZZ", b))
        mine_len = len(re.sub(r"\s", "", re.sub(r"ZZ\w+?ZZ|\|", "", b)))
        print("")
        print("## 내 원고와 대조")
        for name, mine, target in (("본문 키워드 반복", mine_kw, med("본문반복")),
                                   ("사진", mine_img, med("사진")),
                                   ("글자 수", mine_len, med("글자수"))):
            gap = mine - target
            mark = "맞음" if abs(gap) <= max(1, target * 0.25) else ("부족 %d" % -gap if gap < 0 else "초과 %d" % gap)
            print("  %-14s 내 글 %5d / 기준 %5d   -> %s" % (name, mine, target, mark))
    print("")


if __name__ == "__main__":
    main()
