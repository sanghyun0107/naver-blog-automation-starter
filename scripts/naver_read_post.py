# -*- coding: utf-8 -*-
"""naver_read_post.py - **발행된** 글을 읽기만 한다. 고치지 않는다.

2026-11-25 신설. 사용자 지시:
  "글 발행했는데 불필요한 내용들은 다 지웠어 ... 개선해야 할 부분 찾아서"

naver_read.py 는 '임시저장' 글을 읽는다. 발행하고 나면 그 길이 막힌다.
사람이 발행 직전에 지우고 고친 문장을 다시 읽으려면 **발행본**을 꺼내야 한다.
그 문장이 말투 학습기(humanize_diff.py)의 재료다.

  python scripts/naver_read_post.py --최근
  python scripts/naver_read_post.py --글번호 224250000000
  python scripts/naver_read_post.py --최근 --저장 "학습/회고/발행본/<슬러그>.txt"

에디터를 열지 않는다. 저장 버튼·발행 버튼을 누르지 않는다. 화면을 바꾸지 않는다.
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
    const zw = String.fromCharCode(8203);
    const clean = (s) => (s || '').split(zw).join('').trim();
    const root = document.querySelector('.se-main-container');
    if (!root) return {title: '', blocks: [], found: false};

    const te = document.querySelector('.se-title-text, .pcol1, .se-documentTitle');
    const out = [];
    const comps = root.querySelectorAll('.se-component');
    for (const c of comps) {
        if (c.parentElement && c.parentElement.closest('.se-component')) continue;
        const cls = c.className || '';
        let kind = 'text';
        if (cls.includes('se-image')) kind = 'image';
        else if (cls.includes('se-oglink')) kind = 'link';
        else if (cls.includes('se-quotation')) kind = 'quote';
        else if (cls.includes('se-table')) kind = 'table';
        else if (cls.includes('se-horizontalLine')) kind = 'hr';
        else if (cls.includes('se-sticker')) kind = 'sticker';
        else if (cls.includes('se-video')) kind = 'video';
        else if (cls.includes('se-material')) kind = 'toc';
        let t = clean(c.innerText);
        if (kind === 'image') {
            const img = c.querySelector('img');
            const src = img ? (img.getAttribute('src') || '') : '';
            t = src.split('?')[0].split('/').pop();
        }
        if (kind === 'link') {
            const a = c.querySelector('a');
            t = a ? (a.getAttribute('href') || '') : t;
        }
        out.push({kind: kind, text: t});
    }
    const tags = [];
    document.querySelectorAll('.post_tag a, .wrap_tag a, .item_tag').forEach(
        (a) => { const s = clean(a.innerText); if (s) tags.push(s); });
    return {title: te ? clean(te.innerText) : '', blocks: out,
            tags: tags, found: true, url: location.href};
}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--글번호", dest="logno", default="")
    ap.add_argument("--최근", dest="latest", action="store_true",
                    help="블로그 첫 화면의 최신 글을 읽는다")
    ap.add_argument("--확인", dest="check", default="",
                    help="읽은 글 제목에 이 말이 있어야 한다 (안전장치)")
    ap.add_argument("--저장", dest="out", default="")
    ap.add_argument("--headless", action="store_true")
    args = ap.parse_args()

    if not args.logno and not args.latest:
        raise SystemExit("--글번호 또는 --최근 중 하나가 필요합니다.")

    load_env()
    blog_id = os.environ.get("NAVER_BLOG_ID", "")
    if not blog_id:
        raise SystemExit("[.env 설정 필요] NAVER_BLOG_ID")

    if args.logno:
        url = "https://blog.naver.com/%s/%s" % (blog_id, args.logno)
    else:
        url = "https://blog.naver.com/%s" % blog_id

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            profile_dir(), headless=args.headless,
            viewport={"width": 1400, "height": 1000})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        naver_session.load(ctx)
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(6000)

        data = None
        for _ in range(10):
            cands = [page] + list(page.frames)
            for f in cands:
                try:
                    d = f.evaluate(DUMP_JS)
                except Exception:
                    continue
                if d and d.get("found"):
                    data = d
                    break
            if data:
                break
            page.wait_for_timeout(2000)

        if not data:
            ctx.close()
            raise SystemExit("[멈춤] 본문(.se-main-container)을 찾지 못했습니다.")

        title = data.get("title", "")
        blocks = data.get("blocks", [])
        tags = data.get("tags", [])
        print("  주소 : %s" % data.get("url", url))
        print("  제목 : %s" % (title or "(비어 있음)"))

        if args.check and args.check not in title:
            ctx.close()
            raise SystemExit(
                "[안전장치 작동] 제목에 '%s' 가 없습니다. 다른 글입니다. 멈춥니다." % args.check)

        lines = ["# 네이버 발행본 읽기", "", "주소: %s" % data.get("url", url),
                 "제목: %s" % title, ""]
        n_img = n_txt = n_vid = 0
        for b in blocks:
            k, t = b["kind"], b["text"]
            if k == "image":
                n_img += 1
                lines.append("[사진 %d] %s" % (n_img, t))
            elif k == "video":
                n_vid += 1
                lines.append("[영상 %d]" % n_vid)
            elif k == "link":
                lines.append("[링크카드] %s" % t)
            elif k == "quote":
                lines.append("[인용구] %s" % t)
            elif k == "table":
                lines.append("[표] %s" % t.replace("\n", " | "))
            elif k == "toc":
                lines.append("[목차] %s" % t.replace("\n", " / "))
            elif k == "hr":
                lines.append("[구분선]")
            elif k == "sticker":
                lines.append("[스티커]")
            else:
                if t:
                    n_txt += 1
                    lines.append(t)
            lines.append("")
        if tags:
            lines.append("[태그] %s" % " ".join(tags))

        text = "\n".join(lines)
        print("  블록 %d개 (사진 %d · 영상 %d · 글 %d · 태그 %d)"
              % (len(blocks), n_img, n_vid, n_txt, len(tags)))

        if args.out:
            op = Path(args.out)
            if not op.is_absolute():
                op = ROOT / op
            op.parent.mkdir(parents=True, exist_ok=True)
            op.write_text(text, encoding="utf-8")
            print("  저장 : %s" % op)
        else:
            print("")
            print(text)

        ctx.close()


if __name__ == "__main__":
    main()
