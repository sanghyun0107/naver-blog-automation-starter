# -*- coding: utf-8 -*-
"""naver_read.py - 임시저장 글을 **읽기만** 한다. 고치지 않는다.

2026-10-24 신설. 사용자 지시:
  "이 글을 일부 내가 좀 수정을 했거든 ... 임시저장 파일로 네가 들어가서"

naver_editor.py 의 --이어쓰기 는 불러오면서 본문을 **비운다**.
사람이 에디터에서 직접 고친 문장을 읽으려면 비우지 않고 꺼내는 길이 따로 있어야 한다.
이 스크립트는 에디터를 열어 '작성 중인 글' 을 불러온 뒤 제목·본문을 그대로 받아 적는다.

  python scripts/naver_read.py --확인 [[고객사C]]
  python scripts/naver_read.py --확인 [[고객사C]] --저장 vault/40-posts/3-review/[[고객사C]]-발행본.txt

--확인 에 넣은 말이 불러온 글 제목에 없으면 멈춘다. 엉뚱한 글을 읽지 않기 위해서다.
저장 버튼·발행 버튼은 누르지 않는다. 화면을 바꾸지 않는다.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from naver_editor import profile_dir, load_env   # noqa: E402
import naver_session                              # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent

DUMP_JS = r"""
() => {
    const out = [];
    const title = document.querySelector('.se-documentTitle');
    const comps = document.querySelectorAll('.se-component');
    for (const c of comps) {
        if (c.closest('.se-documentTitle')) continue;
        const cls = c.className || '';
        let kind = 'text';
        if (cls.includes('se-image')) kind = 'image';
        else if (cls.includes('se-oglink')) kind = 'link';
        else if (cls.includes('se-quotation')) kind = 'quote';
        else if (cls.includes('se-table')) kind = 'table';
        else if (cls.includes('se-horizontalLine')) kind = 'hr';
        else if (cls.includes('se-sticker')) kind = 'sticker';
        let t = (c.innerText || '').replace(/​/g, '').trim();
        if (kind === 'image') {
            const img = c.querySelector('img');
            t = img ? (img.getAttribute('src') || '').split('?')[0].split('/').pop() : '';
        }
        if (kind === 'link') {
            const a = c.querySelector('a');
            t = a ? (a.getAttribute('href') || '') : t;
        }
        out.push({kind: kind, text: t});
    }
    return {
        title: title ? (title.innerText || '').replace(/​/g, '').trim() : '',
        blocks: out
    };
}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--확인", dest="check", default="",
                    help="불러온 글 제목에 이 말이 있어야 한다 (안전장치)")
    ap.add_argument("--저장", dest="out", default="")
    ap.add_argument("--headless", action="store_true")
    args = ap.parse_args()

    load_env()
    blog_id = os.environ.get("NAVER_BLOG_ID", "")
    if not blog_id:
        raise SystemExit("[.env 설정 필요] NAVER_BLOG_ID")

    from playwright.sync_api import sync_playwright

    url = "https://blog.naver.com/%s/postwrite" % blog_id

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            profile_dir(), headless=args.headless,
            viewport={"width": 1500, "height": 1100})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        naver_session.load(ctx)
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(6000)

        if "nid.naver.com" in page.url:
            ctx.close()
            raise SystemExit("로그인이 필요합니다: python scripts/naver_stats.py --login")

        target = page
        for f in page.frames:
            if "PostWriteForm" in (f.url or "") or "editor" in (f.url or "").lower():
                target = f

        # '작성 중인 글이 있습니다' -> 확인을 눌러 불러온다. 비우지 않는다.
        # 2026-10-24: 팝업이 늦게 떠서 빈 새 글을 읽은 적이 있다. 최대 30초 기다린다.
        got = False
        for _ in range(15):
            for f in [target] + list(page.frames):
                b = f.query_selector(".se-popup-button-confirm")
                if b:
                    label = (b.inner_text() or "").strip()
                    if "발행" in label:
                        ctx.close()
                        raise SystemExit("[멈춤] 버튼에 '발행' 이 있습니다. 누르지 않습니다.")
                    b.click()
                    got = True
                    break
            if got:
                break
            page.wait_for_timeout(2000)
        page.wait_for_timeout(6000)
        print("  임시저장 글 불러옴 (%s)" % ("확인 클릭" if got else "팝업 없음"))

        # 팝업이 없으면 '저장 N' 목록을 열어 제목으로 고른다. 읽기만 하므로 저장하지 않는다.
        if not got and args.check:
            for sel in ("[class*=save_count]", "[class*=save_btn_area]",
                        "[class*=save_btn]", "button:has-text('저장')"):
                try:
                    target.click(sel, timeout=4000)
                    page.wait_for_timeout(2500)
                    break
                except Exception:
                    continue
            rows = target.evaluate(
                """(key) => {
                    const box = document.querySelector(
                        '.se-sidebar-container, .se-popup-container') || document;
                    const els = box.querySelectorAll('li, a');
                    const out = [];
                    for (const el of els) {
                        const s = (el.textContent || '').replace(/\\s+/g, ' ').trim();
                        if (!s || s.length > 160) continue;
                        const r = el.getBoundingClientRect();
                        if (r.width < 60 || r.height < 14) continue;
                        out.push({txt: s, x: r.left + r.width / 2,
                                  y: r.top + r.height / 2, hit: s.includes(key)});
                    }
                    return out;
                }""", args.check)
            print("  저장 글 목록 %d줄" % len(rows))
            for r in rows[:12]:
                print("    %s %s" % ("->" if r["hit"] else "  ", r["txt"][:60]))
            picks = [r for r in rows if r["hit"]]
            if not picks:
                ctx.close()
                raise SystemExit("[멈춤] 목록에서 '%s' 가 들어간 글을 못 찾았습니다." % args.check)
            page.mouse.click(picks[0]["x"], picks[0]["y"])
            page.wait_for_timeout(6000)

        data = target.evaluate(DUMP_JS)
        title = data.get("title", "")
        blocks = data.get("blocks", [])
        print("  제목 : %s" % (title or "(비어 있음)"))

        if args.check and args.check not in title:
            ctx.close()
            raise SystemExit(
                "[안전장치 작동] 제목에 '%s' 가 없습니다. 다른 글입니다. 멈춥니다." % args.check)

        lines = ["# 네이버 임시저장 글 읽기", "", "제목: %s" % title, ""]
        n_img = n_txt = 0
        for b in blocks:
            k, t = b["kind"], b["text"]
            if k == "image":
                n_img += 1
                lines.append("[사진 %d] %s" % (n_img, t))
            elif k == "link":
                lines.append("[링크카드] %s" % t)
            elif k == "quote":
                lines.append("[인용구] %s" % t)
            elif k == "table":
                lines.append("[표] %s" % t.replace("\n", " | "))
            elif k == "hr":
                lines.append("[구분선]")
            elif k == "sticker":
                lines.append("[스티커]")
            else:
                if t:
                    n_txt += 1
                    lines.append(t)
            lines.append("")

        text = "\n".join(lines)
        print("  블록 %d개 (사진 %d · 글 %d)" % (len(blocks), n_img, n_txt))

        if args.out:
            op = Path(args.out)
            op.parent.mkdir(parents=True, exist_ok=True)
            op.write_text(text, encoding="utf-8")
            print("  저장 : %s" % op)
        else:
            print("")
            print(text)

        print("")
        print("  화면은 건드리지 않았습니다. 저장도 발행도 누르지 않았습니다.")
        ctx.close()


if __name__ == "__main__":
    main()
