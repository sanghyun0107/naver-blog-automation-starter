# -*- coding: utf-8 -*-
"""mask_image.py - 캡처에서 개인정보 가리기 + 위치정보(EXIF) 제거. 전부 이 컴퓨터 안에서.

인터넷에 사진을 보내지 않는다. OpenCV 가 로컬에서 돈다.
원본은 건드리지 않는다. 결과는 항상 `이미지/가공/` 에 새로 만든다.
AI 가 글에 쓰는 것은 `이미지/가공/` 뿐이다 (rules/안전장치.md 3번).

가리는 대상: 전화번호 · 상세주소 · 사업자번호 · 주문자명 · 예약자명
(얼굴은 다루지 않는다)

    # 영역 지정 — 좌표는 x,y,너비,높이 (픽셀). 여러 번 쓸 수 있다
    python scripts/mask_image.py 캡처.png --box 120,340,500,60 --box 120,410,500,60

    # 비율로 지정 (0~1). 화면 크기를 몰라도 된다
    python scripts/mask_image.py 캡처.png --rbox 0.1,0.5,0.8,0.06

    # 가릴 것 없이 위치정보만 지우기
    python scripts/mask_image.py 사진.jpg --strip

    # 폴더 통째로 위치정보 제거
    python scripts/mask_image.py 이미지/받은사진 --strip --all

옵션
    --mode blur | pixel | black   기본 blur
    --strength 1~10               기본 6
    --out <경로>                  기본 이미지/가공/<원본이름>
    --dry                         좌표만 보고 저장하지 않는다

EXIF(촬영 위치·기기 정보)는 저장할 때 전부 사라진다. 방향 정보만 미리 적용한다.
"""
import argparse
import os
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
OUTDIR = ROOT / "이미지" / "가공"
EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def load_image(path):
    """EXIF 방향을 적용해 읽고 BGR 배열로 돌려준다. (저장할 때 EXIF 는 사라진다)"""
    import numpy as np
    from PIL import Image, ImageOps

    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        im = im.convert("RGB")
        arr = np.array(im)
    return arr[:, :, ::-1].copy()  # RGB -> BGR


def apply_mask(img, boxes, mode, strength):
    import cv2
    for (x, y, bw, bh) in boxes:
        x, y = max(0, x), max(0, y)
        bw = max(1, min(bw, img.shape[1] - x))
        bh = max(1, min(bh, img.shape[0] - y))
        roi = img[y:y + bh, x:x + bw]
        if roi.size == 0:
            continue
        if mode == "black":
            roi[:] = 0
        elif mode == "pixel":
            step = max(2, int(min(bw, bh) / max(1, 12 - strength)))
            small = cv2.resize(roi, (max(1, bw // step), max(1, bh // step)),
                               interpolation=cv2.INTER_LINEAR)
            roi[:] = cv2.resize(small, (bw, bh), interpolation=cv2.INTER_NEAREST)
        else:
            k = int(max(bw, bh) / max(1, 12 - strength)) | 1
            k = max(k, 9)
            roi[:] = cv2.GaussianBlur(roi, (k, k), 0)
        img[y:y + bh, x:x + bw] = roi
    return img


def parse_box(s, w=None, h=None, ratio=False):
    parts = [p.strip() for p in s.split(",")]
    if len(parts) != 4:
        raise SystemExit("박스는 x,y,너비,높이 네 개를 쉼표로 씁니다: %s" % s)
    v = [float(p) for p in parts]
    if ratio:
        return (int(v[0] * w), int(v[1] * h), int(v[2] * w), int(v[3] * h))
    return tuple(int(x) for x in v)


def process(path, args):
    import cv2
    img = load_image(path)
    h, w = img.shape[:2]

    print("")
    print("# %s  (%dx%d)" % (Path(path).name, w, h))

    boxes = []
    for b in (args.box or []):
        boxes.append(parse_box(b))
    for b in (args.rbox or []):
        boxes.append(parse_box(b, w, h, ratio=True))
    for i, b in enumerate(boxes, 1):
        print("  가릴 영역 %d: x=%d y=%d w=%d h=%d" % (i, *b))
    if not boxes:
        print("  가릴 영역 없음 — 위치정보(EXIF)만 지웁니다")

    if args.dry:
        print("  (dry — 저장하지 않았습니다)")
        return None

    if boxes:
        apply_mask(img, boxes, args.mode, args.strength)

    out = Path(args.out) if args.out else OUTDIR / Path(path).name
    out.parent.mkdir(parents=True, exist_ok=True)
    # imencode + 직접 쓰기 — 한글 경로에서 imwrite 가 실패하는 것을 피한다
    ext = out.suffix.lower() or ".jpg"
    # 네이버는 원본 화질을 좋아한다. 재인코딩 손실을 줄이려고 품질을 높게 둔다.
    # 92 -> 97. 용량은 늘지만 블로그 업로드에는 문제 없다. 2026-09-12 수정.
    q = int(os.environ.get("JPEG_QUALITY", "97"))
    ok, buf = cv2.imencode(ext, img, [int(cv2.IMWRITE_JPEG_QUALITY), q,
                                      int(cv2.IMWRITE_JPEG_OPTIMIZE), 1])
    if not ok:
        raise SystemExit("저장 실패: %s" % out)
    out.write_bytes(buf.tobytes())
    try:
        shown = out.relative_to(ROOT)
    except ValueError:
        shown = out
    print("  저장: %s  (EXIF 제거됨)" % shown)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path", help="이미지 파일 또는 폴더")
    ap.add_argument("--box", action="append", help="x,y,너비,높이 (픽셀)")
    ap.add_argument("--rbox", action="append", help="x,y,너비,높이 (0~1 비율)")
    ap.add_argument("--strip", action="store_true", help="가리지 않고 위치정보만 제거")
    ap.add_argument("--mode", choices=["blur", "pixel", "black"], default="blur")
    ap.add_argument("--strength", type=int, default=6, help="1~10")
    ap.add_argument("--out")
    ap.add_argument("--all", action="store_true", help="폴더 안 전부")
    ap.add_argument("--dry", action="store_true", help="좌표만 보고 저장하지 않는다")
    args = ap.parse_args()

    if not (args.box or args.rbox or args.strip):
        ap.error("--box / --rbox 로 가릴 영역을 주거나, --strip 으로 위치정보만 지웁니다")

    p = Path(args.path)
    if not p.exists():
        raise SystemExit("파일을 찾을 수 없습니다: %s" % p)

    if p.is_dir():
        if not args.all:
            raise SystemExit("폴더를 처리하려면 --all 을 붙입니다")
        targets = sorted(f for f in p.iterdir() if f.suffix.lower() in EXTS)
        if not targets:
            raise SystemExit("이미지가 없습니다: %s" % p)
        args.out = None
    else:
        targets = [p]

    done = 0
    for t in targets:
        if process(t, args):
            done += 1
    print("")
    print("  %d개 처리 완료. 글에 쓰는 것은 이미지/가공/ 에 있는 것만입니다." % done)
    print("")


if __name__ == "__main__":
    main()
