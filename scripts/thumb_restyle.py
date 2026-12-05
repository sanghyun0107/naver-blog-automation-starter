# -*- coding: utf-8 -*-
"""thumb_restyle.py - 한 카테고리의 지난 글 썸네일을 같은 디자인으로 다시 만든다.

2026-11-01 신설. 사용자 지시:
  "네이버마케팅노트 카테고리에 올린 글에서 2026년 2월 13일부터 올린 글은
   첨부한 썸네일 디자인 형태로 모두 바꿔줘 핏을 맞춰야 해"

기준 디자인(사용자 제공 이미지 773px 에서 실측, 2026-11-01):
  - 1:1 · 사진은 **원본 색 그대로** · 아래 1/3 은 흰 띠
  - 띠 상단 y = 0.666
  - 띠 경계에 흰 반원(반지름 0.111) + 그 위에 네이버 초록 N (#1EC900)
  - 윗줄  : 검정(#000000) · 가운데 · 폭 약 0.48
  - 아랫줄: 회색(#7F7F7F) · 가운데 · **폭을 꽉 채운다**(여백 좌우 0.017)

  python scripts/thumb_restyle.py --목록 68 --이후 2026-02-13        # 대상 뽑기
  python scripts/thumb_restyle.py --받기 68 --이후 2026-02-13        # 대표이미지 내려받기
  python scripts/thumb_restyle.py --만들기 data/썸네일-재작업.json    # 새 썸네일 생성
"""
import argparse
import html
import json
import re
import sys
import urllib.parse
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from thumb import find_font, cover  # noqa: E402

SIZE = 1080
BAND = 0.666          # 흰 띠 상단
ARCH_R = 0.111        # 흰 반원 반지름
LOGO_W, LOGO_H = 0.108, 0.121
LOGO_CY = 0.640
GREEN = (30, 201, 0)
GRAY = (127, 127, 127)
BLACK = (0, 0, 0)
TOP_CY, TOP_W = 0.758, 0.48    # 윗줄 중심 y · 목표 폭
BIG_CY, BIG_W = 0.864, 0.962   # 아랫줄 중심 y · 목표 폭

BOLD = ["GmarketSansTTFBold.ttf", "GmarketSansBold.ttf", "malgunbd.ttf", "arialbd.ttf"]

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
      " (KHTML, like Gecko) Chrome/124.0 Safari/537.36")
ROW = re.compile(
    r'"logNo"\s*:\s*"(\d+)".*?"title"\s*:\s*"(.*?)".*?"addDate"\s*:\s*"(.*?)"', re.S)


def ymd(s):
    m = re.match(r"(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})", s or "")
    return "%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3))) if m else ""


def listing(blog_id, cat_no, since):
    """카테고리 전체를 페이지로 넘기며 읽는다. 한 페이지만 읽으면 30편에서 끊긴다."""
    from playwright.sync_api import sync_playwright
    rows = {}
    with sync_playwright() as p:
        ctx = p.request.new_context(extra_http_headers={
            "Referer": "https://blog.naver.com/%s" % blog_id, "User-Agent": UA})
        for page in range(1, 40):
            url = ("https://blog.naver.com/PostTitleListAsync.naver?blogId=%s&viewdate="
                   "&currentPage=%d&categoryNo=%s&parentCategoryNo=&countPerPage=30"
                   % (blog_id, page, cat_no))
            found = ROW.findall(ctx.get(url, timeout=30000).text() or "")
            if not found:
                break
            before = len(rows)
            for no, title, date in found:
                rows[no] = {
                    "logNo": no,
                    "date": ymd(date),
                    "title": html.unescape(urllib.parse.unquote_plus(title)).strip(),
                    "url": "https://blog.naver.com/%s/%s" % (blog_id, no)}
            if len(rows) == before:        # 같은 페이지가 반복되면 끝
                break
        ctx.dispose()
    out = [r for r in rows.values() if r["date"] >= since]
    out.sort(key=lambda r: r["date"])
    return out


def fetch_covers(posts, outdir):
    """각 글의 대표 이미지(og:image)를 내려받는다."""
    from playwright.sync_api import sync_playwright
    outdir.mkdir(parents=True, exist_ok=True)
    og = re.compile(r'property="og:image"\s+content="([^"]+)"')
    with sync_playwright() as p:
        ctx = p.request.new_context(extra_http_headers={
            "Referer": "https://blog.naver.com/", "User-Agent": UA})
        for r in posts:
            m = og.search(ctx.get("https://m.blog.naver.com/%s/%s"
                                  % (r["blogId"], r["logNo"]), timeout=30000).text() or "")
            if not m:
                print("  [대표이미지 못 찾음] %s" % r["logNo"])
                r["cover"] = ""
                continue
            src = html.unescape(m.group(1))   # blogthumb 은 ?type 을 바꾸면 404 가 난다
            dest = outdir / ("%s.jpg" % r["logNo"])
            body = ctx.get(src, timeout=60000, headers={"Referer": "https://m.blog.naver.com/",
                                            "User-Agent": UA}).body()
            if not body:
                print("  [빈 파일] %s" % r["logNo"]); r["cover"] = ""; continue
            dest.write_bytes(body)
            r["cover"] = str(dest.relative_to(ROOT)).replace("\\", "/")
            print("  받음 %s  %s" % (r["logNo"], r["title"][:40]))
        ctx.dispose()
    return posts


