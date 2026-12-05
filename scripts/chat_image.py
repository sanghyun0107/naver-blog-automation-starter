# -*- coding: utf-8 -*-
"""chat_image.py - **대화창(Claude Code)으로 받은 이미지**를 원고에 붙인다.

2026-11-15 신설. 사용자 지시: "텔레그램이 아니라 여기서도 이미지를 보내면 첨부하도록 해줘"

왜
--
텔레그램으로 온 사진은 `telegram_bridge.py` 가 `이미지/받은사진/` 에 쌓는다.
그런데 이 대화창으로 보낸 이미지는 세션 임시 폴더에만 잠깐 생겼다 사라진다.
그래서 본 적은 있는데 에디터에 넣을 파일이 없는 일이 생긴다 (2026-11-15 실제로 겪음).

이 도구가 하는 일
-----------------
1. 세션 임시 폴더에서 최근 이미지를 찾는다 (또는 경로를 직접 받는다)
2. `mask_image.py --strip` 으로 **EXIF(촬영 위치·기기)를 지우고** `이미지/가공/` 에 사본을 만든다
3. 원고 폴더의 `이미지매핑.json` 에 슬롯 번호로 등록한다

원본은 건드리지 않는다. 글에 쓰는 것은 `이미지/가공/` 사본뿐이다 (rules/안전장치.md 3번).

    # 방금 대화창에 보낸 사진 2장을 슬롯 2·3 에 넣기
    python scripts/chat_image.py 스마트플레이스광고-변동비율-순증이익 --최근 2 --슬롯 2,3

    # 경로를 직접 줄 때
    python scripts/chat_image.py <슬러그> --파일 D:/캡처.png --슬롯 4

    # 무엇이 잡히는지만 보기
    python scripts/chat_image.py <슬러그> --최근 3 --보기

가릴 것(전화번호·주문자명 등)이 있으면 이 도구를 쓰기 전에 `mask_image.py --box` 로 먼저 가린다.
"""
import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
DRAFT = ROOT / "vault" / "40-posts" / "2-draft"
EXTS = (".png", ".jpg", ".jpeg", ".webp")


def chat_dirs():
    """Claude Code 가 대화창 이미지를 떨궈 두는 세션 폴더들."""
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Temp" / "claude"
    if not base.exists():
        return []
    out = []
    for p in base.glob("*/*/images"):
        if p.is_dir():
            out.append(p)
    return out


def recent(n):
    """세션 폴더들에서 최근 수정된 이미지 n 장."""
    files = []
    for d in chat_dirs():
        for p in d.iterdir():
            if p.suffix.lower() in EXTS:
                files.append((p.stat().st_mtime, p))
    files.sort(reverse=True)
    return [p for _, p in files[:n]][::-1]      # 보낸 순서대로 돌려준다


MEDIA_EXT = {
    "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png",
    "image/webp": ".webp", "image/gif": ".gif",
}


def transcript_file(given=""):
    """이 프로젝트의 세션 전사(.jsonl) 중 가장 최근 것.

    Claude Code 는 작업 폴더 경로의 비영문·기호를 전부 '-' 로 바꿔
    ~/.claude/projects/<그 이름>/ 아래에 세션별 .jsonl 을 쌓는다.
    """
    if given:
        p = Path(given)
        return p if p.exists() else None
    enc = "".join(c if (c.isascii() and c.isalnum()) else "-"
                  for c in ROOT.as_posix())
    base = Path.home() / ".claude" / "projects"
    dirs = [base / enc] if (base / enc).is_dir() else []
    if not dirs and base.is_dir():
        dirs = [d for d in base.iterdir() if d.is_dir()]
    cands = []
    for d in dirs:
        for p in d.glob("*.jsonl"):
            cands.append((p.stat().st_mtime, p))
    if not cands:
        return None
    cands.sort(reverse=True)
    return cands[0][1]


