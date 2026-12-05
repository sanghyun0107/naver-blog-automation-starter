# -*- coding: utf-8 -*-
"""thread_link.py - 스레드 초안을 썸네일 기획실 '스레드 테스트'에 넣는 링크 만들기

    python scripts/thread_link.py <슬러그>          # 링크만 출력
    python scripts/thread_link.py <슬러그> --send   # 텔레그램으로 링크 보내기 (스레드방이 있으면 그 방)

클로드 코드 대화에서 직접 쓴 한 편은 그 폴더의 `스레드-한편.md` 를 쓴다 (2026-10-27~).
`스레드.md`(스레드 팀 형식)보다 `스레드-한편.md` 가 있으면 그것을 먼저 쓴다.
`스레드-한편.md` 모양:
    # 제목
    에피소드: <한 줄>
    기둥: <현장 작업 로그 | 사장님 결정의 기준 | 매출 설계 순서 | 시스템·AI 실험>
    메모: <글자 수 · 검사 결과 등 한 줄>
    ```
    본문
    ```

링크를 누르면 썸네일 기획실이 열리며 초안이 스레드 테스트 카드로 들어간다.
같은 슬러그로 다시 보내면(작가가 다듬은 뒤) 같은 카드의 초안이 바뀐다.
초안은 주소의 # 뒤에만 실린다 — 서버로 가지 않고 폰 브라우저 안에서만 읽힌다.
"""
import argparse
import base64
import json
import re
import sys
import zlib
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
DRAFTS = ROOT / "vault" / "40-posts" / "2-draft"
APP = "https://thumbnail-lab-gamma.vercel.app/"
SLUG_OK = re.compile(r"^[0-9A-Za-z가-힣-]+$")

# 브랜드 코어 콘텐츠 기둥 → 썸네일 기획실 유형 id
PILLARS = {
    "현장 작업 로그": "client",
    "사장님 결정의 기준": "rule",
    "매출 설계 순서": "lesson",
    "시스템·AI 실험": "system",
}


def section(md, title):
    m = re.search(r"^## %s\s*$(.*?)(?=^## |\Z)" % re.escape(title), md, re.S | re.M)
    return m.group(1).strip() if m else ""


def split_draft(block):
    """섹션에서 (머리줄, 본문, 댓글들) 을 꺼낸다. 본문은 첫 코드 블록."""
    head = block.splitlines()[0].strip() if block else ""
    code = re.search(r"```[^\n]*\n(.*?)```", block, re.S)
    text = (code.group(1) if code else "").strip()
    # [댓글 1] 로 이어 쓴 부분은 따로 뗀다
    parts = re.split(r"^\s*\[댓글\s*\d+\]\s*", text, flags=re.M)
    body, comments = parts[0].strip(), [p.strip() for p in parts[1:] if p.strip()]
    # 코드 블록 밖에 💬 댓글 줄로 적은 경우
    for m in re.finditer(r"^💬\s*댓글\s*\d+\s*[:：]\s*(.+)$", block, re.M):
        comments.append(m.group(1).strip())
    return head, body, comments


def build(slug):
    if not SLUG_OK.match(slug):
        raise SystemExit("슬러그에 쓸 수 없는 글자가 있습니다: %s" % slug)
    one = DRAFTS / slug / "스레드-한편.md"
    if one.exists():
        return pack(single(slug, one.read_text(encoding="utf-8")))
    f = DRAFTS / slug / "스레드.md"
    if not f.exists():
        raise SystemExit("초안 파일이 없습니다: %s" % f)
    md = f.read_text(encoding="utf-8")
    ep = re.search(r"^에피소드:\s*(.+)$", md, re.M)
    head, body, comments = split_draft(section(md, "추천 초안"))
    alt_head, alt, alt_comments = split_draft(section(md, "다른 초안"))
    if not body:
        raise SystemExit("추천 초안 본문(코드 블록)을 못 찾았습니다.")
    meta = re.search(r"\((.*)\)", head)
    pillar = next((v for k, v in PILLARS.items() if k in head), "")
    if alt_comments:
        alt += "\n\n" + "\n".join("[댓글 %d] %s" % (i + 1, c) for i, c in enumerate(alt_comments))
    payload = {
        "k": slug,
        "e": (ep.group(1).strip() if ep else slug)[:200],
        "b": body,
        "c": comments,
        "a": alt,
        "m": meta.group(1) if meta else head,
        "t": pillar,
    }
    return pack(payload)


def single(slug, md):
    """대화에서 쓴 한 편 (스레드-한편.md)."""
    def field(name):
        m = re.search(r"^%s:\s*(.+)$" % name, md, re.M)
        return m.group(1).strip() if m else ""
    code = re.search(r"```[^\n]*\n(.*?)```", md, re.S)
    body = (code.group(1) if code else "").strip()
    if not body:
        raise SystemExit("스레드-한편.md 에서 본문(코드 블록)을 못 찾았습니다.")
    pillar = field("기둥")
    return {
        "k": slug,
        "e": (field("에피소드") or slug)[:200],
        "b": body,
        "c": [],
        "a": "",
        "m": " · ".join(x for x in (field("메모"), pillar and "기둥: " + pillar) if x),
        "t": PILLARS.get(pillar, ""),
    }


def pack(payload):
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    z = zlib.compressobj(9, zlib.DEFLATED, -15)
    packed = z.compress(raw) + z.flush()
    return APP + "#draft=" + base64.urlsafe_b64encode(packed).decode().rstrip("=")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--send", action="store_true")
    a = ap.parse_args()
    url = build(a.slug)
    print(url)
    print("링크 길이: %d자" % len(url))
    if a.send:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from notify import send
        room = json.loads((ROOT / "data" / "thread_room.json").read_text(encoding="utf-8") or "{}") \
            if (ROOT / "data" / "thread_room.json").exists() else {}
        ok = send("🗂 썸네일 기획실 스레드 테스트에 넣기 (누르면 들어가요)\n" + url, room.get("chat_id"))
        print("전송 %s" % ("완료" if ok else "실패"))


if __name__ == "__main__":
    main()
