"""확정 전 자동 검사: 공문 표기, 금액 한글 병기, 양식에서 남은 옛 글.

paper.py가 불러 쓴다(serve 경고, verify 명령). 단독 실행은 하지 않는다.
"""
import json
import os
import re

NORM = re.compile(r"\s+")

# ------------------------------------------------------------------ 금액 한글
DIGITS = "영일이삼사오육칠팔구"
SMALL = ["", "십", "백", "천"]
BIG = ["", "만", "억", "조"]


def won_korean(n):
    """1350000 → 일백삼십오만 (공문 관행: 일천·일백·일십처럼 '일'을 붙인다)"""
    if n == 0:
        return "영"
    out, g = [], 0
    while n:
        n, part = divmod(n, 10000)
        if part:
            s = ""
            for i in range(3, -1, -1):
                d = part // (10 ** i) % 10
                if d:
                    s += DIGITS[d] + SMALL[i]
            out.append(s + BIG[g])
        g += 1
    return "".join(reversed(out))


def korean_won_value(s):
    """'일백삼십오만' → 1350000 (못 읽으면 None)"""
    s = s.replace(" ", "")
    total, section, num = 0, 0, 0
    small = {"십": 10, "백": 100, "천": 1000}
    big = {"만": 10 ** 4, "억": 10 ** 8, "조": 10 ** 12}
    for ch in s:
        if ch in DIGITS:
            num = DIGITS.index(ch)
        elif ch in small:
            section += (num or 1) * small[ch]
            num = 0
        elif ch in big:
            total += (section + num) * big[ch]
            section, num = 0, 0
        else:
            return None
    return total + section + num


AMOUNT = re.compile(r"금\s?([\d,]+)\s?원\s?\(\s?금?\s?([영일이삼사오육칠팔구십백천만억조\s]+)\s?원?\s?\)")


# ------------------------------------------------------------------ 표기 규칙
def lint_text(tx):
    """한 문단 글의 공문 표기 문제. 오탐이 적은 규칙만."""
    out = []
    t = tx.strip()
    for m in re.finditer(r"(?<![\d.])(20\d{2})\.(\d{1,2})\.(\d{1,2})\.?", t):   # 2026.9.13 → 2026. 9. 13.
        out.append(f"날짜 띄어쓰기: 「{m[0]}」 → 「{m[1]}. {int(m[2])}. {int(m[3])}.」")
    for m in re.finditer(r"(?<![\d.])(20\d{2})\.\s(\d{1,2})\.\s(\d{1,2})(?=[(（\s]|$)", t):   # 끝 마침표 빠짐
        out.append(f"날짜 끝 마침표: 「{m[0]}」 → 「{m[0]}.」")
    for m in re.finditer(r"(?:(오전|오후)\s?)?(?<!\d)(\d{1,2})\s?시\s?(?:(\d{1,2})\s?분|(?!간|경))", t):
        # 14시 30분 → 14:30, 오후 1시 30분 → 13:30, 오후 2시 → 14:00 (「3시간」「몇 시경」은 건드리지 않음)
        h, mi = int(m[2]), int(m[3] or 0)
        if not m[3] and not m[1]:
            continue          # 「5시」만 있으면 시각인지 확실하지 않아 넘긴다
        if m[1] == "오후" and h < 12:
            h += 12
        if m[1] == "오전" and h == 12:
            h = 0
        if h > 24 or mi > 59:
            continue
        out.append(f"시간 표기: 「{m[0].strip()}」 → 「{h:02d}:{mi:02d}」")
    for m in re.finditer(r"(?<![\d,])(\d{4,})(\s?)원", t):   # 1350000원 → 1,350,000원
        if m[2] and len(m[1]) == 4 and 1900 <= int(m[1]) <= 2100:
            continue   # 「2026 원격수업」「2027 원서접수」처럼 연도 뒤에 띄어 쓴 「원…」은 금액이 아니다
        out.append(f"금액 쉼표: 「{m[0]}」 → 「{int(m[1]):,}원」")
    for m in AMOUNT.finditer(t):   # 금1,350,000원(금일백삼십오만원) 숫자와 한글이 같은지
        n = int(m[1].replace(",", "") or 0)
        k = korean_won_value(m[2])
        if k is not None and k != n:
            out.append(f"금액 한글 병기가 숫자와 다름: 「{m[0]}」 → 「금{n:,}원(금{won_korean(n)}원)」")
    if re.search(r"(?<![가-힣])끝\s*$", t) and not t.endswith("끝."):
        out.append(f"「끝」 뒤 마침표: 「…{t[-12:]}」 → 「끝.」")
    if re.search(r"\S끝\.$", t) and not re.search(r"\s{2,}끝\.$|\s끝\.$", t):
        out.append(f"「끝.」 앞은 두 칸 띄운다: 「…{t[-12:]}」")
    elif re.search(r"\S[ ]끝\.$", t):
        out.append(f"「끝.」 앞은 두 칸(2타) 띄운다: 「…{t[-12:]}」")
    return out


