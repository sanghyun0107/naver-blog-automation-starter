# -*- coding: utf-8 -*-
"""photo_scenes.py - 시간 순으로 찍은 사진을 '장면' 단위로 끊는다.

2026-10-11 신설.
텔레그램으로 받은 식사 사진은 같은 접시를 여러 각도로 연달아 찍은 묶음이다.
평균 해시로 전체를 비교하면 손·숟가락 위치 때문에 안 묶인다.
그래서 **시간 순으로 이웃한 사진끼리만** 색 분포를 비교해, 확 달라지는 지점에서 끊는다.

    python scripts/photo_scenes.py "이미지/가공/20261011-13*.jpg" --민감도 0.72

장면마다 대표 1장만 눈으로 확인하면 되고,
사진 1장에 글 1줄을 쓸 때 같은 장면 안에서는 같은 대상을 다르게 적으면 된다.
외부로 아무것도 보내지 않는다.
"""
import argparse
import glob
import sys
from pathlib import Path

from PIL import Image

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def sig(path, bins=6):
    """가로 3 x 세로 3 칸마다 RGB 히스토그램. 구도가 조금 흔들려도 비슷하게 나온다."""
    im = Image.open(path).convert("RGB").resize((120, 120), Image.LANCZOS)
    out = []
    for gy in range(3):
        for gx in range(3):
            cell = im.crop((gx * 40, gy * 40, gx * 40 + 40, gy * 40 + 40))
            hist = [0] * (bins * 3)
            for r, g, b in cell.getdata():
                hist[r * bins // 256] += 1
                hist[bins + g * bins // 256] += 1
                hist[bins * 2 + b * bins // 256] += 1
            tot = sum(hist) or 1
            out.extend(v / tot for v in hist)
    return out


def overlap(a, b):
    return sum(min(x, y) for x, y in zip(a, b)) / 9.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("패턴")
    ap.add_argument("--민감도", type=float, default=0.72,
                    help="이웃 사진 유사도가 이 값 아래로 떨어지면 장면을 끊는다 (0~1)")
    args = ap.parse_args()

    files = sorted(glob.glob(args.패턴))
    if not files:
        raise SystemExit("사진을 찾지 못했습니다: %s" % args.패턴)

    sigs = [sig(f) for f in files]
    scenes = [[files[0]]]
    scores = []
    for i in range(1, len(files)):
        s = overlap(sigs[i - 1], sigs[i])
        scores.append(s)
        if s < args.민감도:
            scenes.append([files[i]])
        else:
            scenes[-1].append(files[i])

    print("사진 %d장 -> 장면 %d개 (민감도 %.2f)" % (len(files), len(scenes), args.민감도))
    print("")
    n = 1
    for i, sc in enumerate(scenes, 1):
        names = [Path(f).name.replace("20261011-", "").replace("-photo.jpg", "") for f in sc]
        print("장면 %2d  (%d장)  슬롯 %d~%d" % (i, len(sc), n + 1, n + len(sc)))
        print("    대표: %s" % Path(sc[0]).name)
        print("    시각: %s" % " ".join(names))
        n += len(sc)
    print("")
    print("대표 %d장만 눈으로 보면 됩니다." % len(scenes))


if __name__ == "__main__":
    main()
