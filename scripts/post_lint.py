# -*- coding: utf-8 -*-
"""post_lint.py - 관문(게이트) 검사기. 12단계 중 자동 검사 가능한 22개 항목.

사용법:
    python scripts/post_lint.py vault/40-posts/2-draft/<슬러그>/<슬러그>.md
    python scripts/post_lint.py <파일> --json
    python scripts/post_lint.py <파일> --gate 6      # 특정 관문만
    python scripts/post_lint.py <파일> --gate 13     # GEO(굳케이스)만

ERROR 가 1건이라도 있으면 종료코드 1. 발행 파이프라인은 여기서 멈춘다.
WARN 은 사람이 판단한다(종료코드 0).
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

REQUIRED_FM = ["keyword", "slug", "post_type", "industry", "naver_category", "stage"]
POST_TYPES = ["탐색", "분석", "탐방", "마케팅", "생각", "대행", "수강생",
               "강의", "강의노트", "독서", "자기계발", "책", "정보", "광고"]
# 2026-09-27: 브랜드가 문구를 지정하는 경우가 있다 (젠스파크 가이드 06번:
#   "젠스파크(Genspark)의 지원을 받아 제작되었습니다" 표시 필수). 그 형태도 대가성 표시로 인정한다
DISCLOSURE_HINTS = ["수수료를 제공받", "수수료 제공", "무상으로 제공받", "협찬", "제휴 링크",
                    "지원을 받아 제작", "지원을 받아 작성", "지원받아 제작"]

# 관계를 밝혀야 하는 글 종류 — 본문 앞부분에 아래 표현 중 하나가 있어야 한다
RELATION_HINTS = {
    "수강생": ["수강생", "수강 사례", "수강하신", "기수", "과정에서", "교육 이수"],
    "대행": ["당사 대행", "저희가 대행", "대행 사례", "컨설팅", "대행을 맡", "함께 일한"],
    "강의": ["출강", "강의", "특강", "교육", "강연"],
}
# 사람·업체가 등장하는 글은 동의 표기가 필수다
CONSENT_REQUIRED = ["수강생", "대행", "강의"]
CONSENT_VALUES = ["동의", "익명", "자사"]

# 관문 16 — 본문에 노출되면 안 되는 식별정보
PII = [
    ("전화번호", re.compile(r"(?<!\d)0(?:2|[3-6][1-5]|7[0-9]|80|1[016-9])[-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)")),
    ("사업자등록번호", re.compile(r"(?<!\d)\d{3}[-\s]\d{2}[-\s]\d{5}(?!\d)")),
    ("이메일", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]{2,}")),
    ("상세주소", re.compile(r"[가-힣]{2,}(?:로|길)\s?\d+(?:-\d+)?\s?(?:번길)?\s*\d*\s*(?:호|층)")),
    ("카드번호", re.compile(r"(?<!\d)\d{4}[-\s]\d{4}[-\s]\d{4}[-\s]\d{4}(?!\d)")),
]

# 관문 16 예외 — 내 연락처는 노출이 목적이다.
# 막으려는 건 고객·수강생·거래처의 정보다. 내 번호를 내 글에 적는 것은 그 반대다.
#
# 내 전화번호·이메일·카톡 아이디를 글에 적는다면 여기에 넣는다.
# 하이픈 없이, 띄어쓰기 없이 적는다 (예: "01012345678").
# 비워 두면 모든 연락처가 관문 16 에서 걸린다 — 그게 기본값이다.
MY_CONTACT = [
]


def is_mine(hit):
    """허용 목록에 있는 내 연락처면 True. 하이픈·점·공백은 무시한다."""
    flat = re.sub(r"[^0-9A-Za-z@.]", "", hit).lower()
    return flat in [re.sub(r"[^0-9A-Za-z@.]", "", m).lower() for m in MY_CONTACT]
# 관문 13 — GEO(굳케이스). rules/GEO-굳케이스.md
TITLE_BAD_END = re.compile(r"(?:다|니다)\.?\s*$")
READER_HOOK = [
    "라면", "사장님", "하는 분", "하시는 분", "이신 분", "경우라면",
    "찾는 사람", "고민", "하려는", "준비하는", "운영하는",
]
LABELS = ["단점:", "실제로:", "비교:", "꿀팁:", "주의:", "한계:"]
LIMIT_WORDS = ["단점:", "한계", "다만", "모른다", "모릅니다", "단정하지", "확실하지",
               "아직", "바뀔 수", "달라질 수", "장담", "보장하지"]
QUESTION_HEAD = re.compile(r"^#{2,4}\s.*(?:\?|？)\s*$|^#{2,4}\s*Q[\s.]")

# 관문 14 — 레퍼런스 글 패턴. rules/패턴-레퍼런스글.md
# 존댓말 + 번호 소제목을 쓰는 세 카테고리 (질문형 소제목 면제)
REFERENCE_TYPES = ["대행", "수강생", "강의"]

# 레퍼런스 글에서 '상황별로 갈리는 기준' 을 문장으로 쓴 자리.
# 2026-12-02 실측: 발행본(컨설팅레퍼런스-당일예약)에 표 0줄 · '비교:' 라벨 0개.
# rules/패턴-레퍼런스글.md 0-1장 — "갈리는 조건은 문장으로 푼다".
CONDITION_SPLIT = re.compile(
    r"(?:라면|집은|집이면|경우는|쪽은|곳은|매장은)[^." + chr(10) + r"]{0,60}?"
    r"(?:맞습니다|맞아요|정답|손해|안 됩니다|안됩니다|다릅니다|달라요|갈립니다|갈려요"
    r"|버티|못 버|빠집니다|됩니다)")
# 그중 '성과 수치'를 다루는 것만 과대해석 차단 문단을 강제한다
RESULT_TYPES = ["대행", "수강생"]
# 강의 글은 날짜·장소·주최가 근거다 (CLAUDE.md 5장)
LECTURE_FACTS = re.compile(r"\d{1,2}\s*월\s*\d{1,2}\s*일|\d{4}[-.]\d{1,2}[-.]\d{1,2}")
# 존댓말 종결 (레퍼런스 글은 존댓말이 정본)
POLITE_END = re.compile(r"(?:습니다|합니다|입니다|어요|에요|예요|죠|거든요|세요)[.!?]?\s*$")
PLAIN_END = re.compile(r"(?:[^니]다|았다|었다|한다|된다)\.\s*$")
# 과대해석 차단 문단 (골격 13칸 ★) — 성과를 스스로 깎는 문장
SELF_LIMIT = ["읽으면 안", "보면 안", "절반도", "전부는 아니", "만은 아니",
              "그만큼 올랐다고", "다 그렇게 되는 건 아니", "장담", "보장하지",
              "단정", "한계", "다만", "모릅니다", "모른다"]
HEADING = re.compile(r"^#{2,4}\s+\S")
NUM_HEAD = re.compile(r"^#{2,4}\s*\d+[.)]\s*\S")
TOC_TOKEN = "ZZTOCZZ"

# 관문 15 — 정보 글(PREP). rules/패턴-정보글.md
PREP_TYPES = ["정보", "강의노트"]
# "그 이유는 세 가지입니다" 처럼 개수를 먼저 밝히는 문장
REASON_COUNT = re.compile('(?:이유|까닭|근거|개념|단계)[^\n]{0,12}(둘|셋|넷|다섯|두|세|네|\\d+)\\s*가지')
NUM_WORD = {"둘": 2, "두": 2, "셋": 3, "세": 3, "넷": 4, "네": 4, "다섯": 5}
# 마지막에 오늘 할 행동 하나
ACTION_END = ["보세요", "보십시오", "적어", "꺼내", "열어", "확인해", "해보시", "시작해",
              "훑어", "점검해", "정리해"]

# 관문 17 — 종결어미. 존댓말 글이 '~습니다' 로만 끝나면 읽기가 딱딱해진다.
# 실측: 발행본·당일예약 글은 '~습니다' 와 '~요/~죠' 가 거의 1:1. 2026-09-12 사용자 지시.
POLITE_TYPES = ["대행", "수강생", "강의", "마케팅", "정보", "강의노트"]
HARD_END = re.compile(r"(?:습니다|입니다|됩니다|합니다)[.!?]?$")
SOFT_END = re.compile(r"(?:어요|에요|예요|죠|거든요|께요|을까요|ㄹ까요|나요|세요|네요|라고요)[.!?]?$")

# 관문 4 검사 38 — 선택속성 점검. 현장 글은 무엇을 보고 왔는지 장부에 남긴다.
# 11칸을 다 쓰라는 게 아니라, 척추로 쓸 1~2칸을 고른 근거를 남기라는 것이다. 2026-09-13.
FIELD_TYPES = ["탐방", "탐색", "분석"]
SPINE_MARK = re.compile(r"척추로\s*쓸\s*칸|척추로\s*쓸\s*컬럼|\*\*척추")

# 성과 수치도 장부에 있어야 한다 (WARN)
METRIC = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|퍼센트|배|위|건|명|회)")

TRANSLATIONESE = [
    "구조예요", "구조에요", "구조입니다",
    "방식이에요", "방식예요", "방식입니다",
    "셈이에요", "셈입니다",
    "경향이 있어요", "것으로 보입니다",
    "물러설 자리",
]
PARALLEL = re.compile(r"[가-힣\w)\]]\s*(?:이|가)\s*아니라\s")
HANGUL_DIGITS = re.compile(r"\d+\s*만\s*\d+\s*천|\d+\s*억\s*\d+\s*만")
MONEY = re.compile(r"([0-9][0-9,]{2,})\s*원")
EMOJI = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\U00002B00-\U00002BFF"
    "]"
)
ZZSLOT = re.compile(r"ZZSLOT(\d+)ZZ")
SKIP_TOKEN = re.compile(r"ZZTOCZZ|ZZ(?:PLACE|LINK):.+ZZ")
# 독자가 속으로 묻는 질문. 'Q.' 라벨이 없어도 물음표로 끝나면 질문이다.
# 5개를 강제했더니 'Q.' 소제목만 늘어놓는 글이 나왔다. 실측(발행본 4편)은 2~3개. 2026-09-10 수정.
FAQ_Q = re.compile(
    r"^\s*(?:#{2,4}\s*)?Q\s*\d*\s*[.:)?？·]"
    r"|^\s*[-*]\s*Q\s*\d*\s*[.:)]"
    r"|[?？]\s*$"
)
URL = re.compile(r"https?://[^\s)\]\"'<>]+")
COND_DATE = re.compile(r"\d{4}[-./]\d{1,2}[-./]\d{1,2}|\d{1,2}\s*월\s*\d{1,2}\s*일|\d{1,2}[-/]\d{1,2}\s*\(")
COND_PEOPLE = re.compile(r"\d+\s*(?:인|명)|성인\s*\d+|1인\s*기준")
COND_TAX = re.compile(r"세금|부가세|수수료\s*포함|총액|쿠폰\s*적용")
# 2026-11-14 사용자 지시: "출처: … 공식 자료로 대조하지 않았습니다 이런 내용도 넣지마"
# 현장 글(탐방·탐색)의 근거는 **방문 날짜**다. 공시문처럼 "출처:" 줄을 달지 않는다.
# 날짜가 들어간 방문·일정 문장을 근거로 본다. 조건은 수치 문장 안에 쓴다("~라고 합니다").
VISIT_MARK = re.compile(
    r"(?:\d{1,2}월\s*\d{1,2}일|\d{4}년\s*\d{1,2}월|\d{1,2}월\s*\d{1,2}일부터)"
    r"[^\n]{0,40}(?:일정|방문|다녀|원정대|출강|강의|현장|갔|봤|들렀)"
    r"|(?:일정|방문|다녀|원정대|출강|현장)[^\n]{0,40}\d{1,2}월\s*\d{1,2}일"
)

SOURCE_MARK = re.compile(
    r"(?:출처|근거|기준|확인|조회)[^\n]{0,20}(?:\d{4}[-./]\d{1,2}|\d{1,2}\s*월)"
    r"|(?:\d{4}[-./]\d{1,2}[-./]?\d{0,2})[^\n]{0,20}(?:출처|기준|확인|조회)"
    r"|출처\s*[::]"
)



class Report:
    def __init__(self):
        self.items = []

    def add(self, gate, num, name, level, msg, detail=None):
        self.items.append(
            {"gate": gate, "check": num, "name": name, "level": level,
             "message": msg, "detail": detail or []}
        )

    def ok(self, gate, num, name):
        self.add(gate, num, name, "PASS", "통과")

    def err(self, gate, num, name, msg, detail=None):
        self.add(gate, num, name, "ERROR", msg, detail)

    def warn(self, gate, num, name, msg, detail=None):
        self.add(gate, num, name, "WARN", msg, detail)

    def counts(self):
        e = sum(1 for i in self.items if i["level"] == "ERROR")
        w = sum(1 for i in self.items if i["level"] == "WARN")
        return e, w


def split_frontmatter(text):
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    raw = text[3:end]
    body = text[end + 4:]
    fm = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        k, v = line.split(":", 1)
        fm[k.strip()] = v.strip().strip("'\"")
    return fm, body


def prose_lines(body):
    """표/헤딩/이미지슬롯/코드블록을 제외한 본문 산문 줄."""
    out = []
    in_code = False
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not s:
            continue
        if s.startswith("|") or s.startswith("#") or s.startswith(">"):
            continue
        if (ZZSLOT.fullmatch(s) or s.startswith("![")
                or SKIP_TOKEN.fullmatch(s)):
            continue
        s = re.sub(r"==([^=]*)==", r"\1", s)
        s = re.sub(r"\*\*([^*]*)\*\*", r"\1", s)
        s = URL.sub("", s)
        s = re.sub(r"^[-*+]\s*", "", s)
        if s.strip():
            out.append(s.strip())
    return out


def load_json(relpath, default):
    p = ROOT / relpath
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def read(relpath):
    p = ROOT / relpath
    return p.read_text(encoding="utf-8") if p.exists() else None


def split_tables(body):
    """(시작줄index, [줄...]) 형태로 마크다운 표를 잘라낸다."""
    lines = body.splitlines()
    res, cur, start = [], [], None
    for i, line in enumerate(lines):
        if line.strip().startswith("|"):
            if start is None:
                start = i
            cur.append(line)
        else:
            if cur:
                res.append((start, cur))
            cur, start = [], None
    if cur:
        res.append((start, cur))
    return res, lines


def section_block(text, heading_pattern):
    """## 헤딩 아래 블록을 잘라 돌려준다."""
    m = re.search(heading_pattern, text, re.M)
    if not m:
        return None
    tail = text[m.end():]
    nxt = re.search(r"^##\s", tail, re.M)
    return tail[:nxt.start()] if nxt else tail


