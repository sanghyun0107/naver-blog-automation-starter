# -*- coding: utf-8 -*-
"""사진이 없는 글(컨설팅 레퍼런스 등)의 카드 배경을 만든다.

사진 대신 쓰는 단색/그라데이션 배경이다. 현장 사진인 척하지 않는다.
사용: python scripts/make_bg.py <출력경로> [색상코드]
"""
import sys

from PIL import Image

W, H = 1200, 900
DEFAULT = "#14263a"


def hex_rgb(s):
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def main():
    if len(sys.argv) < 2:
        print("사용: python scripts/make_bg.py <출력경로> [색상코드]")
        return 1
    out = sys.argv[1]
    base = hex_rgb(sys.argv[2] if len(sys.argv) > 2 else DEFAULT)

    img = Image.new("RGB", (W, H))
    px = img.load()
    for y in range(H):
        # 위에서 아래로 어두워지는 세로 그라데이션
        k = 1.0 - (y / H) * 0.45
        row = tuple(max(0, min(255, int(c * k))) for c in base)
        for x in range(W):
            px[x, y] = row
    img.save(out, quality=92)
    print("만들었습니다: %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
