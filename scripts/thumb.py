# -*- coding: utf-8 -*-
"""thumb.py - 대표 이미지(썸네일)를 만든다.

내 블로그 썸네일 규격 (기존 발행본에서 뽑은 것):
  - 1:1 정사각. **실사 사진**이 배경이다 (내가 찍은 것)
  - 아래쪽에 검은 그라데이션을 깔고 그 위에 글자를 얹는다
  - 윗줄: 작게 (상황·대상) / 메인: 크고 굵게 2줄 / 핵심 단어 하나만 노란색
  - 맨 아래: 가는 구분선 + 노란 세로 바 + 작은 서브 카피 한 줄

사용법:
  python scripts/thumb.py --사진 이미지/가공/20260910-224335-photo.jpg \\
      --윗줄 "삼성동 평양냉면" \\
      --메인 "냉면집이 술을 파는" "==순서==를 만든 법" \\
      --서브 "메뉴 값을 안 올리고 객단가를 3배로 만든 장치" \\
      --출력 이미지/썸네일/[[탐방지D]].jpg

  ==단어== 로 감싼 부분이 노란색이 된다.

  후보 사진을 한 장에 모아 고르려면:
  python scripts/thumb.py --contact 이미지/가공 --출력 이미지/썸네일/후보.jpg
"""
import argparse
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from PIL import Image, ImageDraw, ImageFont, ImageEnhance

ROOT = Path(__file__).resolve().parent.parent
SIZE = 1080
YELLOW = (255, 212, 0)
WHITE = (255, 255, 255)
SUBGRAY = (222, 222, 222)

FONT_DIRS = [Path("C:/Windows/Fonts"), Path.home() / "AppData/Local/Microsoft/Windows/Fonts"]
# G마켓 산스가 이 블로그 커버의 기본 폰트다 (2026-09-15 확정).
# 없는 PC 에서도 돌아가도록 뒤에 대체 폰트를 남겨 둔다.
FONT_BOLD = ["GmarketSansTTFBold.ttf", "GmarketSansBold.otf",
             "NanumGothicExtraBold.ttf", "NotoSansKR-Bold.ttf", "malgunbd.ttf"]
FONT_TEXT = ["GmarketSansTTFMedium.ttf", "GmarketSansMedium.otf",
             "NanumGothicBold.ttf", "NotoSansKR-Medium.ttf", "malgunbd.ttf"]


def find_font(names):
    for n in names:
        for d in FONT_DIRS:
            p = d / n
            if p.exists():
                return str(p)
    raise SystemExit("한글 굵은 폰트를 찾지 못했습니다: %s" % ", ".join(names))


def font(names, size):
    return ImageFont.truetype(find_font(names), size)


def cover(img, size):
    """정사각으로 꽉 채워 자른다 (가운데 기준)."""
    w, h = img.size
    scale = max(size / w, size / h)
    img = img.resize((int(w * scale + 0.5), int(h * scale + 0.5)), Image.LANCZOS)
    w, h = img.size
    left, top = (w - size) // 2, (h - size) // 2
    return img.crop((left, top, left + size, top + size))


def gradient(img, start=0.52, strength=0.95):
    """글자가 앉는 아래쪽만 어둡게 한다.

    위쪽은 손대지 않는다. 사진이 살아 있어야 썸네일이 눈에 띈다.
    0.28 로 시작해 전체를 덮었더니 사진이 죽었다. 2026-09-12 수정.
    """
    grad = Image.new("L", (1, SIZE), 0)
    px = grad.load()
    top = int(SIZE * start)
    for y in range(SIZE):
        if y < top:
            px[0, y] = 0
        else:
            t = (y - top) / float(SIZE - top)
            px[0, y] = int(255 * strength * (t ** 0.45))
    mask = grad.resize((SIZE, SIZE))
    black = Image.new("RGB", (SIZE, SIZE), (0, 0, 0))
    return Image.composite(black, img, mask)


def draw_marked(d, xy, text, f, fill, hi=YELLOW):
    """==단어== 부분만 다른 색으로 칠하며 한 줄을 그린다. 끝 x 좌표를 돌려준다."""
    x, y = xy
    for part in re.split(r"(==[^=]+==)", text):
        if not part:
            continue
        if part.startswith("==") and part.endswith("=="):
            s, c = part[2:-2], hi
        else:
            s, c = part, fill
        # 밝은 사진 위에서도 읽히도록 얇은 그림자를 깐다
        d.text((x + 3, y + 3), s, font=f, fill=(0, 0, 0))
        d.text((x, y), s, font=f, fill=c)
        x += d.textlength(s, font=f)
    return x


