# -*- coding: utf-8 -*-
"""humanize_diff.py - 말투 학습기 (새벽 00:30)

AI가 쓴 초안과 내가 고쳐서 발행한 글을 한 문장씩 대조한다.
같은 수정이 2회 이상 나오면 rules/글쓰기규칙.md 의 학습 기록 영역에 자동으로 적는다.
"이 숫자(내가 고치는 양)가 줄어드는 게 성적표다."

    # 발행본 텍스트를 파일로 저장해 두고 대조
    python scripts/humanize_diff.py vault/40-posts/4-published/<슬러그>/<슬러그>.md \
        --published 학습/회고/발행본/<슬러그>.txt

    # 폴더 전체 (스케줄러가 매일 밤 실행)
    python scripts/humanize_diff.py --all

발행본 텍스트를 얻는 방법: 네이버 글을 열어 본문을 복사해
`학습/회고/발행본/<슬러그>.txt` 로 저장한다. (브라우저 에이전트에게 시켜도 된다)
"""
import argparse
import datetime as dt
import difflib
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
FEEDBACK = ROOT / "data" / "style_feedback.json"
RULES = ROOT / "rules" / "글쓰기규칙.md"
PUBDIR = ROOT / "학습" / "회고" / "발행본"
RETRO = ROOT / "학습" / "회고"

SENT_SPLIT = re.compile(r"(?<=[.!?요다죠임함])\s+|\n+")
MIN_FRAGMENT = 2
CONFIRM_AT = 2


