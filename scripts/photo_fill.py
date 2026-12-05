# -*- coding: utf-8 -*-
"""photo_fill.py - 임시저장 글에 남아 있는 ZZSLOT 토큰 자리에 사진 한 장만 끼워 넣는다.

2026-11-03 신설. 사용자 지시: "사진 2번 자리에 넣어줘"

왜 필요한가
-----------
`naver_editor.py --사진만` 은 **이미 들어간 사진을 바꾸는** 도구다.
업로드가 실패해 `ZZSLOT2ZZ` 글자만 남은 자리는 바꿀 사진이 없어서 못 쓴다.
그렇다고 전체를 다시 넣으면 본문을 지우고 사진을 전부 다시 올린다 — 한 장 때문에 너무 크다.

이 스크립트는 **그 토큰 한 자리만** 건드린다. 본문도 다른 사진도 그대로 둔다.

    python scripts/photo_fill.py --글고르기 "[[주최 단체]]" --슬롯 2 --사진 이미지/가공/남도아카데미-155919.jpg

발행 버튼은 누르지 않는다 (CLAUDE.md 0장 1).
"""
import argparse
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from naver_editor import (profile_dir, load_env, photo_button,  # noqa: E402
                          caret_to_token, guard_button, ROWS_JS_PICK)
import naver_session  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--글고르기", dest="pick", required=True)
    ap.add_argument("--슬롯", dest="slot", type=int, default=0)
    ap.add_argument("--뒤에", dest="after", default="",
                    help="이 문장이 있는 문단 바로 뒤에 넣는다 (토큰이 이미 지워졌을 때)")
    ap.add_argument("--사진", dest="photo", required=True)
    ap.add_argument("--headless", action="store_true")
    args = ap.parse_args()

    photo = Path(args.photo)
    if not photo.exists():
        raise SystemExit("사진을 못 찾았습니다: %s" % photo)
    token = "ZZSLOT%dZZ" % args.slot

    load_env()
    blog_id = os.environ.get("NAVER_BLOG_ID", "")
    if not blog_id:
        raise SystemExit("[.env 설정 필요] NAVER_BLOG_ID")

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            profile_dir(), headless=args.headless,
            viewport={"width": 1500, "height": 1100})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        naver_session.load(ctx)
        page.goto("https://blog.naver.com/%s/postwrite" % blog_id,
                  wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(8000)
        if "nid.naver.com" in page.url:
            ctx.close()
            raise SystemExit("로그인이 필요합니다: python scripts/naver_stats.py --login")

        target = page
        for f in page.frames:
            if "PostWriteForm" in (f.url or "") or "editor" in (f.url or "").lower():
                target = f

        # 저장 글 목록에서 고른다
        for _ in range(4):
            for sel in ("[class*=save_count]", "[class*=save_btn_area]",
                        "[class*=save_btn]", "button:has-text('저장')"):
                try:
                    target.click(sel, timeout=2000)
                    page.wait_for_timeout(2500)
                except Exception:
                    continue
                if target.evaluate(ROWS_JS_PICK, args.pick):
                    break
            if target.evaluate(ROWS_JS_PICK, args.pick):
                break
            page.wait_for_timeout(1500)

        hit = target.evaluate(ROWS_JS_PICK, args.pick)
        if not hit:
            ctx.close()
            raise SystemExit("[멈춤] 목록에서 '%s' 를 못 찾았습니다." % args.pick)
        page.mouse.click(hit["x"], hit["y"])
        page.wait_for_timeout(5000)

        title = target.evaluate(
            "() => { const e=document.querySelector('.se-documentTitle');"
            " return e ? (e.innerText||'').replace(/\\u200b/g,'').trim() : ''; }")
        print("  열린 글 : %s" % title)
        if args.pick not in title:
            ctx.close()
            raise SystemExit("[안전장치] 제목에 '%s' 가 없습니다. 멈춥니다." % args.pick)

        body = target.inner_text("body") or ""
        if args.after:
            hit2 = target.evaluate(
                """(key) => {
                    for (const el of document.querySelectorAll('.se-text-paragraph')) {
                        const s = (el.innerText || '').replace(/\u200b/g, '');
                        if (s.includes(key)) {
                            const r = el.getBoundingClientRect();
                            return {x: r.right - 8, y: r.top + r.height / 2};
                        }
                    }
                    return null;
                }""", args.after)
            if not hit2:
                ctx.close()
                raise SystemExit("[멈춤] '%s' 문단을 못 찾았습니다." % args.after[:24])
            page.mouse.click(hit2["x"], hit2["y"])
            page.wait_for_timeout(400)
            page.keyboard.press("End")
            page.wait_for_timeout(200)
            page.keyboard.press("Enter")
            page.wait_for_timeout(700)
        else:
            if token not in body:
                ctx.close()
                raise SystemExit("[멈춤] 본문에 %s 가 없습니다. --뒤에 로 자리를 지정하세요." % token)
            if not caret_to_token(page, target, token):
                ctx.close()
                raise SystemExit("[멈춤] %s 자리에 커서를 두지 못했습니다." % token)
            page.keyboard.press("End")
            for _ in range(len(token) + 2):
                page.keyboard.press("Backspace")
                page.wait_for_timeout(40)
            page.wait_for_timeout(600)

        btn = photo_button(target)
        if not btn:
            ctx.close()
            raise SystemExit("[멈춤] 사진 버튼을 못 찾았습니다.")

        last = ""
        for _try in range(3):
            try:
                with page.expect_file_chooser(timeout=25000) as fc:
                    btn.click()
                fc.value.set_files(str(photo))
                last = ""
                break
            except Exception as e:
                last = str(e).splitlines()[0][:70]
                page.wait_for_timeout(3000)
                btn = photo_button(target) or btn
        if last:
            ctx.close()
            raise SystemExit("[실패] 사진 업로드: %s" % last)

        for _ in range(60):
            page.wait_for_timeout(500)
            if not target.query_selector(".se-image-uploading, .se-loading"):
                break
        page.wait_for_timeout(1200)
        print("  %s 자리에 넣음: %s" % (token, photo.name))

        # 임시저장
        saved = False
        for f in [target] + list(page.frames):
            for b in f.query_selector_all("button"):
                t = (b.inner_text() or "").strip()
                if t in ("저장", "임시저장"):
                    guard_button(t)
                    b.click()
                    saved = True
                    break
            if saved:
                break
        page.wait_for_timeout(4000)
        print("  임시저장 %s" % ("완료" if saved else "버튼을 못 찾음 — 화면에서 직접 저장하세요"))
        print("  본문과 다른 사진은 건드리지 않았습니다. 발행 버튼은 누르지 않습니다.")
        page.wait_for_timeout(30000)
        ctx.close()


if __name__ == "__main__":
    main()
