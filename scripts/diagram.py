# -*- coding: utf-8 -*-
"""본문 도식 이미지를 만든다. 사진이 없는 개념 글에서 슬롯을 채우는 용도.

2026-10-11 신설. 숫자를 지어내지 않는다 — 도식에 들어가는 값은
원고·조사 장부에 있는 것이거나, 값이 없는 '빈 양식' 이다.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT_DIRS = [Path("C:/Windows/Fonts"), Path.home() / "AppData/Local/Microsoft/Windows/Fonts"]
BOLD = ["GmarketSansTTFBold.ttf", "GmarketSansBold.otf", "NanumGothicExtraBold.ttf",
        "NotoSansKR-Bold.ttf", "malgunbd.ttf"]
TEXT = ["GmarketSansTTFMedium.ttf", "GmarketSansMedium.otf", "NanumGothicBold.ttf",
        "NotoSansKR-Medium.ttf", "malgun.ttf"]

W, H = 1000, 640
BG = (250, 249, 246)
INK = (32, 32, 32)
GRAY = (130, 130, 130)
LINE = (210, 208, 202)
ACCENT = (0, 150, 110)     # 차는 쪽
WARN = (200, 70, 60)       # 비는 쪽

Q = chr(34)                # 큰따옴표. 문자열 안에서 직접 쓰지 않는다


def _find(names):
    for d in FONT_DIRS:
        for n in names:
            p = d / n
            if p.exists():
                return str(p)
    raise SystemExit("한글 폰트를 찾지 못했습니다")


def f(names, size):
    return ImageFont.truetype(_find(names), size)


def canvas(title, sub=""):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((56, 48), title, font=f(BOLD, 42), fill=INK)
    if sub:
        d.text((56, 108), sub, font=f(TEXT, 26), fill=GRAY)
    d.line([(56, 156), (W - 56, 156)], fill=LINE, width=2)
    return im, d


def box(d, xy, label, color=INK, fill=None, fsize=28, sub=None):
    x0, y0, x1, y1 = xy
    d.rounded_rectangle(xy, radius=14, outline=color, width=3, fill=fill)
    ft = f(BOLD, fsize)
    tw = d.textlength(label, font=ft)
    cy = (y0 + y1) / 2 - (fsize / 2 + (16 if sub else 0))
    d.text(((x0 + x1 - tw) / 2, cy), label, font=ft, fill=color)
    if sub:
        fs = f(TEXT, 22)
        sw = d.textlength(sub, font=fs)
        d.text(((x0 + x1 - sw) / 2, cy + fsize + 10), sub, font=fs, fill=GRAY)


def arrow(d, x0, y, x1, color=GRAY):
    d.line([(x0, y), (x1 - 14, y)], fill=color, width=3)
    d.polygon([(x1, y), (x1 - 16, y - 9), (x1 - 16, y + 9)], fill=color)


def down_arrow(d, x, y0, y1, color=GRAY):
    d.line([(x, y0), (x, y1 - 14)], fill=color, width=3)
    d.polygon([(x, y1), (x - 9, y1 - 16), (x + 9, y1 - 16)], fill=color)


def caption(d, text):
    d.text((56, H - 62), text, font=f(TEXT, 23), fill=GRAY)


def save(im, name):
    out = ROOT / "이미지" / "도식"
    out.mkdir(parents=True, exist_ok=True)
    p = out / name
    im.save(p, quality=95)
    print("  " + str(p.relative_to(ROOT)))


def d_path():
    im, d = canvas("룸을 늘린 매장이 걷는 길", "매장 A 에서 실제로 일어난 순서")
    ys = 200
    steps = [("룸 문의 반복", Q + "룸 있나요" + Q), ("매장 절반 룸 공사", None), ("매출 상승", None)]
    x = 60
    for i, (s, sub) in enumerate(steps):
        box(d, (x, ys, x + 250, ys + 110), s, sub=sub, fsize=26)
        if i < 2:
            arrow(d, x + 258, ys + 55, x + 300)
        x += 308
    down_arrow(d, 185, ys + 120, ys + 185)
    box(d, (60, ys + 190, 450, ys + 300), "홀이 비기 시작", WARN,
        sub="객단가·서비스가 룸에 맞춰짐", fsize=30)
    arrow(d, 462, ys + 245, 540, WARN)
    box(d, (548, ys + 190, 940, ys + 300), "전면 룸화 계산", WARN,
        sub="업태가 바뀐다", fsize=30)
    caption(d, "2026년 10월 방문 · 대표 구술. 매장 장부는 보지 못했습니다")
    save(im, "룸수렴-경로.jpg")


def d_two():
    im, d = canvas("업종도 상권도 다른데 도착지가 같다", "열흘 사이에 다녀온 두 매장")
    rows = [("매장 A", "분당 서현", "한우·한돈 그릴링", "매장 절반을 룸으로 공사"),
            ("매장 B", "청담동", "남도 한정식", "처음부터 홀·룸 분리")]
    for i, (t, a, b, c) in enumerate(rows):
        x = 60 + i * 450
        d.rounded_rectangle((x, 196, x + 400, 416), radius=14, outline=LINE, width=3,
                            fill=(255, 255, 255))
        d.text((x + 28, 222), t, font=f(BOLD, 34), fill=INK)
        for j, s in enumerate([a, b, c]):
            d.text((x + 28, 284 + j * 38), "· " + s, font=f(TEXT, 23), fill=GRAY)
    down_arrow(d, 500, 426, 482)
    box(d, (230, 486, 770, 576), "룸은 차고 홀은 빈다", WARN, fill=(255, 250, 249), fsize=34)
    caption(d, "조건이 달라도 결과가 같으면, 매장 문제가 아니라 구조입니다")
    save(im, "룸수렴-두매장.jpg")


def d_revpash():
    im, d = canvas("좌석은 재고입니다", "RevPASH · Sheryl Kimes, Cornell")
    d.rounded_rectangle((60, 190, 940, 280), radius=14, outline=LINE, width=3,
                        fill=(255, 255, 255))
    t = "RevPASH  =  기간 매출  ÷  ( 좌석 수 × 영업시간 )"
    ft = f(BOLD, 31)
    d.text(((W - d.textlength(t, font=ft)) / 2, 216), t, font=ft, fill=INK)
    base = 530
    for i, (lab, h, col) in enumerate([("룸", 180, ACCENT), ("홀", 10, WARN)]):
        x = 300 + i * 260
        d.rectangle((x, base - h, x + 150, base), fill=col)
        d.text((x + 58, base + 16), lab, font=f(BOLD, 30), fill=INK)
    d.line([(240, base), (820, base)], fill=LINE, width=3)
    d.text((468, 318), "높다", font=f(TEXT, 24), fill=ACCENT)
    d.text((712, base - 50), "0 에 수렴", font=f(TEXT, 24), fill=WARN)
    caption(d, "막대는 크기가 아니라 방향만 나타낸 그림입니다 (실측값 아님)")
    save(im, "룸수렴-revpash.jpg")


def d_kano():
    im, d = canvas("룸은 있으면 좋은 것에서 넘어갔습니다", "카노 모델 · Kano et al. 1984")
    box(d, (80, 222, 430, 352), "매력적 품질", GRAY, sub="있으면 만족도가 오른다", fsize=30)
    arrow(d, 448, 287, 560, INK)
    box(d, (578, 222, 928, 352), "당연적 품질", WARN, fill=(255, 250, 249),
        sub="없으면 후보에서 빠진다", fsize=30)
    d.text((80, 396), "손님이 먼저 묻는 말", font=f(TEXT, 25), fill=GRAY)
    d.rounded_rectangle((80, 434, 560, 520), radius=14, outline=WARN, width=3,
                        fill=(255, 255, 255))
    d.text((122, 458), Q + "룸 있나요" + Q, font=f(BOLD, 40), fill=WARN)
    d.text((596, 464), "메뉴는 그다음입니다", font=f(TEXT, 25), fill=GRAY)
    caption(d, "갖춰도 칭찬받지 못하고, 없으면 탈락합니다")
    save(im, "룸수렴-카노.jpg")


def d_count():
    im, d = canvas("전환을 정하기 전에 3개월치를 세어 보세요", "값은 사장님 매장에서 채우는 빈 양식입니다")
    rows = [("예약 인원 분포", "2인 / 4인 / 6인 / 8인 / 10인 이상"),
            ("좌석 유형별 RevPASH", "룸 ____원      홀 ____원"),
            ("룸 노쇼 건수", "월 ____건")]
    y = 196
    for i, (a, b) in enumerate(rows):
        d.rounded_rectangle((60, y, 940, y + 108), radius=14, outline=LINE, width=3,
                            fill=(255, 255, 255))
        d.ellipse((92, y + 34, 132, y + 74), outline=ACCENT, width=3)
        d.text((106, y + 42), str(i + 1), font=f(BOLD, 26), fill=ACCENT)
        d.text((158, y + 26), a, font=f(BOLD, 28), fill=INK)
        d.text((158, y + 64), b, font=f(TEXT, 23), fill=GRAY)
        y += 128
    caption(d, "1번이 룸 크기를 정합니다. 8인 룸에 6명이면 두 자리가 죽습니다")
    save(im, "룸수렴-세는양식.jpg")


def d_search():
    im, d = canvas("검색이 조건으로 바뀌는 중입니다", "AI 가 집어 가는 것은 형용사가 아닙니다")
    d.rounded_rectangle((60, 204, 450, 322), radius=14, outline=LINE, width=3,
                        fill=(255, 255, 255))
    d.text((92, 230), "예전", font=f(TEXT, 23), fill=GRAY)
    d.text((92, 264), Q + "분당 고깃집" + Q, font=f(BOLD, 30), fill=GRAY)
    arrow(d, 468, 263, 548, INK)
    d.rounded_rectangle((566, 204, 940, 322), radius=14, outline=ACCENT, width=3,
                        fill=(255, 255, 255))
    d.text((598, 230), "지금", font=f(TEXT, 23), fill=ACCENT)
    d.text((598, 264), Q + "8명 룸 되는 분당 고깃집" + Q, font=f(BOLD, 25), fill=ACCENT)
    d.text((60, 378), "그래서 이렇게 적습니다", font=f(TEXT, 25), fill=GRAY)
    box(d, (60, 418, 940, 522), "단체 룸   8인 / 12인 / 16인 / 20인석", ACCENT,
        fill=(246, 253, 250), fsize=36)
    caption(d, "룸을 만들고 적지 않으면, 검색에서는 룸 없는 집입니다")
    save(im, "룸수렴-조건검색.jpg")


if __name__ == "__main__":
    print("도식 생성")
    d_path()
    d_two()
    d_revpash()
    d_kano()
    d_count()
    d_search()


# ---------------------------------------------------------------- 복옥정 (일산 세미한정식)
def bok_market():
    im, d = canvas("상품은 그대로, 시장을 옮겼다", "복옥정 · 플레이스 업종 카테고리 재설계")
    box(d, (60, 210, 440, 330), "복어요리", GRAY, sub="주력 상품 · 바꾸지 않았다", fsize=34)
    arrow(d, 458, 270, 560, INK)
    box(d, (578, 210, 940, 330), "한정식", ACCENT, fill=(246, 253, 250),
        sub="받으러 간 수요", fsize=34)
    d.text((60, 384), "같은 메뉴판, 다른 검색 결과 줄", font=f(TEXT, 25), fill=GRAY)
    box(d, (60, 424, 940, 528), "메뉴는 그대로 · 서는 자리만 옮김", INK, fsize=32)
    caption(d, "상품을 바꾸는 데는 돈과 시간이 들지만, 시장은 바꿀 수 있습니다")
    save(im, "복옥정-시장이동.jpg")


def bok_keyword():
    im, d = canvas("손님은 어느 말을 치고 있었나", "네이버 검색광고 키워드도구 · 2026-10-13 조회")
    rows = [("일산한정식", 4380, ACCENT), ("복어요리", 520, WARN), ("세미한정식", 30, GRAY)]
    top = 4380
    y = 230
    for name, v, col in rows:
        w = int(620 * (v / top) ** 0.5)
        w = max(w, 60)
        d.rounded_rectangle((250, y, 250 + w, y + 72), radius=10, fill=col)
        d.text((60, y + 20), name, font=f(BOLD, 28), fill=INK)
        d.text((250 + w + 16, y + 20), "월 %s회" % format(v, ","), font=f(BOLD, 28), fill=col)
        y += 104
    d.text((60, 560), "전국 검색량 · 2024년 6월 당시 값이 아니다", font=f(TEXT, 23), fill=GRAY)
    caption(d, "막대 길이는 비교용으로 눌러 그린 것입니다 (비례 아님)")
    save(im, "복옥정-키워드.jpg")


def bok_check():
    im, d = canvas("카테고리를 옮겨도 되는 집일까?", "옮기기 전에 이것부터 봅니다")
    rows = [("받으러 가는 수요를 소화할 수 있나", "상차림·공간이 이미 그 손님을 받을 수준인가"),
            ("기대하고 온 손님이 실망하지 않나", "실망은 리뷰에 남는다"),
            ("안 되면 카테고리가 아니라 메뉴부터", "순서를 바꾸면 손해가 쌓인다")]
    y = 200
    for i, (a, b) in enumerate(rows):
        d.rounded_rectangle((60, y, 940, y + 108), radius=14, outline=LINE, width=3,
                            fill=(255, 255, 255))
        d.ellipse((92, y + 34, 132, y + 74), outline=ACCENT, width=3)
        d.text((106, y + 42), str(i + 1), font=f(BOLD, 26), fill=ACCENT)
        d.text((158, y + 26), a, font=f(BOLD, 27), fill=INK)
        d.text((158, y + 64), b, font=f(TEXT, 23), fill=GRAY)
        y += 128
    caption(d, "세 개가 다 되는 집만 카테고리를 옮깁니다")
    save(im, "복옥정-점검3.jpg")


# ---------------------------------------------------------------- 독서노트 (뱀의 뇌)
def snake_keywords():
    im, d = canvas("이 책에서 건진 세 가지", "뱀의 뇌에게 말을 걸지 마라")
    rows = [("탐정놀이", "대화를 테니스처럼 주고받지 않는다"),
            ("FTD 화술", "감정 Feel · 생각 Think · 행동 Do"),
            ("뱀의 뇌", "상황을 알기 전에 반응부터 하는 것")]
    y = 200
    for i, (a, b) in enumerate(rows):
        d.rounded_rectangle((60, y, 940, y + 108), radius=14, outline=LINE, width=3,
                            fill=(255, 255, 255))
        d.ellipse((92, y + 34, 132, y + 74), outline=ACCENT, width=3)
        d.text((106, y + 42), str(i + 1), font=f(BOLD, 26), fill=ACCENT)
        d.text((158, y + 26), a, font=f(BOLD, 30), fill=INK)
        d.text((158, y + 66), b, font=f(TEXT, 23), fill=GRAY)
        y += 128
    caption(d, "셋 다 '내가 먼저 말하고 싶어지는 순간' 에 걸린다")
    save(im, "뱀의뇌-키워드3.jpg")


def snake_ftd():
    im, d = canvas("사장님은 행동만 말한다", "FTD — 앞의 둘을 물어야 이유가 나온다")
    xs = [(60, "감정", "Feel", GRAY), (375, "생각", "Think", GRAY), (690, "행동", "Do", ACCENT)]
    for i, (x, ko, en, col) in enumerate(xs):
        d.rounded_rectangle((x, 230, x + 250, 370), radius=14, outline=col, width=3,
                            fill=(246, 253, 250) if col == ACCENT else (255, 255, 255))
        d.text((x + 90, 262), ko, font=f(BOLD, 36), fill=col)
        d.text((x + 86, 312), en, font=f(TEXT, 24), fill=GRAY)
        if i < 2:
            arrow(d, x + 258, 300, x + 310)
    d.text((690, 392), "여기만 말씀하신다", font=f(TEXT, 23), fill=ACCENT)
    box(d, (60, 440, 940, 540), "광고를 돌렸어요 · 리뷰 이벤트를 했어요", GRAY, fsize=30)
    caption(d, "앞의 둘을 안 물으면, 같은 처방을 또 권하게 된다")
    save(im, "뱀의뇌-FTD.jpg")


def snake_pause():
    im, d = canvas("한 박자를 버는 자리", "반응하기 전에 묻는다")
    box(d, (60, 220, 430, 340), "보고 없이 처리", GRAY, sub="직원이 혼자 협상했다", fsize=30)
    arrow(d, 448, 280, 560, WARN)
    box(d, (578, 220, 940, 340), "왜 승인 없이?", WARN, fill=(255, 250, 249),
        sub="뱀의 뇌 — 반응부터", fsize=30)
    down_arrow(d, 240, 352, 420, ACCENT)
    box(d, (60, 430, 940, 540), "왜 그랬는지부터 묻는다", ACCENT, fill=(246, 253, 250), fsize=34)
    caption(d, "상황을 아는 데 드는 시간은 한 박자다")
    save(im, "뱀의뇌-한박자.jpg")


# ---------------------------------------------------------------- [[고객사C]] AI 실무 교육
def edu_tracks():
    im, d = canvas("한 교실, 두 트랙", "예비 창업자와 기존 사업자를 같이 앉혔다")
    box(d, (60, 210, 440, 340), "신규 브랜드", ACCENT, fill=(246, 253, 250),
        sub="네이밍 · USP · 페르소나 설계", fsize=32)
    box(d, (578, 210, 940, 340), "기존 사업자", INK,
        sub="같은 과제를 지금 사업에 대입", fsize=32)
    d.line([(250, 352), (250, 410), (750, 410), (750, 352)], fill=LINE, width=3)
    down_arrow(d, 500, 410, 460)
    box(d, (60, 470, 940, 570), "실습 과제는 하나 · 적용하는 자리가 둘", INK, fsize=32)
    caption(d, "난이도를 낮추는 게 아니라, 같은 과제를 각자의 자리에 대입시킨다")
    save(im, "교육-두트랙.jpg")


def edu_stic():
    im, d = canvas("STIC — 프롬프트 네 칸", "AI 가 빈칸을 그럴듯하게 채우지 못하게")
    rows = [("S 상황", "지금 어떤 상태인가"),
            ("T 할 일", "무엇을 시킬 것인가"),
            ("I 의도", "그걸 왜 하는가"),
            ("C 제약", "무엇을 하지 말아야 하는가")]
    y = 196
    for i, (a, b) in enumerate(rows):
        col = WARN if i == 3 else INK
        fill = (255, 250, 249) if i == 3 else (255, 255, 255)
        d.rounded_rectangle((60, y, 940, y + 92), radius=14, outline=col, width=3, fill=fill)
        d.text((100, y + 18), a, font=f(BOLD, 30), fill=col)
        d.text((320, y + 24), b, font=f(TEXT, 25), fill=GRAY)
        y += 108
    caption(d, "실습에서는 '사업 소개글에 없는 정보는 쓰지 말라' 를 제약에 박았다")
    save(im, "교육-STIC.jpg")


def edu_ai_wrong():
    im, d = canvas("AI 가 틀리는 장면을 보여줬다", "일본 시장으로 답한 조사를 현장에서 바로잡기")
    box(d, (60, 220, 430, 340), "AI 의 첫 답", WARN, fill=(255, 250, 249),
        sub="일본 인구 · 일본 시장 기준", fsize=30)
    arrow(d, 448, 280, 560, INK)
    box(d, (578, 220, 940, 340), "조건을 다시 넣는다", ACCENT, fill=(246, 253, 250),
        sub="한국 런칭이라고 명시", fsize=30)
    box(d, (60, 420, 940, 540), "엉뚱한 전제로 답하면 그대로 받지 않는다", INK, fsize=32)
    caption(d, "말로 설명하는 것과 눈앞에서 한 번 보여주는 것은 다르다")
    save(im, "교육-AI정정.jpg")


def edu_speed():
    """강의에서 꺼낸 대행 생산성 (장부: [[고객사C]]-AI실무교육-1일차)."""
    im, d = canvas("강의 재료는 어제까지 돌리던 계정에서 나온다",
                   "AI 를 쓰기 전과 후, 대행 현장에서 달라진 두 칸")
    d.rounded_rectangle((60, 200, 490, 330), radius=14, outline=GRAY, width=3,
                        fill=(250, 250, 250))
    d.text((100, 226), "AI 전", font=f(BOLD, 30), fill=GRAY)
    d.text((100, 276), "직원 1인당 20개 업체가 한도", font=f(TEXT, 25), fill=GRAY)
    arrow(d, 506, 265, 548, INK)
    d.rounded_rectangle((566, 200, 940, 330), radius=14, outline=ACCENT, width=3,
                        fill=(246, 253, 250))
    d.text((606, 226), "AI 후", font=f(BOLD, 30), fill=ACCENT)
    d.text((606, 276), "같은 인원으로 더 많은 계정", font=f(TEXT, 25), fill=GRAY)
    box(d, (60, 400, 940, 520), "블로그 글 1건   1시간 → 10분", INK, fsize=36)
    caption(d, "강의용으로 만든 예시가 아니라 대행 업무에서 그대로 꺼낸 숫자다")
    save(im, "교육-생산성.jpg")


# ---------------------------------------------------------------- 당일 예약 (상암동 매장 4개월 추적)
def sameday_door():
    """막아 뒀던 예약 창구를 연 전후. 장부: 당일예약-4개월추적.md"""
    im, d = canvas("막아 뒀던 창구를 열었더니",
                   "오퍼레이션이 안 돼 꺼 두던 당일 예약을, 예약 마감 0분으로 열었다")

    d.rounded_rectangle((56, 196, 490, 420), radius=14, outline=GRAY, width=3,
                        fill=(250, 250, 250))
    d.text((92, 222), "꺼 두었을 때", font=f(BOLD, 30), fill=GRAY)
    for i, s in enumerate(["예약은 영업시간 안에서만",
                           "실시간 예약 지면에서 빠진다",
                           "문 열기 전 손님 = 없던 손님"]):
        d.text((92, 286 + i * 38), "· " + s, font=f(TEXT, 23), fill=GRAY)

    arrow(d, 506, 308, 556, INK)

    d.rounded_rectangle((572, 196, 944, 420), radius=14, outline=ACCENT, width=3,
                        fill=(246, 253, 250))
    d.text((608, 222), "직전까지 열었을 때", font=f(BOLD, 30), fill=ACCENT)
    for i, s in enumerate(["이용 직전까지 예약이 들어온다",
                           "실시간 예약 최상단에 걸린다",
                           "안 보이던 자리가 채워진다"]):
        d.text((608, 286 + i * 38), "· " + s, font=f(TEXT, 22), fill=GRAY)

    box(d, (56, 456, 944, 556),
        "유입 -23%   ·   예약 신청 +45%   ·   전환율 16.1% → 30.4%", INK, fsize=32,
        sub="들어온 사람은 줄었는데, 그중 예약을 누른 비율이 두 배가 됐다")
    caption(d, "2026년 7월 대비 10월 · 네이버 예약 지표 · 순위를 올린 게 아니라, 안 나가던 지면에 나갔다")
    save(im, "당일예약-창구.jpg")


def sameday_conv():
    """4개월 전환율 추이. 유입은 줄고 전환율은 오른다."""
    im, d = canvas("유입은 줄고, 전환율은 올랐다",
                   "신청 ÷ 유입 · 네이버 예약 지표 2026년 7~10월")
    data = [("7월", 1974, 16.1), ("8월", 2313, 19.1),
            ("9월", 1963, 21.2), ("10월", 1517, 30.4)]
    x0, base, bw, gap = 110, 470, 120, 90
    for i, (m, inflow, conv) in enumerate(data):
        x = x0 + i * (bw + gap)
        h = int(inflow / 2313.0 * 180)
        d.rounded_rectangle((x, base - h, x + bw, base), radius=6,
                            fill=(226, 228, 230))
        d.text((x + 10, base - h - 30), "%s회" % format(inflow, ","),
               font=f(TEXT, 20), fill=GRAY)
        ch = int(conv / 30.4 * 180)
        col = ACCENT if i == 3 else INK
        d.rounded_rectangle((x + bw + 10, base - ch, x + bw + 58, base),
                            radius=6, fill=col)
        d.text((x + bw - 4, base - ch - 32), "%.1f%%" % conv,
               font=f(BOLD, 24), fill=col)
        d.text((x + 34, base + 14), m, font=f(BOLD, 24), fill=INK)
    d.line([(90, base), (W - 60, base)], fill=LINE, width=2)
    d.text((110, 196), "■ 유입(회)", font=f(TEXT, 21), fill=GRAY)
    d.text((240, 196), "■ 전환율(%)", font=f(TEXT, 21), fill=INK)
    caption(d, "10월은 연휴가 두 번 껴 오피스 수요가 빠진 달이다. 가장 불리한 달에 신청이 가장 많았다")
    save(im, "당일예약-전환율.jpg")


# ------------------------------------------------- 스마트플레이스광고 변동비율 (2026-11-15)
def ad_cost_stack():
    """증가 매출에서 무엇을 빼면 무엇이 남는지. 파출부 240만 원이 끼어든 자리."""
    im, d = canvas("늘어난 매출에서 빼고 남은 것",
                   "2026년 10월 · 부가세 제외 후 · 증가분 변동비율 40% 가정")
    rows = [("증가 실매출(부가세 제외)", 33549030, (226, 228, 230), INK),
            ("- 변동비 40%", 13419612, (226, 228, 230), GRAY),
            ("= 공헌이익", 20129418, (214, 236, 228), ACCENT),
            ("- 광고비", 5000000, (246, 224, 221), WARN),
            ("- 주말 파출부", 2400000, (246, 224, 221), WARN),
            ("= 순증 이익(세전)", 12729418, (214, 236, 228), ACCENT)]
    top, gap, bh = 184, 10, 50
    xl, xr = 56, W - 56
    for i, (label, val, fill, col) in enumerate(rows):
        y = top + i * (bh + gap)
        wpx = int((xr - xl) * (val / 33549030.0))
        d.rounded_rectangle((xl, y, xl + max(wpx, 190), y + bh), radius=10, fill=fill)
        d.text((xl + 16, y + 14), label, font=f(BOLD, 25), fill=col)
        txt = format(val, ",") + "원"
        tw = d.textlength(txt, font=f(BOLD, 25))
        d.text((xr - tw, y + 14), txt, font=f(BOLD, 25), fill=col)
    caption(d, "광고비만 빼면 1,512만 원이다. 주말 파출부 240만 원을 빼야 실제로 남은 돈이 나온다")
    save(im, "광고비-남은돈.jpg")


def ad_breakeven():
    """본전 기준이 167%에서 247%로 올라간 이유."""
    im, d = canvas("본전 기준이 80%포인트 올라갔다",
                   "증가분 변동비율 40% · 부가세 제외 · 광고비 500만 원 기준")
    bars = [("광고비만 셀 때", 167, GRAY, "5,000,000 ÷ 0.6 = 833만 원"),
            ("파출부까지 셀 때", 247, WARN, "7,400,000 ÷ 0.6 = 1,233만 원"),
            ("이 매장 실제", 671, ACCENT, "3,355만 원 ÷ 500만 원")]
    base, x0, bw, gap = 466, 128, 150, 128
    for i, (label, pct, col, sub) in enumerate(bars):
        x = x0 + i * (bw + gap)
        h = int(pct / 671.0 * 228)
        d.rounded_rectangle((x, base - h, x + bw, base), radius=8, fill=col)
        t = "%d%%" % pct
        tw = d.textlength(t, font=f(BOLD, 38))
        d.text((x + (bw - tw) / 2, base - h - 50), t, font=f(BOLD, 38), fill=col)
        lw = d.textlength(label, font=f(BOLD, 24))
        d.text((x + (bw - lw) / 2, base + 16), label, font=f(BOLD, 24), fill=INK)
        sw = d.textlength(sub, font=f(TEXT, 20))
        d.text((x + (bw - sw) / 2, base + 50), sub, font=f(TEXT, 20), fill=GRAY)
    d.line([(100, base), (W - 60, base)], fill=LINE, width=2)
    caption(d, "손님이 늘면 고정비인 줄 알았던 인건비가 따라 는다. 그만큼 본전 기준이 올라간다")
    save(im, "광고비-본전기준.jpg")