def run(md_path, gates=None):
    rep = Report()
    text = Path(md_path).read_text(encoding="utf-8")
    fm, body = split_frontmatter(text)
    # HTML 주석(<!-- ※ 보충 필요: ... -->)은 원고가 아니라 메모다. 세지 않는다.
    # 2026-09-27: 주석 기호의 '!' 가 느낌표로 잡혀 검사 11 이 잘못 걸렸다
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    slug = fm.get("slug") or Path(md_path).stem
    body_lines = body.splitlines()
    plines = prose_lines(body)

    affiliate_hosts = [h.strip() for h in os.environ.get("AFFILIATE_HOSTS", "3ha.in").split(",") if h.strip()]
    my_blog_id = os.environ.get("NAVER_BLOG_ID", "")

    def want(g):
        return gates is None or g in gates

    ptype = fm.get("post_type", "")

    # ---- 관문 1 : 시작 전 ----
    if want(1):
        problems = []
        missing = [k for k in REQUIRED_FM if not fm.get(k)]
        if missing:
            problems.append("필드 누락: %s" % ", ".join(missing))
        if ptype and ptype not in POST_TYPES:
            problems.append("post_type '%s' 은 %s 중 하나여야 한다" % (ptype, "/".join(POST_TYPES)))

        catfile = load_json("data/categories.json", {}) or {}
        cats = catfile.get("매핑", {})
        want_cat = cats.get(ptype, "")
        have_cat = fm.get("naver_category", "")
        # 마케팅노트는 주제(topic)별로 카테고리가 갈린다 (rules/패턴-마케팅노트.md 1장)
        if ptype == "탐방":
            sub = catfile.get("탐방세부", {})
            region = fm.get("region", "").strip()
            if not region:
                problems.append("post_type '탐방' 은 region 이 필요하다 (%s)"
                                % "/".join(k for k in sub if k != "설명"))
            elif region not in sub:
                problems.append("region '%s' 은 %s 중 하나여야 한다"
                                % (region, "/".join(k for k in sub if k != "설명")))
            else:
                want_cat = sub.get(region, "") or want_cat
        if ptype == "마케팅":
            sub = catfile.get("마케팅세부", {})
            topic = fm.get("topic", "").strip()
            if not topic:
                problems.append("post_type '마케팅' 은 topic 이 필요하다 (%s)"
                                % "/".join(k for k in sub if k != "설명"))
            elif topic not in sub:
                problems.append("topic '%s' 은 %s 중 하나여야 한다"
                                % (topic, "/".join(k for k in sub if k != "설명")))
            else:
                want_cat = sub.get(topic, "") or want_cat
        if want_cat and have_cat and want_cat != have_cat:
            problems.append("카테고리 불일치: post_type '%s' 는 '%s' 인데 '%s' 로 적혀 있다"
                            % (ptype, want_cat, have_cat))

        if problems:
            rep.err(1, 1, "프론트매터·카테고리", "%d건" % len(problems), problems)
        elif ptype and not want_cat:
            rep.warn(1, 1, "프론트매터·카테고리",
                     "post_type '%s' 의 카테고리가 data/categories.json 에 아직 비어 있다" % ptype)
        else:
            rep.ok(1, 1, "프론트매터·카테고리")

        head = "\n".join(body_lines[:20])
        if ptype == "광고":
            if any(h in head for h in DISCLOSURE_HINTS):
                rep.ok(1, 2, "대가성·관계 표기")
            else:
                rep.err(1, 2, "대가성·관계 표기", "광고 글인데 본문 앞부분에 대가성 표시가 없다")
        elif ptype in RELATION_HINTS:
            hints = RELATION_HINTS[ptype]
            if any(h in head for h in hints):
                rep.ok(1, 2, "대가성·관계 표기")
            else:
                rep.err(1, 2, "대가성·관계 표기",
                        "%s 글인데 관계를 밝히는 표현이 앞부분에 없다" % ptype,
                        ["다음 중 하나를 쓴다: %s" % " / ".join(hints)])
        else:
            rep.ok(1, 2, "대가성·관계 표기")

    # ---- 관문 2 : 글감 ----
    proposal = read("학습/이번주제안.md") or ""
    kw = fm.get("keyword", "")
    if want(2):
        if kw and kw in proposal:
            rep.ok(2, 3, "글감 판정 기록")
            line = next((l for l in proposal.splitlines() if kw in l), "")
            if any(t in line for t in ("지금", "상시", "승인")):
                rep.ok(2, 4, "시즌 타이밍")
            else:
                rep.err(2, 4, "시즌 타이밍",
                        "'%s' 판정에 [지금]·[상시]·승인 표기가 없다" % kw, [line.strip()])
        else:
            rep.err(2, 3, "글감 판정 기록", "'%s' 가 학습/이번주제안.md 에 없다" % kw)
            rep.err(2, 4, "시즌 타이밍", "판정 기록이 없어 확인 불가")

    # ---- 관문 3 : 조사 전 ----
    ledger = read("vault/20-조사/%s.md" % slug) or ""
    if want(3):
        block = section_block(ledger, r"^#{2,3}\s*(?:출처|판매처).*$")
        rows = 0
        if block:
            rows = len([l for l in block.splitlines()
                        if l.strip().startswith(("-", "*", "|")) and l.strip(" -*|")])
        if rows >= 1:
            rep.ok(3, 5, "근거(출처) 확인 기록")
        else:
            rep.err(3, 5, "근거(출처) 확인 기록",
                    "vault/20-조사/%s.md 의 '출처' 항목이 비어 있다 -> 소재를 바꾼다" % slug)

    # ---- 관문 4 : 조사 ----
    if want(4):
        body_money = set(m.group(1).replace(",", "") for m in MONEY.finditer(body))
        ledger_norm = set(d.replace(",", "") for d in re.findall(r"[0-9][0-9,]{2,}", ledger))
        orphan = sorted(v for v in body_money if v not in ledger_norm)
        if not body_money:
            rep.warn(4, 6, "본문 금액 = 장부 금액", "본문에 금액이 없다")
        elif orphan:
            rep.err(4, 6, "본문 금액 = 장부 금액", "장부에 없는 금액 %d건" % len(orphan), orphan[:20])
        else:
            rep.ok(4, 6, "본문 금액 = 장부 금액")

        body_metric = set(m.group(1) for m in METRIC.finditer(body))
        orphan_m = sorted(v for v in body_metric
                          if v.replace(".", "") not in ledger.replace(",", "").replace(".", "")
                          and v not in ledger)
        if orphan_m:
            rep.warn(4, 6, "성과 수치 = 장부",
                     "장부에 없는 수치(%%·배·위·건) %d건 - 성과 숫자는 장부에 남긴다" % len(orphan_m),
                     orphan_m[:15])

        tbls, lines = split_tables(body)
        bad = []
        for start, tl in tbls:
            if "원" not in "\n".join(tl):
                continue
            lo, hi = max(0, start - 4), min(len(lines), start + len(tl) + 4)
            ctx = "\n".join(lines[lo:hi])
            hits = sum(1 for r in (COND_DATE, COND_PEOPLE, COND_TAX) if r.search(ctx))
            if hits < 2:
                bad.append("%d행 표: 조건 표기 %d/3 (날짜/인원/세금)" % (start + 1, hits))
        if bad:
            rep.warn(4, 7, "금액 조건 표기", "%d개 표에 조건이 부족" % len(bad), bad)
        else:
            rep.ok(4, 7, "금액 조건 표기")

        has_third = re.search(r"^#{2,3}\s*3층", ledger, re.M)
        has_time = re.search(r"\d{1,2}:\d{2}|(?:조회|확인|방문|측정)\s*(?:시각|시간|일시|일)", ledger)
        # 강의·대행·수강생의 3층은 현장 기록이다. 인터넷 주소가 없을 수 있다.
        # 대신 촬영한 사진 경로나 날짜가 근거가 된다. 2026-09-12 수정.
        field_types = ("강의", "대행", "수강생", "탐색", "탐방")
        has_file = re.search(r"이미지/|\.jpg|\.png|현장|촬영|사용자 진술", ledger)
        has_src = URL.search(ledger) or (ptype in field_types and has_file)
        if has_third and has_src and has_time:
            rep.ok(4, 8, "3층 실값 출처/조회시각")
        else:
            rep.err(4, 8, "3층 실값 출처/조회시각",
                    "장부에 '3층' 섹션 + 출처(주소 또는 촬영물) + 조회 시각이 모두 필요하다")

    # ---- 관문 5 : 뼈대 ----
    if want(5):
        brief = read("vault/40-posts/1-brief/%s.md" % slug)
        if brief is None:
            rep.err(5, 9, "글 뼈대 4칸", "vault/40-posts/1-brief/%s.md 가 없다" % slug)
        else:
            filled = 0
            for head in ["뒤집는 통설", "비교 기준", "지금 예약할 근거", "독자 질문"]:
                block = section_block(brief, r"^#{2,4}\s*.*%s.*$" % head)
                if block is None:
                    continue
                cleaned = re.sub(r"\(미정\)|\(비움\)|TODO", "", block).strip()
                if len(cleaned) >= 10:
                    filled += 1
            if filled >= 3:
                rep.ok(5, 9, "글 뼈대 4칸")
            else:
                rep.err(5, 9, "글 뼈대 4칸", "채워진 칸 %d/4 (3칸 이상 필요)" % filled)

    # ---- 관문 6 : 집필(말투) ----
    if want(6):
        if plines:
            # 기준은 실측이다. 학습/기존글/ 의 발행본 4편 평균 46~69자.
            # 12~20자로 잡았더니 시(詩)처럼 끊긴 글이 나왔다. 2026-09-10 수정.
            avg = sum(len(l) for l in plines) / float(len(plines))
            # 2026-11-14 사용자 지시: "가장 최적화되도록 줄 간격도" / "모바일 화면에 맞춰서"
            # 네이버 모바일 본문은 한 줄에 한글 22~26자다. 35자 하한은 PC 폭 기준이었고,
            # 그 기준을 지키면 폰에서 3줄 넘는 문단이 줄줄이 생긴다. 하한을 28자로 내린다.
            # 이 관문이 원래 잡으려던 건 "문장 중간에서 끊은 줄" 이라 그것을 직접 센다.
            lo, hi = 28, 80
            ENDS_OK = (".", "?", "!", "==", "**", ":", "：", "다", "요", "죠", "까")
            cut = [l for l in plines if not l.rstrip().endswith(ENDS_OK)]
            frac = len(cut) / float(len(plines))
            if lo <= avg <= hi and frac <= 0.2:
                rep.ok(6, 10, "한 줄 평균 길이")
            elif frac > 0.2:
                rep.err(6, 10, "한 줄 평균 길이",
                        "문장 중간에서 끊은 줄이 %d/%d (20%% 넘음)" % (len(cut), len(plines)),
                        cut[:5])
            elif avg < lo:
                short = [l for l in plines if len(l) < 18][:5]
                rep.err(6, 10, "한 줄 평균 길이",
                        "평균 %.1f자 (기준 %d~%d자) - 너무 잘게 끊었다" % (avg, lo, hi),
                        short)
            else:
                longest = sorted(plines, key=len, reverse=True)[:5]
                rep.err(6, 10, "한 줄 평균 길이",
                        "평균 %.1f자 (기준 %d~%d자) - 한 줄에 두 문장이 들어가 있다" % (avg, lo, hi),
                        longest)
        else:
            rep.err(6, 10, "한 줄 평균 길이", "본문 산문 줄이 없다")

        bangs = body.count("!") + body.count("！")
        if bangs <= 3:
            rep.ok(6, 11, "느낌표 3개 이하")
        else:
            rep.err(6, 11, "느낌표 3개 이하", "%d개" % bangs)

        emo = EMOJI.findall(body)
        if len(emo) <= 5:
            rep.ok(6, 12, "이모지 5개 이하")
        else:
            rep.err(6, 12, "이모지 5개 이하", "%d개" % len(emo), sorted(set(emo)))

        # 'A가 아니라 B' 는 원래 이 사람 문체다. 실측: 등용문 글 3건, 발행본 1건.
        # 1건만 나와도 막던 것을 고친다. 문제는 사용이 아니라 반복이다. 2026-09-12 수정.
        par = [l for l in plines if PARALLEL.search(l)]
        if len(par) <= 3:
            rep.ok(6, 13, "대구 구문 %d건 (3건까지)" % len(par))
        elif len(par) <= 5:
            rep.warn(6, 13, "대구 구문 반복",
                     "%d건 - 같은 틀이 반복되면 리듬이 죽는다" % len(par), par[:6])
        else:
            rep.err(6, 13, "대구 구문 반복",
                    "%d건 - 절반은 한 문장으로 단정한다" % len(par), par[:10])

        tr = [(t, l) for l in plines for t in TRANSLATIONESE if t in l]
        if not tr:
            rep.ok(6, 14, "번역투 명사구 금지")
        else:
            rep.err(6, 14, "번역투 명사구 금지", "%d건" % len(tr),
                    ["[%s] %s" % (t, l) for t, l in tr[:10]])

        hd = HANGUL_DIGITS.findall(body)
        if not hd:
            rep.ok(6, 15, "한글 자릿수 금지")
        else:
            rep.err(6, 15, "한글 자릿수 금지", "%d건 - 숫자로 쓴다" % len(hd), hd[:10])

    # ---- 관문 7 : 집필(연결·정보 보호) ----
    if want(7):
        problems = []
        for label, pat in PII:
            hits = sorted(set(m.group(0) for m in pat.finditer(body)))
            hits = [h for h in hits if not is_mine(h)]
            if hits:
                problems.append("%s %d건: %s" % (label, len(hits), ", ".join(hits[:3])))

        if ptype in CONSENT_REQUIRED:
            consent = fm.get("consent", "")
            if consent not in CONSENT_VALUES:
                problems.append("%s 글인데 consent 가 %s 중 하나가 아니다 (현재 '%s')"
                                % (ptype, "/".join(CONSENT_VALUES), consent))
            elif consent == "익명":
                client = fm.get("client", "").strip()
                if client and client in body:
                    problems.append("consent 가 익명인데 client '%s' 가 본문에 나온다" % client)

        if problems:
            rep.err(7, 16, "식별정보 노출", "%d건" % len(problems), problems)
        else:
            rep.ok(7, 16, "식별정보 노출")

        internal = 0
        if my_blog_id:
            internal = len(re.findall(r"blog\.naver\.com/%s" % re.escape(my_blog_id), body))
        if internal >= 1:
            rep.ok(7, 17, "내부 링크 1개 이상")
        else:
            note = "" if my_blog_id else " (.env 의 NAVER_BLOG_ID 미설정)"
            rep.err(7, 17, "내부 링크 1개 이상", "예전 글 링크가 없다" + note)

    # ---- 관문 8 : 링크·출처 ----
    if want(8):
        # ZZLINK:<주소>ZZ 토큰에서 끝의 'ZZ' 까지 주소로 딸려 들어온다.
        # 그 상태로는 장부 대조가 영원히 실패한다. 떼고 본다 (2026-10-11).
        urls = sorted(set(re.sub(r"ZZ$", "", u) for u in URL.findall(body)))
        internal_pat = ("blog.naver.com/%s" % my_blog_id) if my_blog_id else None
        external = [u for u in urls if not (internal_pat and internal_pat in u)]

        n = len(external)
        # 강의 글은 근거가 현장 기록이라 외부 링크가 없는 게 정상이다 (실측: [[주최 단체]] 특강 글)
        # 2026-10-13 실측으로 대행·수강생 추가: 발행본 두 편(당일예약·리뷰이벤트473개)
        # 모두 외부 링크 0개다. 레퍼런스 글의 근거는 그 계정 실측이지 공개 출처가 아니다.
        # 억지로 링크를 붙이면 근거가 아니라 장식이 된다.
        # 2026-10-17 독서 추가: 근거가 책 본문이다. 주소가 없는 근거다.
        # 억지로 서점 링크를 붙이면 근거가 아니라 광고가 된다
        # 2026-11-01 추가: 마케팅노트라도 **근거가 내 계정 실측**이면 공개 출처가 없다.
        # 당일예약 4개월 추적 글이 그 경우다 — 근거가 내가 맡은 매장의 네이버 예약 지표다.
        # 남의 매장을 다루는 마케팅노트(consent 비어 있음)는 그대로 외부 링크를 요구한다.
        own_account = ptype == "마케팅" and (fm.get("consent") or "").strip() in (
            "동의", "익명", "자사")
        lo_link = 0 if (ptype in ("강의", "강의노트", "탐방", "탐색",
                                  "대행", "수강생", "독서") or own_account) else 1
        if lo_link <= n <= 10:
            rep.ok(8, 18, "외부 링크 %d~10개" % lo_link)
        else:
            rep.err(8, 18, "외부 링크 %d~10개" % lo_link,
                    "%d개%s" % (n, " - 링크 모음이 되지 않게 줄인다" if n > 10 else " - 근거 링크가 없다"))

        # 본문 링크는 조사 장부에 출처로 기록된 것만 쓴다
        unlogged = [u for u in external if u.rstrip("/") not in ledger and u not in ledger]
        if not external:
            if lo_link == 0:
                rep.ok(8, 19, "링크 출처 기록 — 외부 링크 없음")
            else:
                rep.err(8, 19, "링크 출처 기록", "확인할 링크가 없다")
        elif unlogged:
            rep.err(8, 19, "링크 출처 기록",
                    "조사 장부에 없는 링크 %d건 - 삭제하거나 장부에 출처로 적는다" % len(unlogged),
                    unlogged[:10])
        else:
            rep.ok(8, 19, "링크 출처 기록")

        # 현장 글은 방문 날짜가 근거다 (2026-11-14). 그 밖의 글은 출처 문장을 그대로 본다.
        field = fm.get("post_type") in ("탐방", "탐색", "강의", "강의노트")
        if SOURCE_MARK.search(body) or (field and VISIT_MARK.search(body)):
            rep.ok(8, 20, "본문 출처 표기")
        elif field:
            rep.err(8, 20, "본문 출처 표기",
                    "언제 가서 본 글인지가 없다 (예: '11월 3일부터 6일까지 … 일정이었습니다')")
        else:
            rep.err(8, 20, "본문 출처 표기",
                    "근거를 밝히는 문장이 없다 (예: '2026-09-09 확인 · 공식 공지 기준')")

        # 제휴/협찬 글일 때만 링크 라벨 장부를 함께 본다
        if fm.get("post_type") == "광고":
            links_db = load_json("data/links.json", {"links": []}) or {"links": []}
            by_url = {}
            for e in links_db.get("links", []):
                by_url[str(e.get("url", "")).rstrip("/")] = e
            aff = [u for u in urls if any(h in u for h in affiliate_hosts)]
            missing = [u for u in aff if u.rstrip("/") not in by_url]
            if aff and missing:
                rep.warn(8, 20, "제휴 링크 라벨 장부",
                         "라벨 미기록 %d건 (scripts/links_add.py)" % len(missing), missing[:10])

    # ---- 관문 9 : 발행 직전 ----
    if want(9):
        try:
            min_photos = int(os.environ.get("MIN_PHOTOS", "12"))
        except ValueError:
            min_photos = 12
        # 현장 글은 사진이 근거라 많이 필요하지만, 강의·레퍼런스 글은 찍을 장면 자체가 적다.
        # 12장을 강제하면 같은 사진을 억지로 늘리게 된다. 2026-09-12 수정.
        # 2026-09-27: 광고(협업) 글도 마케팅노트와 성격이 같다. 현장 사진이 아니라 화면 캡처다
        if ptype in ("강의", "대행", "수강생", "마케팅", "정보", "광고"):
            min_photos = min(min_photos, 5)
        if ptype in ("강의노트", "독서"):   # 내용 정리 글. 찍을 장면이 거의 없다
            # 2026-10-17 독서 추가: 찍을 것이 책 한 권뿐이다.
            # 12장을 강제하면 같은 표지를 각도만 바꿔 올리게 된다
            min_photos = min(min_photos, 3)
        slots = ZZSLOT.findall(body)
        if len(slots) >= min_photos:
            rep.ok(9, 21, "사진 슬롯 %d개 이상" % min_photos)
        else:
            rep.err(9, 21, "사진 슬롯 %d개 이상" % min_photos, "%d개" % len(slots))

        try:
            min_faq = int(os.environ.get("MIN_FAQ", "2"))
        except ValueError:
            min_faq = 2
        # 5개를 요구하면 'Q.' 소제목만 늘어놓은 글이 나온다. 실측은 2~3개다.
        min_faq = min(min_faq, 3)
        faq = [l for l in body_lines if FAQ_Q.search(l)]
        # 2026-12-02: 레퍼런스 글(대행·수강생·강의)은 면제한다.
        # 근거 ① 발행본 실측 — 컨설팅레퍼런스-당일예약 발행본에 물음표 0개
        #      ② 2026-11-25 사용자 지시 "독자질문은 하지마"
        # 레퍼런스 글은 사장님께 하는 보고라, 되묻는 문장이 들어가면 보고가 교안이 된다.
        if ptype in REFERENCE_TYPES:
            rep.ok(9, 22, "독자 질문 — 레퍼런스 글 면제 (발행본 실측 0개)")
        elif len(faq) >= min_faq:
            rep.ok(9, 22, "독자 질문 %d개 이상" % min_faq)
        else:
            rep.err(9, 22, "독자 질문 %d개 이상" % min_faq, "%d개" % len(faq))

    # ---- 관문 13 : GEO (굳케이스) ----
    if want(13):
        # 2026-10-11 실측으로 뺀 것: 대행·수강생·강의(레퍼런스 글).
        # 발행본 두 편(당일예약·리뷰이벤트473개)에 ## 소제목 0개, 표 0개, 목차 없음.
        # GEO 관문이 질문형 소제목·비교표를 요구하면서 발행본과 다른 구조를 강제하고 있었다.
        # AI 인용은 소제목이 아니라 조건이 붙은 수치로 가져간다 (rules/패턴-레퍼런스글.md 0-1장).
        # 2026-11-16 사용자 지시로 **모든 글 종류**에 적용한다.
        #   "블로그 제목 잡을 때 항상 두 가지가 같이 이루어져야 돼:
        #    1. 네이버 SEO  2. GEO ... 그래서 본문 구성도 geo를 고려해서 작성"
        # 10/11 에 대행·수강생·강의를 뺐던 근거(발행본에 소제목·표·목차 0개)는
        # 그 뒤 레퍼런스 글에 소제목·비교표·목차가 들어가면서 사라졌다.
        # 레퍼런스 글의 '첫째/둘째' 골격은 관문 25 안에서 따로 면제한다.
        if False:
            rep.ok(13, 23, "GEO 적용 대상 아님")
        else:
            # 23. 제목
            title = fm.get("title", "").strip()
            if not title:
                rep.err(13, 23, "제목(title)", "프론트매터에 title 이 없다. GEO 는 제목이 열쇠다")
            # 탐방노트는 '인스타 커버 문구 공식' 을 쓴다 — 과거형 '~다' 가 그 공식의 일부다.
            # 2026-11-25 사용자 지시 "탐방노트 제목은 이 인스타그램 커버문구 벤치마킹"
            # (@kiyeobkim 커버 11개 실측 · rules/패턴-탐방노트.md 맨 끝 절)
            # 다른 카테고리는 그대로 막는다. 탐방에서도 '~니다' 는 계속 막는다 —
            # 커버 공식이 쓰는 것은 과거형 평서('열었다·됐다·세웠다')이지 존댓말이 아니다.
            is_tamb = "탐방" in (fm.get("post_type", "") + fm.get("naver_category", ""))
            bad_end = TITLE_BAD_END.search(title)
            if bad_end and is_tamb and not re.search(r"니다\.?\s*$", title):
                rep.ok(13, 23, "제목(title) — 탐방 커버 공식(과거형 ~다) 허용")
            elif bad_end:
                rep.err(13, 23, "제목(title)", "'~다/~니다' 로 끝난다. '~이유·~할까·~하는 법·~N가지' 로", [title])
            else:
                rep.ok(13, 23, "제목(title)")

            # 24. 독자·상황 못박기 (굳케이스 ①)
            # 2026-11-14: 빈 줄까지 세고 있었다. 모바일용으로 문단을 짧게 끊으면
            # 같은 내용인데도 창 밖으로 밀려 "없다" 고 오판한다. 빈 줄은 빼고 센다.
            head = chr(10).join([l for l in body_lines if l.strip()][:30])
            if any(h in head for h in READER_HOOK):
                rep.ok(13, 24, "독자·상황 못박기")
            else:
                rep.err(13, 24, "독자·상황 못박기",
                        "도입부에 '누가 어떤 상황에서 읽는 글인지' 가 없다",
                        ["예: '리뷰 20개대인데 예약이 안 잡히는 한식당 사장님이라면'"])

            # 25. 질문형 소제목 (AI 가 Q-A 로 집어 간다)
            # 대행·수강생은 '첫째/둘째/셋째' 골격이 정본이라 면제 (rules/패턴-레퍼런스글.md 5장)
            qheads = [l for l in body_lines if QUESTION_HEAD.search(l)]
            nheads = [l for l in body_lines if NUM_HEAD.search(l)]
            if ptype in REFERENCE_TYPES:
                rep.ok(13, 25, "질문형 소제목 — 레퍼런스 글 면제")
            elif len(qheads) >= 2:
                rep.ok(13, 25, "질문형 소제목 2개 이상")
            elif len(nheads) >= 3 and TOC_TOKEN in body:
                # 번호 소제목 + 목차도 AI 가 항목으로 집어 간다 (마케팅노트 표준)
                rep.ok(13, 25, "번호 소제목 %d개 + 목차" % len(nheads))
            else:
                rep.err(13, 25, "질문형 소제목 2개 이상", "%d개" % len(qheads),
                        ["소제목을 질문으로 바꾸면 그 아래 문단이 그대로 답이 된다",
                         "또는 번호 소제목 3개 이상 + ZZTOCZZ(목차) 조합도 통과한다"])

            # 26. 대안 비교 — 표로 (굳케이스 ③)
            tbls, _ = split_tables(body)
            conds = CONDITION_SPLIT.findall(body)
            if tbls or "비교:" in body:
                rep.ok(13, 26, "대안 비교(표)")
            elif ptype in REFERENCE_TYPES and len(conds) >= 2:
                # 레퍼런스 글은 표를 쓰지 않는다 (패턴 0-1장). 갈림을 문장으로 푼 것을 인정한다.
                rep.ok(13, 26, "대안 비교 — 문장으로 갈림 %d군데 (레퍼런스 글)" % len(conds))
            elif ptype in REFERENCE_TYPES:
                rep.err(13, 26, "대안 비교 — 상황별로 갈리는 문장",
                        "갈리는 기준이 %d군데뿐이다 (2군데 이상 필요)" % len(conds),
                        ["레퍼런스 글은 표를 쓰지 않는다. 문장으로 푼다",
                         "예: '점심만 하는 집이라면 지금 이 배분이 맞습니다'"])
            else:
                rep.err(13, 26, "대안 비교(표)",
                        "비교 표도 '비교:' 라벨도 없다. 상황별 선택 기준을 표로 낸다")

            # 27. 한계·단점 명시 (굳케이스 ④)
            if any(w in body for w in LIMIT_WORDS):
                rep.ok(13, 27, "한계·단점 명시")
            else:
                rep.err(13, 27, "한계·단점 명시",
                        "솔직한 한계가 없다. 근거 없이 단정한 글은 AI 가 다시 인용하지 않는다")

            # 28. 라벨 5개 이하 (원칙 7 리듬 보호)
            nlab = sum(body.count(x) for x in LABELS)
            if nlab <= 5:
                rep.ok(13, 28, "라벨 5개 이하")
            else:
                rep.warn(13, 28, "라벨 5개 이하", "%d개 — 리듬이 죽고 정보 나열이 된다" % nlab)

            # 29. 글자 수
            # 세는 방법도 실측에 맞춘다. 공백·표 기호·토큰은 빼고 글자만 센다.
            # 발행본 4편 실측: 1,299 ~ 2,348자. 2026-09-10 수정.
            plain = re.sub(r"ZZSLOT\d+ZZ|ZZTOCZZ", "", body)
            plain = re.sub(r"<!--.*?-->", "", plain, flags=re.S)
            plain = re.sub(r"^#{1,6}\s*", "", plain, flags=re.M)
            plain = re.sub(r"[|>=*`-]", "", plain)
            plain = re.sub(r"https?://\S+", "", plain)
            n = len(re.sub(r"\s+", "", plain))
            lo, hi = 1200, 2600
            # 인터뷰 버전은 상한이 다르다 (2026-11-25 실측으로 수정).
            # 발행본 「[[탐방지E]] 장어집」(logNo [[글번호]]) 이 3,705자다.
            # Q 를 8~12개 받는 글에 2,600자를 물리면 답을 한 줄씩으로 깎게 된다.
            # 질문 개수로 판정한다 — Q 소제목 6개 이상이면 인터뷰로 본다.
            nq = len(re.findall(r"^#{1,6}\s*Q[\s.．]", body, re.M))
            if nq >= 6:
                hi = 4000
                rep.note(13, 29, "인터뷰 버전(Q %d개) — 상한을 %d자로 본다" % (nq, hi)) \
                    if hasattr(rep, "note") else None
            if lo <= n <= hi:
                rep.ok(13, 29, "글자 수 %d~%d" % (lo, hi))
            else:
                rep.warn(13, 29, "글자 수 %d~%d" % (lo, hi),
                         "%d자 — %s" % (n, "재료를 더 캔다" if n < lo else "척추 하나로 줄인다"))

    # ---- 관문 14 : 레퍼런스 글 패턴 · 목차 ----
    if want(14):
        heads = [l for l in body_lines if HEADING.search(l)]
        # 소제목 중 '이어서 함께 읽으면 좋은 글' 같은 꼬리 소제목은 목차에서 뺀다
        body_heads = [h for h in heads if "이어서" not in h]

        # 30. 목차 — 소제목 3개 이상이면 ZZTOCZZ 필요
        # 2026-11-25 사용자 지시 "탐방노트는 미리보기 표 빼줘" — 탐방·탐색은 면제한다.
        # 탐방노트는 Q 소제목이 8~12개라 목차가 '미리 보기' 11항목짜리 덩어리로 들어가고,
        # 그게 커버 바로 밑에 앉아 모바일 첫 화면을 통째로 먹는다. 읽는 흐름이 거기서 끊긴다.
        is_tamb30 = "탐방" in (ptype + fm.get("naver_category", ""))
        if is_tamb30:
            rep.ok(14, 30, "목차 — 탐방노트는 면제 (2026-11-25 사용자 지시)")
        elif len(body_heads) < 3:
            rep.ok(14, 30, "목차 — 소제목 %d개라 불필요" % len(body_heads))
        elif TOC_TOKEN in body:
            rep.ok(14, 30, "목차(ZZTOCZZ)")
        else:
            rep.err(14, 30, "목차(ZZTOCZZ)",
                    "소제목이 %d개인데 목차가 없다" % len(body_heads),
                    ["커버 이미지 다음 줄에 ZZTOCZZ 를 넣는다",
                     "에디터 입력 때 소제목을 그대로 목차 블록으로 만든다"])

        if ptype not in REFERENCE_TYPES:
            rep.ok(14, 31, "레퍼런스 패턴 적용 대상 아님")
        else:
            # 31. 존댓말 — 레퍼런스 글은 존댓말이 정본
            ends = [l.strip() for l in prose_lines(body) if len(l.strip()) > 8]
            polite = sum(1 for l in ends if POLITE_END.search(l))
            plain = sum(1 for l in ends if PLAIN_END.search(l))
            if ends and polite >= plain:
                rep.ok(14, 31, "존댓말(대표님께 보고하는 말투)")
            else:
                rep.err(14, 31, "존댓말(대표님께 보고하는 말투)",
                        "했다체 %d줄 vs 존댓말 %d줄" % (plain, polite),
                        ["레퍼런스 글은 '~습니다/~죠/~거든요' 다",
                         "했다체는 탐색·탐방노트 문체다 (rules/패턴-레퍼런스글.md 0장)"])

            # 32. 과대해석 차단 — 성과를 스스로 깎는 문단 (골격 13칸 ★)
            if ptype not in RESULT_TYPES:
                # 강의 글은 성과 수치가 본체가 아니다. 대신 날짜·장소가 근거다
                if LECTURE_FACTS.search(body):
                    rep.ok(14, 32, "강의 날짜 명시")
                else:
                    rep.err(14, 32, "강의 날짜 명시",
                            "언제 한 강의인지가 본문에 없다. 날짜·장소·주최가 강의 글의 3층이다")
            elif any(w in body for w in SELF_LIMIT):
                rep.ok(14, 32, "과대해석 차단 문단")
            else:
                rep.err(14, 32, "과대해석 차단 문단",
                        "성과만 있고 스스로 깎는 문단이 없다. 이게 빠지면 홍보글이 된다",
                        ["예: '건수만 보고 매출도 그만큼 올랐다고 읽으면 안 되는 겁니다'"])

    # ---- 관문 15 : 정보 글(PREP) ----
    if want(15):
        if ptype not in PREP_TYPES:
            rep.ok(15, 33, "PREP 적용 대상 아님")
        else:
            nheads = [l for l in body_lines if NUM_HEAD.search(l)]

            # 33. R — 이유 개수를 먼저 밝히고, 그 수와 소제목 수가 같은가
            m = REASON_COUNT.search(body)
            if not m:
                rep.err(15, 33, "이유 개수 예고",
                        "'그 이유는 세 가지입니다' 처럼 개수를 먼저 밝힌다",
                        ["밝힌 개수가 곧 소제목 개수가 된다 (rules/패턴-정보글.md 2장)"])
            else:
                said = m.group(1)
                want_n = NUM_WORD.get(said, 0) or (int(said) if said.isdigit() else 0)
                if want_n and len(nheads) != want_n:
                    rep.err(15, 33, "이유 개수 예고",
                            "%s 가지라 했는데 번호 소제목은 %d개다" % (said, len(nheads)),
                            [l.strip() for l in nheads[:6]])
                else:
                    rep.ok(15, 33, "이유 개수 예고")

            # 34. E — 이유마다 '그래서 우리 매장에서는' 이 있는가
            applied = len(re.findall(r"그래서[^\n]{0,20}(?:사장님|대표님|우리|매장|가게)", body))
            if applied >= max(1, len(nheads) - 1):
                rep.ok(15, 34, "적용 문장(그래서 …)")
            else:
                rep.err(15, 34, "적용 문장(그래서 …)",
                        "소제목 %d개에 적용 문장이 %d개다" % (len(nheads), applied),
                        ["이유마다 '그래서 사장님 매장에서는 …' 을 붙인다",
                         "없으면 남의 이야기로 끝난다"])

            # 35. P — 오늘 할 행동 하나로 닫는가
            tail = "\n".join(prose_lines(body)[-6:])
            if any(a in tail for a in ACTION_END):
                rep.ok(15, 35, "닫는 행동 하나")
            else:
                rep.err(15, 35, "닫는 행동 하나",
                        "마지막에 오늘 할 행동이 없다",
                        ["예: '오늘 예약 관리 화면을 열어 신청 시간을 훑어보세요'",
                         "5분 안에 되는 것이어야 한다"])

    # ---- 관문 4 : 선택속성 점검 (검사 38) ----
    if want(4):
        if ptype not in FIELD_TYPES:
            rep.ok(4, 38, "선택속성 점검 — 현장 글 아님")
        elif "선택속성" not in ledger:
            rep.err(4, 38, "선택속성 점검",
                    "장부에 선택속성 표가 없다",
                    ["vault/20-조사/_템플릿.md 의 표를 옮겨 채운다",
                     "현장에서 본 칸만 채우고, 못 본 칸은 본문에 쓰지 않는다"])
        elif not SPINE_MARK.search(ledger):
            rep.err(4, 38, "선택속성 점검",
                    "척추로 쓸 칸을 고르지 않았다",
                    ["'척추로 쓸 칸:' 과 고른 이유를 장부에 적는다",
                     "11칸을 다 쓰지 않는다. 1~2칸만 글의 중심으로 삼는다"])
        else:
            rep.ok(4, 38, "선택속성 점검")

    # ---- 관문 17 : 종결어미 ----
    if want(17):
        if ptype not in POLITE_TYPES:
            rep.ok(17, 36, "종결어미 — 존댓말 글 아님")
        else:
            ends = [l for l in plines if len(l) > 8]
            hard = [l for l in ends if HARD_END.search(l)]
            soft = [l for l in ends if SOFT_END.search(l)]
            total = len(hard) + len(soft)

            # 36. 같은 종결이 내리 이어지는가 (읽기가 딱딱해지는 진짜 원인)
            run, worst, worst_at = 0, 0, []
            cur = []
            for l in ends:
                if HARD_END.search(l):
                    run += 1
                    cur.append(l)
                    if run > worst:
                        worst, worst_at = run, cur[-run:]
                else:
                    run, cur = 0, []
            if worst >= 5:
                rep.err(17, 36, "'~습니다' 연속",
                        "%d문장이 내리 '~습니다' 로 끝난다" % worst,
                        [l[:46] for l in worst_at[:5]]
                        + ["사이에 '~어요/~죠/~거든요' 를 한둘 섞는다"])
            else:
                rep.ok(17, 36, "'~습니다' 연속 %d문장 이하" % max(worst, 0))

            # 37. 전체 비율 (실측: 발행본은 ~습니다 : ~요 가 거의 1:1)
            if total < 8:
                rep.ok(17, 37, "종결어미 비율 — 문장이 적다")
            else:
                pct = 100.0 * len(soft) / total
                if pct >= 25:
                    rep.ok(17, 37, "종결어미 비율 (~요 %.0f%%)" % pct)
                else:
                    rep.warn(17, 37, "종결어미 비율",
                             "~요/~죠 가 %.0f%% 다 (~습니다 %d · ~요 %d). 25%% 이상으로"
                             % (pct, len(hard), len(soft)))

    # ---- 관문 18 : 최신 블로그 로직 (2026-11-24 사용자 지시) ----
    # "제목과 본문은 늘 seo 검색 노출과 최신 블로그 로직 그리고 geo 인용을
    #  고려해서 만들어야 해"
    # rules/네이버블로그로직.md — 기계가 볼 수 있는 두 개만 본다.
    if want(18):
        kw18 = (fm.get("keyword") or "").strip()
        prose = [l.strip() for l in plines
                 if not (l.strip().startswith("#") and l.count("#") >= 3)]
        joined = chr(10).join(prose)

        # 39. 제목에 건 검색어를 본문이 받아 주는가 (제목-본문 일치)
        if not kw18:
            rep.err(18, 39, "제목 검색어 <-> 본문", "프론트매터에 keyword 가 없다")
        elif kw18 in joined[:600]:
            rep.ok(18, 39, "제목 검색어가 본문 앞부분에 있다")
        elif kw18 in joined:
            rep.warn(18, 39, "제목 검색어 위치",
                     "'%s' 가 본문에 있지만 앞 600자 밖이다" % kw18,
                     ["첫 화면에서 한 번 받아 주면 사람도 AI도 같은 글로 읽는다"])
        else:
            rep.err(18, 39, "제목 검색어 <-> 본문",
                    "'%s' 가 본문에 한 번도 없다 (해시태그는 안 센다)" % kw18,
                    ["제목과 본문이 따로 가면 그 검색어로 걸리지 않는다",
                     "억지로 반복하지 않는다. 자연스럽게 한 번이면 된다"])

        # 40. 유사문서 — 내 다른 글과 긴 문장이 그대로 겹치지 않는가
        mine = []
        for pat in ("vault/40-posts/2-draft/*/*.md",
                    "vault/40-posts/3-review/*.md",
                    "vault/40-posts/4-published/*.md",
                    "학습/기존글/*.md"):
            mine += sorted(ROOT.glob(pat))
        # 하단 "이어서 함께 읽으면 좋은 글" 은 다른 글 제목을 그대로 적는 자리다.
        # 글마다 겹치는 것이 정상이라 유사문서 검사에서 뺀다.
        tpos = body.find("이어서 함께 읽으면")
        here = sorted(set(s for s in prose if len(s) >= 30
                          and (tpos < 0 or body.find(s) < tpos)))
        dup = []
        for other in mine:
            if other.stem == slug:
                continue
            try:
                otxt = other.read_text(encoding="utf-8")
            except Exception:
                continue
            for s in here:
                if s in otxt:
                    dup.append("%s . %s" % (other.stem, s[:40]))
        if not dup:
            rep.ok(18, 40, "유사문서 — 겹치는 긴 문장 없음")
        else:
            rep.warn(18, 40, "유사문서",
                     "다른 글과 30자 이상 문장이 %d개 그대로 겹친다" % len(dup),
                     dup[:5] + ["같은 문장 덩어리 반복은 유사문서로 처리될 수 있다"])

    return rep, fm


