# -*- coding: utf-8 -*-
"""related_posts.py - '이어서 함께 읽으면 좋은 글' 에 넣을 최신 글을 가져온다.

**같은 카테고리 안에서, 주제가 가장 가까운 글 2편**을 넣는 것이 규칙이다.
카테고리 밖에서 고르지 않는다. 고르는 것은 AI 가 한다. 2026-09-12 규칙.

    python scripts/related_posts.py --카테고리 "강의 레퍼런스" --개수 2
    python scripts/related_posts.py --원고 vault/40-posts/2-draft/<슬러그>/<슬러그>.md
    python scripts/related_posts.py --목록            # 카테고리 번호 전체 보기

`--원고` 를 주면 그 원고의 naver_category 를 읽어 자동으로 같은 카테고리에서 가져온다.
"""
import argparse
import html
import json
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
CATS = ROOT / "data" / "categories.json"


def load_env():
    envp = ROOT / ".env"
    if not envp.exists():
        return
    for line in envp.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def cat_map():
    data = json.loads(CATS.read_text(encoding="utf-8"))
    return data.get("카테고리번호", {})


def group_of(name):
    """이 카테고리가 속한 묶음의 카테고리 목록. 묶음이 없으면 자기 자신만."""
    data = json.loads(CATS.read_text(encoding="utf-8"))
    for gname, members in (data.get("카테고리그룹") or {}).items():
        if gname == "설명" or not isinstance(members, list):
            continue
        if name in members:
            return gname, members
    return None, [name]


def find_no(name):
    m = cat_map()
    if name in m:
        return m[name]
    # 공백·조사 차이를 봐준다
    flat = name.replace(" ", "")
    for k, v in m.items():
        if k.replace(" ", "") == flat:
            return v
    return None


def fetch(blog_id, cat_no, n, skip=None):
    """카테고리 글 목록 API 를 쓴다.

    화면을 긁으면 공지글과 인기글 위젯이 섞여 들어와 카테고리가 달라도 같은 글이 나온다.
    이 endpoint 는 categoryNo 로 실제 필터되고 발행 날짜도 준다. 2026-09-12 수정.
    """
    from playwright.sync_api import sync_playwright
    import urllib.parse
    url = ("https://blog.naver.com/PostTitleListAsync.naver?blogId=%s&viewdate="
           "&currentPage=1&categoryNo=%s&parentCategoryNo=&countPerPage=%d"
           % (blog_id, cat_no, max(n + 5, 10)))
    out = []
    with sync_playwright() as p:
        # 브라우저 화면을 거치지 않고 응답 본문을 그대로 받는다.
        # innerText 로 읽으면 JSON 뷰어가 줄을 접어 파싱이 깨진다.
        ctx = p.request.new_context(extra_http_headers={
            "Referer": "https://blog.naver.com/%s" % blog_id,
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                          " (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        })
        r = ctx.get(url, timeout=30000)
        raw = r.text()
        ctx.dispose()
    # 네이버 응답에는 잘못된 이스케이프가 섞여 있어 json.loads 가 깨진다.
    # 필요한 값만 정규식으로 뽑는다. 2026-09-12 수정.
    raw = (raw or "").strip()
    pat = re.compile(
        r'"logNo"\s*:\s*"(\d+)".*?"title"\s*:\s*"(.*?)".*?"addDate"\s*:\s*"(.*?)"',
        re.S)
    for no, title, date in pat.findall(raw):
        if skip and no in skip:
            continue
        out.append({"logNo": no,
                    "title": html.unescape(urllib.parse.unquote_plus(title)).strip(),
                    "date": date.strip(),
                    "url": "https://blog.naver.com/%s/%s" % (blog_id, no)})
    if not out:
        raise SystemExit("글 목록을 읽지 못했습니다. 카테고리 번호를 확인하세요.")
    return out[:n]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--카테고리", "--category", dest="cat")
    ap.add_argument("--개수", "--count", dest="n", type=int, default=2)
    ap.add_argument("--원고", "--post", dest="post")
    ap.add_argument("--후보", "--candidates", dest="cand", type=int, default=0,
                    help="고를 후보를 N개 보여준다 (AI 가 주제로 2편을 고른다)")
    ap.add_argument("--목록", "--list", dest="list", action="store_true")
    args = ap.parse_args()
    load_env()

    if args.list:
        for k, v in sorted(cat_map().items(), key=lambda x: x[0]):
            print("%-28s %s" % (k, v))
        return

    cat = args.cat
    if args.post and not cat:
        txt = Path(args.post).read_text(encoding="utf-8")
        m = re.search(r"^naver_category:\s*(.+)$", txt, re.M)
        if m:
            cat = m.group(1).strip()
    if not cat:
        raise SystemExit("--카테고리 또는 --원고 가 필요합니다.")

    gname, members = group_of(cat)
    no = find_no(cat)
    if not no:
        raise SystemExit("'%s' 의 카테고리 번호가 data/categories.json 에 없습니다.\n"
                         "  python scripts/related_posts.py --목록 으로 확인하세요." % cat)

    blog_id = os.environ.get("NAVER_BLOG_ID", "")
    if not blog_id:
        raise SystemExit("[.env 설정 필요] NAVER_BLOG_ID")

    if args.cand:
        posts = []
        for m in members:
            mno = find_no(m)
            if not mno:
                print("  [건너뜀] '%s' 의 번호가 없습니다" % m)
                continue
            for it in fetch(blog_id, mno, args.cand):
                it["cat"] = m
                posts.append(it)
        posts.sort(key=lambda x: x["logNo"], reverse=True)
        label = ("%s 묶음 (%s)" % (gname, " · ".join(members))) if gname else cat
        print("")
        print("# %s — 후보 %d편. 이 중에서 주제가 가까운 2편을 고른다" % (label, len(posts)))
        print("")
        for i, p in enumerate(posts, 1):
            print("%2d. [%s] %s  (%s)" % (i, p.get("cat", cat), p["title"], p.get("date", "")))
            print("    %s" % p["url"])
        print("")
        print("이 목록 밖의 글은 고르지 않는다.")
        print("")
        return

    posts = fetch(blog_id, no, args.n)
    print("")
    print("# %s (categoryNo=%s) 최신 %d편" % (cat, no, len(posts)))
    print("")
    for i, p in enumerate(posts, 1):
        print("%d. %s  (%s)" % (i, p["title"], p.get("date", "")))
        print("   %s" % p["url"])
    print("")
    print("원고 하단에 이렇게 넣습니다:")
    print("")
    for p in posts:
        print("ZZLINK:%sZZ" % p["url"])
        print("")
        print(p["url"])
        print("")


if __name__ == "__main__":
    main()
