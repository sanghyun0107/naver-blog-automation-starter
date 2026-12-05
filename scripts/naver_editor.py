# -*- coding: utf-8 -*-
"""naver_editor.py - 네이버 스마트에디터에 원고를 넣는다. 임시저장까지만.

★ 안전장치 (rules/안전장치.md)
  - '발행' 버튼을 클릭하는 코드가 이 파일에 없다.
  - 클릭 직전 버튼 텍스트를 검증해 '발행' 이 포함되면 그 자리에서 중단한다.
  - 비밀번호를 다루지 않는다. 최초 1회 사용자가 직접 로그인한 프로필을 재사용한다.
  - 쓰다 만 임시저장 글이 있으면 덮어쓰지 않고 멈춘다.

★ 이 스크립트는 보조 수단이다.
  네이버 에디터는 iframe + 클립보드 서식 붙여넣기 구조라 UI 가 바뀌면 자주 깨진다.
  주 경로는 Claude in Chrome(에이전트 브라우징)으로 눈앞에서 채우는 방식이다.
  ( .claude/commands/발행.md 참고 )

    python scripts/naver_editor.py vault/40-posts/3-review/<슬러그>/<슬러그>.md --dry-run
    python scripts/naver_editor.py vault/40-posts/3-review/<슬러그>/<슬러그>.md --go
"""
import argparse
import time
import json
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

# 소제목을 네이버 인용구(버티컬 라인)로 넣을지 판정한다. 2026-11-25 확장.
#   1. 2.   번호 소제목            (2026-10-09 사용자 지시)
#   Q. Q1)  인터뷰 질문            (인터뷰 버전)
#   ...?    질문형 소제목          (칼럼니스트 버전 / GEO)
HEAD_QUOTE = re.compile(r'^\s*(?:\d+[.)]|Q\s*\d*\s*[.:)])\s*\S|.*[?？]\s*$')

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN_BUTTON = ["발행", "publish", "Publish"]
ALLOWED_SAVE = ["저장"]
TOC_TOKEN = "ZZTOCZZ"
# 형광펜 색. 쨍한 노랑(#fef244)은 본문에서 부담스러워 파스텔로 낮췄다. 2026-09-11
HIGHLIGHT = "#fff5b1"
TOC_HEADER_BG = "#00c471"


sys.path.insert(0, str(Path(__file__).resolve().parent))
import naver_session


# 저장 글 목록 줄 읽기 (2026-10-24). 목록 컨테이너의 클래스가 자주 바뀌어서
# 컨테이너를 못 찾으면 문서 전체로 흘려보낸다. 대신 li/a 와 크기로 좁힌다.
ROWS_JS_COUNT = r"""
() => {
    const box = document.querySelector(
        '.se-sidebar-container, .se-popup-container') || document;
    let n = 0;
    for (const el of box.querySelectorAll('li, a')) {
        const s = (el.textContent || '').replace(/\s+/g, ' ').trim();
        if (!s || s.length > 160) continue;
        const r = el.getBoundingClientRect();
        if (r.width > 60 && r.height > 14) n++;
    }
    return n;
}
"""

ROWS_JS_PICK = r"""
(key) => {
    const box = document.querySelector(
        '.se-sidebar-container, .se-popup-container') || document;
    for (const el of box.querySelectorAll('li, a')) {
        const s = (el.textContent || '').replace(/\s+/g, ' ').trim();
        if (!s || s.length > 160 || !s.includes(key)) continue;
        const r = el.getBoundingClientRect();
        if (r.width > 60 && r.height > 14)
            return {x: r.left + r.width / 2, y: r.top + r.height / 2,
                    txt: s.slice(0, 70)};
    }
    return null;
}
"""


def load_env():
    envp = ROOT / ".env"
    if not envp.exists():
        return
    for line in envp.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def profile_dir():
    p = os.environ.get("NAVER_PROFILE_DIR", "")
    if not p:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        p = str(Path(base) / "naver-blog-auto" / "profile")
    if "onedrive" in p.lower():
        raise SystemExit("[안전장치] 프로필을 OneDrive 밖으로 옮기세요: %s" % p)
    Path(p).mkdir(parents=True, exist_ok=True)
    return p


def split_frontmatter(text):
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    fm = {}
    for line in text[3:end].splitlines():
        line = line.strip()
        if line and not line.startswith("#") and ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip().strip("'\"")
    return fm, text[end + 4:]


def headings(body):
    """본문 소제목. 목차(미리 보기) 항목이 된다. 꼬리 소제목은 뺀다."""
    out = []
    for line in body.splitlines():
        m = re.match(r"^#{2,4}\s+(\S.*)$", line.strip())
        if m and "이어서" not in m.group(1):
            out.append(m.group(1).strip())
    return out


def toc_block(body):
    """목차 항목. 번호를 붙이지 않는다.

    '1. ' 로 시작하는 줄을 타이핑하면 에디터가 자동으로 번호 목록으로 바꾸면서
    제 번호를 또 붙인다. 그래서 '2. 2. Q...' 가 됐다. 번호는 에디터가 매기게 둔다.
    """
    hs = headings(body)
    if not hs:
        return ""
    return "\n".join(["미리 보기"] + hs)


def to_plain(body):
    """에디터에 넣을 평문. 이미지 슬롯 표시는 남겨 사람이 알아보게 한다."""
    body = body.replace("ZZTOCZZ", toc_block(body))
    out = []
    for line in body.splitlines():
        s = line.rstrip()
        s = re.sub(r"^#{1,6}\s*", "", s)          # 소제목 표시
        s = re.sub(r"^>\s?", "", s)               # 인용구 표시
        s = re.sub(r"==([^=]*)==", r"\1", s)      # 형광펜
        s = re.sub(r"\*\*([^*]*)\*\*", r"\1", s)  # 굵게
        out.append(s)
    return "\n".join(out)


