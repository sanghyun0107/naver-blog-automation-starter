# -*- coding: utf-8 -*-
"""place_capture.py - 네이버 플레이스 화면을 캡처한다. 컨설팅·분석 글의 3층 근거용.

2026-10-13 신설.
로그인하지 않은 깨끗한 창으로 연다 (내 계정 UI 가 화면에 섞이지 않게).
캡처는 이미지/가공/ 에 저장하고, 개인정보가 보이면 scripts/mask_image.py 로 가린다.

    python scripts/place_capture.py 복옥정 --이름 복옥정-플레이스
    python scripts/place_capture.py 복옥정 --이름 복옥정-플레이스 --전체
"""
import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "이미지" / "가공"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("검색어")
    ap.add_argument("--이름", dest="name", required=True, help="저장할 파일 이름 (확장자 빼고)")
    ap.add_argument("--전체", dest="full", action="store_true", help="페이지 전체를 담는다")
    args = ap.parse_args()

    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    url = "https://m.place.naver.com/restaurant/list?query=" + args.검색어
    with sync_playwright() as p:
        b = p.chromium.launch(headless=False)
        ctx = b.new_context(viewport={"width": 430, "height": 932},
                            user_agent=("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                                        "AppleWebKit/605.1.15 (KHTML, like Gecko) "
                                        "Version/17.0 Mobile/15E148 Safari/604.1"))
        page = ctx.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        for _ in range(12):
            page.wait_for_timeout(2000)
            t = (page.inner_text("body") or "")
            if "로딩중" not in t and len(t.strip()) > 30:
                break
        txt = (page.inner_text("body") or "")[:600]
        print("--- 화면에 보이는 글 (앞 600자) ---")
        print(txt)
        print("-----------------------------------")
        out = OUT / (args.name + ".png")
        page.screenshot(path=str(out), full_page=args.full)
        print("저장: %s" % out.relative_to(ROOT))
        page.wait_for_timeout(1500)
        ctx.close()
        b.close()


if __name__ == "__main__":
    main()