def normalize(text):
    text = re.sub(r"ZZSLOT\d+ZZ", " ", text)
    text = re.sub(r"!\[[^\]]*\]", " ", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[=*`>#|]+", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text


def strip_frontmatter(text):
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            return text[end + 4:]
    return text


def drop_noise(text):
    """표 줄 / 이미지 슬롯 / 해시태그 줄 / URL 줄은 대조 대상이 아니다."""
    keep = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("|") or set(s) <= set("-| :"):
            continue
        if re.fullmatch(r"ZZSLOT\d+ZZ", s):
            continue
        if s.startswith("#") and re.search(r"#\S+\s+#\S+", s):
            continue
        if re.fullmatch(r"https?://\S+", s):
            continue
        keep.append(s)
    return "\n".join(keep)


def sentences(text):
    out = []
    for s in SENT_SPLIT.split(normalize(drop_noise(text))):
        s = s.strip()
        if len(s) >= 6:
            out.append(s)
    return out


def fragment_pairs(a, b):
    """두 문장 사이 바뀐 조각 (지운 것, 넣은 것) 목록."""
    pairs = []
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        removed = a[i1:i2].strip()
        added = b[j1:j2].strip()
        if len(removed) >= MIN_FRAGMENT and len(added) >= MIN_FRAGMENT:
            pairs.append((removed, added))
    return pairs


def compare(draft_text, published_text):
    a = sentences(strip_frontmatter(draft_text))
    b = sentences(published_text)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    changed, frags = [], []
    added = deleted = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        if tag == "replace":
            # 문장끼리 짝을 맞춘다. 닮은 정도가 낮으면 '고친 것' 이 아니라 넣고 뺀 것이다.
            for k in range(max(i2 - i1, j2 - j1)):
                oa = a[i1 + k] if i1 + k < i2 else ""
                ob = b[j1 + k] if j1 + k < j2 else ""
                if oa and ob:
                    ratio = difflib.SequenceMatcher(None, oa, ob).ratio()
                    if ratio >= 0.5:
                        changed.append({"ai": oa, "mine": ob, "ratio": round(ratio, 2)})
                        frags.extend(fragment_pairs(oa, ob))
                    else:
                        deleted += 1
                        added += 1
                elif oa:
                    deleted += 1
                elif ob:
                    added += 1
        elif tag == "delete":
            deleted += i2 - i1
        elif tag == "insert":
            added += j2 - j1
    return {
        "draft_sentences": len(a),
        "published_sentences": len(b),
        "changed": changed,
        "added": added,
        "deleted": deleted,
        "fragments": frags,
        "changed_words": sum(len(c["mine"].split()) for c in changed),
    }


def load_feedback():
    if FEEDBACK.exists():
        try:
            return json.loads(FEEDBACK.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"total_compared": 0, "posts_touched": [], "patterns": {}, "learned": []}


def save_feedback(fb):
    FEEDBACK.parent.mkdir(parents=True, exist_ok=True)
    FEEDBACK.write_text(json.dumps(fb, ensure_ascii=False, indent=2), encoding="utf-8")


def append_learned(lines):
    if not lines or not RULES.exists():
        return []
    text = RULES.read_text(encoding="utf-8")
    start = text.find("<!-- LEARNED:START -->")
    end = text.find("<!-- LEARNED:END -->")
    if start == -1 or end == -1:
        return []
    block = text[start + len("<!-- LEARNED:START -->"):end]
    added = [l for l in lines if l not in block]
    if not added:
        return []
    block = block.replace("(아직 없음 — 첫 발행 후 채워진다)", "").rstrip()
    stamp = dt.date.today().isoformat()
    block = block + "\n" + "\n".join("- %s  <!-- %s -->" % (l, stamp) for l in added) + "\n"
    RULES.write_text(
        text[: start + len("<!-- LEARNED:START -->")] + block + text[end:], encoding="utf-8"
    )
    return added


def process(draft_path, published_path, fb, dry=False):
    draft = Path(draft_path)
    pub = Path(published_path)
    result = compare(draft.read_text(encoding="utf-8"), pub.read_text(encoding="utf-8"))
    slug = draft.stem

    fb["total_compared"] += result["draft_sentences"]
    if slug not in fb["posts_touched"]:
        fb["posts_touched"].append(slug)

    newly = []
    for removed, added in result["fragments"]:
        if not removed or not added:
            continue
        key = "%s -> %s" % (removed, added)
        fb["patterns"][key] = fb["patterns"].get(key, 0) + 1
        if fb["patterns"][key] == CONFIRM_AT:
            rule = '"%s" 로 쓰지 않고 "%s" 로 쓴다 (같은 수정 %d회)' % (removed, added, CONFIRM_AT)
            if rule not in fb["learned"]:
                fb["learned"].append(rule)
                newly.append(rule)

    RETRO.mkdir(parents=True, exist_ok=True)
    retro = RETRO / ("%s-%s.md" % (dt.date.today().isoformat(), slug))
    lines = [
        "# 발행 회고 - %s" % slug,
        "",
        "- 초안 문장 %d / 발행본 문장 %d" % (result["draft_sentences"], result["published_sentences"]),
        "- 고친 문장 %d개 / 덧붙인 문장 %d개 / 뺀 문장 %d개" % (len(result["changed"]), result["added"], result["deleted"]),
        "- 고친 단어 약 %d개" % result["changed_words"],
        "",
        "## 내가 고친 것",
        "",
        "| AI가 쓴 것 | 내가 고친 것 |",
        "|---|---|",
    ]
    for c in result["changed"][:60]:
        lines.append("| %s | %s |" % (c["ai"].replace("|", "/"), c["mine"].replace("|", "/")))
    if newly:
        lines += ["", "## 규칙으로 올린 것 (같은 수정 2회 이상)", ""] + ["- %s" % r for r in newly]
    if not dry:
        retro.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return result, newly, retro


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("draft", nargs="?")
    ap.add_argument("--published")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    fb = load_feedback()
    jobs = []

    if args.all:
        for pub in sorted(PUBDIR.glob("*.txt")):
            slug = pub.stem
            cands = list((ROOT / "vault" / "40-posts").glob("*/%s/%s.md" % (slug, slug)))
            if cands:
                jobs.append((cands[0], pub))
            else:
                print("  [건너뜀] 초안을 못 찾음: %s" % slug)
    else:
        if not args.draft or not args.published:
            ap.error("초안 경로와 --published 를 함께 주거나 --all 을 쓴다")
        jobs.append((Path(args.draft), Path(args.published)))

    if not jobs:
        print("대조할 것이 없다. 발행본 텍스트를 학습/회고/발행본/<슬러그>.txt 로 저장한다.")
        return

    total_new = []
    for draft, pub in jobs:
        result, newly, retro = process(draft, pub, fb, args.dry)
        print("")
        print("# %s" % draft.stem)
        print("  초안 %d문장 / 발행본 %d문장" % (result["draft_sentences"], result["published_sentences"]))
        print("  고친 문장 %d개 / 덧붙임 %d / 뺌 %d / 고친 단어 약 %d개"
              % (len(result["changed"]), result["added"], result["deleted"], result["changed_words"]))
        for c in result["changed"][:8]:
            print("   - AI: %s" % c["ai"][:60])
            print("     나: %s" % c["mine"][:60])
        print("  회고: %s" % retro.relative_to(ROOT))
        total_new += newly

    if not args.dry:
        added = append_learned(total_new)
        save_feedback(fb)
        if added:
            print("")
            print("규칙으로 올렸다 (rules/글쓰기규칙.md):")
            for a in added:
                print("  + %s" % a)

    print("")
    print("누적 대조 %d문장 / 손댄 글 %d편" % (fb["total_compared"], len(fb["posts_touched"])))
    print("이 숫자가 줄어드는 게 성적표다.")
    print("")


if __name__ == "__main__":
    main()
