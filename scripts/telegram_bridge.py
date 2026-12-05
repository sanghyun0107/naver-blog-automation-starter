# -*- coding: utf-8 -*-
"""telegram_bridge.py - 텔레그램으로 소재를 던지면 받아 쌓는다

영상의 폰으로 던지는 방식: 폰에서 말로 소재를 던지고, AI가 받아서 일하고, 다 되면 알림이 온다.

받는 것
  글      -> vault/10-소재/<날짜>.md 에 시각과 함께 적는다
  음성    -> 이 컴퓨터 안에서 받아 적어(faster-whisper) 소재로 적는다. 인터넷에 안 보낸다
  사진    -> 이미지/받은사진/ 에 저장하고 소재에 기록만 남긴다
  파일    -> vault/10-소재/첨부/ 에 저장

명령 (/ 로 시작)
  /상태            지금 상황 요약
  /소재            오늘 받은 소재 보기
  /목록            초안 · 검토 대기 · 발행 목록
  /할일 <내용>     클로드 코드에 넘길 지시를 큐에 넣는다
  /글감 <주제>     /글쓰기 <주제>     /검사     /브리핑
  /도움

실행
    python scripts/telegram_bridge.py                 # 받아 쌓기만 (권장)
    python scripts/telegram_bridge.py --auto          # 명령을 claude -p 로 바로 실행
    python scripts/telegram_bridge.py --whoami        # 내 텔레그램 user id 확인

★ 안전
  - 허용한 user id 의 메시지만 처리한다 (.env 의 TELEGRAM_ALLOWED_USER_IDS)
  - 받은 내용은 **소재(데이터)** 로만 다룬다. 문장을 명령으로 해석해 실행하지 않는다
  - --auto 도 정해진 슬래시 명령만 `claude -p` 로 넘긴다. 임의 셸 명령을 만들지 않는다
  - 발행 버튼은 여전히 사람이 누른다 (CLAUDE.md 0장)
"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

STATE = ROOT / "data" / "telegram_state.json"
LOCK = ROOT / "data" / "telegram.lock"
QUEUE = ROOT / "data" / "queue.json"
SOJAE = ROOT / "vault" / "10-소재"
PHOTOS = ROOT / "이미지" / "받은사진"
ATTACH = SOJAE / "첨부"

API = "https://api.telegram.org/bot%s/%s"
FILEAPI = "https://api.telegram.org/file/bot%s/%s"

# --auto 에서 claude 에게 넘길 수 있는 명령만 여기에 있다
# 오토 모드 상태 — 소재가 들어오면 조용해질 때까지 기다렸다가 /자동 을 돌린다
PENDING = {"since": 0.0, "last": 0.0, "n": 0, "chat": None, "running": False}

# /발행완료 로 받는 슬러그. 경로를 만들 값이라 글자를 제한한다
SLUG_OK = re.compile(r"^[0-9A-Za-z가-힣_.-]{1,80}$")

N_ = chr(10)

# 무인 실행(claude -p)이 쓸 수 있는 도구. 이게 없으면 파일을 못 써서 초안이 안 나온다 (2026-09-19 실측).
# 파일 수정은 acceptEdits 로 받고, 셸은 이 폴더의 파이썬 도구만 연다.
# .env · 이미지/원본 · 이미지/받은사진 읽기 금지는 .claude/settings.json 의 deny 가 그대로 막는다.
AUTO_TOOLS = [
    "Read", "Write", "Edit", "Glob", "Grep", "Skill", "WebSearch", "WebFetch",
    # /스레드 는 서브에이전트 팀(이슈 리서처·구조 설계자·작가·검수자)을 부른다 (2026-10-25)
    "Agent", "Task",
    "Bash(python scripts/*)", "Bash(python scripts/*:*)",
    "Bash(ls:*)", "Bash(cat:*)", "Bash(mkdir:*)", "Bash(head:*)", "Bash(tail:*)",
    # 무인 세션이 PowerShell 로 먼저 시도하는 경우가 있다 (2026-09-19 실측). 같은 범위만 연다
    "PowerShell(python scripts/*)", "PowerShell(python scripts/*:*)",
]

# settings.json 의 deny 와 같은 것. 작업 폴더 신뢰 여부와 상관없이 무인 실행에서 막는다
AUTO_DENY = [
    "Read(./.env)", "Read(.env)",
    "Read(./이미지/원본/**)", "Read(./이미지/받은사진/**)",
]

AUTO_STATE = ROOT / "data" / "auto_state.json"

# 슬래시 없이 이렇게만 보내도 '지금 시작' 으로 알아듣는다
START_WORDS = {"시작", "시작해", "시작해줘", "시작해주세요", "진행", "진행해", "진행해줘",
               "진행해주세요", "승인", "고", "ㄱ", "go", "ok", "오케이"}

AUTO_COMMANDS = {
    "글감": "/글감 %s",
    "글쓰기": "/글쓰기 %s",
    "검사": "/검사 %s",
    "브리핑": "/주간분석",
    "시작": "/자동",
    "할일": "%s",
    "스레드": "/스레드 %s",
}

HELP = """받는 것
· 그냥 말하면(글/음성) 오늘 소재로 쌓입니다
· 음성은 이 컴퓨터 안에서 받아 적습니다. 인터넷에 안 보냅니다
· 사진·파일도 받아둡니다

