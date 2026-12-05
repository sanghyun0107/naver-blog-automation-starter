# -*- coding: utf-8 -*-
"""naver_stats.py - 성과 측정기 (밤 23:30). 읽기 전용.

브라우저를 사람처럼 열어 블로그 관리 통계 탭을 눌러가며 받아 적는다.
비밀번호는 다루지 않는다. 최초 1회만 사용자가 직접 로그인하고, 그 프로필을 재사용한다.

    # 최초 1회: 창이 열리면 직접 로그인한 뒤 창을 닫는다
    python scripts/naver_stats.py --login

    # 수집
    python scripts/naver_stats.py
    python scripts/naver_stats.py --headless        # 스케줄러용

결과: data/stats.json
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "stats.json"


sys.path.insert(0, str(Path(__file__).resolve().parent))
import naver_session


def load_env():
    envp = ROOT / ".env"
    if not envp.exists():
        return
    for line in envp.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def profile_dir():
    p = os.environ.get("NAVER_PROFILE_DIR", "")
    if not p:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        p = str(Path(base) / "naver-blog-auto" / "profile")
    Path(p).mkdir(parents=True, exist_ok=True)
    if "onedrive" in p.lower():
        raise SystemExit(
            "[안전장치] 프로필 경로가 OneDrive 안입니다: %s\n"
            "  세션 쿠키가 클라우드로 동기화되지 않도록 .env 의 NAVER_PROFILE_DIR 를 "
            "%%LOCALAPPDATA%% 아래로 바꾸세요." % p
        )
    return p



def stat_text(page):
    """통계 수치는 blog.stat.naver.com **iframe** 안에 있다.

    2026-11-14 실측: 바깥 페이지(admin.blog.naver.com)에는 메뉴만 있고 표가 없다.
    그래서 'URL 에 blog.stat.naver.com 이 들어간 프레임' 중 가장 글이 많은 것을 읽는다.
    """
    page.wait_for_timeout(2500)
    best = ""
    for f in page.frames:
        if "blog.stat.naver.com" not in (f.url or ""):
            continue
        try:
            t = f.inner_text("body") or ""
        except Exception:
            continue
        if len(t) > len(best):
            best = t
    return best or (page.inner_text("body") or "")


def parse_pairs(text):
    """통계 표를 (기간, 값) 으로 긁는다.

    두 가지 모양을 다 받는다 (2026-11-14 실측):
      주간  '2026.08.31. ~ 2026.09.06.   2,364'
      일간  '2026.11.13. (금)	168'
    예전에는 주간만 찾아서, 화면이 일간으로 열려 있으면 한 줄도 못 읽었다.
    """
    rows = []
    span = re.compile(
        r"(\d{2}\.\d{2}\.\s*~\s*\d{2}\.\d{2}\.|\d{4}\.\d{2}\.\d{2}\.?\s*~\s*\d{4}\.\d{2}\.\d{2}\.?)\s*([\d,]+)")
    for m in span.finditer(text):
        rows.append({"period": m.group(1).strip(), "value": int(m.group(2).replace(",", ""))})
    if rows:
        return rows

    day = re.compile(r"(\d{4}\.\d{2}\.\d{2}\.)\s*\([월화수목금토일]\)\s*([\d,]+)")
    seen = set()
    for m in day.finditer(text):
        d = m.group(1)
        if d in seen:
            continue
        seen.add(d)
        rows.append({"period": d, "value": int(m.group(2).replace(",", ""))})
    return rows


def collect(headless, login_only):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit(
            "playwright 가 없습니다.\n"
            "  pip install playwright\n"
            "  python -m playwright install chromium"
        )

    blog_id = os.environ.get("NAVER_BLOG_ID", "")
    if not blog_id:
        raise SystemExit("[.env 설정 필요] NAVER_BLOG_ID (내 블로그 주소의 아이디)")

    result = {
        "collected_at": dt.datetime.now().isoformat(timespec="seconds"),
        "blog_id": blog_id,
        "visits_weekly": [],
        "views_weekly": [],
        "referrers": [],
        "notes": [],
    }

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            profile_dir(),
            headless=(headless and not login_only),
            args=["--disable-blink-features=AutomationControlled"],
            viewport={"width": 1400, "height": 950},
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        if login_only:
            page.goto("https://nid.naver.com/nidlogin.login", wait_until="domcontentloaded")
            print("")
            print("  크롬 창이 열렸습니다. 그 창에서 직접 로그인하세요.")
            print("  비밀번호는 이 스크립트가 다루지 않습니다. 저장하지도 않습니다.")
            print("  로그인이 끝나면 자동으로 알아채고 창을 닫습니다. (최대 10분 대기)")
            print("")

            done = False
            for i in range(200):  # 3초 x 200 = 10분
                page.wait_for_timeout(3000)
                try:
                    cookies = ctx.cookies()
                except Exception:
                    break
                names = set(c["name"] for c in cookies)
                if "NID_AUT" in names and "NID_SES" in names:
                    done = True
                    break
                if i and i % 20 == 0:
                    print("  기다리는 중... (%d분 경과)" % (i * 3 // 60))

            if done:
                sp, missing = naver_session.save(ctx)
                print("")
                print("  로그인 확인됐습니다.")
                if sp:
                    print("  세션 저장 완료: %s" % sp)
                    print("  (쿠키만 저장합니다. 비밀번호는 저장하지 않습니다.)")
                else:
                    print("  [경고] 세션 저장 실패 - 빠진 쿠키: %s" % ", ".join(missing))
            else:
                print("")
                print("  로그인을 확인하지 못했습니다. 창을 닫고 다시 실행해 주세요.")
            ctx.close()
            return None

        naver_session.load(ctx)

        base = "https://admin.blog.naver.com/%s" % blog_id

        page.goto(base + "/stat/visit", wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        if "nid.naver.com" in page.url:
            ctx.close()
            raise SystemExit(
                "로그인이 필요합니다. 먼저 실행하세요:\n  python scripts/naver_stats.py --login"
            )

        body = stat_text(page)
        result["visits_weekly"] = parse_pairs(body)
        if not result["visits_weekly"]:
            result["notes"].append("방문 횟수 표를 못 읽었다 (네이버 화면 구조 변경 가능). 화면을 직접 확인한다.")

        for path, key in (("/stat/view", "views_weekly"),):
            try:
                page.goto(base + path, wait_until="domcontentloaded")
                page.wait_for_timeout(2500)
                result[key] = parse_pairs(stat_text(page))
            except Exception as e:
                result["notes"].append("%s 수집 실패: %s" % (path, e))

        try:
            page.goto(base + "/stat/referer", wait_until="domcontentloaded")
            page.wait_for_timeout(2500)
            txt = stat_text(page)
            for m in re.finditer(r"([^\n]{2,40}?)\s+([\d.]+)\s*%", txt):
                label = m.group(1).strip()
                if label and not label.startswith("("):
                    result["referrers"].append({"label": label, "pct": float(m.group(2))})
            result["referrers"] = result["referrers"][:40]
        except Exception as e:
            result["notes"].append("유입분석 수집 실패: %s" % e)

        ctx.close()

    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--login", action="store_true", help="최초 1회 직접 로그인")
    ap.add_argument("--headless", action="store_true")
    args = ap.parse_args()

    load_env()
    result = collect(args.headless, args.login)
    if result is None:
        return

    OUT.parent.mkdir(parents=True, exist_ok=True)
    history = []
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8"))
            history = old.get("history", [])[-59:]
            old.pop("history", None)
            history.append(old)
        except Exception:
            pass
    result["history"] = history
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print("")
    print("# 성과 측정 %s" % result["collected_at"])
    for r in result["visits_weekly"][:6]:
        print("  방문 %s  %s" % (r["period"], format(r["value"], ",")))
    if result["referrers"]:
        print("  유입 상위:")
        for r in result["referrers"][:8]:
            print("    %-30s %s%%" % (r["label"][:30], r["pct"]))
    for n in result["notes"]:
        print("  ! %s" % n)
    print("")
    print("  저장: %s" % OUT.relative_to(ROOT))
    print("")


if __name__ == "__main__":
    main()
