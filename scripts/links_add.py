# -*- coding: utf-8 -*-
"""links_add.py - 제휴 링크 장부 (data/links.json)

같은 상품이라도 위치마다 새 링크를 발급하고 라벨로 식별한다.
라벨 형식: YYMMDD_키워드_상품_위치

    # 기록
    python scripts/links_add.py --slug 도고온천-스파-숙소값 --keyword 도고온천 \
        --product "파라다이스 스파 도고 입장권" --vendor 와그 \
        --position 본문상단 --url https://3ha.in/r/691801 --emphasis

    # 라벨만 미리 만들어 보기 (제휴 사이트에 붙여넣을 값)
    python scripts/links_add.py --label-only --keyword 도고온천 --product 파라다이스스파 --position 본문상단

    # 점검: 이 글의 링크가 규칙(4~6개, 강조 1개)에 맞나
    python scripts/links_add.py --check 도고온천-스파-숙소값

위치 값 예: 본문상단 / 가격표 / 비교표 / 본문하단 / 하단버튼 / 후기확인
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
DB = ROOT / "data" / "links.json"
POSITIONS = ["본문상단", "가격표", "비교표", "본문하단", "하단버튼", "후기확인", "지도", "FAQ"]


def load():
    if DB.exists():
        try:
            return json.loads(DB.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"links": []}


def save(db):
    DB.parent.mkdir(parents=True, exist_ok=True)
    DB.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")


def slugify(s):
    s = re.sub(r"\s+", "", s)
    return re.sub(r"[^0-9A-Za-z가-힣]", "", s)


def make_label(keyword, product, position, when=None):
    d = (when or dt.date.today()).strftime("%y%m%d")
    return "%s_%s_%s_%s" % (d, slugify(keyword), slugify(product)[:16], slugify(position))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug")
    ap.add_argument("--keyword")
    ap.add_argument("--product")
    ap.add_argument("--vendor", default="")
    ap.add_argument("--position", choices=POSITIONS)
    ap.add_argument("--url")
    ap.add_argument("--commission", default="")
    ap.add_argument("--emphasis", action="store_true", help="강조 링크 카드 (글당 1개)")
    ap.add_argument("--label-only", action="store_true")
    ap.add_argument("--check")
    args = ap.parse_args()

    db = load()

    if args.check:
        rows = [e for e in db["links"] if e.get("post_slug") == args.check]
        print("")
        print("# %s - 링크 %d개" % (args.check, len(rows)))
        for e in rows:
            print("  %s  %-10s %-8s %s" % (
                e.get("url", ""), e.get("position", ""),
                "[강조]" if e.get("emphasis") else "", e.get("label", "")))
        print("")
        problems = []
        if not 4 <= len(rows) <= 6:
            problems.append("링크 개수 %d개 (기준 4~6개)" % len(rows))
        emph = [e for e in rows if e.get("emphasis")]
        if len(emph) != 1:
            problems.append("강조 카드 %d개 (기준 1개)" % len(emph))
        dup = [e["url"] for e in rows if [x["url"] for x in rows].count(e["url"]) > 1]
        if dup:
            problems.append("중복 URL: %s (위치마다 새 링크를 발급한다)" % sorted(set(dup)))
        no_label = [e.get("url") for e in rows if not e.get("label")]
        if no_label:
            problems.append("라벨 없음: %s" % no_label)
        if problems:
            for p in problems:
                print("  ERROR %s" % p)
            sys.exit(1)
        print("  ERROR 0")
        print("")
        return

    if not (args.keyword and args.product and args.position):
        ap.error("--keyword --product --position 은 필수")

    label = make_label(args.keyword, args.product, args.position)

    if args.label_only:
        print("")
        print("  라벨: %s" % label)
        print("  -> 제휴 사이트에서 이 라벨로 새 링크를 발급하고, 받은 URL 로 다시 실행한다:")
        print("     python scripts/links_add.py --slug <슬러그> --keyword %s --product \"%s\" \\"
              % (args.keyword, args.product))
        print("        --position %s --url <발급된URL>" % args.position)
        print("")
        return

    if not (args.slug and args.url):
        ap.error("--slug 과 --url 이 필요하다 (라벨만 볼 때는 --label-only)")

    for e in db["links"]:
        if e.get("url", "").rstrip("/") == args.url.rstrip("/"):
            print("  [경고] 이미 기록된 URL 이다. 위치마다 새 링크를 발급해야 한다.")
            print("         기존 라벨: %s (%s)" % (e.get("label"), e.get("post_slug")))
            sys.exit(1)

    if args.emphasis:
        already = [e for e in db["links"] if e.get("post_slug") == args.slug and e.get("emphasis")]
        if already:
            print("  [경고] 이 글에 이미 강조 카드가 있다: %s" % already[0].get("label"))
            sys.exit(1)

    db["links"].append({
        "url": args.url,
        "label": label,
        "post_slug": args.slug,
        "keyword": args.keyword,
        "product": args.product,
        "vendor": args.vendor,
        "position": args.position,
        "commission": args.commission,
        "emphasis": bool(args.emphasis),
        "issued": dt.date.today().isoformat(),
        "clicks": 0,
        "conversions": 0,
        "revenue": 0,
    })
    save(db)
    print("")
    print("  기록됨: %s" % label)
    print("  %s (%s / %s)" % (args.url, args.vendor or "-", args.position))
    print("  장부 총 %d건" % len(db["links"]))
    print("")


if __name__ == "__main__":
    main()
