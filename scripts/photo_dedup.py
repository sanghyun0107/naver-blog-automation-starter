# -*- coding: utf-8 -*-
"""photo_dedup.py - 거의 같은 사진을 묶는다.

2026-10-11 신설. 텔레그램으로 연사로 찍어 보낸 사진은 몇 초 간격의 near-duplicate 가 많다.
사진 1장에 글 1줄을 붙이려면 같은 컷에 억지 문장을 쓰게 되므로, 먼저 묶어서 대표 1장만 고른다.

    python scripts/photo_dedup.py "이미지/가공/20261011-13*.jpg" --임계 8

평균 해시(average hash) 로 비교한다. 외부로 아무것도 보내지 않는다.
"""
import argparse
import glob
import sys
from pathlib import Path

from PIL import Image

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent


def ahash(path, size=16):
    im = Image.open(path).convert("L").resize((size, size), Image.LANCZOS)
    px = list(im.getdata())
    avg = sum(px) / len(px)
    return [1 if p > avg else 0 for p in px]


def dist(a, b):
    return sum(1 for x, y in zip(a, b) if x != y)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("패턴", help='예: "이미지/가공/20261011-13*.jpg"')
    ap.add_argument("--임계", type=int, default=8,
                    help="이 값 이하로 다르면 같은 컷으로 본다 (기본 8 · 256비트 기준)")
    args = ap.parse_args()

    files = sorted(glob.glob(args.패턴))
    if not files:
        raise SystemExit("사진을 찾지 못했습니다: %s" % args.패턴)

    hashes = [(f, ahash(f)) for f in files]
    groups = []
    for f, h in hashes:
        for g in groups:
            if dist(h, g["h"]) <= args.임계:
                g["files"].append(f)
                break
        else:
            groups.append({"h": h, "files": [f]})

    print("사진 %d장 -> 묶음 %d개 (임계 %d)" % (len(files), len(groups), args.임계))
    print("")
    for i, g in enumerate(groups, 1):
        rep = Path(g["files"][0]).name
        rest = len(g["files"]) - 1
        mark = "  (+%d장 중복)" % rest if rest else ""
        print("%3d. %s%s" % (i, rep, mark))
        for f in g["files"][1:]:
            print("       - %s" % Path(f).name)
    print("")
    print("대표 %d장만 쓰면 사진 1장에 글 1줄을 붙일 수 있습니다." % len(groups))


if __name__ == "__main__":
    main()
