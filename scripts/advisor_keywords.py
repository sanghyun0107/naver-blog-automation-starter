# -*- coding: utf-8 -*-
"""advisor_keywords.py - 크리에이터 어드바이저에서 '유입검색어' 를 가져온다.

2026-10-17 신설. 사용자 지시:
  "creator-advisor.naver.com/naver_blog/[[블로그ID]] 이것도 참고해서 앞으로 제목 키워드 잡는데 참고하도록 해"

검색광고 API 의 검색량은 **세상 전체가 치는 말**이고,
여기 숫자는 **내 블로그에 실제로 들어온 말**이다. 둘은 다르다.
제목 키워드를 고를 때 kwpick(검색량) 과 이 표(실유입) 를 같이 본다.

    python scripts/advisor_keywords.py
    python scripts/advisor_keywords.py --날짜 2026-10-16 --개수 40

결과는 data/advisor_keywords.json 에 날짜별로 쌓는다. 화면도 캡처해 둔다.
로그인은 naver_editor 와 같은 프로필을 쓴다. 비밀번호는 다루지 않는다.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from naver_editor import profile_dir, load_env   # noqa: E402
import naver_session                              # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "advisor_keywords.json"
SHOT = ROOT / "이미지" / "가공"

ROW = re.compile(r"^(.{2,40}?)\s+([\d.]+)\s*%$")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--날짜", dest="date", default="")
    ap.add_argument("--개수", dest="n", type=int, default=30)
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--캡처", dest="shot", action="store_true", help="화면도 저장한다")
    args = ap.parse_args()

    load_env()
    blog_id = os.environ.get("NAVER_BLOG_ID", "")
    if not blog_id:
        raise SystemExit("[.env 설정 필요] NAVER_BLOG_ID")

    from playwright.sync_api import sync_playwright

    url = "https://creator-advisor.naver.com/naver_blog/%s/inflow-analysis" % blog_id
    rows, when = [], ""

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            profile_dir(), headless=args.headless, viewport={"width": 1500, "height": 1100})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        naver_session.load(ctx)
        page.goto(url, wait_until="domcontentloaded", timeout=60000)

        for _ in range(12):
            page.wait_for_timeout(2000)
            if "유입검색어" in (page.inner_text("body") or ""):
                break

        if "nid.naver.com" in page.url:
            ctx.close()
            raise SystemExit("로그인이 필요합니다: python scripts/naver_stats.py --login")

        try:
            page.get_by_text("유입검색어 분석", exact=False).first.click(timeout=10000)
            page.wait_for_timeout(5000)
        except Exception as e:
            print("  [탭 클릭 실패] %s" % str(e).splitlines()[0][:60])

        # '더보기' 가 있으면 눌러서 목록을 펼친다
        for _ in range(4):
            try:
                page.get_by_text("더보기", exact=True).first.click(timeout=3000)
                page.wait_for_timeout(1500)
            except Exception:
                break

        body = page.inner_text("body") or ""
        m = re.search(r"(20\d\d)\.\s*(\d{1,2})\.\s*(\d{1,2})", body)
        when = "%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3))) if m else args.date

        skip = ("유입경로", "유입검색어", "게시글", "동영상", "클립", "더보기",
                "이전 기간", "다음 기간", "달력보기")
        for line in body.split("\n"):
            line = line.strip()
            mm = ROW.match(line)
            if not mm:
                continue
            label = mm.group(1).strip()
            if any(s in label for s in skip):
                continue
            rows.append({"keyword": label, "pct": float(mm.group(2))})

        # 화면 글이 '검색어' 와 '%' 가 줄로 나뉘는 경우도 있다
        if not rows:
            lines = [l.strip() for l in body.split("\n") if l.strip()]
            for i, l in enumerate(lines[:-1]):
                nxt = lines[i + 1]
                if re.fullmatch(r"[\d.]+\s*%", nxt) and 1 < len(l) < 40 \
                        and not any(s in l for s in skip):
                    rows.append({"keyword": l, "pct": float(nxt.replace("%", ""))})

        if args.shot:
            SHOT.mkdir(parents=True, exist_ok=True)
            sp = SHOT / ("어드바이저-유입검색어-%s.png" % (when or "오늘"))
            page.screenshot(path=str(sp))
            print("  캡처: %s" % sp.relative_to(ROOT))

        ctx.close()

    rows = rows[:args.n]
    if not rows:
        print("  유입검색어를 한 줄도 못 읽었습니다. 화면 구조가 바뀌었을 수 있습니다.")
        print("  --캡처 로 화면을 저장해 눈으로 확인하세요.")
        return

    OUT.parent.mkdir(parents=True, exist_ok=True)
    db = {}
    if OUT.exists():
        try:
            db = json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:
            db = {}
    key = when or dt.date.today().isoformat()
    db[key] = rows
    OUT.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")

    print("")
    print("# 유입검색어 %s  (내 블로그에 실제로 들어온 말)" % key)
    for r in rows:
        print("  %-34s %5.2f%%" % (r["keyword"][:34], r["pct"]))
    print("")
    print("  기록: %s" % OUT.relative_to(ROOT))
    print("  검색광고 API 의 검색량은 '세상이 치는 말', 이 표는 '내게 들어온 말' 이다. 같이 본다.")


if __name__ == "__main__":
    main()
