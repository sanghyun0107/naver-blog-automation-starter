# -*- coding: utf-8 -*-
"""sync_categories.py - 블로그의 실제 카테고리 이름을 다시 읽어 data/categories.json 을 맞춘다.

카테고리 이름은 사용자가 언제든 바꾼다. 손으로 고치면 어긋난다.
이 스크립트가 **네이버에 있는 이름이 정본**임을 전제로 파일을 갱신한다.

    python scripts/sync_categories.py            # 무엇이 달라졌는지 보여주기만 한다
    python scripts/sync_categories.py --반영      # data/categories.json 에 실제로 쓴다

번호(categoryNo)는 이름이 바뀌어도 그대로다. 그래서 번호를 열쇠로 삼아 이름만 갈아 끼운다.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
CATS = ROOT / "data" / "categories.json"


def load_env():
    envp = ROOT / ".env"
    if not envp.exists():
        return
    for line in envp.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def scrape(blog_id):
    """블로그 사이드바에서 번호 -> 이름 을 긁는다."""
    from playwright.sync_api import sync_playwright
    found = {}
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        pg = b.new_page()
        # 하위 카테고리까지 펼쳐진 화면으로 들어간다
        pg.goto("https://blog.naver.com/PostList.naver?blogId=%s&categoryNo=0" % blog_id,
                wait_until="domcontentloaded")
        pg.wait_for_timeout(6000)
        for fr in pg.frames:
            try:
                links = fr.eval_on_selector_all(
                    "a", "els=>els.map(e=>({h:e.getAttribute('href')||'',"
                         " t:(e.innerText||'').trim()}))")
            except Exception:
                continue
            for l in links:
                m = re.search(r"categoryNo=(\d+)", l["h"])
                t = (l["t"] or "").split("\n")[0].strip()
                # 글 제목이 섞여 들어오는 것을 거른다 (카테고리 이름은 짧다)
                t = re.sub(r"\s+", " ", t.replace("​", "")).strip()
                if m and t and len(t) <= 24:
                    found.setdefault(m.group(1), t)
        b.close()
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--반영", "--apply", dest="apply", action="store_true")
    args = ap.parse_args()
    load_env()

    blog_id = os.environ.get("NAVER_BLOG_ID", "")
    if not blog_id:
        raise SystemExit("[.env 설정 필요] NAVER_BLOG_ID")

    data = json.loads(CATS.read_text(encoding="utf-8"))
    have = data.get("카테고리번호", {})
    live = scrape(blog_id)

    # 지금 파일: 이름 -> 번호  /  긁은 것: 번호 -> 이름
    by_no = {v: k for k, v in have.items() if k != "설명"}

    changed, added = [], []
    for no, name in sorted(live.items(), key=lambda x: int(x[0])):
        if no in ("0", "79"):          # 전체보기 · 비공개
            continue
        old = by_no.get(no)
        if old is None:
            added.append((no, name))
        elif re.sub(r"\s+", " ", old).strip() != name:
            changed.append((no, old, name))

    print("")
    if not changed and not added:
        print("  달라진 것 없음. 카테고리 이름이 그대로입니다.")
        print("")
        return

    if changed:
        print("# 이름이 바뀐 카테고리")
        for no, old, new in changed:
            print("  %-5s %s  ->  %s" % (no, old, new))
        print("")
    if added:
        print("# 파일에 없던 카테고리")
        for no, name in added:
            print("  %-5s %s" % (no, name))
        print("")

    if not args.apply:
        print("  반영하려면: python scripts/sync_categories.py --반영")
        print("  ※ 이름을 바꾸면 매핑·그룹·세부 표도 같이 손봐야 합니다. 목록을 보고 판단하세요.")
        print("")
        return

    newmap = {"설명": have.get("설명", "")}
    for no, name in sorted(live.items(), key=lambda x: int(x[0])):
        if no in ("0", "79"):
            continue
        newmap[name] = no
    # 파일에만 있고 블로그에서 안 보인 것은 지우지 않는다 (접혀 있었을 수 있다)
    for name, no in have.items():
        if name != "설명" and name not in newmap and no not in live:
            newmap[name] = no
    data["카테고리번호"] = newmap
    CATS.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("  반영했습니다: %s" % CATS)
    print("  ※ '매핑' · '카테고리그룹' · '탐방세부' · '마케팅세부' 는 자동으로 안 고칩니다.")
    print("    바뀐 이름이 거기 들어 있으면 직접 확인하세요.")
    print("")


if __name__ == "__main__":
    main()
