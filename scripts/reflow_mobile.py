# -*- coding: utf-8 -*-
"""reflow_mobile.py - 원고의 문단을 네이버 **모바일** 기준으로 다시 끊는다.

2026-11-14 신설. 사용자 지시: "가장 최적화되도록 줄 간격도 잘 맞춰주고" / "모바일에서"

왜
--
네이버 모바일 본문은 한 줄에 한글 **22~26자**가 들어간다.
그래서 56자가 넘는 문단은 폰에서 3줄 이상이 되고, 그게 이어지면 벽처럼 보인다.
이 도구는 **문장 경계에서만** 끊는다. 글자는 하나도 바꾸지 않는다.

지키는 것
---------
- `==형광펜==` 과 `**굵게**` 가 반으로 갈리는 자리에서는 끊지 않는다
- 표(`|`) · 소제목(`##`) · 토큰(`ZZ…`) · 출처 줄 · 해시태그 줄은 건드리지 않는다
- 조각이 너무 짧아지면(기본 14자) 끊지 않는다
- `**` 로 시작하는 목록형 줄은 끊지 않고, **줄 사이만 띄운다** (목록 모양을 살린다)

    python scripts/reflow_mobile.py <원고경로>            # 고쳐 쓴다
    python scripts/reflow_mobile.py <원고경로> --보기      # 바뀔 자리만 보여준다
"""
import argparse
import io
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# 모바일 한 줄 ≈ 24자. 두 줄(48자) 까지는 그대로, 52자를 넘으면 끊는다.
LIMIT = 52
NL = chr(10)
NLNL = NL * 2
MIN_PIECE = 14
SKIP_PREFIX = ("|", "#", ">", "ZZ", "==출처", "출처:")
# 문장 끝 + 닫는 표시(==, **)까지 한 조각으로 본다
BOUND = re.compile(r"(?<=[다요죠까네음임됨])([.?!](?:==|\*\*)?)\s+")


def balanced(s):
    return s.count("==") % 2 == 0 and s.count("**") % 2 == 0


def split_paragraph(t, limit=LIMIT, minp=MIN_PIECE):
    if len(t) <= limit or any(t.startswith(k) for k in SKIP_PREFIX):
        return [t]
    out, buf, pos = [], "", 0
    for m in BOUND.finditer(t):
        cand = t[pos:m.end(1)]
        left = (buf + cand).strip()
        right = t[m.end():].strip()
        if balanced(left) and len(left) >= minp and len(right) >= minp:
            out.append(left)
            buf, pos = "", m.end()
        else:
            buf += t[pos:m.end()]
            pos = m.end()
    tail = (buf + t[pos:]).strip()
    if tail:
        out.append(tail)
    out = out or [t]

    # 문장이 하나뿐인데도 긴 조각은 쉼표에서 한 번 더 끊는다.
    # 2026-11-14: `==형광펜==` 이 문장 끝까지 덮은 줄은 문장 경계로 못 끊었다.
    final = []
    for q in out:
        if len(q) <= limit or any(q.startswith(k) for k in SKIP_PREFIX):
            final.append(q)
            continue
        # 쉼표라고 다 끊지 않는다. 열거(A, B, C) 의 쉼표에서 끊으면 목록이 반 토막 난다.
        # 쉼표 앞뒤 토막이 둘 다 10자 이상일 때만 '절 경계' 로 본다 (2026-11-14).
        commas = [m.start() for m in re.finditer(r",\s+", q)]
        best = None
        mid = len(q) / 2.0
        for m in re.finditer(r",\s+", q):
            l, r = q[:m.start() + 1].strip(), q[m.end():].strip()
            if not balanced(l) or len(l) < minp or len(r) < minp:
                continue
            prev_c = max([c for c in commas if c < m.start()] or [-1])
            next_c = min([c for c in commas if c > m.start()] or [len(q)])
            if len(q[prev_c + 1:m.start()].strip()) < 10:
                continue
            if len(q[m.end():next_c].strip()) < 10:
                continue
            if best is None or abs(m.start() - mid) < abs(best[0] - mid):
                best = (m.start(), l, r)
        final.extend([best[1], best[2]] if best else [q])
    return final