def lint(paras):
    seen, out = set(), []
    texts = [p["text"].strip() for p in paras if p["text"].strip()]
    # 계획안·공문은 붙임 줄이나 본문 끝에 「끝.」이 있어야 한다(가정통신문은 날짜·학교장으로 맺으므로 붙임이 있을 때만 본다)
    is_plan = any(re.search(r"계획\s*\((안|수정안)\)|기안", t) for t in texts[:8])
    has_attach = any(re.match(r"붙\s?임", t) for t in texts)
    is_letter = any(re.search(r"가정\s?통신문|학부모님", t) for t in texts[:15])   # 가정통신문은 날짜·학교장으로 맺는다
    is_letter = is_letter or any(re.search(r"보\s?도\s?자\s?료", t) for t in texts[:6])   # 보도자료도 「끝.」을 쓰지 않는다
    is_letter = is_letter or any(re.search(r"회\s?의\s?록|협\s?의\s?록", t) for t in texts[:6])   # 회의록은 확인 문구·서명으로 맺는다
    if (is_plan or has_attach) and not is_letter and not any(re.search(r"끝\.?\s*$", t) for t in texts):
        out.append("「끝.」 빠짐: 붙임 줄 끝(붙임이 없으면 본문 마지막 줄 끝)에 두 칸 띄우고 「끝.」을 붙이세요")
    for p in paras:
        for w in lint_text(p["text"]):
            if w not in seen:
                seen.add(w)
                out.append(w)
    try:   # 본문 끝 붙임 줄 ↔ 뒤쪽 [붙임 n] 서식 제목 (개수·번호·이름)
        out += attach_report(paras)["warnings"]
    except Exception:  # noqa: BLE001 — 붙임 대조가 실패해도 다른 검사는 돌려준다
        pass
    for w in privacy_lint(paras):
        if w not in seen:
            seen.add(w)
            out.append(w)
    return out


# ------------------------------------------------------------------ 개인정보 자동 탐지
RRN_RE = re.compile(r"(?<!\d)(\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01]))\s*-\s*([1-4]\d{6})(?!\d)")
MOBILE_RE = re.compile(r"(?<!\d)(01[016789])\s*[-.]\s*(\d{3,4})\s*[-.]\s*(\d{4})(?!\d)")
EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")


def privacy_lint(paras):
    """문서 본문에서 마스킹되지 않은 개인정보(주민등록번호·휴대전화·개인 이메일)를 탐지."""
    out, seen = [], set()
    for p in paras:
        t = (p.get("text") if isinstance(p, dict) else str(p)) or ""
        for m in RRN_RE.finditer(t):
            val = f"{m.group(1)}-{m.group(2)[0]}******"
            msg = f"개인정보 의심(주민등록번호): 「{val}」 — 문서에서 삭제하거나 마스킹하세요"
            if msg not in seen:
                seen.add(msg)
                out.append(msg)
        for m in MOBILE_RE.finditer(t):
            val = f"{m.group(1)}-****-{m.group(3)}"
            msg = f"개인정보 의심(휴대전화번호): 「{val}」 — 학교 대표번호 사용 또는 마스킹을 확인하세요"
            if msg not in seen:
                seen.add(msg)
                out.append(msg)
        for m in EMAIL_RE.finditer(t):
            addr = m.group(1)
            if addr.lower().endswith(("example.com", "example.kr", "sen.go.kr", "korea.kr")):
                continue
            msg = f"개인정보 의심(개인 이메일): 「{addr}」 — 공문서 노출 여부를 확인하세요"
            if msg not in seen:
                seen.add(msg)
                out.append(msg)
    return out