def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def inline(t):
    """==형광== / **굵게** 를 HTML 로."""
    t = esc(t)
    t = re.sub(r"==([^=]+)==",
               '<span style="background-color:%s">\\1</span>' % HIGHLIGHT, t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
    # 평문 URL 은 에디터에서 링크가 안 걸린다. a 태그로 감싼다.
    t = re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', t)
    return t


def toc_table_html(body):
    """미리 보기 목차를 '표'로 만든다. 에디터 표 기능으로 들어간다."""
    hs = headings(body)
    if not hs:
        return ""
    rows = ['<tr><td style="background-color:%s;color:#ffffff;'
            'text-align:center;padding:10px"><b>미리 보기</b></td></tr>' % TOC_HEADER_BG]
    # 2026-11-03: 소제목이 이미 '1. ' 로 시작하는 글에서 번호가 두 번 붙었다
    # ('1. 1. 많이 보이면...'). 소제목에 번호가 있으면 그대로 쓴다.
    for i, h in enumerate(hs, 1):
        label = h if re.match(r"^\d+[.)]\s", h) else "%d. %s" % (i, h)
        rows.append('<tr><td style="padding:10px">%s</td></tr>' % esc(label))
    return ('<table border="1" style="border-collapse:collapse;width:100%">'
            + "".join(rows) + "</table>")


def md_table_html(rows):
    """마크다운 표 줄 목록을 HTML 표로."""
    cells = []
    for r in rows:
        r = r.strip().strip("|")
        if re.fullmatch(r"[\s:|-]+", r):      # |---|---| 구분선
            continue
        cells.append([c.strip() for c in r.split("|")])
    if not cells:
        return ""
    out = ['<table border="1" style="border-collapse:collapse;width:100%">']
    for i, row in enumerate(cells):
        tag = "th" if i == 0 else "td"
        bg = ' style="background-color:#f2f2f2;padding:8px"' if i == 0 else ' style="padding:8px"'
        out.append("<tr>" + "".join("<%s%s>%s</%s>" % (tag, bg, inline(c), tag)
                                    for c in row) + "</tr>")
    out.append("</table>")
    return "".join(out)


# 2026-11-14: 빈 줄 자리에 빈 문단을 넣어 봤다가 **되돌렸다.**
# 사용자 확인: "모바일에서 줄 간격이 너무 많이 떨어져 있잖아. 원래 상태로 돌려줘, 다시 붙여서"
# 네이버 에디터는 문단마다 이미 여백을 준다. 거기에 빈 문단을 또 넣으면 폰에서 글이 흩어진다.
SPACER = False


def to_html(body):
    """원고를 에디터에 붙여넣을 HTML 로. 표·인용구·형광펜·소제목을 살린다."""
    # 2026-12-03: HTML 주석(<!-- ... -->)을 버린다.
    # [[고객매장A]] 글에서 `ZZSLOT1ZZ <!-- 슬롯1: ... -->` 처럼 토큰 옆에 메모를 달았더니
    # 사진 9장이 전부 '자리를 못 찾음' 으로 떨어졌다. insert_photos 는 문단 글자가
    # 토큰과 **정확히 같을 때만** 자리로 인정한다. 하단 `※ 보충 필요:` 주석도
    # 본문에 글자로 들어갔다. 주석은 사람이 보라고 쓴 것이지 글의 내용이 아니다.
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    marked = body.replace(TOC_TOKEN, "ZZTOCHTMLZZ")
    out, tbl, quote = [], [], []

    def flush_tbl():
        if tbl:
            emit("table", md_table_html(tbl))
            del tbl[:]

    def flush_quote():
        if quote:
            emit("quote", "<blockquote>"
                 + "<br>".join(inline(q) for q in quote) + "</blockquote>")
            del quote[:]

    # 2026-11-14 사용자 지시: "가장 최적화되도록 줄 간격도 잘 맞춰주고"
    # 원고의 빈 줄을 통째로 버리고 있었다. 그래서 에디터에서 모든 문단이 한 덩어리로 붙었다.
    # 빈 줄이 있던 자리에 빈 문단(<p><br></p>)을 하나 넣는다.
    # 소제목(h3·번호 인용구)은 자기 여백이 있으므로 그 앞뒤에는 넣지 않는다.
    kinds = []
    gap = [False]

    def emit(kind, h):
        if (SPACER and gap[0] and kinds and kind in ("p", "slot", "table")
                and kinds[-1] in ("p", "slot", "table")):
            out.append("<p><br></p>")
            kinds.append("gap")
        gap[0] = False
        out.append(h)
        kinds.append(kind)

    for line in marked.splitlines():
        t = line.strip()
        if t.startswith("|"):
            flush_quote()
            tbl.append(t)
            continue
        flush_tbl()
        if t.startswith(">"):
            quote.append(re.sub(r"^>\s?", "", t))
            continue
        flush_quote()
        if not t:
            gap[0] = True
            continue
        if t == "ZZTOCHTMLZZ":
            emit("toc", toc_table_html(body))
            continue
        m = re.match(r"^(#{2,6})\s+(.*)$", t)
        if m:
            htxt = m.group(2)
            # 2026-10-09 사용자 지시: "번호로 매긴 소제목은 인용구를 써주도록 해 백경처럼"
            # 번호가 붙은 소제목만 네이버 인용구(버티컬 라인)로 넣는다.
            # 목차는 markdown 의 '##' 를 따로 읽으므로 영향받지 않는다.
            #
            # 2026-11-25 사용자 지시: "억지로 넘버링을 하지는 말고 ... GEO에 인용되는 걸 반영"
            # 번호를 빼면 소제목이 밋밋한 h3 로 들어가 글 생김새가 달라졌다.
            # 질문형 소제목(`## ...?`)과 인터뷰 질문(`## Q. ...`)도 같은 인용구로 넣는다.
            # 발행본 대조: 나리타산 키쿠야 인터뷰([[글번호]])의 Q 12개가 전부 인용구다.
            if HEAD_QUOTE.search(htxt):
                # 2026-10-09 사용자 지정: 세로선(버티컬 라인) 인용구. 굵게 하지 않는다.
                # se-l-quotation_line 은 네이버 에디터의 '라인' 인용구 클래스다.
                emit("head",
                    '<blockquote class="se-quotation-container se-l-quotation_line"'
                    ' style="border-left:4px solid #3b3b3b;padding-left:14px;'
                    'margin:28px 0 14px 0;color:#555;font-weight:normal">%s</blockquote>'
                    % inline(htxt))
            else:
                emit("head", "<h3><b>%s</b></h3>" % inline(htxt))
            continue
        if re.fullmatch(r"ZZSLOT\d+ZZ", t) or re.fullmatch(r"ZZ(?:PLACE|LINK):.+ZZ", t):
            emit("slot", '<p style="color:#b0b0b0">%s</p>' % esc(t))
            continue
        emit("p", "<p>%s</p>" % inline(t))
    flush_tbl()
    flush_quote()
    return "".join(out)


def load_image_map(md_path):
    """<원고 폴더>/이미지매핑.json 에서 슬롯 -> 사진 경로를 읽는다."""
    p = Path(md_path).parent / "이미지매핑.json"
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}
    out = {}
    for k, v in (data.get("슬롯") or {}).items():
        f = Path(v)
        if not f.is_absolute():
            f = ROOT / v
        if f.exists():
            out[str(k)] = str(f)
        else:
            print("  [사진 없음] 슬롯 %s -> %s" % (k, v))
    return out


def photo_button(target):
    """툴바의 '사진' 버튼."""
    for sel in ('button[data-name="image"]', 'button[data-log="ect.photo"]',
                '.se-toolbar-item-image button', 'button:has-text("사진")'):
        try:
            el = target.query_selector(sel)
            if el:
                return el
        except Exception:
            continue
    return None