명령
/상태 · /소재 · /목록
/할일 <내용>
/글감 <주제> · /글쓰기 <주제> · /검사 · /브리핑
/스레드 <소재>   ← 스레드 한 편 (작가 + 사실 검사기 → 초안이 여기로, 블로그는 안 씀)
/메모 <내용>   ← 글감이 아닌 말. 적어만 두고 아무것도 안 돌림
※ 앞에 명령 없이 그냥 보내면 블로그 소재로 쌓이고, 3분 뒤 블로그 글쓰기가 돌아요
/발행완료 <슬러그> <글번호>   ← 네이버에서 발행 버튼 누른 뒤
/시작 (지금 바로 글쓰기) · /취소 (대기 중인 자동 실행 취소)
/도움

발행 버튼은 직접 누르셔야 합니다."""


def load_env():
    envp = ROOT / ".env"
    if not envp.exists():
        return
    for line in envp.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def load_json(path, default):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def save_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def api(token, method, params=None, timeout=60):
    url = API % (token, method)
    data = urllib.parse.urlencode(params or {}).encode("utf-8")
    req = urllib.request.Request(url, data=data)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def reply(token, chat_id, text):
    try:
        api(token, "sendMessage", {"chat_id": chat_id, "text": text[:3800],
                                   "disable_web_page_preview": "true"}, timeout=20)
    except Exception as e:
        print("  [응답 실패] %s" % e)


def download(token, file_id, dest_dir, prefix):
    info = api(token, "getFile", {"file_id": file_id}, timeout=30)
    path = info.get("result", {}).get("file_path")
    if not path:
        return None
    ext = os.path.splitext(path)[1] or ".bin"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / ("%s-%s%s" % (dt.datetime.now().strftime("%Y%m%d-%H%M%S"), prefix, ext))
    with urllib.request.urlopen(FILEAPI % (token, path), timeout=120) as r:
        dest.write_bytes(r.read())
    return dest


def append_sojae(kind, text, meta="", folder=None):
    """소재 파일에 적는다. 받은 내용은 데이터로만 다룬다.
    folder 를 주면 그 하위 폴더에 적는다. 블로그 /자동 은 SOJAE 바로 아래 파일만 보므로
    스레드·메모는 하위 폴더에 적어 블로그 글쓰기를 깨우지 않는다 (2026-10-25)."""
    base = SOJAE / folder if folder else SOJAE
    base.mkdir(parents=True, exist_ok=True)
    day = dt.date.today().isoformat()
    f = base / ("%s.md" % day)
    if not f.exists():
        f.write_text("# 소재 %s\n\n> 텔레그램으로 받은 것. 아직 정리되지 않은 원재료다.\n\n" % day,
                     encoding="utf-8")
    now = dt.datetime.now().strftime("%H:%M")
    block = "## %s · %s%s\n\n%s\n\n" % (now, kind, (" · " + meta) if meta else "", text.strip())
    with f.open("a", encoding="utf-8") as fp:
        fp.write(block)
    return f


def enqueue(kind, text, user):
    q = load_json(QUEUE, {"items": []})
    q["items"].append({
        "id": dt.datetime.now().strftime("%Y%m%d-%H%M%S"),
        "at": dt.datetime.now().isoformat(timespec="seconds"),
        "from": user,
        "kind": kind,
        "text": text,
        "status": "대기",
    })
    save_json(QUEUE, q)
    return len([i for i in q["items"] if i["status"] == "대기"])


def status_text():
    day = dt.date.today().isoformat()
    sojae = SOJAE / ("%s.md" % day)
    n_sojae = 0
    if sojae.exists():
        n_sojae = len(re.findall(r"^## \d\d:\d\d ", sojae.read_text(encoding="utf-8"), re.M))
    drafts = list((ROOT / "vault" / "40-posts" / "2-draft").glob("*/*.md"))
    review = list((ROOT / "vault" / "40-posts" / "3-review").glob("*/*.md"))
    pub = list((ROOT / "vault" / "40-posts" / "4-published").glob("*/*.md"))
    q = load_json(QUEUE, {"items": []})
    waiting = [i for i in q["items"] if i["status"] == "대기"]
    lines = [
        "오늘 소재 %d건" % n_sojae,
        "초안 %d편 · 검토 대기 %d편 · 발행 %d편" % (len(drafts), len(review), len(pub)),
        "대기 중인 지시 %d건" % len(waiting),
    ]
    if waiting:
        lines.append("")
        for i in waiting[:5]:
            lines.append("· [%s] %s" % (i["kind"], i["text"][:60]))
    return "\n".join(lines)


def list_text():
    out = []
    for stage, label in (("2-draft", "초안"), ("3-review", "검토 대기"), ("4-published", "발행")):
        items = sorted(p.stem for p in (ROOT / "vault" / "40-posts" / stage).glob("*/*.md"))
        items = [i for i in items if not i.startswith("_")]
        out.append("[%s] %s" % (label, ", ".join(items) if items else "없음"))
    return "\n".join(out)


def sojae_text():
    f = SOJAE / ("%s.md" % dt.date.today().isoformat())
    if not f.exists():
        return "오늘 받은 소재가 없습니다."
    return f.read_text(encoding="utf-8")[-3500:]


def find_claude(given=""):
    """claude CLI 를 찾는다. --claude 로 준 것이 먼저, 그다음 흔한 설치 위치.

    작업 스케줄러로 돌 때는 PATH 가 얇아서 'claude' 만으로는 못 찾는다.
    그래서 전체 경로를 직접 찾아 둔다.
    """
    if given and given != "claude":
        return given
    home = Path.home()
    cands = [
        home / ".local" / "bin" / "claude.exe",
        Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "claude" / "claude.exe",
    ]
    for c in cands:
        try:
            if c.is_file():
                return str(c)
        except Exception:
            continue
    found = shutil.which("claude")
    return found or "claude"


# 이 말이 출력에 있으면 클로드 코드 로그인이 풀린 것이다 (2026-11-24)
AUTH_SIGNS = [
    "Failed to authenticate",
    "OAuth session expired",
    "could not be refreshed",
    "Invalid API key",
    "Please run /login",
]


def run_claude(prompt, claude_bin):
    """정해진 슬래시 명령만 클로드 코드에 넘긴다. 셸 문자열을 만들지 않는다."""
    try:
        p = subprocess.run(
            [claude_bin, "-p", prompt,
             "--permission-mode", "acceptEdits",
             "--allowedTools", *AUTO_TOOLS,
             "--disallowedTools", *AUTO_DENY],
            cwd=str(ROOT), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=3600,
        )
    except FileNotFoundError:
        return "claude CLI 를 찾을 수 없습니다. --claude <경로> 로 지정하세요."
    except subprocess.TimeoutExpired:
        return "60분이 넘어 중단했습니다. 컴퓨터에서 직접 확인해 주세요."
    out = (p.stdout or "").strip() or (p.stderr or "").strip()
    # 텔레그램으로만 보내면 컴퓨터에 흔적이 안 남는다. 매번 파일로도 남긴다
    try:
        d = ROOT / "logs" / "auto_runs"
        d.mkdir(parents=True, exist_ok=True)
        f = d / (dt.datetime.now().strftime("%Y%m%d-%H%M%S") + ".txt")
        f.write_text("prompt: %s" % prompt + N_ + "exit: %s" % p.returncode + N_ + N_ + (out or ""),
                     encoding="utf-8")
        print("  [자동] 결과 기록: %s (exit %s)" % (f.name, p.returncode))
    except Exception as e:
        print("  [결과 기록 실패] %s" % e)

    # 2026-11-24: 클로드 코드 로그인이 11/17 에 풀렸는데 11/24 까지 아무도 몰랐다.
    # 영어 한 줄("Failed to authenticate...")만 폰으로 가니 그냥 오류로 보였다.
    # 무엇을 해야 하는지로 바꿔 보낸다.
    if any(x.lower() in (out or "").lower() for x in AUTH_SIGNS):
        return (
            "[클로드 코드 로그인이 풀렸습니다]" + N_ +
            "소재는 다 받아서 저장해 뒀습니다. 글만 못 썼어요." + N_ + N_ +
            "컴퓨터에서 터미널을 열고:" + N_ +
            "  claude" + N_ +
            "창이 뜨면 /login → 브라우저 로그인 → /exit" + N_ + N_ +
            "그다음 여기에 '시작해' 를 다시 보내시면 밀린 소재부터 씁니다."
        )
    return out[-3500:] if out else "(출력 없음)"


def prep_photo(src):
    """받은 사진을 위치정보(EXIF) 지운 사본으로 이미지/가공/ 에 만든다.

    오토 모드에서는 사람이 손댈 틈이 없으므로 여기서 바로 처리한다.
    AI 가 쓰는 것은 이 가공본뿐이다 (CLAUDE.md 2장).
    """
    out = ROOT / "이미지" / "가공" / src.name
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "mask_image.py"),
             "--strip", str(src), "--out", str(out)],
            cwd=str(ROOT), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=120,
        )
    except Exception as e:
        print("  [사진 가공 실패] %s" % e)
        return None
    return out if out.exists() else None


# 스레드 소재 대기열. 마지막 소재 뒤 조용해지면 모아서 /스레드 한 번 (2026-10-27)
THREAD_PENDING = {"texts": [], "last": 0.0, "chat": None, "running": False}
DRAFTS = ROOT / "vault" / "40-posts" / "2-draft"


def _thread_job(token, claude_bin, chat_id, prompt, note):
    """스레드 작가 + 사실 검사기. 브리지가 계속 메시지를 받도록 따로 돈다."""
    try:
        reply(token, chat_id, note)
        print("  [스레드] %s" % prompt[:60].replace(chr(10), " "))
        reply(token, chat_id, run_claude(prompt, claude_bin))
    except Exception as e:
        print("  [스레드 실행 오류] %s" % e)
    finally:
        THREAD_PENDING["running"] = False


def start_thread_job(token, claude_bin, chat_id, prompt, note):
    import threading
    THREAD_PENDING["running"] = True
    threading.Thread(target=_thread_job, args=(token, claude_bin, chat_id, prompt, note), daemon=True).start()


def fire_thread(token, claude_bin, quiet):
    """스레드 소재가 들어온 뒤 조용해졌으면 모아서 한 편을 쓴다."""
    tp = THREAD_PENDING
    if tp["running"] or not tp["texts"] or time.time() - tp["last"] < quiet:
        return
    texts, chat_id = tp["texts"], tp["chat"]
    tp.update({"texts": [], "last": 0.0, "chat": None})
    start_thread_job(token, claude_bin, chat_id, "/스레드 " + (N_ + N_).join(texts),
                     "✍️ 소재 %d개를 한 편으로 쓰는 중이에요. 5~10분 걸려요." % len(texts))


def mark_pending(chat_id):
    """소재가 들어왔다. 조용해지면 자동으로 글쓰기를 시작한다."""
    now = time.time()
    if not PENDING["n"]:
        PENDING["since"] = now
        PENDING["chat"] = chat_id
    PENDING["last"] = now
    PENDING["n"] += 1


def clear_pending():
    PENDING.update({"since": 0.0, "last": 0.0, "n": 0, "chat": None})


def fire_auto(token, claude_bin, quiet):
    """대기가 끝났으면 /자동 을 돌린다. 돌렸으면 True."""
    if PENDING["running"] or not PENDING["n"]:
        return False
    if time.time() - PENDING["last"] < quiet:
        return False
    chat_id = PENDING["chat"]
    n = PENDING["n"]
    PENDING["running"] = True
    clear_pending()
    import threading
    threading.Thread(target=_auto_job, args=(token, claude_bin, chat_id, n), daemon=True).start()
    return True


def keepalive():
    """네이버 로그인이 살아 있나. 풀렸으면 notify 는 keepalive 가 알아서 보낸다."""
    try:
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "naver_keepalive.py"), "--조용히"],
                           cwd=str(ROOT), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=180)
        return r.returncode == 0
    except Exception:
        return True   # 확인 자체가 실패하면 막지 않는다


def _auto_job(token, claude_bin, chat_id, n):
    """/자동 한 번. 브리지가 계속 메시지를 받도록 따로 돈다."""
    try:
        logged = keepalive()
        if chat_id:
            reply(token, chat_id, "소재 %d건으로 글을 씁니다. 다 되면 알려드릴게요.%s"
                  % (n, "" if logged else N_ + "(네이버 로그인이 풀려 있어 원고까지만 만들고, 로그인하시면 이어서 넣습니다)"))
        print("  [자동] /자동 실행 (소재 %d건, 로그인 %s)" % (n, "O" if logged else "X"))
        out = run_claude("/자동", claude_bin)
        st = load_json(AUTO_STATE, {})
        st["last_run"] = time.time()
        save_json(AUTO_STATE, st)
        if chat_id:
            reply(token, chat_id, out)
    except Exception as e:
        print("  [자동 실행 오류] %s" % e)
    finally:
        PENDING["running"] = False


def backlog_on_start(chat_id_hint=None):
    """켜졌을 때 아직 안 돌린 소재가 있으면 대기열에 올린다."""
    st = load_json(AUTO_STATE, {})
    last = st.get("last_run", 0)
    files = sorted(SOJAE.glob("20*.md"))
    newest = max((f.stat().st_mtime for f in files), default=0)
    if newest > last:
        PENDING.update({"since": time.time(), "last": time.time(), "n": 1,
                        "chat": chat_id_hint})
        print("  켜질 때 확인: 아직 글로 안 만든 소재가 있습니다. 조용해지면 /자동 을 돌립니다.")


THREAD_ROOM = ROOT / "data" / "thread_room.json"

THREAD_HELP = """🧵 스레드 전용방
· 여기에 보내는 글·음성은 스레드 소재로 저장하고, 3분 조용하면 모아서 한 편으로 써요
· 초안이 이 방으로 와요. 좋으면 복사해서 스레드 앱에서 예약
· 고칠 점: /스레드 <슬러그> <고칠 점>
· 블로그 글쓰기도 이 방에서는 절대 돌지 않아요

