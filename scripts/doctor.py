# -*- coding: utf-8 -*-
"""doctor.py - 설치·설정 점검. 6단계 흐름 중 어디가 준비됐고 어디가 막혀 있는지 본다.

    python scripts/doctor.py
"""
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
OK, NO, WARN = "[ok]  ", "[--]  ", "[!]   "


def load_env():
    envp = ROOT / ".env"
    if not envp.exists():
        return
    for line in envp.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def has(mod):
    return importlib.util.find_spec(mod) is not None


def env(name):
    v = os.environ.get(name, "").strip()
    return v and v != "YOUR_BLOG_ID"


def main():
    load_env()
    rows = []          # (단계, 항목, 상태, 설명)
    blockers = []

    def add(step, item, ok, note="", soft=False):
        rows.append((step, item, ok, note, soft))
        if not ok and not soft:
            blockers.append((step, item, note))

    # 1 소재 던지기
    add("1 소재 던지기", "텔레그램 봇 토큰", env("TELEGRAM_BOT_TOKEN"),
        ".env 의 TELEGRAM_BOT_TOKEN — @BotFather 에서 /newbot")
    add("1 소재 던지기", "허용 user id", env("TELEGRAM_ALLOWED_USER_IDS"),
        "python scripts/telegram_bridge.py --whoami 로 확인")
    add("1 소재 던지기", "알림 받을 대화방", env("TELEGRAM_CHAT_ID"),
        "user id 와 같은 값을 넣으면 된다")

    # 2 수집·정리
    add("2 수집·정리", "faster-whisper (음성)", has("faster_whisper"), "pip install faster-whisper")
    add("2 수집·정리", "ffmpeg (오디오 변환)", bool(shutil.which("ffmpeg")), "winget install Gyan.FFmpeg")
    add("2 수집·정리", "OpenCV (캡처 마스킹·EXIF 제거)", has("cv2"), "pip install opencv-python")
    add("2 수집·정리", "Pillow (이미지 읽기)", has("PIL"), "pip install pillow")

    # 3 키워드 선정
    add("3 키워드 선정", "숫자 수동 입력 도구", (ROOT / "scripts" / "kwscore.py").exists(),
        "scripts/kwscore.py — 키워드마스터에서 본 숫자를 넣으면 계산·판정·기록")
    add("3 키워드 선정", "네이버 오픈API (선택)", env("NAVER_CLIENT_ID") and env("NAVER_CLIENT_SECRET"),
        "2026-09 기준 신규 등록 차단됨. 제휴 승인을 받으면 자동화 가능", soft=True)
    add("3 키워드 선정", "네이버 검색광고API (선택)",
        env("NAVER_AD_API_KEY") and env("NAVER_AD_SECRET_KEY") and env("NAVER_AD_CUSTOMER_ID"),
        "searchad.naver.com — 도구 > API 사용 관리", soft=True)

    # 4 초안·검수
    add("4 초안·검수", "규칙 문서 8종",
        all((ROOT / "rules" / f).exists() for f in
            ["글쓰기규칙.md", "스타일-프로필.md", "글감선정.md", "검수체크리스트.md",
             "네이버검색정책.md", "주간분석.md", "안전장치.md"]),
        "rules/ 폴더")
    prof = (ROOT / "rules" / "스타일-프로필.md")
    add("4 초안·검수", "문체 학습 완료",
        prof.exists() and "미확정" not in prof.read_text(encoding="utf-8"),
        "학습/기존글/ 에 옛 글 3~5편 넣고 /문체학습", soft=True)
    add("4 초안·검수", "카테고리 매핑",
        all((json.loads((ROOT / "data" / "categories.json").read_text(encoding="utf-8"))
             ["매핑"].get(k)) for k in ["탐색", "분석", "수강생", "대행", "강의"]),
        "data/categories.json — 정보 카테고리는 아직 비어 있어도 된다", soft=True)

    # 5 임시저장·예약
    add("5 임시저장·예약", "Playwright", has("playwright"), "pip install playwright")
    pw = Path(os.environ.get("LOCALAPPDATA", "")) / "ms-playwright"
    add("5 임시저장·예약", "크롬 바이너리",
        pw.exists() and any(p.name.startswith("chromium") for p in pw.iterdir()),
        "python -m playwright install chromium")
    add("5 임시저장·예약", "내 블로그 ID", env("NAVER_BLOG_ID"), ".env 의 NAVER_BLOG_ID")
    profile = os.environ.get("NAVER_PROFILE_DIR") or str(
        Path(os.environ.get("LOCALAPPDATA", "")) / "naver-blog-auto" / "profile")
    add("5 임시저장·예약", "네이버 로그인 프로필",
        Path(profile).exists() and any(Path(profile).iterdir()),
        "python scripts/naver_stats.py --login (직접 로그인)")

    # 6 읽고 발행
    add("6 읽고 발행", "사람이 한다", True, "자동화 대상이 아니다")

    print("")
    print("=" * 74)
    print(" 설치·설정 점검   (1번과 6번은 사람, 2~5번은 AI)")
    print("=" * 74)
    cur = None
    for step, item, ok, note, soft in rows:
        if step != cur:
            cur = step
            print("")
            print(" %s" % step)
        mark = OK if ok else (WARN if soft else NO)
        line = "   %s%-24s" % (mark, item)
        if not ok and note:
            line += " %s" % note
        print(line)

    print("")
    print("-" * 74)
    if blockers:
        print(" 아직 막혀 있는 것 %d개:" % len(blockers))
        for step, item, note in blockers:
            print("   · [%s] %s — %s" % (step, item, note))
    else:
        print(" 막힌 것 없음. 흐름 전체가 돌 준비가 됐다.")
    soft_left = [r for r in rows if not r[2] and r[4]]
    if soft_left:
        print("")
        print(" 선택 항목 %d개 (없어도 돌아간다):" % len(soft_left))
        for step, item, ok, note, _ in soft_left:
            print("   · %s — %s" % (item, note))
    print("")


if __name__ == "__main__":
    main()