def replace_photo(page, target, idx, path):
    """문서의 idx 번째(1부터) 이미지를 새 사진으로 바꾼다. 본문 글은 건드리지 않는다.

    2026-10-11 신설. 썸네일 한 장을 바꾸려고 33장을 다시 올리던 것을 없애려는 것이다.
    """
    box = target.evaluate(
        """(i) => {
            const imgs = Array.from(document.querySelectorAll('.se-component.se-image'));
            const el = imgs[i - 1];
            if (!el) return {total: imgs.length};
            el.scrollIntoView({block: 'center'});
            const r = el.getBoundingClientRect();
            return {x: r.left + r.width / 2, y: r.top + r.height / 2, total: imgs.length};
        }""",
        idx,
    )
    if not box or "x" not in box:
        return False, "이미지 %d번이 없다 (문서에 %d장)" % (idx, (box or {}).get("total", 0))

    page.mouse.click(box["x"], box["y"])
    page.wait_for_timeout(500)
    page.keyboard.press("Delete")
    page.wait_for_timeout(800)

    btn = photo_button(target)
    if not btn:
        return False, "사진 버튼을 못 찾음"
    # 2026-11-03: 두 번째 사진이 늘 같은 자리에서 타임아웃이 났다. 파일 탓이 아니라
    # 앞 사진을 넣은 직후 에디터가 아직 준비되지 않은 탓이다. 기다렸다가 두 번 시도한다.
    last = ""
    for attempt in range(2):
        try:
            with page.expect_file_chooser(timeout=25000) as fc:
                btn.click()
            fc.value.set_files(path)
            last = ""
            break
        except Exception as ex:
            last = str(ex).splitlines()[0][:60]
            page.wait_for_timeout(3000)
            btn = photo_button(target) or btn
    if last:
        return False, last

    for _ in range(40):
        page.wait_for_timeout(500)
        n = target.evaluate(
            "() => document.querySelectorAll('.se-component.se-image').length")
        if n >= box["total"]:
            break
    return True, ""


def insert_photos(page, target, images):
    """ZZSLOT 자리를 실제 사진으로 바꾼다. 위에서부터 하나씩."""
    done, failed = 0, []
    for n in sorted(images, key=lambda x: int(x)):
        token = "ZZSLOT%sZZ" % n
        box = target.evaluate(
            """(tok) => {
                const ps = Array.from(document.querySelectorAll(
                    '.se-text-paragraph, .se-component-content p, p'));
                for (const el of ps) {
                    if ((el.textContent || '').trim() === tok) {
                        el.scrollIntoView({block: 'center'});
                        const r = el.getBoundingClientRect();
                        return {x: r.left + 8, y: r.top + r.height / 2};
                    }
                }
                return null;
            }""",
            token,
        )
        if not box:
            failed.append("%s (자리를 못 찾음)" % token)
            continue

        page.mouse.click(box["x"], box["y"])
        page.wait_for_timeout(250)
        # 자리표시 글자를 지우고 그 자리에 사진을 넣는다
        page.keyboard.press("Home")
        page.keyboard.press("Shift+End")
        page.keyboard.press("Delete")
        page.wait_for_timeout(250)

        btn = photo_button(target)
        if not btn:
            failed.append("%s (사진 버튼을 못 찾음)" % token)
            break
        # 2026-11-03: 늘 **두 번째 사진**에서만 타임아웃이 났다. 파일 탓이 아니라
        # 앞 사진 업로드 직후 에디터가 아직 준비되지 않은 탓이다. 기다렸다 두 번 시도한다.
        last = ""
        for attempt in range(2):
            try:
                with page.expect_file_chooser(timeout=25000) as fc:
                    btn.click()
                fc.value.set_files(images[n])
                last = ""
                break
            except Exception as e:
                last = str(e).splitlines()[0][:60]
                page.wait_for_timeout(3000)
                btn = photo_button(target) or btn
        if last:
            failed.append("%s (%s)" % (token, last))
            continue

        # 업로드가 끝날 때까지 기다린다
        for _ in range(40):
            page.wait_for_timeout(500)
            if not target.query_selector(".se-image-uploading, .se-loading"):
                break
        page.wait_for_timeout(700)
        done += 1
        print("  사진 %s/%s 넣음 (%s)" % (done, len(images), Path(images[n]).name))
    return done, failed


def insert_place(page, target, keyword):
    """툴바 '장소' 로 네이버 플레이스 카드를 넣는다."""
    btn = target.query_selector('button[data-name="map"]')
    if not btn:
        return False, "장소 버튼을 못 찾음"
    btn.click()
    page.wait_for_timeout(2500)
    try:
        page.fill("input.react-autosuggest__input", keyword)
        page.click(".se-place-search-button")
        page.wait_for_timeout(4000)
        items = page.query_selector_all(".se-place-map-search-result-item")
        if not items:
            page.click(".se-popup-close-button")
            return False, "검색 결과 없음: %s" % keyword
        first = (items[0].inner_text() or "").replace("\n", " / ")[:60]
        items[0].click()
        page.wait_for_timeout(1200)
        # '추가' 를 눌러야 '확인' 이 열린다. 이 단계를 빼면 확인이 disabled 로 남는다.
        add = page.query_selector(".se-place-add-button")
        if add:
            add.click()
            page.wait_for_timeout(1200)
        page.click(".se-popup-button-confirm", timeout=10000)
        page.wait_for_timeout(2500)
        return True, first
    except Exception as e:
        try:
            page.click(".se-popup-close-button")
        except Exception:
            pass
        return False, str(e).splitlines()[0][:60]


def insert_link(page, target, url):
    """툴바 '링크' 로 링크 카드(og) 를 넣는다. 평문 URL 은 링크가 안 걸린다."""
    btn = target.query_selector('button[data-name="oglink"]')
    if not btn:
        return False, "링크 버튼을 못 찾음"
    btn.click()
    page.wait_for_timeout(2000)
    try:
        page.fill(".se-popup-oglink-input", url)
        page.click(".se-popup-oglink-button")
        page.wait_for_timeout(4000)
        page.click(".se-popup-button-confirm")
        page.wait_for_timeout(2500)
        return True, url
    except Exception as e:
        try:
            page.click(".se-popup-close-button")
        except Exception:
            pass
        return False, str(e).splitlines()[0][:60]


def caret_to_token(page, target, token):
    """자리표시 문단에 커서를 놓고 그 줄을 지운다. 못 찾으면 False."""
    box = target.evaluate(
        """(tok) => {
            const ps = Array.from(document.querySelectorAll(
                '.se-text-paragraph, .se-component-content p, p'));
            for (const el of ps) {
                if ((el.textContent || '').trim() === tok) {
                    el.scrollIntoView({block: 'center'});
                    const r = el.getBoundingClientRect();
                    return {x: r.left + 8, y: r.top + r.height / 2};
                }
            }
            return null;
        }""",
        token,
    )
    if not box:
        return False
    page.mouse.click(box["x"], box["y"])
    page.wait_for_timeout(250)
    page.keyboard.press("Home")
    page.keyboard.press("Shift+End")
    page.keyboard.press("Delete")
    page.wait_for_timeout(250)
    return True