명령
/메모 <내용> ← 글감이 아닌 말. 적어만 둠
/스레드방해제 ← 이 방을 일반 방으로 되돌림
/도움"""


def thread_room_id():
    """스레드 전용방 chat id. /스레드방 으로 등록한다 (2026-10-25)."""
    return load_json(THREAD_ROOM, {}).get("chat_id")


def handle(msg, token, allowed, auto, claude_bin, oto=False, quiet=180):
    frm = msg.get("from", {}) or {}
    chat = msg.get("chat", {}) or {}
    chat_id = chat.get("id")
    # 봇을 관리자로 올리면 그룹이 슈퍼그룹으로 바뀌며 chat id 가 새로 생긴다.
    # 스레드방이 옮겨 갔으면 새 id 로 따라간다 (2026-10-26 실측: 놓쳐서 블로그로 샘)
    old, new = msg.get("migrate_from_chat_id"), msg.get("migrate_to_chat_id")
    if old is not None and old == thread_room_id():
        save_json(THREAD_ROOM, {"chat_id": chat_id, "title": chat.get("title") or ""})
        print("  [스레드방] 슈퍼그룹으로 옮겨 감: %s → %s" % (old, chat_id))
    if new is not None and chat_id == thread_room_id():
        save_json(THREAD_ROOM, {"chat_id": new, "title": chat.get("title") or ""})
        print("  [스레드방] 슈퍼그룹으로 옮겨 감: %s → %s" % (chat_id, new))
        return
    in_thread_room = chat_id is not None and chat_id == thread_room_id()
    is_channel = chat.get("type") == "channel"
    # 채널 글에는 보낸 사람이 없다. 그 경우 채널 자체가 신원이 된다
    uid = frm.get("id") if not is_channel else chat_id
    name = frm.get("first_name") or frm.get("username") or chat.get("title") or str(uid)

    if not allowed:
        print("  [설정 필요] 허용 user id 가 비어 있습니다. 이 사람의 id: %s" % uid)
        reply(token, chat_id,
              "아직 허용 목록이 비어 있습니다.\n"
              "이 id 를 .env 의 TELEGRAM_ALLOWED_USER_IDS 에 넣어주세요: %s" % uid)
        return
    if uid not in allowed:
        print("  [차단] 허용되지 않은 user id: %s" % uid)
        return

    text = (msg.get("text") or msg.get("caption") or "").strip()

    # ── 음성 ──
    if msg.get("voice") or msg.get("audio") or msg.get("video_note"):
        obj = msg.get("voice") or msg.get("audio") or msg.get("video_note")
        reply(token, chat_id, "음성 받았습니다. 받아 적는 중입니다...")
        f = download(token, obj["file_id"], SOJAE / "음성", "voice")
        if f is None:
            reply(token, chat_id, "파일을 못 받았습니다.")
            return
        try:
            from voice_to_text import transcribe
            said = transcribe(str(f), plain=True)
        except SystemExit as e:
            reply(token, chat_id, "받아 적기 실패: %s" % e)
            return
        except Exception as e:
            reply(token, chat_id, "받아 적기 실패: %s" % e)
            return
        if not said:
            reply(token, chat_id, "말소리를 못 알아들었습니다. 다시 보내주세요.")
            return
        if in_thread_room:
            # 스레드방 음성은 스레드 에피소드로. 블로그 소재로 쌓지 않는다
            reply(token, chat_id, "받아 적었어요.\n\n%s" % said[:1500])
            text = "/스레드 " + said
            msg = {}  # 아래 사진·파일 분기를 건너뛰고 명령 처리로 간다
        else:
            append_sojae("음성 소재", said, "%s · %ss" % (f.name, obj.get("duration", "?")))
            if oto:
                mark_pending(chat_id)
            reply(token, chat_id, "소재로 적었습니다.\n\n%s" % said[:1500])
            return

    # ── 동영상 ── (2026-11-24 신설)
    # 그동안 폰에서 동영상을 보내면 msg["video"] 로 오는데 받는 분기가 아예 없었다.
    # 아무 말 없이 버려져서 "동영상 첨부가 안 된다" 가 됐다.
    # 영상 자체는 네이버에 자동으로 못 올린다. 대신 **말소리를 받아 적어** 소재로 쌓는다.
    if msg.get("video"):
        v = msg["video"]
        secs = v.get("duration", 0)
        reply(token, chat_id, "동영상 받았습니다. 저장하고 말소리를 받아 적는 중입니다...")
        f = download(token, v["file_id"], SOJAE / "동영상", "video")
        if f is None:
            reply(token, chat_id, "파일을 못 받았습니다. (텔레그램 봇은 20MB까지만 받습니다)")
            return

        said = ""
        if secs and secs <= 600:
            try:
                from voice_to_text import transcribe
                said = transcribe(str(f), plain=True) or ""
            except Exception as e:
                said = ""
                print("  [동영상 받아적기 실패] %s" % e)

        body = "받은 동영상: `%s` (%ss)" % (f.name, secs or "?")
        if text:
            body += N_ + "설명: " + text
        if said:
            body += N_ * 2 + "말소리:" + N_ + said
        else:
            body += N_ * 2 + "※ 말소리 없음(또는 못 알아들음). 영상 내용은 직접 알려주세요."
        append_sojae("동영상 소재", body, f.name)

        if oto:
            mark_pending(chat_id)
        out = "동영상 저장했습니다: %s" % f.name
        if said:
            out += N_ * 2 + "말소리를 받아 적었어요." + N_ + said[:1200]
        out += (N_ * 2 + "영상 자체는 네이버에 자동으로 못 올립니다. "
                "글에 넣으시려면 임시저장 뒤 에디터에서 직접 올려 주세요.")
        reply(token, chat_id, out)
        return

    if in_thread_room and (msg.get("photo") or msg.get("document")):
        # 스레드방 사진·파일은 저장만 한다. 블로그 글쓰기를 깨우지 않는다
        if msg.get("photo"):
            best = sorted(msg["photo"], key=lambda p: p.get("file_size", 0))[-1]
            f = download(token, best["file_id"], PHOTOS, "thread_photo")
        else:
            f = download(token, msg["document"]["file_id"], ATTACH, "thread_doc")
        append_sojae("스레드 첨부", "받은 파일: `%s`%s" % (f.name if f else "?", ("\n설명: " + text) if text else ""),
                     folder="스레드")
        reply(token, chat_id, "저장만 했어요. 스레드 글은 글로 보내 주세요.")
        return

    # ── 사진 ──
    if msg.get("photo"):
        best = sorted(msg["photo"], key=lambda p: p.get("file_size", 0))[-1]
        f = download(token, best["file_id"], PHOTOS, "photo")
        append_sojae("사진", "받은 사진: `%s`%s" % (f.name if f else "?", ("\n설명: " + text) if text else ""))
        made = None
        if oto:
            mark_pending(chat_id)
            if f:
                made = prep_photo(f)
        # 텔레그램 '사진' 전송은 가로 1280px 로 압축한다.
        # 네이버는 원본 화질과 고유한 파일을 좋아하므로 원본으로 받는 편이 낫다.
        w, h = best.get("width", 0), best.get("height", 0)
        squeezed = w and w <= 1600
        note = ("\n가공본(위치정보 제거) 만들었습니다." if made
                else "\n위치정보 제거한 사본을 이미지/가공/ 에 두면 글에 씁니다.")
        if squeezed:
            note += ("\n\n[알림] %dx%d 로 압축돼 왔습니다. 원본으로 보내시려면"
                     " 클립(📎) > 파일 로 고르거나, 갤러리에서 고른 뒤"
                     " 점 세 개 > '파일로 보내기' 를 쓰세요." % (w, h))
        reply(token, chat_id, "사진 저장했습니다: %s%s" % (f.name if f else "?", note))
        return

    # ── 파일 ──
    if msg.get("document"):
        d = msg["document"]
        f = download(token, d["file_id"], ATTACH, "doc")
        append_sojae("첨부", "받은 파일: `%s`%s" % (f.name if f else d.get("file_name"),
                                                ("\n설명: " + text) if text else ""))
        made = None
        if oto:
            mark_pending(chat_id)
            # 사진을 '파일로 보내기' 하면 document 로 온다. 이것도 사진으로 다룬다
            if f and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".heic", ".webp"):
                made = prep_photo(f)
        reply(token, chat_id, "파일 저장했습니다: %s%s"
              % (f.name if f else "?", " (사진으로 보고 가공본 만듦)" if made else ""))
        return

    if not text:
        return

    # ── 스레드 전용방 등록 · 해제 ──
    head = text.split(None, 1)[0].split("@")[0] if text.startswith("/") else ""
    if head == "/스레드방":
        save_json(THREAD_ROOM, {"chat_id": chat_id, "title": chat.get("title") or name})
        reply(token, chat_id, "✅ 이 방을 스레드 전용방으로 정했어요.\n\n" + THREAD_HELP)
        return
    if head == "/스레드방해제":
        if in_thread_room:
            save_json(THREAD_ROOM, {})
            reply(token, chat_id, "이 방을 일반 방으로 되돌렸어요. 이제 그냥 보내면 블로그 소재가 돼요.")
        else:
            reply(token, chat_id, "이 방은 스레드 전용방이 아니에요.")
        return

    # ── 스레드 전용방: 명령 없이 보낸 글은 전부 스레드 에피소드 ──
    if in_thread_room:
        if head in ("/도움", "/help", "/start"):
            reply(token, chat_id, THREAD_HELP)
            return
        if head not in ("/스레드", "/메모", "/상태"):
            # '시작' 같은 말도 블로그 /시작 으로 바꾸지 않는다
            text = "/스레드 " + (text[1:] if text.startswith("/") else text)

    # 슬래시 없이 '시작' '승인' '진행해줘' 만 보내면 명령으로 받는다 (소재로 쌓지 않는다)
    bare = text.strip().rstrip(".!~ ").lower()
    if bare in START_WORDS:
        text = "/시작"

    # ── 명령 ──
    if text.startswith("/"):
        parts = text[1:].split(None, 1)
        cmd = parts[0].split("@")[0]
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd in ("도움", "help", "start"):
            reply(token, chat_id, HELP)
            return
        if cmd in ("상태", "status"):
            reply(token, chat_id, status_text())
            return
        if cmd in ("소재",):
            reply(token, chat_id, sojae_text())
            return
        if cmd in ("목록", "list"):
            reply(token, chat_id, list_text())
            return
        if cmd in ("취소", "cancel"):
            if PENDING["n"]:
                n = PENDING["n"]
                clear_pending()
                reply(token, chat_id, "대기 중이던 자동 실행을 취소했습니다. (소재 %d건은 그대로 남아 있습니다)" % n)
            else:
                reply(token, chat_id, "대기 중인 자동 실행이 없습니다.")
            return

        if cmd in ("발행완료",):
            # 발행 버튼은 사람이 누른다 (CLAUDE.md 0장 1).
            # 이 명령은 그 "뒤"에 글번호를 붙이고 사례집 채굴을 부르는 것뿐이다.
            bits = arg.split()
            if len(bits) < 2 or not bits[1].isdigit():
                reply(token, chat_id,
                      "형식: /발행완료 <슬러그> <글번호>" + chr(10)
                      + "글번호는 발행된 글 주소 끝 숫자입니다." + chr(10)
                      + "blog.naver.com/[[블로그ID]]/[[글번호]] -> [[글번호]]")
                return
            slug, logno = bits[0], bits[1]
            if not SLUG_OK.match(slug):
                reply(token, chat_id, "슬러그에 쓸 수 없는 글자가 있습니다: %s" % slug)
                return
            try:
                p = subprocess.run(
                    [sys.executable, str(ROOT / "scripts" / "capture_logno.py"), slug, logno],
                    cwd=str(ROOT), capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=120,
                )
            except Exception as e:
                reply(token, chat_id, "글번호 붙이기 실패: %s" % e)
                return
            msg = ((p.stdout or "") + (p.stderr or "")).strip()[-1200:] or "(출력 없음)"
            if p.returncode != 0:
                reply(token, chat_id, "글번호 붙이기 실패" + chr(10) + msg)
                return
            reply(token, chat_id, msg)
            if not auto:
                reply(token, chat_id,
                      "사례집 채굴은 컴퓨터에서 클로드 코드를 열고" + chr(10)
                      + "/extract-episodes 라고 하면 됩니다.")
                return
            reply(token, chat_id, "발행본에서 에피소드를 뽑습니다...")
            reply(token, chat_id, run_claude("/extract-episodes %s" % slug, claude_bin))
            return

        # 오토 모드의 /시작 은 대기 시간을 건너뛰고 같은 길(로그인 확인 + 백그라운드 실행)로 보낸다
        if cmd == "시작" and oto:
            if PENDING["running"]:
                reply(token, chat_id, "지금 글을 쓰는 중입니다. 끝나면 새 소재로 한 번 더 돌립니다.")
                mark_pending(chat_id)
                return
            mark_pending(chat_id)
            PENDING["last"] = 0.0
            return

        if cmd == "스레드":
            # 2026-10-27: 작가 한 명 + 사실 검사기로 바꾸고 자동 초안을 다시 켰다.
            # 소재는 저장하고, 조용해지면(대기 시간) 모아서 한 편을 쓴다. 여러 편으로 쪼개지 않는다.
            if not arg.strip():
                reply(token, chat_id, "소재를 같이 보내 주세요.")
                return
            first = arg.split(None, 1)[0]
            if SLUG_OK.match(first) and (DRAFTS / first / "스레드-한편.md").exists():
                # 고쳐 쓰기: /스레드 <슬러그> <고칠 점>
                if THREAD_PENDING["running"]:
                    reply(token, chat_id, "지금 다른 스레드 글을 쓰는 중이에요. 끝나면 다시 보내 주세요.")
                    return
                start_thread_job(token, claude_bin, chat_id, "/스레드 " + arg.strip(),
                                 "✏️ 고칠 점대로 다시 쓰는 중이에요. 5~10분 걸려요.")
                return
            append_sojae("스레드", arg.strip(), folder="스레드")
            tp = THREAD_PENDING
            tp["texts"].append(arg.strip())
            tp["last"] = time.time()
            tp["chat"] = chat_id
            if len(tp["texts"]) == 1:
                reply(token, chat_id, "🧵 저장했어요. %d분 동안 더 보낼 게 없으면 한 편으로 써서 이 방으로 보내 드릴게요."
                      % max(1, quiet // 60))
            else:
                reply(token, chat_id, "➕ 같은 글 소재로 더했어요 (%d개)." % len(tp["texts"]))
            return

        if cmd == "메모":
            # 글감이 아닌 말(규칙 피드백, 생각 정리). 블로그·스레드 어느 쪽도 돌리지 않는다
            if arg.strip():
                append_sojae("메모", arg.strip(), folder="메모")
                reply(token, chat_id, "📝 메모로 적었어요. 글쓰기는 돌리지 않아요.")
            else:
                reply(token, chat_id, "/메모 뒤에 내용을 적어 주세요.")
            return

        if cmd in AUTO_COMMANDS:
            prompt = AUTO_COMMANDS[cmd] % arg if "%s" in AUTO_COMMANDS[cmd] else AUTO_COMMANDS[cmd]
            prompt = prompt.strip()
            if auto:
                if cmd == "스레드":
                    # 스레드 팀은 10~15분 걸린다. 그동안 조용하면 멈춘 줄 안다 (2026-10-25 사용자 지적)
                    reply(token, chat_id, "🧵 스레드 팀이 쓰는 중이에요. 10~15분쯤 걸려요.\n"
                                          "이슈 리서처 → 구조 설계자 → 작가 → 검수자 순서로 돌고, 끝나면 초안을 보내 드릴게요.")
                else:
                    reply(token, chat_id, "돌립니다: %s" % prompt[:200])
                out = run_claude(prompt, claude_bin)
                reply(token, chat_id, out)
            else:
                n = enqueue(cmd, prompt, name)
                reply(token, chat_id,
                      "지시를 큐에 넣었습니다 (대기 %d건).\n"
                      "컴퓨터에서 클로드 코드를 열고 /소재 라고 하면 처리합니다." % n)
            return

        reply(token, chat_id, "모르는 명령입니다.\n\n%s" % HELP)
        return

    # ── 그냥 말한 것 = 소재 ──
    append_sojae("소재", text)
    if oto:
        mark_pending(chat_id)
        reply(token, chat_id,
              "소재로 적었습니다. 더 없으면 %d초 뒤에 글쓰기를 시작합니다." % quiet
              + chr(10) + "지금 바로 시작하려면 /시작, 취소하려면 /취소.")
    else:
        reply(token, chat_id, "소재로 적었습니다. (오늘 %s)" % dt.date.today().isoformat())


def pid_alive(pid):
    """그 pid 가 지금도 살아 있나. 죽이지 않고 보기만 한다."""
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ok = k.GetExitCodeProcess(h, ctypes.byref(code))
    k.CloseHandle(h)
    return bool(ok) and code.value == 259      # STILL_ACTIVE


def single_instance():
    """브리지가 두 개 돌면 텔레그램 메시지를 서로 뺏어간다. 한 개만 돌게 막는다."""
    import atexit
    if LOCK.exists():
        try:
            old = int((LOCK.read_text(encoding="utf-8") or "0").strip())
        except Exception:
            old = 0
        if old and old != os.getpid() and pid_alive(old):
            raise SystemExit(
                "이미 브리지가 돌고 있습니다 (pid %d).\n"
                "  두 개가 돌면 텔레그램 메시지를 서로 뺏어가서 소재가 샙니다.\n"
                "  끄려면: Stop-Process -Id %d" % (old, old))
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    LOCK.write_text(str(os.getpid()), encoding="utf-8")

    def _clean():
        try:
            if LOCK.exists() and LOCK.read_text(encoding="utf-8").strip() == str(os.getpid()):
                LOCK.unlink()
        except Exception:
            pass
    atexit.register(_clean)


# 일주일에 한 번 스레드 인기글을 모아 썸네일 기획실 링크로 보낸다 (2026-10-28 사용자 요청: 자동으로 당겨 줘)
HITS_STATE = ROOT / "data" / "threads_hits.json"
HITS = {"running": False}


def weekly_hits():
    if HITS["running"] or dt.datetime.now().hour < 9:
        return
    last = load_json(HITS_STATE, {}).get("last_run", 0)
    if time.time() - last < 7 * 86400:
        return
    HITS["running"] = True

    def job():
        try:
            print("  [인기글] 스레드 인기글 모으기 시작")
            r = subprocess.run([sys.executable, str(ROOT / "scripts" / "threads_hits.py")],
                               cwd=str(ROOT), capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=900)
            print("  [인기글] %s" % ((r.stdout or r.stderr or "").strip().splitlines() or ["(출력 없음)"])[-1])
        except Exception as e:
            print("  [인기글 오류] %s" % e)
        finally:
            HITS["running"] = False
    import threading
    threading.Thread(target=job, daemon=True).start()


# 브리지 코드가 바뀌면 스스로 다시 켠다. 사람이 끄고 켤 필요가 없다 (2026-10-27 사용자 요청: 상시 켜 두기)
SELF = Path(__file__).resolve()
SELF_MTIME = SELF.stat().st_mtime


def reload_if_changed(st):
    if PENDING["running"] or THREAD_PENDING["running"] or THREAD_PENDING["texts"] or HITS["running"]:
        return  # 글을 쓰는 중이거나 모으는 중이면 끝난 뒤에
    try:
        if SELF.stat().st_mtime == SELF_MTIME:
            return
        compile(SELF.read_text(encoding="utf-8"), str(SELF), "exec")  # 고친 코드가 깨졌으면 그대로 둔다
    except Exception as e:
        print("  [다시 켜기 보류] 고친 코드에 오류: %s" % e)
        return
    save_json(STATE, st)
    # 직접 새로 띄우면 로그 파일에 연결되지 않는다 (2026-10-27 실측).
    # 그래서 여기서는 끝내기만 하고, 작업 스케줄러(NaverBlog-Telegram-Auto)가 10분 안에 auto_start.ps1 로 다시 켠다.
    # 그사이 온 메시지는 텔레그램에 남아 있다가 켜지면 받는다.
    print("  [다시 켜기] 브리지 코드가 바뀌었습니다. 10분 안에 작업 스케줄러가 새 코드로 다시 켭니다.")
    sys.stdout.flush()
    try:
        LOCK.unlink()
    except Exception:
        pass
    os._exit(0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--auto", action="store_true", help="명령을 claude -p 로 바로 실행")
    ap.add_argument("--오토", "--full-auto", dest="오토", action="store_true",
                    help="소재만 던지면 알아서 초안까지 만든다 (--auto 포함)")
    ap.add_argument("--대기", "--quiet", dest="대기", type=int, default=180,
                    help="마지막 소재 뒤 몇 초 조용하면 시작할지 (기본 180초)")
    ap.add_argument("--claude", default="claude", help="claude CLI 경로")
    ap.add_argument("--whoami", action="store_true", help="다음 메시지의 user id / chat id 를 출력")
    ap.add_argument("--once", action="store_true", help="한 번만 받고 끝낸다")
    args = ap.parse_args()

    if args.오토:
        args.auto = True
    if not args.whoami:
        single_instance()
    args.claude = find_claude(args.claude)

    load_env()
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        raise SystemExit(
            "[.env 설정 필요] TELEGRAM_BOT_TOKEN\n"
            "  텔레그램에서 @BotFather 에게 /newbot 을 보내 봇을 만들고\n"
            "  받은 토큰을 .env 의 TELEGRAM_BOT_TOKEN 에 직접 붙여넣으세요."
        )

    allowed = set()
    for x in os.environ.get("TELEGRAM_ALLOWED_USER_IDS", "").replace(" ", "").split(","):
        if x.isdigit():
            allowed.add(int(x))

    st = load_json(STATE, {"offset": 0})
    if args.오토:
        cid = os.environ.get("TELEGRAM_CHAT_ID", "")
        backlog_on_start(int(cid) if cid.lstrip("-").isdigit() else None)
    print("")
    mode = "오토 (소재 던지면 알아서 씀)" if args.오토 else ("자동 실행 ON" if args.auto else "받아 쌓기만")
    print("텔레그램 브리지 시작. %s" % mode)
    print("  claude : %s" % args.claude)
    if args.오토:
        print("  마지막 소재 뒤 %d초 조용하면 /자동 을 돌립니다. /시작 으로 즉시, /취소 로 취소." % args.대기)
    print("  1:1 대화 · 그룹 · 채널 모두 받습니다.")
    print("  허용 id: %s" % (sorted(allowed) if allowed else "(없음 - 첫 메시지로 확인하세요)"))
    print("  PC 가 꺼져 있어도 텔레그램에 남아 있다가, 켜면 밀린 것부터 받습니다.")
    print("  다만 텔레그램은 밀린 메시지를 약 24시간만 보관합니다. 하루 안에 한 번은 켜세요.")
    print("  Ctrl+C 로 종료")
    print("")

    while True:
        try:
            res = api(token, "getUpdates",
                      {"offset": st["offset"], "timeout": 50,
                       "allowed_updates": '["message","channel_post"]'},
                      timeout=70)
        except urllib.error.HTTPError as e:
            print("  [HTTP %s] 토큰을 확인하세요." % e.code)
            time.sleep(10)
            continue
        except Exception as e:
            print("  [연결 오류] %s" % e)
            time.sleep(5)
            continue

        batch = res.get("result", [])
        if len(batch) > 3:
            print("  밀려 있던 %d건을 처리합니다." % len(batch))
        for upd in batch:
            st["offset"] = upd["update_id"] + 1
            # 1:1 대화 · 그룹 · 채널 모두 받는다
            msg = upd.get("message") or upd.get("channel_post")
            if not msg:
                continue
            if args.whoami:
                frm = msg.get("from", {}) or {}
                chat = msg.get("chat", {}) or {}
                who = frm.get("first_name") or frm.get("username") or chat.get("title") or "?"
                uid = frm.get("id") or chat.get("id")
                print("")
                print("  보낸 곳: %s (%s)" % (who, chat.get("type")))
                print("  TELEGRAM_ALLOWED_USER_IDS = %s" % uid)
                print("  TELEGRAM_CHAT_ID          = %s" % chat.get("id"))
                print("")
                print("  위 두 줄을 .env 에 넣으세요.")
                save_json(STATE, st)
                return
            who = (msg.get("from", {}) or {}).get("first_name", "?")
            print("  %s  %s: %s" % (dt.datetime.now().strftime("%H:%M:%S"), who,
                                    (msg.get("text") or "[첨부]")[:60]))
            try:
                handle(msg, token, allowed, args.auto, args.claude, args.오토, args.대기)
            except Exception as e:
                print("  [처리 오류] %s" % e)

        save_json(STATE, st)
        reload_if_changed(st)
        try:
            weekly_hits()
        except Exception as e:
            print("  [인기글 오류] %s" % e)

        # 소재가 들어온 뒤 조용해졌으면 알아서 글을 쓴다
        if args.오토:
            try:
                fire_auto(token, args.claude, args.대기)
            except Exception as e:
                print("  [자동 실행 오류] %s" % e)
            try:
                fire_thread(token, args.claude, args.대기)
            except Exception as e:
                print("  [스레드 실행 오류] %s" % e)

        if args.once and res.get("result"):
            return


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n종료했습니다.")
