# -*- coding: utf-8 -*-
"""내 이름·회사·블로그 아이디를 키트 전체에 한 번에 꽂는다.

스타터 키트의 문서에는 `[[내이름]]` 처럼 대괄호로 묶인 빈 칸이 들어 있다.
그중 **사람·회사·블로그 아이디처럼 전역으로 같은 값이 들어가는 것**만 이 스크립트가 바꾼다.

문체·브랜드·카테고리처럼 **생각해서 채워야 하는 칸은 건드리지 않는다.**
그건 `내것으로바꾸기.md` 를 보고 손으로 쓴다.

  python scripts/setup_rename.py --보기
  python scripts/setup_rename.py --이름 홍길동 --회사 "길동컴퍼니" --블로그 gildong
  python scripts/setup_rename.py --이름 홍길동 --되돌리기록 변경기록.txt

바꾸기 전에 `--보기` 로 몇 군데가 바뀌는지 먼저 확인한다.
"""
import argparse
import io
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {"__pycache__", ".venv", ".git", "logs"}
EXTS = (".md", ".py", ".json", ".ps1", ".txt")

# 전역으로 같은 값이 들어가는 칸만 여기 둔다.
SLOTS = [
    ("이름", "[[내이름]]", "내 이름 (글에 쓰는 이름)"),
    ("회사", "[[회사명]]", "회사·브랜드 이름 (없으면 건너뛴다)"),
    ("블로그", "[[블로그ID]]", "blog.naver.com/<이 값>"),
    ("톤스킬", "[[스킬:톤과구조]]", "톤·구조를 잡는 내 글쓰기 스킬 이름"),
    ("제목스킬", "[[스킬:제목과커버]]", "제목·커버 문구를 잡는 내 스킬 이름"),
]


SELF = os.path.abspath(__file__)


def walk_files():
    for root, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if not f.endswith(EXTS):
                continue
            p = os.path.join(root, f)
            if os.path.abspath(p) == SELF:
                continue  # 이 스크립트 안의 토큰 표는 바꾸지 않는다
            yield p


def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--보기", dest="dry", action="store_true",
                    help="바꾸지 않고 몇 군데가 바뀔지만 센다")
    ap.add_argument("-h", "--help", action="help")
    for key, token, desc in SLOTS:
        ap.add_argument("--" + key, dest=key, default=None, help=desc + "  → " + token)
    ap.add_argument("--되돌리기록", dest="log", default=None,
                    help="바꾼 파일 목록을 이 파일에 적어 둔다")
    args = ap.parse_args()

    pairs = []
    for key, token, _ in SLOTS:
        val = getattr(args, key)
        if val:
            pairs.append((token, val))

    if not pairs:
        print("")
        print("  무엇으로 바꿀지 하나도 안 줬습니다.")
        print("")
        print("  예) python scripts/setup_rename.py --이름 홍길동 --블로그 gildong")
        print("")
        print("  바꿀 수 있는 칸:")
        for key, token, desc in SLOTS:
            print("    --%-10s %-22s %s" % (key, token, desc))
        print("")
        print("  그 밖의 [[빈 칸]] 은 생각해서 채우는 자리입니다 — 내것으로바꾸기.md 를 보세요.")
        print("")
        return 1

    hit_files = []
    total = 0
    for path in walk_files():
        try:
            s = io.open(path, encoding="utf-8").read()
        except (UnicodeDecodeError, OSError):
            continue
        n = sum(s.count(t) for t, _ in pairs)
        if not n:
            continue
        total += n
        rel = os.path.relpath(path, ROOT)
        hit_files.append((rel, n))
        if not args.dry:
            for t, v in pairs:
                s = s.replace(t, v)
            io.open(path, "w", encoding="utf-8", newline="").write(s)

    print("")
    print("  바꿀 칸: " + " · ".join("%s → %s" % (t, v) for t, v in pairs))
    print("")
    for rel, n in sorted(hit_files, key=lambda x: -x[1]):
        print("  %4d곳  %s" % (n, rel))
    print("")
    if args.dry:
        print("  [보기] 파일 %d개 / %d곳. 실제로 바꾸려면 --보기 를 빼고 다시 돌리세요." % (len(hit_files), total))
    else:
        print("  파일 %d개 / %d곳 바꿨습니다." % (len(hit_files), total))
        print("")
        print("  다음: 남은 [[빈 칸]] 을 채웁니다 — 내것으로바꾸기.md 2장")
    print("")

    if args.log and not args.dry:
        with io.open(args.log, "w", encoding="utf-8", newline="") as fh:
            for rel, n in hit_files:
                fh.write("%s\t%d\n" % (rel, n))
        print("  기록: %s" % args.log)
    return 0


if __name__ == "__main__":
    sys.exit(main())
