# -*- coding: utf-8 -*-
"""capture_logno.py - 예약 발행된 글의 글번호(logNo)를 이어 붙인다

예약 발행은 공개된 뒤에야 글번호가 생긴다. 이걸 안 붙이면 성과 측정에서 빠진다.
발표에서도 "내일 07:00 공개된 뒤 글 번호를 잡아와야 실험이 된다" 고 남겨둔 항목이다.

    python scripts/capture_logno.py <슬러그> 224392232
    python scripts/capture_logno.py --list          # 번호가 안 붙은 글 목록
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
PERF = ROOT / "data" / "performance.json"
POSTS = ROOT / "vault" / "40-posts"
EPQ = ROOT / "data" / "에피소드대기.json"


def load(p, default):
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def find_md(slug):
    hits = list(POSTS.glob("*/%s/%s.md" % (slug, slug)))
    return hits[0] if hits else None


def epq_load():
    return load(EPQ, {"대기": [], "완료": []})


def epq_save(q):
    EPQ.parent.mkdir(parents=True, exist_ok=True)
    EPQ.write_text(json.dumps(q, ensure_ascii=False, indent=2), encoding="utf-8")


def epq_add(slug, logno):
    """글번호가 붙으면 에피소드 채굴 대기줄에 세운다.

    발행은 사람이 누른다 (CLAUDE.md 0장 1). 여기는 그 뒤다.
    실제 채굴은 .claude/skills/extract-episodes 가 한다.
    """
    q = epq_load()
    if slug in q.get("완료", []):
        return False
    for row in q.setdefault("대기", []):
        if row.get("slug") == slug:
            return False
    q["대기"].append({
        "slug": slug,
        "logno": logno,
        "붙은시각": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
    })
    epq_save(q)
    return True


def set_fm(path, key, value):
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return False
    end = text.find("\n---", 3)
    fm, rest = text[3:end], text[end:]
    if re.search(r"^%s\s*:" % re.escape(key), fm, re.M):
        fm = re.sub(r"^%s\s*:.*$" % re.escape(key), "%s: %s" % (key, value), fm, flags=re.M)
    else:
        fm = fm.rstrip() + "\n%s: %s\n" % (key, value)
    path.write_text("---" + fm + rest, encoding="utf-8")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug", nargs="?")
    ap.add_argument("logno", nargs="?")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--에피대기", dest="epq", action="store_true",
                    help="에피소드 채굴이 안 된 발행글 목록")
    ap.add_argument("--에피완료", dest="epdone", metavar="슬러그",
                    help="사례집 카드를 만든 슬러그를 대기줄에서 뺀다")
    args = ap.parse_args()

    perf = load(PERF, {"posts": []})

    if args.epdone:
        q = epq_load()
        n = len(q.get("대기", []))
        q["대기"] = [r for r in q.get("대기", []) if r.get("slug") != args.epdone]
        if args.epdone not in q.setdefault("완료", []):
            q["완료"].append(args.epdone)
        epq_save(q)
        print("")
        print("  %s 채굴 완료 처리. 대기 %d -> %d" % (args.epdone, n, len(q["대기"])))
        print("")
        return

    if args.epq:
        rows = epq_load().get("대기", [])
        print("")
        print("에피소드 채굴 대기 %d편" % len(rows))
        for r in rows:
            print("  %-36s logNo %s  (%s)" % (r.get("slug"), r.get("logno"), r.get("붙은시각")))
        if rows:
            print("")
            print("  채굴: 클로드에게 '발행한 글에서 에피소드 뽑아줘' 라고 한다")
            print("  빼기: python scripts/capture_logno.py --에피완료 <슬러그>")
        print("")
        return

    if args.list or not args.slug:
        pending = []
        for md in POSTS.glob("*/*/*.md"):
            text = md.read_text(encoding="utf-8")
            if not re.search(r"^logno\s*:\s*\S+", text, re.M):
                st = re.search(r"^stage\s*:\s*(\S+)", text, re.M)
                pending.append((md.stem, st.group(1) if st else "?"))
        print("")
        print("글번호가 안 붙은 글 %d편" % len(pending))
        for slug, stage in pending:
            print("  %-40s %s" % (slug, stage))
        print("")
        print("  붙이기: python scripts/capture_logno.py <슬러그> <글번호>")
        print("  글번호는 발행된 글 주소 끝 숫자다. blog.naver.com/<id>/224392232")
        print("")
        return

    if not args.logno:
        ap.error("글번호가 필요하다")

    md = find_md(args.slug)
    if md is None:
        print("  초안/발행본을 못 찾았다: %s" % args.slug)
        sys.exit(1)

    set_fm(md, "logno", args.logno)
    set_fm(md, "published_at", dt.datetime.now().strftime("%Y-%m-%d %H:%M"))

    posts = perf.setdefault("posts", [])
    row = next((p for p in posts if p.get("slug") == args.slug), None)
    if row is None:
        row = {"slug": args.slug}
        posts.append(row)
    row["logno"] = args.logno
    row["captured_at"] = dt.datetime.now().isoformat(timespec="seconds")
    PERF.parent.mkdir(parents=True, exist_ok=True)
    PERF.write_text(json.dumps(perf, ensure_ascii=False, indent=2), encoding="utf-8")

    queued = epq_add(args.slug, args.logno)

    print("")
    print("  %s -> logNo %s" % (args.slug, args.logno))
    print("  %s 갱신" % md.relative_to(ROOT))
    print("  이제 성과 측정에 들어간다.")
    if queued:
        print("  에피소드 채굴 대기줄에 세웠다 (--에피대기 로 확인).")
    print("")


if __name__ == "__main__":
    main()