def _walk_images(obj, out):
    """중첩 구조 어디에 있든 base64 이미지 블록을 순서대로 긁는다."""
    if isinstance(obj, dict):
        if obj.get("type") == "image":
            s = obj.get("source") or {}
            if s.get("type") == "base64" and s.get("data"):
                out.append((s.get("media_type") or "image/png", s["data"]))
        for v in obj.values():
            _walk_images(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _walk_images(v, out)


def from_transcript(n, given=""):
    """전사에서 **내가 보낸 사진**을 꺼내 이미지/받은사진/대화창/ 에 쓴다.

    세션 임시 폴더에 파일이 안 생기는 묶음이 있다 (2026-11-25 두 번 겪음).
    화면에는 떴는데 넣을 파일이 없는 그 상황을 이쪽으로 막는다.
    """
    f = transcript_file(given)
    if not f:
        print("  [전사] 세션 전사 파일을 못 찾았습니다.")
        return []
    print("  전사: %s (%.0fMB)" % (f.name, f.stat().st_size / 1048576.0))
    found, seen = [], set()
    with f.open(encoding="utf-8", errors="replace") as io:
        for line in io:
            if '"base64"' not in line:
                continue
            try:
                o = json.loads(line)
            except Exception:
                continue
            # api-request-blob 은 앞 기록을 그대로 다시 담는다 — 세면 두 배가 된다
            if o.get("type") == "api-request-blob":
                continue
            got = []
            _walk_images(o, got)
            for mt, data in got:
                h = hashlib.sha256(data.encode("ascii", "ignore")).hexdigest()
                if h in seen:
                    continue
                seen.add(h)
                found.append((mt, data, o.get("timestamp") or ""))
    if not found:
        print("  [전사] 전사 안에 사진이 없습니다.")
        return []
    take = found[-n:] if n else found
    out_dir = ROOT / "이미지" / "받은사진" / "대화창"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    paths = []
    for i, (mt, data, ts) in enumerate(take, 1):
        ext = MEDIA_EXT.get(mt, ".png")
        p = out_dir / ("chat-%s-%02d%s" % (stamp, i, ext))
        try:
            p.write_bytes(base64.b64decode(data))
        except Exception as e:
            print("  [전사] %d번 복원 실패: %s" % (i, str(e)[:80]))
            continue
        paths.append(p)
    print("  전사에서 꺼냄: 총 %d장 중 최근 %d장" % (len(found), len(paths)))
    return paths


def strip_to_gaggong(src, name):
    """EXIF 를 지운 사본을 이미지/가공/<name> 으로 만든다."""
    out = ROOT / "이미지" / "가공" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "mask_image.py"),
         str(src), "--strip", "--out", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if not out.exists():
        print("  [mask_image 실패] %s" % (r.stderr or r.stdout or "")[:200])
        return None
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug", help="원고 슬러그 (vault/40-posts/2-draft/<슬러그>)")
    ap.add_argument("--최근", dest="recent", type=int, default=0,
                    help="대화창에 마지막으로 보낸 이미지 N장을 가져온다 (전사에서 꺼낸다)")
    ap.add_argument("--임시", dest="tmp", action="store_true",
                    help="전사 대신 세션 임시 폴더에서 찾는다 (옛 방식)")
    ap.add_argument("--전사파일", dest="tfile", default="",
                    help="쓸 전사 .jsonl 을 직접 지정")
    ap.add_argument("--파일", dest="files", action="append", default=[],
                    help="경로를 직접 지정 (여러 번 쓸 수 있다)")
    ap.add_argument("--슬롯", dest="slots", default="",
                    help="넣을 슬롯 번호. 쉼표로 (예: 2,3). 생략하면 등록하지 않는다")
    ap.add_argument("--메모", dest="memo", default="")
    ap.add_argument("--보기", dest="dry", action="store_true")
    args = ap.parse_args()

    print("")
    print("# 대화창 이미지 받기 — %s" % args.slug)

    srcs = [Path(x) for x in args.files]
    if args.recent:
        if args.tmp:
            srcs = recent(args.recent) + srcs
        else:
            # 전사가 정본이다. 임시 폴더에는 안 떨어지는 묶음이 있다.
            got = from_transcript(args.recent, args.tfile)
            if not got:
                print("  전사에 없어서 세션 임시 폴더를 봅니다.")
                got = recent(args.recent)
            srcs = got + srcs
    if not srcs:
        print("")
        print("  대화창에서 받은 이미지를 못 찾았습니다.")
        print("  찾아본 곳:")
        print("    세션 전사 (~/.claude/projects/<프로젝트>/*.jsonl)")
        for d in chat_dirs() or ["(세션 임시 폴더 없음)"]:
            print("    %s" % d)
        return

    for p in srcs:
        age = time.time() - p.stat().st_mtime
        print("  찾음: %s  (%.0f초 전 · %d bytes)" % (p.name, age, p.stat().st_size))
    if args.dry:
        print("")
        print("  --보기 입니다. 넣으려면 --보기 를 빼고 --슬롯 을 지정하세요.")
        return

    stamp = time.strftime("%Y%m%d-%H%M%S")
    saved = []
    for i, p in enumerate(srcs, 1):
        name = "%s-%s-%d%s" % (args.slug[:28], stamp, i, p.suffix.lower())
        out = strip_to_gaggong(p, name)
        if out:
            rel = str(out.relative_to(ROOT)).replace("\\", "/")
            saved.append(rel)
            print("  저장: %s  (EXIF 제거됨)" % rel)

    nums = [x.strip() for x in re.split(r"[,\s]+", args.slots) if x.strip()]
    if not nums:
        print("")
        print("  --슬롯 을 안 줘서 이미지매핑.json 에는 등록하지 않았습니다.")
        return
    if len(nums) != len(saved):
        print("")
        print("  [멈춤] 사진 %d장인데 슬롯은 %d개입니다. 짝이 맞아야 넣습니다."
              % (len(saved), len(nums)))
        return

    mp = DRAFT / args.slug / "이미지매핑.json"
    data = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {}
    data.setdefault("슬롯", {})
    data.setdefault("메모", {})
    for n, rel in zip(nums, saved):
        data["슬롯"][n] = rel
        if args.memo:
            data["메모"][n] = args.memo
        print("  슬롯 %s <- %s" % (n, rel))
    mp.parent.mkdir(parents=True, exist_ok=True)
    mp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("")
    print("  기록: %s" % mp.relative_to(ROOT))
    print("  다음: python scripts/naver_editor.py <원고> --go  (또는 --사진만 %s)" % ",".join(nums))


if __name__ == "__main__":
    main()
