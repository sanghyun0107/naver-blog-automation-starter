# -*- coding: utf-8 -*-
"""threads_hits.py - 내 스레드 글 중 반응 좋은 글을 모아 썸네일 기획실 '스레드 인기글'로 보내기

    python scripts/threads_hits.py              # 모으고 텔레그램으로 링크 보내기
    python scripts/threads_hits.py --보기       # 보내지 않고 목록만 출력
    python scripts/threads_hits.py --일 60      # 최근 60일 (기본 30일)

하는 일
  1. 공개 프로필(@kangsanghyun.official)에서 최근 글 주소를 모은다 (로그인 없음, 창 없음)
  2. 글마다 상세 페이지에 실린 데이터에서 조회·좋아요·댓글·리포스트·공유를 읽는다
  3. 기준을 넘는 글 중 아직 안 보낸 것만 링크로 보낸다. 링크를 누르면 기획실에 카드가 생긴다
     (이미 있는 글이면 반응 숫자만 새로 바뀐다)

기준 (2026-10-28): 최근 글 조회 중간값의 2배 이상 (최소 300회, 최대 1,000회).
  조회 1,000+ (10-25 히트 기준)만 쓰면 90일에 1개뿐이라 매주 당기기에 너무 빡빡했다 (10-28 실측: 18개 중 1개).
역할 분리: 스레드 초안·예약은 이 폴더+스레드 앱, 기획실은 이미 올라가 반응 좋은 글만 받는다.
브리지가 일주일에 한 번 알아서 돌린다 (telegram_bridge.py 의 weekly_hits).
"""
import argparse
import base64
import datetime as dt
import json
import re
import sys
import time
import zlib
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "threads_hits.json"
HANDLE = "kangsanghyun.official"
PROFILE = "https://www.threads.com/@%s" % HANDLE
APP = "https://thumbnail-lab-gamma.vercel.app/"
FLOOR, CEIL = 300, 1000


def threshold(posts):
    vs = sorted(d["views"] for d in posts)
    if not vs:
        return CEIL
    mid = vs[len(vs) // 2] if len(vs) % 2 else (vs[len(vs) // 2 - 1] + vs[len(vs) // 2]) / 2
    return int(min(CEIL, max(FLOOR, mid * 2)))
MAX_SEND = 5          # 한 번에 보내는 링크 수


def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"sent": {}, "last_run": 0}


def save_state(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v)


def page_json(page):
    """페이지에 실린 JSON 덩어리들."""
    blobs = page.eval_on_selector_all('script[type="application/json"]', "els => els.map(e => e.textContent)")
    out = []
    for b in blobs:
        try:
            out.append(json.loads(b))
        except Exception:
            pass
    return out


def read_post(page, code):
    page.goto("%s/post/%s" % (PROFILE, code), wait_until="domcontentloaded", timeout=40000)
    page.wait_for_timeout(3500)
    post, views = None, None
    for blob in page_json(page):
        for d in walk(blob):
            if post is None and d.get("code") == code and "like_count" in d:
                post = d
            if views is None and isinstance(d.get("view_counts"), int):
                views = d["view_counts"]
    if post is None:
        return None
    info = post.get("text_post_app_info") or {}
    cap = post.get("caption") or {}
    taken = post.get("taken_at") or 0
    return {
        "code": code,
        "url": "%s/post/%s" % (PROFILE, code),
        "text": (cap.get("text") or "").strip(),
        "date": dt.datetime.fromtimestamp(taken).strftime("%Y-%m-%d") if taken else "",
        "taken_at": taken,
        "views": views or 0,
        "likes": post.get("like_count") or 0,
        "replies": info.get("direct_reply_count") or 0,
        "reposts": (info.get("repost_count") or 0) + (info.get("quote_count") or 0),
        "shares": info.get("reshare_count") or 0,
    }


def collect(days):
    from playwright.sync_api import sync_playwright
    since = time.time() - days * 86400
    posts = []
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        page = b.new_page(locale="ko-KR")
        page.goto(PROFILE, wait_until="domcontentloaded", timeout=40000)
        page.wait_for_timeout(4000)
        codes = []
        for _ in range(8):  # 스크롤로 더 불러온다
            for h in page.eval_on_selector_all("a[href*='/post/']", "els => els.map(e => e.getAttribute('href'))"):
                m = re.match(r"^/@%s/post/([A-Za-z0-9_-]+)$" % re.escape(HANDLE), h or "")
                if m and m.group(1) not in codes:
                    codes.append(m.group(1))
            page.mouse.wheel(0, 4000)
            page.wait_for_timeout(1500)
        for code in codes:
            try:
                d = read_post(page, code)
            except Exception as e:
                print("  [건너뜀] %s: %s" % (code, e))
                continue
            if not d:
                continue
            if d["taken_at"] and d["taken_at"] < since:
                continue
            posts.append(d)
        b.close()
    return posts


def hit_link(d):
    payload = {
        "u": d["url"],
        "x": d["text"][:1500],
        "d": d["date"],
        "s": [d["views"], d["likes"], d["replies"], d["reposts"], d["shares"]],
    }
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    z = zlib.compressobj(9, zlib.DEFLATED, -15)
    return APP + "#hit=" + base64.urlsafe_b64encode(z.compress(raw) + z.flush()).decode().rstrip("=")


def first_line(t, n=40):
    line = next((l.strip() for l in t.splitlines() if l.strip()), "(글 없음)")
    return line if len(line) <= n else line[:n] + "…"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--일", dest="days", type=int, default=30)
    ap.add_argument("--보기", dest="dry", action="store_true")
    a = ap.parse_args()

    st = load_state()
    posts = collect(a.days)
    cut = threshold(posts)
    hits = sorted([d for d in posts if d["views"] >= cut], key=lambda d: -d["views"])
    print("최근 %d일 글 %d개 중 조회 %d회 이상 %d개" % (a.days, len(posts), cut, len(hits)))
    for d in posts:
        print("  %s 조회 %5d · 좋아요 %3d · 댓글 %3d · 리포스트 %2d · 공유 %2d  %s"
              % (d["date"], d["views"], d["likes"], d["replies"], d["reposts"], d["shares"], first_line(d["text"], 30)))
    new = [d for d in hits if d["code"] not in st["sent"]][:MAX_SEND]
    if a.dry:
        return
    st["last_run"] = time.time()
    if not new:
        save_state(st)
        print("새로 보낼 인기글 없음")
        return

    sys.path.insert(0, str(ROOT / "scripts"))
    from notify import send
    room = {}
    try:
        room = json.loads((ROOT / "data" / "thread_room.json").read_text(encoding="utf-8") or "{}")
    except Exception:
        pass
    send("🔥 이번 주 스레드 인기글 %d개 (조회 %s회 이상)\n링크를 누르면 썸네일 기획실 「스레드 인기글」에 들어가요."
         % (len(new), format(cut, ",")), room.get("chat_id"))
    for d in new:
        ok = send("· %s\n조회 %s · 좋아요 %d · 댓글 %d · 리포스트 %d · 공유 %d\n%s"
                  % (first_line(d["text"]), format(d["views"], ","), d["likes"], d["replies"],
                     d["reposts"], d["shares"], hit_link(d)), room.get("chat_id"))
        if ok:
            st["sent"][d["code"]] = d["views"]
    save_state(st)
    print("보냄 %d개" % len(new))


if __name__ == "__main__":
    main()