def load_env():
    envp = ROOT / ".env"
    if not envp.exists():
        return
    for line in envp.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--gate", type=int, action="append")
    args = ap.parse_args()

    load_env()
    rep, fm = run(args.path, args.gate)
    e, w = rep.counts()

    if args.json:
        print(json.dumps({"file": args.path, "errors": e, "warns": w, "items": rep.items},
                         ensure_ascii=False, indent=2))
    else:
        print("")
        print("# %s  (%s / %s)" % (Path(args.path).name, fm.get("keyword", "?"), fm.get("post_type", "?")))
        print("")
        cur = None
        for it in rep.items:
            if it["gate"] != cur:
                cur = it["gate"]
                print("  -- 관문 %d" % cur)
            mark = {"PASS": "  ok ", "WARN": " WARN", "ERROR": "ERROR"}[it["level"]]
            print("  %s %2d. %s: %s" % (mark, it["check"], it["name"], it["message"]))
            for d in it["detail"][:8]:
                print("          . %s" % d)
        print("")
        print("  ERROR %d . WARN %d" % (e, w))
        print("")
        if e == 0:
            print("  ERROR 0 - 다음 단계로. (검사는 형식만 본다. 글이 좋다는 뜻은 아니다.)")
            print("")

    sys.exit(1 if e else 0)


if __name__ == "__main__":
    main()