def fit(draw, text, target_px, start, floor=28):
    """목표 폭을 넘지 않는 가장 큰 글자 크기. start 가 상한이다."""
    from thumb import font as mkfont
    for size in range(start, floor, -2):
        f = mkfont(BOLD, size)
        w = draw.textbbox((0, 0), text, font=f)[2]
        if w <= target_px:
            return f, w
    f = mkfont(BOLD, floor)
    return f, draw.textbbox((0, 0), text, font=f)[2]


def naver_n(d, cx, cy, w, h):
    """네이버 초록 N. 왼쪽 기둥 · 오른쪽 기둥 · 가운데 사선."""
    x0, y0 = cx - w / 2.0, cy - h / 2.0
    sw = w * 0.30
    d.rectangle([x0, y0, x0 + sw, y0 + h], fill=GREEN)
    d.rectangle([x0 + w - sw, y0, x0 + w, y0 + h], fill=GREEN)
    d.polygon([(x0 + sw, y0), (x0 + w - sw, y0 + h * 0.55),
               (x0 + w - sw, y0 + h), (x0 + sw, y0 + h * 0.45)], fill=GREEN)


def build(photo, top_line, big_line, out):
    # 2026-11-01 사용자 지시: 흑백으로 바꾸지 않는다.
    # 기준 이미지가 흑백이었던 건 그 사진이 원래 흑백이어서였다. 규격이 아니다.
    img = cover(Image.open(photo).convert("RGB"), SIZE)
    d = ImageDraw.Draw(img)

    band = int(SIZE * BAND)
    d.rectangle([0, band, SIZE, SIZE], fill=(255, 255, 255))
    r = int(SIZE * ARCH_R)
    d.ellipse([SIZE // 2 - r, band - r, SIZE // 2 + r, band + r], fill=(255, 255, 255))
    naver_n(d, SIZE / 2.0, SIZE * LOGO_CY, SIZE * LOGO_W, SIZE * LOGO_H)

    # 윗줄은 기준 이미지의 글자 크기(78)를 그대로 쓰고, 길면 그때만 줄인다.
    f1, w1 = fit(d, top_line, SIZE * 0.86, start=78)
    b1 = d.textbbox((0, 0), top_line, font=f1)
    d.text(((SIZE - w1) / 2.0, SIZE * TOP_CY - (b1[3] - b1[1]) / 2.0 - b1[1]),
           top_line, font=f1, fill=BLACK)

    f2, w2 = fit(d, big_line, SIZE * BIG_W, start=125)
    b2 = d.textbbox((0, 0), big_line, font=f2)
    d.text(((SIZE - w2) / 2.0, SIZE * BIG_CY - (b2[3] - b2[1]) / 2.0 - b2[1]),
           big_line, font=f2, fill=GRAY)

    Path(out).parent.mkdir(parents=True, exist_ok=True)
    img.save(out, quality=94)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--블로그", dest="blog", default="[[블로그ID]]")
    ap.add_argument("--목록", dest="list_cat", default="")
    ap.add_argument("--받기", dest="get_cat", default="")
    ap.add_argument("--이후", dest="since", default="2026-02-13")
    ap.add_argument("--만들기", dest="build_json", default="")
    ap.add_argument("--저장", dest="save", default="data/썸네일-재작업.json")
    ap.add_argument("--한장", dest="one", default="", help="사진 한 장으로 A형 썸네일 하나 만들기")
    ap.add_argument("--윗줄", dest="top", default="")
    ap.add_argument("--아랫줄", dest="big", default="")
    ap.add_argument("--출력", dest="out", default="")
    args = ap.parse_args()

    if args.one:
        if not (args.top and args.big and args.out):
            raise SystemExit("--윗줄 --아랫줄 --출력 이 모두 필요합니다")
        build(args.one, args.top, args.big, args.out)
        print("  만듦: %s" % args.out)
        print("  A형(네이버마케팅노트) · rules/썸네일-디자인.md 규격")
        return

    if args.list_cat or args.get_cat:
        cat = args.list_cat or args.get_cat
        posts = listing(args.blog, cat, args.since)
        for r in posts:
            r["blogId"] = args.blog
        print("# categoryNo=%s · %s 이후 %d편" % (cat, args.since, len(posts)))
        for r in posts:
            print("  %s  %s  %s" % (r["date"], r["logNo"], r["title"][:54]))
        if args.get_cat:
            print()
            fetch_covers(posts, ROOT / "이미지" / "가공" / "썸네일소재")
        p = ROOT / args.save
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(posts, ensure_ascii=False, indent=2), encoding="utf-8")
        print("\n  기록: %s" % args.save)
        return

    if args.build_json:
        data = json.loads((ROOT / args.build_json).read_text(encoding="utf-8"))
        for r in data:
            if not r.get("cover") or not r.get("윗줄") or not r.get("아랫줄"):
                print("  건너뜀(재료 부족) %s" % r["logNo"])
                continue
            out = ROOT / "이미지" / "썸네일" / "재작업" / ("%s.jpg" % r["logNo"])
            build(ROOT / r["cover"], r["윗줄"], r["아랫줄"], out)
            print("  만듦 %s  %s / %s" % (r["logNo"], r["윗줄"], r["아랫줄"]))
        return

    ap.print_help()


if __name__ == "__main__":
    main()