def build(photo, top_line, main_lines, sub, out, bright=1.0):
    img = Image.open(photo).convert("RGB")
    img = cover(img, SIZE)
    if bright != 1.0:
        img = ImageEnhance.Brightness(img).enhance(bright)
    img = gradient(img)
    d = ImageDraw.Draw(img)

    M = 64                      # 좌우 여백

    # 긴 줄이 오른쪽으로 잘리지 않게 본문 글자 크기를 줄여 맞춘다.
    # 82 고정이던 것을 2026-09-15 에 고쳤다 - 14자 줄에서 끝 글자가 잘렸다.
    main_size = 104
    if main_lines:
        # 왼쪽은 하단 바와 줄을 맞추고(M), 오른쪽은 조금 더 쓴다.
        avail = SIZE - M - 40
        while main_size > 48:
            f_try = font(FONT_BOLD, main_size)
            widest = max(d.textlength(re.sub(r"==", "", l), font=f_try)
                         for l in main_lines)
            if widest <= avail:
                break
            main_size -= 2
    f_main = font(FONT_BOLD, main_size)
    line_gap = max(56, int(main_size * 1.17))
    f_top = font(FONT_BOLD, 46)
    f_sub = font(FONT_TEXT, 30)

    # 아래에서부터 쌓는다
    y = SIZE - 62
    # 서브 카피 + 노란 세로 바
    if sub:
        y -= 34
        d.rectangle([M, y + 4, M + 6, y + 30], fill=YELLOW)
        d.text((M + 20, y), sub, font=f_sub, fill=SUBGRAY)
        y -= 26
        d.line([M, y, SIZE - M, y], fill=(255, 255, 255, 90), width=2)
        y -= 22

    for line in reversed(main_lines):
        y -= line_gap
        draw_marked(d, (M, y), line, f_main, WHITE)

    if top_line:
        y -= 62
        draw_marked(d, (M, y), top_line, f_top, WHITE)

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, quality=92, subsampling=0)
    return out


def contact(folder, out, cols=5, cell=260):
    """후보 사진을 한 장에 모아 번호를 붙인다. 어느 사진을 쓸지 고르는 용도."""
    files = sorted([p for p in Path(folder).iterdir()
                    if p.suffix.lower() in (".jpg", ".jpeg", ".png")])
    if not files:
        raise SystemExit("사진이 없습니다: %s" % folder)
    rows = (len(files) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * cell), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    f = font(FONT_BOLD, 34)
    for i, p in enumerate(files):
        im = cover(Image.open(p).convert("RGB"), cell).resize((cell, cell))
        x, y = (i % cols) * cell, (i // cols) * cell
        sheet.paste(im, (x, y))
        d.rectangle([x + 6, y + 6, x + 62, y + 50], fill=(0, 0, 0))
        d.text((x + 16, y + 8), str(i + 1), font=f, fill=YELLOW)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=88)
    print("  후보 %d장 -> %s" % (len(files), out))
    for i, p in enumerate(files):
        print("   %2d. %s" % (i + 1, p.name))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--사진", "--photo", dest="photo")
    ap.add_argument("--윗줄", "--top", dest="top", default="")
    ap.add_argument("--메인", "--main", dest="main", nargs="*", default=[])
    ap.add_argument("--서브", "--sub", dest="sub", default="")
    ap.add_argument("--출력", "--out", dest="out", required=True)
    ap.add_argument("--밝기", "--bright", dest="bright", type=float, default=1.0)
    ap.add_argument("--contact", dest="contact")
    args = ap.parse_args()

    if args.contact:
        contact(args.contact, args.out)
        return

    if not args.photo or not args.main:
        raise SystemExit("--사진 과 --메인 이 필요합니다.")
    if len(args.main) > 3:
        raise SystemExit("메인 문구는 3줄까지입니다. 더 넘으면 안 읽힙니다.")

    out = build(args.photo, args.top, args.main, args.sub, args.out, args.bright)
    print("")
    print("  썸네일 생성: %s" % out)
    print("  1080x1080 · 실사 배경 · 대표 이미지로 지정하세요.")
    print("")


if __name__ == "__main__":
    main()