# ------------------------------------------------------------------ 양식에서 남은 옛 글
COMMON = {NORM.sub("", x) for x in [
    "학부모님 안녕하십니까?", "학부모님 안녕하십니까", "가정통신문", "붙임", "끝.", "구분", "비고", "합계", "계",
    "학부모님의 많은 관심과 참여를 부탁드립니다.", "감사합니다.", "위와 같이 계획을 수립하여 시행하고자 합니다.",
    "추진 목적", "추진 방침", "세부 추진 계획", "기대 효과", "소요 예산", "목적", "방침", "운영 계획",
]}

IDENT = [
    ("날짜", re.compile(r"(?<!\d)20\d{2}\.\s?\d{1,2}\.\s?\d{1,2}\.?(?:\s?\([월화수목금토일]\))?")),
    ("전화번호", re.compile(r"(?<!\d)0\d{1,2}[-)\s]\d{3,4}-\d{4}(?!\d)")),
    ("전자우편", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")),
    ("누리집 주소", re.compile(r"(?:https?://|www\.)[^\s)]+")),
    ("금액", re.compile(r"(?<![\d,])\d{1,3}(?:,\d{3})+\s?원")),
    ("기관·학교명", re.compile(r"[가-힣]{2,}(?:초등학교|중학교|고등학교|교육지원청|교육청|교육원|연수원|대학교)")),
    ("문서 번호", re.compile(r"[가-힣]{2,}-\d{3,}")),
]


def base_texts_path(work_path):
    return os.path.join(os.path.dirname(os.path.abspath(work_path)), ".기록", "양식글.json")


def save_base_texts(work_path, texts):
    p = base_texts_path(work_path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump([t for t in texts if NORM.sub("", t)], open(p, "w", encoding="utf-8"), ensure_ascii=False)


def load_base_texts(work_path):
    p = base_texts_path(work_path)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


BOILER = re.compile(r"위와\s*같이.*(확인|제출|신청|보고)합니다|아래와\s*같이.*합니다\.?$|^\s*\(?서명\)?\s*$|귀하\s*$")


def leftovers(base_texts, paras, fixed=None):
    """양식(바탕 문서)의 글 가운데 새 문서에 그대로 남은 것.
    - ident: 날짜·전화·주소·금액·기관명처럼 문서마다 달라야 하는 값 (고정 사항·사용자가 준 값과 같으면 뺀다)
    - lines: 12자 넘는 문단이 글자 하나 다르지 않고 그대로 남은 것 (인사말 같은 흔한 글은 뺀다)"""
    new_full = "\n".join(p["text"] for p in paras)
    new_norm = NORM.sub("", new_full)
    one = re.compile(r"\s+")
    new_lines = {one.sub(" ", p["text"]).strip() for p in paras}   # 띄어쓰기만 고친 줄은 「그대로 남음」이 아니다
    keep = NORM.sub("", " ".join(str(v) for v in (fixed or {}).values()))
    ident, lines, seen = [], [], set()
    for t in base_texts:
        for kind, rx in IDENT:
            for m in rx.finditer(t):
                v = m.group().strip()
                nv = NORM.sub("", v)
                if "○" in v or nv in seen or nv not in new_norm or nv in keep:
                    continue
                seen.add(nv)
                ident.append({"kind": kind, "text": v})
        n = NORM.sub("", t)
        if BOILER.search(t):   # 「위와 같이 회의하였음을 확인합니다」처럼 양식이 일부러 둔 맺음 문구
            continue
        if len(n) > 12 and one.sub(" ", t).strip() in new_lines and n not in COMMON and n not in seen and "○" not in t:
            seen.add(n)
            lines.append(t.strip()[:60])
    return {"ident": ident, "lines": lines}


# ------------------------------------------------------------------ 예산표 계산
def _num(v):
    v = str(v).replace(",", "").replace("원", "").strip()
    return int(v) if re.fullmatch(r"\d+", v) else None


def table_math(paras, where):
    """예산표(머리 칸에 수량·단가·금액)가 있으면 행마다 수량×단가=금액, 합계·소계 행이 위 행들의 합과 같은지 본다.
    where: {pid: "표3 2행 4열"} (paper.cell_positions). 값이 ○○처럼 숫자가 아니면 건너뛴다."""
    grid = {}
    for p in paras:
        w = where.get(p["pid"])
        m = re.match(r"표(\d+) (\d+)행 (\d+)열", w or "")
        if not m:
            continue
        key = (int(m[1]), int(m[2]), int(m[3]))
        grid[key] = (grid.get(key, "") + " " + p["text"]).strip()
    out = []
    for tno in sorted({k[0] for k in grid}):
        cells = {(r, c): v for (t, r, c), v in grid.items() if t == tno}
        rows = sorted({r for r, _ in cells})
        head = None
        for r in rows[:3]:
            names = {c: NORM.sub("", v) for (rr, c), v in cells.items() if rr == r}
            col = lambda *ks: next((c for c, v in names.items() if any(v.startswith(k) for k in ks)), None)
            q, u, a = col("수량", "인원"), col("단가"), col("금액", "소요액", "예산액")
            if a is not None:
                head = (r, q, u, a)
                break
        if not head:
            continue
        hr, q, u, a = head
        acc = sub = 0
        for r in rows:
            if r <= hr:
                continue
            label = NORM.sub("", " ".join(v for (rr, c), v in cells.items() if rr == r and c < a))
            amt = _num(cells.get((r, a), ""))
            if label.startswith("소계"):
                if amt is not None and acc and amt != acc:
                    out.append(f"예산표 소계가 다름: 표{tno} {r}행 「{amt:,}」 → 위 행들의 합 「{acc:,}」")
                sub += amt if amt is not None else acc
                acc = 0
                continue
            if re.search(r"합계|총계|총액", label) or label == "계":
                want = acc + sub
                if amt is not None and want and amt != want:
                    out.append(f"예산표 합계가 다름: 표{tno} {r}행 「{amt:,}」 → 위 행들의 합 「{want:,}」")
                acc = sub = 0      # 「1인 합계」 뒤 「총계(4명)」처럼 배수로 적는 행은 비교하지 않는다
                continue
            if amt is None:
                continue
            acc += amt
            if q is not None and u is not None:
                qv, uv = _num(cells.get((r, q), "")), _num(cells.get((r, u), ""))
                if qv is not None and uv is not None and qv * uv != amt:
                    out.append(f"예산표 계산이 다름: 표{tno} {r}행 「{cells.get((r, q))} × {cells.get((r, u))} = {amt:,}」 → 「{qv * uv:,}」")
    return out


# ------------------------------------------------------------------ 붙임(본문 끝 붙임 줄 ↔ 뒤쪽 [붙임 n] 서식)
# 붙임 서식 제목: 「[붙임 1] 참가 신청서」, 「[붙임] 보호자 동의서」, 교육청 양식의 「[서식 2] 개인정보 수집·이용 동의서」
ATTACH_HEAD = re.compile(r"^\s*[\[［【〔]\s*(붙\s*임|서\s*식)\s*(\d+)?(?:\s*-\s*\d+)?\s*[\]］】〕]\s*(.*?)\s*$")
ATTACH_LINE = re.compile(r"^\s*붙\s?임(?=[\s\d]|$)")
SEPARATE = re.compile(r"별송|별도\s?보냄|따로\s?보냄|별도\s?제출|따로\s?제출")
# 뒤쪽에 실제로 만드는 서식(SKILL C-3 목록). 이 말이 없는 붙임(「발표회 운영 계획」·포스터·사진·견적서)은 따로 있는 파일일 수 있다
FORM_WORD = re.compile(r"신청서|동의서|회신서|명단|명부|서명부|일정표|분담표|산출표|설문|점검표|수칙|유의\s?사항|약도|안건|확인서|계획서|양식|서식|조사서|평가표|기록표|결과\s?보고서|내역|현황|목록|명세|산출")
# 따로 있는 파일로 보이는 것: 사진·포스터·견적서·영상·「5매」·공문·(안) 붙은 계획
FILE_WORD = re.compile(r"사진|포스터|견적서|영상|홍보물|리플릿|팸플릿|\d+\s*매|공문|파일|계획\s*\(안\)|운영\s?계획(?!서)|추진\s?계획(?!서)")


def _attach_name(s):
    """비교용 이름: 공백·꺾쇠·「(안)」·부수 표기를 뺀다."""
    s = re.sub(r"\(\s*(안|수정안)\s*\)", "", s)
    s = re.sub(r"[「」『』\"'“”‘’<>〈〉《》\[\]()（）·ㆍ,]", "", s)
    return NORM.sub("", s)


def attach_headings(paras):
    """뒤쪽 붙임 서식 제목 문단들: [{"pid", "kind": "붙임"|"서식", "n": 번호 또는 None, "name"}] (문서 순서)."""
    out = []
    for p in paras:
        t = p["text"].strip()
        if not t or len(t) > 60:
            continue
        m = ATTACH_HEAD.match(t)
        if m:
            out.append({"pid": p["pid"], "kind": NORM.sub("", m[1]), "n": int(m[2]) if m[2] else None, "name": m[3].strip()})
    return out


def attach_start(paras):
    """붙임 서식이 시작되는 문단(첫 「[붙임 1]」·「[서식 1]」 제목)의 pid. 없으면 None.
    paper.py serve·fit이 「본문 쪽수」만 셀 때 이 문단부터는 붙임으로 본다."""
    hs = attach_headings(paras)
    return hs[0]["pid"] if hs else None


def attach_items(paras):
    """본문 끝 붙임 줄에 적은 붙임 목록: [{"n", "name", "text", "separate"}].
    「붙임  1. ○○ 계획(안) 1부.」 다음 줄 「2. ○○ 1부.  끝.」처럼 이어진 번호 줄까지 읽는다. 붙임 줄이 없으면 []."""
    start = attach_start(paras)
    order = [p["pid"] for p in paras]
    stop = order.index(start) if start else len(paras)
    texts = [p["text"].strip() for p in paras[:stop]]
    at = None
    for i, t in enumerate(texts):
        if ATTACH_LINE.match(t) and not ATTACH_HEAD.match(t):
            at = i                      # 마지막 붙임 줄(본문 앞쪽 표 칸 「붙임」 글보다 끝 쪽을 믿는다)
    if at is None:
        return []
    chunk = [ATTACH_LINE.sub("", texts[at]).strip()]
    j = at + 1
    while not re.search(r"끝\.?\s*$", chunk[-1]) and j < len(texts) and j <= at + 15:
        t = texts[j]
        if not t:
            j += 1
            continue
        if not re.match(r"\d{1,2}\.\s", t):
            break
        chunk.append(t)
        j += 1
    body = "\n".join(chunk)
    body = re.sub(r"\s*끝\.?\s*$", "", body).strip()
    parts = [x for x in re.split(r"(?:^|\n|\s{2,})(?=\d{1,2}\.\s)", body) if x.strip()]
    items = []
    for k, part in enumerate(parts if len(parts) > 1 or re.match(r"\d{1,2}\.\s", body) else [body], 1):
        part = part.strip()
        m = re.match(r"(\d{1,2})\.\s*(.*)$", part, re.S)
        n, rest = (int(m[1]), m[2]) if m else (k, part)
        name = re.sub(r"\s*(각\s*)?\d+\s*부\.?.*$", "", rest, flags=re.S).strip()
        items.append({"n": n, "name": name, "text": part, "separate": bool(SEPARATE.search(part))})
    return items


def attach_report(paras):
    """붙임 줄 ↔ 붙임 서식 제목 대조.
    반환: {"items": 본문 붙임 목록, "headings": 뒤쪽 제목, "start": 첫 제목 pid,
           "warnings": 서로 어긋난 것(lint·verify에 들어감), "hints": 확인만 할 것(서식이 하나도 없음 등)}"""
    items = attach_items(paras)
    heads = attach_headings(paras)
    use = [h for h in heads if h["kind"] == "붙임"] or [h for h in heads if h["kind"] == "서식"]
    made = [x for x in items if not x["separate"]]
    warnings, hints = [], []
    if use and not items:
        if use[0]["kind"] == "붙임":
            warnings.append(f"붙임 서식 {len(use)}개(「[붙임 1] …」)가 있는데 본문 끝에 「붙임  1. ○○ 1부.」 줄이 없습니다")
    elif items and not use:
        if made:
            hints.append(f"본문 끝 붙임 줄에 {len(made)}개가 있는데 뒤쪽에 「[붙임 n] 이름」 서식이 없습니다. "
                         "신청서·동의서·명단 같은 서식이면 「붙임 만들기」대로 같은 파일 뒤쪽에 만드세요(포스터·견적서처럼 따로 내는 파일이면 그대로 둠).")
    elif items and use:
        forms_ = [x for x in made if FORM_WORD.search(x["name"])]
        if len(forms_) != len(use):   # 서식 말로 못 가르면 「따로 있는 파일」 말이 든 줄을 빼 본다
            alt = [x for x in made if not FILE_WORD.search(x["name"])]
            if len(alt) == len(use):
                forms_ = alt
        if len(made) != len(use) and len(items) != len(use) and len(forms_) == len(use):
            # 서식 말이 든 줄 수가 [붙임 n] 수와 같으면 나머지는 따로 있는 파일로 본다(경고 대신 확인만)
            others = [x["name"][:20] for x in made if x not in forms_]
            hints.append(f"붙임 줄의 「{'」·「'.join(others)}」은(는) 따로 있는 파일로 봤습니다(뒤쪽 서식 없음). 서식이면 뒤쪽에 만드세요.")
            made = forms_
        if len(made) != len(use) and len(items) != len(use):
            warnings.append(f"붙임 개수가 맞지 않음: 본문 끝 붙임 줄 {len(made)}개 ↔ 뒤쪽 「[{use[0]['kind']} n]」 제목 {len(use)}개")
        nums = [h["n"] for h in use]
        if len(use) > 1 and nums != list(range(1, len(use) + 1)):
            warnings.append("붙임 서식 제목 번호가 1부터 차례대로가 아님: " + ", ".join(f"[{h['kind']} {h['n'] or ''}]".replace(" ]", "]") for h in use))
        for it, h in zip(made, use):
            a, b = _attach_name(it["name"]), _attach_name(h["name"])
            if a and b and a not in b and b not in a and "○" not in a + b:
                warnings.append(f"붙임 {it['n']} 이름이 다름: 본문 「{it['name'][:30]}」 ↔ 서식 제목 「{h['name'][:30]}」")
    return {"items": items, "headings": heads, "start": heads[0]["pid"] if heads else None,
            "warnings": warnings, "hints": hints}


def body_page_count(total_pages, paras, line_page):
    """고정 쪽수를 견줄 「본문 쪽수」(붙임 서식 쪽은 뺌).
    total_pages: 전체 쪽 수, line_page: {pid: 그 문단이 처음 보이는 쪽(1부터)} — paper.attach_pids·build_view·link가 돌려주는 것.
    붙임 서식이 없거나 붙임 제목이 그려진 쪽을 못 찾으면 total_pages를 그대로 돌려준다.
    첫 [붙임] 제목이 쪽 나눔으로 새 쪽에서 시작하면 그 앞쪽까지, 본문과 같은 쪽에서 시작하면 그 쪽까지를 본문으로 센다."""
    start = attach_start(paras)
    if not start or not line_page:
        return total_pages
    order = {p["pid"]: i for i, p in enumerate(paras)}
    s = order[start]
    after = [(order[k], pg) for k, pg in line_page.items() if k in order and order[k] >= s and pg]
    if not after:
        return total_pages
    first_pg = min(after)[1]
    shares = any(pg == first_pg for k, pg in line_page.items() if k in order and order[k] < s)
    return max(1, min(total_pages, first_pg if shares else first_pg - 1))


def pages_to_line_page(pages):
    """paper.render_hangul 결과(쪽마다 lines에 pid가 붙은 것)를 {pid: 처음 보이는 쪽}으로."""
    lp = {}
    for n, pg in enumerate(pages, 1):
        for l in pg.get("lines", []):
            if l.get("pid"):
                lp.setdefault(l["pid"], n)
    return lp