def reflow(text, limit=LIMIT):
    head, sep, rest = text.partition("\n---\n")
    if not sep:
        head, rest = "", text
        fm = ""
    else:
        fm = head + "\n---\n"
    lines = rest.split("\n")
    new, changed = [], []
    for i, raw in enumerate(lines):
        t = raw.strip()
        if not t:
            # 목록형(**…) 줄이 붙어 있으면 그 사이를 띄운다 — 아래에서 처리
            new.append("")
            continue
        parts = split_paragraph(t, limit)
        if len(parts) > 1:
            changed.append((t, parts))
        for j, q in enumerate(parts):
            if j:
                new.append("")
            new.append(q)
    # `**` 로 시작하는 줄이 연달아 붙어 있으면 그 사이를 한 줄 띄운다
    out = []
    for k, l in enumerate(new):
        if (out and l.strip().startswith("**") and out[-1].strip().startswith("**")):
            out.append("")
        out.append(l)
    return fm + "\n".join(out), changed


def rejoin(text):
    """쪼개 놓은 문단을 다시 붙인다 (2026-11-14 사용자 지시로 되돌리기).

    split_paragraph 가 결정적이라는 점을 쓴다.
    이웃한 두 문단을 붙여 본 뒤, 그것을 다시 쪼개서 **원래 두 조각이 그대로 나오면**
    그 둘은 이 도구가 쪼갠 것이다. 아니면 원래부터 따로였던 문단이므로 건드리지 않는다.
    """
    head, sep, rest = text.partition("\n---\n")
    fm = (head + "\n---\n") if sep else ""
    if not sep:
        rest = text
    blocks = [b.strip() for b in rest.split(NLNL)]
    n = 0
    changed = True
    while changed:
        changed = False
        i = 0
        out = []
        while i < len(blocks):
            a = blocks[i]
            b = blocks[i + 1] if i + 1 < len(blocks) else ""
            if (a and b and NL not in a and NL not in b
                    and not a.startswith(SKIP_PREFIX) and not b.startswith(SKIP_PREFIX)
                    and not a.startswith("ZZ") and not b.startswith("ZZ")):
                joined = (a + " " + b) if not a.endswith(",") else (a + " " + b)
                if split_paragraph(joined) == [a, b]:
                    out.append(joined)
                    i += 2
                    n += 1
                    changed = True
                    continue
            out.append(a)
            i += 1
        blocks = out
    return fm + NLNL.join([b for b in blocks]), n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--보기", dest="dry", action="store_true")
    ap.add_argument("--글자", dest="limit", type=int, default=LIMIT)
    ap.add_argument("--되돌리기", dest="undo", action="store_true",
                    help="이 도구가 쪼갠 문단을 다시 붙인다")
    args = ap.parse_args()

    p = Path(args.path)
    src = io.open(p, encoding="utf-8").read()
    if args.undo:
        out, n = rejoin(src)
        io.open(p, "w", encoding="utf-8").write(out)
        print("")
        print("# 문단 %d곳을 다시 붙였습니다: %s" % (n, p))
        return
    out, changed = reflow(src, args.limit)

    print("")
    print("# 모바일 줄 맞추기 (기준 %d자 · 모바일 한 줄 ≈ 24자)" % args.limit)
    for before, parts in changed:
        print("")
        print("  전(%d자) %s" % (len(before), before[:70]))
        for q in parts:
            print("  후(%2d자) %s" % (len(q), q[:70]))
    if not changed:
        print("  끊을 문단이 없습니다.")
    print("")
    if args.dry:
        print("  --보기 입니다. 고치려면 --보기 를 빼고 다시 실행하세요.")
        return
    io.open(p, "w", encoding="utf-8").write(out)
    print("  고쳐 썼습니다: %s" % p)


if __name__ == "__main__":
    main()
