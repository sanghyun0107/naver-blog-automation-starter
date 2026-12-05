# -*- coding: utf-8 -*-
"""weekly_brief.py - 주간 브리핑 (일요일 20:00)

data/stats.json + data/performance.json (+ 제휴 글이 있으면 data/links.json) 을 모아
학습/주간브리핑-<날짜>.md 를 만들고, 텔레그램으로 요약을 보낸다.

읽히는 글 = 노출 x 클릭 x 끝까지 읽힘 x 다시 옴 — 한 칸이 0이면 전부 0.
어느 칸이 새는지 찾는 게 이 브리핑의 목적이다.

    python scripts/weekly_brief.py
"""
import datetime as dt
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
OUT = ROOT / "학습"


def load(name, default):
    p = ROOT / "data" / name
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def diagnose(views, stay, revisit, in_topic):
    """새는 칸을 짚는다. 값이 없으면 '측정 필요' 로 남긴다."""
    if views is None:
        return "측정 필요", "글번호를 붙이고 통계를 수집한다 (capture_logno.py -> naver_stats.py)"
    if views == 0:
        return "노출", "검색에 안 뜬다. 글감(체급·시즌)부터 다시. 문서수가 적은 키워드로"
    if views < 10:
        return "클릭", "노출은 되는데 조회가 거의 없다. 제목 · 첫 세 줄 · 미리보기 이미지"
    if in_topic is False:
        return "주제 정합", "유입 검색어가 내 주제 밖이다. 주제 밖 글은 체급을 흩는다"
    if stay is not None and stay < 30:
        return "체류", "금방 나간다. 결론을 앞으로. 표·소제목으로 훑을 수 있게"
    if revisit is not None and revisit == 0:
        return "재방문", "다시 안 온다. 내부 링크로 다음 글로 보낸다. 시리즈로 묶는다"
    return "-", "이 글은 칸이 다 살아 있다. 같은 패턴을 늘린다"


def main():
    today = dt.date.today()
    stats = load("stats.json", {})
    perf = load("performance.json", {"posts": []})
    links = load("links.json", {"links": []})

    visits = stats.get("visits_weekly", [])
    this_week = visits[0]["value"] if visits else 0
    last_week = visits[1]["value"] if len(visits) > 1 else 0
    delta = this_week - last_week

    posts_dir = ROOT / "vault" / "40-posts"
    published = sorted(p.stem for p in (posts_dir / "4-published").glob("*/*.md")
                       if not p.stem.startswith("_"))
    drafts = sorted(p.stem for p in (posts_dir / "2-draft").glob("*/*.md")
                    if not p.stem.startswith("_"))

    perf_by_slug = {p.get("slug"): p for p in perf.get("posts", [])}

    rows = []
    for slug in published or drafts:
        p = perf_by_slug.get(slug, {})
        views = p.get("views")
        leak, advice = diagnose(views, p.get("stay_sec"), p.get("revisit"), p.get("in_topic"))
        rows.append({
            "slug": slug,
            "views": views if views is not None else "-",
            "logno": p.get("logno", "-"),
            "leak": leak,
            "advice": advice,
        })
    rows.sort(key=lambda r: (r["views"] == "-", -(r["views"] if isinstance(r["views"], int) else 0)))

    # 제휴 글을 쓰고 있으면 링크 성과도 함께 (수익화를 안 하면 이 블록은 비어 있다)
    aff = links.get("links", [])
    aff_clicks = sum(int(e.get("clicks") or 0) for e in aff)
    aff_conv = sum(int(e.get("conversions") or 0) for e in aff)
    aff_rev = sum(int(e.get("revenue") or 0) for e in aff)

    lines = [
        "# 주간 브리핑 %s" % today.isoformat(),
        "",
        "## 이번 주 숫자",
        "",
        "- 방문 %s회 (지난주 %s / %+d)" % (format(this_week, ","), format(last_week, ","), delta),
        "- 발행 %d편 · 초안 %d편" % (len(published), len(drafts)),
        "",
        "## 유입 상위",
        "",
    ]
    refs = stats.get("referrers", [])[:10]
    if refs:
        lines += ["| 유입 | % |", "|---|---|"]
        lines += ["| %s | %s |" % (r["label"], r["pct"]) for r in refs]
        lines += ["", "> 유입 검색어가 얼마나 **세부적**인지가 내 체급이다.",
                  "> 그 정도로 세부적으로 써야 사람이 온다.",
                  "> 내 주제 밖 검색어가 상위에 있으면 그건 체급이 아니라 흩어짐이다."]
    else:
        lines.append("(수집 없음 — `python scripts/naver_stats.py` 를 먼저 돌린다)")

    lines += ["", "## 글별 깔때기 진단", "",
              "| 글 | 글번호 | 조회 | 새는 칸 | 처방 |", "|---|---|---|---|---|"]
    for r in rows[:30]:
        lines.append("| %s | %s | %s | %s | %s |"
                     % (r["slug"], r["logno"], r["views"], r["leak"], r["advice"]))
    if not rows:
        lines.append("| (아직 글이 없다) | | | | 첫 글을 쓴다 |")

    if aff:
        lines += ["", "## 제휴 성과 (광고 글이 있을 때만)", "",
                  "- 링크 %d개 · 클릭 %d · 결제 %d건 · 수익 %s원"
                  % (len(aff), aff_clicks, aff_conv, format(aff_rev, ","))]

    lines += [
        "",
        "## 정보 업데이트 후보",
        "",
        "올린 글에서 아래를 찾아 고친다. **발행 버튼은 사람이 누른다.**",
        "- 지난 기한 · 끝난 일정 · 옛 연도/버전 표기",
        "- 죽은 링크 → 조사 장부의 출처를 다시 확인하고 갱신",
        "",
        "## 승인 필요",
        "",
        "- (규칙을 크게 바꿀 후보가 있으면 여기에 적고 사용자에게 묻는다)",
        "",
        "## 다음 주 변경",
        "",
        "1. ",
        "2. ",
        "",
    ]

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / ("주간브리핑-%s.md" % today.isoformat())
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("")
    print("# 주간 브리핑 %s" % today.isoformat())
    print("  방문 %s회 (%+d)" % (format(this_week, ","), delta))
    print("  발행 %d편 · 초안 %d편" % (len(published), len(drafts)))
    if aff:
        print("  제휴 클릭 %d · 결제 %d건 · 수익 %s원" % (aff_clicks, aff_conv, format(aff_rev, ",")))
    for r in rows[:5]:
        print("  %-34s 새는 칸: %s" % (r["slug"][:34], r["leak"]))
    print("")
    print("  저장: %s" % path.relative_to(ROOT))
    print("  브리핑을 읽고 '다음 주 변경' 을 채운 뒤 규칙에 반영한다.")

    try:
        from notify import send
        summary = [
            "[주간 브리핑 %s]" % today.isoformat(),
            "방문 %s회 (%+d)" % (format(this_week, ","), delta),
            "발행 %d편 · 초안 %d편" % (len(published), len(drafts)),
        ]
        if refs:
            summary.append("유입 상위: " + ", ".join(r["label"][:14] for r in refs[:3]))
        for r in rows[:3]:
            summary.append("· %s — 새는 칸: %s" % (r["slug"][:28], r["leak"]))
        summary.append("전체: 학습/%s" % path.name)
        send("\n".join(summary), silent=True)
    except Exception:
        pass

    print("")


if __name__ == "__main__":
    main()