def insert_cards(page, target, body):
    """ZZPLACE / ZZLINK 자리표시를 장소 카드·링크 카드로 바꾼다."""
    done, failed = 0, []
    for m in re.finditer(r"ZZ(PLACE|LINK):([^\n]+?)ZZ", body):
        kind, val = m.group(1), m.group(2).strip()
        token = m.group(0)
        if not caret_to_token(page, target, token):
            failed.append("%s (자리를 못 찾음)" % token)
            continue
        if kind == "PLACE":
            ok, info = insert_place(page, target, val)
        else:
            ok, info = insert_link(page, target, val)
        if ok:
            done += 1
            print("  %s 카드 넣음 (%s)" % ("장소" if kind == "PLACE" else "링크", info))
        else:
            failed.append("%s (%s)" % (token, info))
    return done, failed


def guard_button(text):
    for f in FORBIDDEN_BUTTON:
        if f in (text or ""):
            raise SystemExit(
                "[안전장치 작동] 버튼 텍스트에 '%s' 가 있습니다. 여기서 멈춥니다.\n"
                "  발행은 사람이 누릅니다." % f
            )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--go", action="store_true", help="실제로 에디터에 입력 (기본은 dry-run)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--사진없이", "--nophoto", dest="사진없이", action="store_true",
                    help="사진 업로드를 건너뛴다 (자리표시만 남긴다)")
    ap.add_argument("--새글", "--new", dest="새글", action="store_true",
                    help="쓰다 만 글이 있어도 새 글로 시작 (기존 임시저장 글은 남는다)")
    # 2026-10-09 사용자 지시: "기존 임시저장글에서 수정해주도록 해 계속 재발행을 하지 말고"
    # 2026-10-11 사용자 지적: 썸네일 한 장 바꾸려고 전체를 다시 넣었다.
    # 본문은 건드리지 않고 지정한 사진만 바꾸는 모드.
    ap.add_argument("--사진만", "--photoonly", dest="사진만", default="",
                    help="본문은 그대로 두고 이 슬롯 번호의 사진만 바꾼다 (예: --사진만 1 또는 1,5,7)")
    # 2026-10-12 사용자 지시: "수정 요청할 때 전체글 다시 작성하지 말고 기존 임시저장글에서 수정해줘"
    # --이어쓰기 는 '가장 최근에 손댄 글' 만 불러온다. 어느 글인지 지정할 수 없다.
    # 이 옵션은 저장 글 목록을 열어 제목으로 찾아 그 글을 연다.
    ap.add_argument("--글고르기", "--pick", dest="글고르기", default="",
                    help="임시저장 목록에서 제목에 이 말이 들어간 글을 열어 고친다 (예: --글고르기 [[고객매장D]])")
    ap.add_argument("--이어쓰기", "--resume", dest="이어쓰기", action="store_true",
                    help="기존 임시저장 글을 불러와 본문을 비우고 다시 넣는다 (새 글을 만들지 않는다)")
    # 2026-11-14 사용자 지시: "이미 발행을 했기 때문에 기존 글에서 이 내용으로 수정을 해주도록 해"
    # 발행된 글의 수정 화면을 열어 본문만 갈아 넣는다.
    # CLAUDE.md '이미 올린 글 업데이트' 3단계 — 저장도 발행도 누르지 않는다. 사람이 재발행한다.
    ap.add_argument("--글번호", "--logno", dest="글번호", default="",
                    help="발행된 글의 글번호(logNo). 그 글의 수정 화면을 열어 본문을 바꾼다")
    args = ap.parse_args()

    load_env()
    md = Path(args.path)
    fm, body = split_frontmatter(md.read_text(encoding="utf-8"))
    title = fm.get("title") or fm.get("keyword") or md.stem
    plain = to_plain(body)
    slots = re.findall(r"ZZSLOT(\d+)ZZ", body)
    tables = len([l for l in body.splitlines() if l.strip().startswith("|")])

    print("")
    print("# 에디터 입력 준비")
    print("  제목        : %s" % title)
    print("  카테고리    : %s" % fm.get("naver_category", "(미지정)"))
    print("  본문        : %d자" % len(plain))
    print("  이미지 슬롯 : %d개  %s" % (len(slots), slots[:10]))
    print("  표 줄       : %d줄" % tables)
    print("  글 종류     : %s" % fm.get("post_type", "?"))
    imgmap = load_image_map(md)
    print("  사진 매핑    : %d/%d개" % (len(imgmap), len(slots)))
    hs = headings(body)
    if "ZZTOCZZ" in body:
        print("  목차        : %d항목 — '미리 보기' 로 들어감" % len(hs))
        print("                (붙여넣은 뒤 그 자리를 에디터 '목차' 블록으로 바꿉니다)")
    elif "탐방" in (fm.get("post_type", "") + fm.get("naver_category", "")):
        # 2026-11-25 사용자 지시 "탐방노트는 미리보기 표 빼줘".
        # Q 소제목이 8~12개라 목차가 '미리 보기' 덩어리로 커버 밑에 앉아
        # 모바일 첫 화면을 통째로 먹는다. 탐방은 목차를 안 넣는 것이 정상이다.
        print("  목차        : 탐방노트라 넣지 않음 (정상)")
    elif len(hs) >= 3:
        print("  목차        : 소제목 %d개인데 ZZTOCZZ 가 없습니다" % len(hs))
    print("")

    if not args.go or args.dry_run:
        print("  dry-run 입니다. 실제 입력은 --go 를 붙이세요.")
        print("  입력 뒤에는 관문 11(화면 대조)을 사람이 눈으로 확인합니다.")
        print("")
        return

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit("pip install playwright && python -m playwright install chromium")

    blog_id = os.environ.get("NAVER_BLOG_ID", "")
    if not blog_id:
        raise SystemExit("[.env 설정 필요] NAVER_BLOG_ID")

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            profile_dir(), headless=args.headless, viewport={"width": 1500, "height": 1000}
        )
        try:
            ctx.grant_permissions(["clipboard-read", "clipboard-write"],
                                  origin="https://blog.naver.com")
        except Exception:
            pass
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        # 쿠키 백업이 없어도 프로필 자체에 로그인이 남아 있을 수 있다 (로그인 상태 유지).
        # 백업 유무로 멈추지 않고, 실제로 로그인 화면으로 튕기는지로 판정한다
        naver_session.load(ctx)
        if args.글번호:
            start_url = ("https://blog.naver.com/PostWriteForm.naver"
                         "?blogId=%s&Redirect=Update&logNo=%s" % (blog_id, args.글번호))
        else:
            start_url = ("https://blog.naver.com/PostWriteForm.naver"
                         "?blogId=%s&Redirect=Write" % blog_id)
        page.goto(start_url, wait_until="domcontentloaded")
        page.wait_for_timeout(6000 if args.글번호 else 4000)

        if "nid.naver.com" in page.url:
            ctx.close()
            raise SystemExit("로그인이 필요합니다: python scripts/naver_stats.py --login")
        # 살아 있는 로그인으로 백업을 새로 떠 둔다
        try:
            naver_session.save(ctx)
        except Exception:
            pass

        frame = None
        for f in page.frames:
            if "PostWriteForm" in (f.url or "") or "editor" in (f.url or "").lower():
                frame = f
        target = frame or page

        # ---- 발행된 글 수정 화면 (2026-11-14) ----
        if args.글번호:
            page.wait_for_timeout(3000)
            opened_title = target.evaluate(
                """() => {
                    const el = document.querySelector('.se-documentTitle');
                    return el ? (el.innerText || '').replace(/\u200b/g, '').trim() : '';
                }""")
            key = (fm.get("keyword") or title[:6]).strip()
            print("  수정 화면     : logNo %s" % args.글번호)
            print("  열린 글 제목  : %s" % (opened_title or "(비어 있음)"))
            if key.replace(" ", "") not in opened_title.replace(" ", ""):
                ctx.close()
                raise SystemExit(
                    "[안전장치 작동] 열린 글 제목에 '%s' 가 없습니다.\n"
                    "  다른 글을 덮어쓰지 않도록 아무것도 쓰지 않고 멈춥니다." % key)
            if not args.사진만:
                for sel in (".se-component.se-text .se-text-paragraph",
                            ".se-section-documentTitle"):
                    try:
                        target.click(sel, timeout=5000)
                        page.wait_for_timeout(400)
                        page.keyboard.press("Control+A")
                        page.wait_for_timeout(200)
                        page.keyboard.press("Delete")
                        page.wait_for_timeout(800)
                    except Exception:
                        pass
                n_left = target.evaluate(
                    "() => document.querySelectorAll('.se-component').length")
                print("  기존 내용 비움  : 남은 컴포넌트 %d개" % n_left)

        # ---- 임시저장 목록에서 제목으로 글 고르기 (2026-10-12) ----
        if args.글고르기:
            # 2026-10-24: 옛 주소(PostWriteForm.naver)에는 '저장 N' 헤더가 안 붙는다.
            # naver_read.py 가 쓰는 새 주소로 다시 들어간다. 거기선 목록이 열린다.
            page.goto("https://blog.naver.com/%s/postwrite" % blog_id,
                      wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(8000)
            target = page
            for f in page.frames:
                if "PostWriteForm" in (f.url or "") or "editor" in (f.url or "").lower():
                    target = f
            # '작성 중인 글' 팝업이 떠 있으면 먼저 취소해야 목록을 열 수 있다.
            # 2026-10-24: 팝업이 없는데도 '취소' 로 보이는 버튼을 눌러 화면이 틀어진 적이 있다.
            # 팝업 문구가 실제로 보일 때만 누른다.
            if re.search(r"작성 중인 글이 있습니다|이어서 작성",
                         target.inner_text("body") or ""):
                for f in [target] + list(page.frames):
                    for b in f.query_selector_all("button"):
                        if (b.inner_text() or "").strip() in ("취소", "아니오"):
                            b.click()
                            page.wait_for_timeout(1500)
                            break
            opened = False
            # 2026-10-24: 에디터가 다 뜨기 전에 누르면 목록이 안 열린다.
            # 눌러 보고 '목록 컨테이너가 생겼는지' 를 확인할 때까지 되풀이한다.
            page.wait_for_timeout(6000)
            # 2026-10-15 실측: 저장 글 목록은 헤더의 '저장 N' 영역을 눌러 연다.
            # 클래스명이 해시로 붙어 있어 부분일치로 찾는다.
            # 2026-10-24: 목록은 열리는데 컨테이너 클래스가 달라 '안 열렸다' 고 오판했다.
            # naver_read.py 처럼 문서 전체로 흘려보내고, 줄이 실제로 보이는지로 판정한다.
            scopes = [target] + ([page] if target is not page else []) + list(page.frames)
            for _ in range(4):
                for sc in scopes:
                    for sel in ("[class*=save_count]", "[class*=save_btn_area]",
                                "[class*=save_btn]", "button:has-text('저장')",
                                ".se-documentMenu-save"):
                        try:
                            sc.click(sel, timeout=2000)
                            page.wait_for_timeout(2500)
                        except Exception:
                            continue
                        for probe in scopes:
                            try:
                                n = probe.evaluate(ROWS_JS_COUNT)
                            except Exception:
                                continue
                            if n > 20:
                                opened, target = True, probe
                                break
                        if opened:
                            break
                    if opened:
                        break
                if opened:
                    break
                page.wait_for_timeout(2000)

            if not opened:
                ctx.close()
                raise SystemExit(
                    "[멈춤] 저장 글 목록 버튼을 못 찾았습니다.\n"
                    "  에디터 우상단 '저장' 옆 숫자를 눌러 목록을 연 뒤 다시 실행하세요."
                )
            # 2026-10-24: 예전 선택자는 'div' 까지 훑어서 목록 바깥의 감싸개를 집었고,
            # 그 바람에 **다른 글을 열어 덮어쓴 적이 있다.**
            # 이제 저장 글 목록 컨테이너 안의 li/a 만 본다 (naver_read.py 와 같은 방식).
            hit = target.evaluate(ROWS_JS_PICK, args.글고르기)
            if not hit:
                n_rows = target.evaluate(
                    """() => {
                        const box = document.querySelector(
                            '.se-sidebar-container, .se-popup-container');
                        return box ? box.querySelectorAll('li, a').length : -1;
                    }""")
                print("  [진단] 목록 컨테이너 줄 수: %d (-1 이면 목록이 안 열렸다)" % n_rows)
                # 목록에서 못 찾으면 '작성 중인 글' 팝업으로 불러온 뒤 제목을 확인한다.
                # 엉뚱한 글을 덮어쓰지 않게, 제목에 키워드가 없으면 멈춘다 (2026-10-15).
                print("  목록에서 못 찾음 — 작성 중인 글로 불러와 제목을 확인합니다")
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(4000)
                for f in [target] + list(page.frames):
                    b = f.query_selector(".se-popup-button-confirm")
                    if b:
                        b.click()
                        page.wait_for_timeout(4000)
                        break
                loaded = target.evaluate(
                    """() => {
                        const el = document.querySelector('.se-documentTitle');
                        return el ? (el.innerText || '').trim().slice(0, 80) : '';
                    }""")
                print("  불러온 글 제목 : %s" % (loaded or "(비어 있음)"))
                if args.글고르기 not in loaded:
                    ctx.close()
                    raise SystemExit(
                        "[안전장치 작동] 불러온 글 제목에 '%s' 가 없습니다. "
                        "다른 글을 덮어쓰지 않도록 멈춥니다." % args.글고르기)
                args.이어쓰기 = True
                hit = None
            if hit:
                print("  저장 글 선택  : %s" % hit["txt"])
                page.mouse.click(hit["x"], hit["y"])
                page.wait_for_timeout(5000)
                # 2026-10-24: 눌렀다고 그 글이 열린 게 아니다. 제목을 다시 확인하고,
                # 어긋나면 한 글자도 쓰기 전에 멈춘다.
                opened_title = target.evaluate(
                    """() => {
                        const el = document.querySelector('.se-documentTitle');
                        return el ? (el.innerText || '').replace(/\\u200b/g, '').trim() : '';
                    }""")
                print("  열린 글 제목  : %s" % (opened_title or "(비어 있음)"))
                if args.글고르기 not in opened_title:
                    ctx.close()
                    raise SystemExit(
                        "[안전장치 작동] 열린 글 제목에 '%s' 가 없습니다.\n"
                        "  다른 글을 덮어쓰지 않도록 아무것도 쓰지 않고 멈춥니다."
                        % args.글고르기)
                # 2026-10-24: 목록에서 고른 경로는 아래 '작성 중인 글' 팝업 분기를 타지 않아
                # 기존 본문을 비우는 단계가 통째로 빠졌다. 그 바람에 **글이 두 벌로 쌓였다.**
                # 제목을 확인한 지금, 여기서 비운다.
                if not args.사진만:
                    for sel in (".se-component.se-text .se-text-paragraph",
                                ".se-section-documentTitle"):
                        try:
                            target.click(sel, timeout=5000)
                            page.wait_for_timeout(400)
                            page.keyboard.press("Control+A")
                            page.wait_for_timeout(200)
                            page.keyboard.press("Delete")
                            page.wait_for_timeout(800)
                        except Exception:
                            pass
                    n_left = target.evaluate(
                        "() => document.querySelectorAll('.se-component').length")
                    print("  기존 내용 비움  : 남은 컴포넌트 %d개" % n_left)
            # 불러온 뒤에는 이어쓰기와 같은 경로를 탄다
            args.이어쓰기 = True

        # 쓰다 만 임시저장 글 감지 -> 덮어쓰지 않고 멈춘다
        txt = "" if args.글번호 else target.inner_text("body")
        if re.search(r"작성 중인 글이 있습니다|이어서 작성", txt):
            if args.이어쓰기 or args.사진만:
                # 기존 임시저장 글을 불러온다. 새 글을 만들지 않는다.
                got = False
                for f in [target] + list(page.frames):
                    b = f.query_selector(".se-popup-button-confirm")
                    if b:
                        guard_button((b.inner_text() or "").strip())
                        b.click()
                        got = True
                        break
                page.wait_for_timeout(3000)
                print("  기존 임시저장 글을 불러왔습니다. (%s)"
                      % ("확인 클릭" if got else "버튼을 못 찾음 - 화면 확인 필요"))
                # 제목과 본문을 비운다. 아래에서 다시 채운다.
                # 2026-10-09: 제목만 비웠더니 본문이 두 벌로 쌓였다. 본문도 비운다.
                # 사진만 바꿀 때는 비우지 않는다 (2026-10-11).
                for sel in () if args.사진만 else (".se-component.se-text .se-text-paragraph",
                            ".se-section-documentTitle"):
                    try:
                        target.click(sel, timeout=5000)
                        page.wait_for_timeout(400)
                        page.keyboard.press("Control+A")
                        page.wait_for_timeout(200)
                        page.keyboard.press("Delete")
                        page.wait_for_timeout(600)
                    except Exception:
                        pass
                if not args.사진만:
                    n_left = target.evaluate(
                        "() => document.querySelectorAll('.se-component').length")
                    print("  기존 내용 비움  : 남은 컴포넌트 %d개" % n_left)
            elif not args.새글:
                ctx.close()
                raise SystemExit(
                    "[안전장치 작동] 쓰다 만 글이 있습니다. 덮어쓰지 않고 멈춥니다.\n"
                    "  이어서 쓰려면 에디터에서 직접 정리하세요.\n"
                    "  기존 임시저장 글을 그대로 두고 새 글로 시작하려면 --새글 을 붙이세요."
                )
            # '취소' 를 누르면 새 글로 시작한다. 기존 임시저장 글은 목록에 남는다.
            # 이어쓰기로 이미 불러왔으면 여기는 건너뛴다 (2026-10-09).
            done = args.이어쓰기
            for f in [target] + list(page.frames):
                for btn in f.query_selector_all("button"):
                    t = (btn.inner_text() or "").strip()
                    if t in ("취소", "아니오"):
                        guard_button(t)
                        btn.click()
                        done = True
                        break
                if done:
                    break
            page.wait_for_timeout(1500)
            if not args.이어쓰기:
                print("  기존 임시저장 글은 그대로 두고 새 글로 시작합니다. (%s)"
                      % ("취소 클릭" if done else "버튼을 못 찾음 - 화면 확인 필요"))

        # ---- 사진만 교체하고 끝낸다 (본문·제목은 건드리지 않는다) ----
        if args.사진만:
            try:
                nums = [int(x) for x in re.split(r"[,\s]+", args.사진만.strip()) if x]
            except ValueError:
                ctx.close()
                raise SystemExit("--사진만 에는 슬롯 번호를 적습니다 (예: --사진만 1 또는 1,5,7)")
            total = target.evaluate(
                "() => document.querySelectorAll('.se-component.se-image').length")
            print("  사진만 교체   : 문서에 이미지 %d장" % total)
            ok, bad = 0, []
            for n in nums:
                src = imgmap.get(str(n))
                if not src:
                    bad.append("슬롯 %d (매핑에 없음)" % n)
                    continue
                good, why = replace_photo(page, target, n, src)
                if good:
                    ok += 1
                    print("  %d번 -> %s" % (n, Path(src).name))
                else:
                    bad.append("슬롯 %d (%s)" % (n, why))
            print("  %d장 교체" % ok + (" / 실패 %d" % len(bad) if bad else ""))
            for b in bad:
                print("    - %s" % b)
            clicked = False
            for label in ALLOWED_SAVE:
                for btn in target.query_selector_all("button"):
                    bt = (btn.inner_text() or "").strip()
                    if label in bt:
                        guard_button(bt)
                        try:
                            btn.click(timeout=5000)
                        except Exception:
                            btn.evaluate("b => b.click()")
                        clicked = True
                        break
                if clicked:
                    break
            page.wait_for_timeout(3000)
            print("  임시저장 %s" % ("완료" if clicked else "버튼을 못 찾았다"))
            print("")
            print("  본문은 건드리지 않았습니다.")
            return

        try:
            target.click("text=제목", timeout=5000)
        except Exception:
            pass
        page.keyboard.type(title, delay=25)
        page.wait_for_timeout(600)

        # Tab 은 본문으로 안 넘어간다. 제목 칸에 본문이 통째로 들어간다.
        # 제목 컴포넌트(.se-documentTitle) 가 아닌 첫 본문 문단을 직접 클릭한다.
        focused = target.evaluate(
            """() => {
                const title = document.querySelector('.se-documentTitle');
                const cands = Array.from(document.querySelectorAll(
                    '.se-component.se-text .se-text-paragraph, .se-placeholder'));
                for (const el of cands) {
                    if (title && title.contains(el)) continue;
                    const r = el.getBoundingClientRect();
                    if (r.width < 20) continue;
                    return {x: r.left + r.width / 2, y: r.top + Math.min(r.height / 2, 20)};
                }
                return null;
            }"""
        )
        if focused:
            page.mouse.click(focused["x"], focused["y"])
        else:
            # 마지막 수단: 제목 아래쪽을 찍는다
            page.mouse.click(750, 600)
        page.wait_for_timeout(800)

        in_title = target.evaluate(
            """() => {
                const t = document.querySelector('.se-documentTitle');
                const s = window.getSelection();
                if (!t || !s || s.rangeCount === 0) return false;
                return t.contains(s.getRangeAt(0).startContainer);
            }"""
        )
        if in_title:
            ctx.close()
            raise SystemExit(
                "[안전장치 작동] 커서가 아직 제목 칸에 있습니다. 본문을 제목에 쓰지 않도록 멈춥니다.\n"
                "  에디터 화면에서 본문 영역을 한 번 클릭한 뒤 다시 실행하세요."
            )

        # 본문은 HTML 로 클립보드에 실어 한 번에 붙여넣는다.
        # 한 줄씩 타이핑하면 (1) 표가 파이프 문자 그대로 들어가고
        # (2) 목차 번호를 에디터가 한 번 더 붙이고 (3) URL 자동 링크가 뒷줄을 먹는다.
        pasted = False
        try:
            page.evaluate(
                """async (html) => {
                    const item = new ClipboardItem({
                        'text/html': new Blob([html], {type: 'text/html'}),
                        'text/plain': new Blob([html.replace(/<[^>]+>/g, ' ')],
                                               {type: 'text/plain'})
                    });
                    await navigator.clipboard.write([item]);
                }""",
                to_html(body),
            )
            page.keyboard.press("Control+V")
            page.wait_for_timeout(5000)
            # 2026-10-11: 56슬롯 글에서 붙여넣기가 조용히 실패해 사진 56장이 전부
            # '자리를 못 찾음' 으로 떨어졌다. 들어갔는지 확인하고, 아니면 한 번 더 한다.
            def _landed():
                try:
                    return bool(target.evaluate(
                        """(tok) => (document.body.innerText || '').includes(tok)""",
                        "ZZSLOT1ZZ" if "ZZSLOT1ZZ" in body else (plain[:12] or "")))
                except Exception:
                    return False
            if not _landed():
                # 어느 프레임에 들어갔는지 찍어 본다 (2026-10-11 진단)
                for fr in page.frames:
                    try:
                        hit = fr.evaluate(
                            """() => {
                                const t = document.body ? (document.body.innerText || '') : '';
                                return {len: t.length, slot: t.includes('ZZSLOT1ZZ'),
                                        url: location.href.slice(0, 60)};
                            }""")
                        print("   프레임 %s  글자%d  slot=%s" % (hit["url"], hit["len"], hit["slot"]))
                    except Exception as ex:
                        print("   프레임 읽기 실패: %s" % str(ex)[:60])
                print("  [붙여넣기 확인 실패] 에디터 붙여넣기 이벤트로 다시 넣습니다")
                # 2026-10-11: Ctrl+V 가 에디터에 안 먹는 경우가 있다 (포커스가 본문
                # 편집영역 밖). 클립보드를 거치지 않고 에디터의 paste 핸들러를
                # 직접 호출한다. 서식(표·인용구·형광펜)은 그대로 유지된다.
                try:
                    ok = target.evaluate(
                        """(html) => {
                            const ed = document.querySelector(
                                '.se-content [contenteditable="true"], '
                                + '.se-section-text [contenteditable="true"], '
                                + '[contenteditable="true"]');
                            if (!ed) return 'no-editor';
                            ed.focus();
                            const p = ed.querySelector('.se-text-paragraph') || ed;
                            const r = document.createRange();
                            r.selectNodeContents(p); r.collapse(false);
                            const s = window.getSelection();
                            s.removeAllRanges(); s.addRange(r);
                            const dt = new DataTransfer();
                            dt.setData('text/html', html);
                            dt.setData('text/plain', html.replace(/<[^>]+>/g, ' '));
                            const ev = new ClipboardEvent('paste', {
                                clipboardData: dt, bubbles: true, cancelable: true});
                            return ed.dispatchEvent(ev) ? 'dispatched' : 'prevented';
                        }""",
                        to_html(body))
                    print("   에디터 paste 이벤트: %s" % ok)
                except Exception as ex:
                    print("   에디터 paste 이벤트 실패: %s" % str(ex)[:80])
                page.wait_for_timeout(9000)
            if not _landed():
                ctx.close()
                raise SystemExit(
                    "[안전장치 작동] 본문이 에디터에 들어가지 않았습니다.\n"
                    "  빈 글이 임시저장되지 않도록 여기서 멈춥니다.\n"
                    "  에디터 화면에서 본문 영역을 한 번 클릭한 뒤 다시 실행하세요."
                )
            pasted = True
        except Exception as e:
            print("  [클립보드 붙여넣기 실패] %s" % e)
            print("  평문 타이핑으로 대체합니다. 표는 사람이 다시 잡아야 합니다.")
            for para in plain.split("\n"):
                page.keyboard.type(para, delay=8)
                page.keyboard.press("Enter")

        # 번호 소제목 인용구를 '인용구2(라인)' 으로 바꾼다.
        # 2026-10-09 측정:
        #  - 붙여넣은 blockquote 는 무조건 se-l-default(따옴표형) 으로 들어간다.
        #  - class / inline style 을 미리 실어 보내도 에디터가 떼어낸다.
        #  - DOM 에서 class 만 바꿔도 저장에 반영되지 않는다 (에디터가 내부 모델로 직렬화).
        #  => 인용구 안에 커서를 놓으면 뜨는 '속성 툴바'의 [인용구 2] 버튼을 눌러야 한다.
        if pasted:
            n_q, last = 0, -1
            try:
                for _ in range(30):
                    idx = target.evaluate(r"""() => {
                        const qs = [...document.querySelectorAll('.se-component.se-quotation')];
                        for (let i = 0; i < qs.length; i++) {
                            const q = qs[i];
                            if (/^\s*(?:\d+[.)]|Q\s*\d*\s*[.:)])|[?？]\s*$/.test((q.innerText || '').trim()) &&
                                (q.className || '').includes('se-l-default')) {
                                q.scrollIntoView({block: 'center'});
                                return i;
                            }
                        }
                        return -1;
                    }""")
                    if idx < 0 or idx == last:
                        break
                    last = idx
                    page.wait_for_timeout(400)
                    target.evaluate(r"""(i) => {
                        const qs = [...document.querySelectorAll('.se-component.se-quotation')];
                        const p = qs[i].querySelector('.se-text-paragraph') || qs[i];
                        const r = document.createRange();
                        r.selectNodeContents(p); r.collapse(false);
                        const s = window.getSelection();
                        s.removeAllRanges(); s.addRange(r);
                        p.dispatchEvent(new MouseEvent('mousedown', {bubbles: true}));
                        p.dispatchEvent(new MouseEvent('mouseup', {bubbles: true}));
                        p.click();
                    }""", idx)
                    page.wait_for_timeout(700)
                    hit = target.evaluate(r"""() => {
                        const bs = [...document.querySelectorAll(
                            '.se-quotation-group-toggle-toolbar-button')];
                        const b = bs.find(x => /인용구\s*2/.test(x.innerText || ''));
                        if (!b) return false;
                        b.click();
                        return true;
                    }""")
                    page.wait_for_timeout(700)
                    if not hit:
                        break
                    n_q += 1
                    last = -1
                left = target.evaluate(r"""() => [...document.querySelectorAll(
                    '.se-component.se-quotation')].filter(q =>
                    /^\s*(?:\d+[.)]|Q\s*\d*\s*[.:)])|[?？]\s*$/.test((q.innerText||'').trim()) &&
                    (q.className||'').includes('se-l-default')).length""")
                print("  인용구 스타일   : 소제목 %d개를 '인용구2(라인)' 으로"
                      " (남은 따옴표형 %d개)" % (n_q, left))
            except Exception as ex:
                print("  [인용구 스타일 변경 실패] %s" % ex)

        # 자리표시(ZZSLOT)를 실제 사진으로 바꾼다
        if imgmap and not args.사진없이 and pasted:
            print("  사진 넣는 중 ... %d개" % len(imgmap))
            n_done, n_fail = insert_photos(page, target, imgmap)
            print("  사진 %d개 넣음%s" % (n_done, (" / 실패 %d" % len(n_fail)) if n_fail else ""))
            for f in n_fail:
                print("    - %s" % f)
        elif not imgmap:
            print("  사진 매핑이 없습니다. 이미지매핑.json 을 만들면 자동으로 넣습니다.")

        # 장소 카드 · 링크 카드 (평문 URL 은 링크가 안 걸린다)
        if pasted and re.search(r"ZZ(?:PLACE|LINK):", body):
            c_done, c_fail = insert_cards(page, target, body)
            print("  카드 %d개 넣음%s" % (c_done, (" / 실패 %d" % len(c_fail)) if c_fail else ""))
            for f in c_fail:
                print("    - %s" % f)

        # 카드 넣는 중에 '도움말' 패널이 열려 저장 버튼을 가리는 일이 있다 (2026-09-19 실측).
        # Esc 로 닫고, 그래도 가리면 버튼에 직접 click 을 보낸다. 발행 검사(guard_button)는 그대로다.
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)

        # 저장(임시저장) 버튼만 누른다. '발행' 이면 멈춘다.
        # 2026-11-14: 발행글 수정(--글번호)은 저장조차 누르지 않는다.
        # 화면만 열어둔 채 끝내고, 확인·재발행은 사람이 한다.
        clicked = False
        for label in ([] if args.글번호 else ALLOWED_SAVE):
            for btn in target.query_selector_all("button"):
                t = (btn.inner_text() or "").strip()
                if label in t:
                    guard_button(t)
                    try:
                        btn.click(timeout=5000)
                    except Exception:
                        print("  저장 버튼이 가려져 있어 직접 누릅니다")
                        btn.evaluate("b => b.click()")
                    clicked = True
                    break
            if clicked:
                break

        page.wait_for_timeout(3000)
        print("  본문 입력   : %s"
              % ("HTML 붙여넣기 (표·인용구·형광펜 유지)" if pasted else "평문 타이핑"))
        if args.글번호:
            print("  저장·발행 버튼은 누르지 않았습니다. 화면에서 확인한 뒤 직접 재발행하세요.")
        else:
            print("  임시저장 %s"
                  % ("완료" if clicked else "버튼을 못 찾았다 - 화면을 직접 확인하세요"))

        # 넣었다는 표시를 원고에 남긴다 (2026-10-13).
        # 이게 없어서 자동 모드가 이미 넣은 글을 매번 다시 넣고 있었다.
        # `.claude/commands/자동.md` 0-1장이 saved: 없는 원고를 '밀린 것' 으로 본다.
        if clicked:
            try:
                raw = Path(args.path).read_text(encoding="utf-8")
                stamp = time.strftime("%Y-%m-%d %H:%M")
                if re.search(r"^saved:", raw, re.M):
                    raw = re.sub(r"^saved:.*$", "saved: " + stamp, raw, count=1, flags=re.M)
                else:
                    # 2026-10-13: 역참조가 제어문자로 깨져 stage 줄이 지워졌다. 람다로 쓴다.
                    raw = re.sub(r"^(stage:.*)$",
                                 lambda m: m.group(1) + chr(10) + "saved: " + stamp,
                                 raw, count=1, flags=re.M)
                Path(args.path).write_text(raw, encoding="utf-8")
                print("  원고에 기록   : saved: %s" % stamp)
            except Exception as ex:
                print("  [saved 기록 실패] %s" % str(ex)[:60])
        print("")
        print("  다음: 관문 11 - 화면에 표/이미지/스티커가 다 들어갔는지 눈으로 대조")
        print("  이미지 슬롯 %d개를 실제 이미지로 교체한 뒤, 발행 버튼은 직접 누르세요." % len(slots))
        print("")
        if not args.headless:
            print("  창을 열어둡니다. 확인 후 닫으세요.")
            try:
                input()
            except EOFError:
                # 2026-11-14: 발행글 수정은 사람이 읽고 재발행해야 한다.
                # 입력을 못 받는 자리에서 60초에 창을 닫아버리면 그 사이가 없다.
                # 사람이 창을 먼저 닫으면 여기서 예외가 난다. 그건 오류가 아니다.
                try:
                    page.wait_for_timeout(1800000 if args.글번호 else 60000)
                except Exception:
                    print("  창이 닫혔습니다. 여기서 끝냅니다.")
                    return
        ctx.close()


if __name__ == "__main__":
    main()
