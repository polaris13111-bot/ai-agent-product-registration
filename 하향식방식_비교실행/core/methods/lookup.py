# 하향식 방식(그룹 2)의 조회형 변환으로 브랜드·원산지·배송 조건을 코드에 대응시킨다.
# 상품 표와 키·값 분류표를 읽어 대응 결과와 미일치 표시 위치를 반환한다.
# lookup.py
import pandas as pd
import re

# 값을 받아 None·NaN을 빈 문자열로 바꾸고 나머지는 문자열로 반환한다.
def _to_str(x):
    # 1. 빈 값 여부를 구분한 뒤 문자열로 변환한다.
    if x is None: return ""
    if isinstance(x, float) and pd.isna(x): return ""
    return str(x)

# --- [[숫자]] 폭 규칙 유틸 ---
# 분류코드[[6]]처럼 열 끝에 붙은 자리수 지정만 인식한다.
WIDTH_SUFFIX_RE = re.compile(r"\[\[(\d+)\]\]$")

# 열 이름의 [[숫자]] 표시를 읽어 기본 열 이름과 분류코드 자리수를 반환한다.
def _split_width_suffix(colname):
    """
    '분류코드[[6]]' -> ('분류코드', 6)
    '그냥컬럼'      -> ('그냥컬럼', None)
    """
    # 1. 열 끝의 자리수 표시를 찾는다.
    s = _to_str(colname)
    m = WIDTH_SUFFIX_RE.search(s)
    if m:
        base = s[:m.start()]
        width = int(m.group(1))
        return base, width
    return s, None

# 값과 자리수를 받아 숫자 앞을 0으로 채운 문자열을 반환한다.
def _pad_with_zeros(value, width):
    """
    width가 6이면 '1388' → '001388' 만들어줌.
    width가 None 이거나 값이 비어있으면 그대로 반환.
    """
    # 1. 자리수 지정과 빈 값 여부를 먼저 확인한다.
    s = _to_str(value)
    if not width or s == "":
        return s
    # 2. 숫자 부분만 추려 앞에 0을 붙인다.
    digits = re.sub(r"\D", "", s)
    if digits == "":
        return s
    return digits.zfill(width)

# --- 파일명 메타 수용: {mall}_{recipe}_{job}_LOOKUP.* ---
# 조회용 분류표 파일명을 받아 판매처·열 조합·작업 정보를 반환한다.
def parse_lookup_filename(fname: str):
    """
    {mall|COMMON}_{recipe}_{job}_LOOKUP.(csv|xlsx|xls) -> dict
    예: hyundai_i_원산지_LOOKUP.xlsx
    """
    # 1. 확장자를 빼고 LOOKUP 파일명 규칙과 비교한다.
    base = re.sub(r"\.(csv|xlsx|xls)$", "", _to_str(fname), flags=re.IGNORECASE)
    # 판매처·입력 열 조합·작업명과 LOOKUP 꼬리표를 추출하는 파일명 규칙이다.
    m = re.match(r"^(COMMON|[A-Za-z0-9]+)_(a|ad|i|[a-z]+)_(.+)_LOOKUP$", base, re.IGNORECASE)
    if not m:
        return {"mall": "COMMON", "recipe": "a", "job": "작업", "method": "LOOKUP"}
    mall, recipe, job = m.groups()
    return {"mall": mall, "recipe": recipe, "job": job, "method": "LOOKUP"}

# 브랜드 문자열을 받아 법인 표기와 중복 공백을 정리한 이름을 반환한다.
def normalize_brand(s):
    # 1. 법인 표기를 제거하고 공백을 합친다.
    s = _to_str(s)
    s = s.replace("(주)", "").replace("㈜","")
    return re.sub(r"\s+", " ", s).strip()

# 영문 원산지 표기를 한글 국가명으로 바꾸며 먼저 일치한 규칙을 사용한다.
_EN_COUNTRY_MAP = [
    (re.compile(r"(?i)\bSOUTH\s*KOREA\b"), "한국"),
    (re.compile(r"(?i)\bKOREA\b"),          "한국"),
    (re.compile(r"(?i)\bCHINA\b"),          "중국"),
    (re.compile(r"(?i)\bJAPAN\b"),          "일본"),
    (re.compile(r"(?i)\bU\.?S\.?A\.?\b"),   "미국"),
    (re.compile(r"(?i)\bUNITED\s*STATES\b"),"미국"),
    (re.compile(r"(?i)\bFRANCE\b"),         "프랑스"),
    (re.compile(r"(?i)\bITALY\b"),          "이탈리아"),
    (re.compile(r"(?i)\bGERMANY\b"),        "독일"),
    (re.compile(r"(?i)\bVIETNAM\b"),        "베트남"),
    (re.compile(r"(?i)\bINDIA\b"),          "인도"),
    (re.compile(r"(?i)\bTAIWAN\b"),         "대만"),
    (re.compile(r"(?i)\bTHAILAND\b"),       "태국"),
    (re.compile(r"(?i)\bINDONESIA\b"),      "인도네시아"),
    (re.compile(r"(?i)\bSPAIN\b"),          "스페인"),
    (re.compile(r"(?i)\bAUSTRALIA\b"),      "호주"),
    (re.compile(r"(?i)\bCANADA\b"),         "캐나다"),
]

# 긴 한국어 별칭부터 바꾸어 짧은 표현의 부분 일치 영향을 줄인다.
_KR_COUNTRY_MAP = [
    # 한국 동의어 (긴 것 먼저)
    ("대한민국산", "한국"),
    ("대한민국",   "한국"),
    ("한국산",     "한국"),
    ("국내산",     "한국"),
    ("국내제조",   "한국"),
    ("국산",       "한국"),
    ("남한",       "한국"),
    ("코리아",     "한국"),
    ("국내",       "한국"),
    # 기타 국가 동의어
    ("중화인민공화국", "중국"),
    ("미합중국",       "미국"),
    ("일본국",         "일본"),
]

# 원산지 문자열을 받아 국가명 표기를 통일한 한글 이름을 반환한다.
def normalize_country(s):
    # 1. 구분자로 나열된 원산지는 앞쪽 값을 사용한다.
    s = _to_str(s).strip()

    # 구분자가 있으면 첫 번째 값만 사용
    for sep in (",", "/", "·", "｜"):
        if sep in s:
            s = s.split(sep)[0].strip()

    # 영문 국가명 → 한글 (제거 전에 먼저 변환)
    # 2. 영문 국가명을 한글로 바꾼 뒤 남은 영문을 제거한다.
    for pat, repl in _EN_COUNTRY_MAP:
        if pat.search(s):
            s = repl
            break

    # 나머지 영문 제거
    s = re.sub(r"[A-Za-z]", "", s)

    # 한국어 동의어 정규화
    # 3. 한국어 별칭과 끝의 산·제 표현을 정리한다.
    for src, dst in _KR_COUNTRY_MAP:
        if src in s:
            s = s.replace(src, dst)

    # '산' / '제' 접미사 제거 (중국산 → 중국, 독일제 → 독일)
    s = re.sub(r"(산|제)$", "", s.strip())

    s = s.replace(" ", "").strip()
    return s if s else ""

# 조회용 분류표를 받아 검색할 열과 결과값 열의 이름을 반환한다.
def detect_key_value_cols(map_df):
    # 1. 영문·한글 열 이름을 우선하고 없으면 앞쪽 열을 쓴다.
    cols = list(map_df.columns)
    low = [str(c).lower() for c in cols]
    # eng
    # 2. 열 이름이 없으면 앞의 두 열을 검색 키와 값으로 사용한다.
    if "key" in low and "value" in low:
        return cols[low.index("key")], cols[low.index("value")]
    # kor
    if "키워드" in cols and "코드" in cols:
        return "키워드", "코드"
    # fallback first two columns
    if len(cols) >= 2:
        return cols[0], cols[1]
    return cols[0], cols[0]

# 상품 표와 조회용 분류표를 받아 대응 결과 표와 미일치 셀 목록을 반환한다.
def apply_lookup(df, map_df, job_name, recipe, mode_hint=None):
    # 1. 검색 키·결과값·추가 출력 열을 구분한다.
    key_col, val_col = detect_key_value_cols(map_df)
    keys = map_df[key_col].astype(str).fillna("")
    vals = map_df[val_col].astype(str).fillna("")
    extra_cols = [c for c in map_df.columns if c not in [key_col, val_col]]

    # extra 컬럼 헤더에서 [[숫자]] 규칙 파싱
    # 2. 부가 출력 열의 자리수 규칙을 추출한다.
    extra_specs = {}
    for c in extra_cols:
        base, width = _split_width_suffix(c)
        extra_specs[c] = (base, width)

    out_key = []
    out_val = []
    red = []

    # 규칙 보강:
    # - 배송비류: transform이 만든 '가공_배송요약' 사용
    # - 원산지: recipe == 'i' 이면 무조건 I열 원산지 우선
    # - 브랜드/운영사: B → C 우선
    # 3. 작업명·입력 열 조합으로 배송비·원산지·브랜드의 조회 기준을 고른다.
    is_shipping = (recipe.lower().replace("+","") == "mn") or ("배송비" in job_name)
    is_origin = ("원산지" in job_name) or (recipe.lower() == "i")

    # source columns
    bcol = 1  # B
    ccol = 2  # C
    icol = 8  # I

    # build a map dict
    # 4. 검색 키별 결과와 부가 값을 사전으로 준비한다.
    kv = {str(keys.iloc[i]).strip(): vals.iloc[i] for i in range(len(map_df))}
    # extras mapping by key (원래 컬럼 이름 기준)
    extra_maps = {}
    for c in extra_cols:
        extra_maps[c] = {str(keys.iloc[i]).strip(): map_df[c].iloc[i] for i in range(len(map_df))}

    # prepare extra outputs (출력 컬럼 이름은 [[숫자]] 제거한 base 사용)
    extra_out = {}
    for c in extra_cols:
        base, width = extra_specs[c]
        extra_out[f"{job_name}_{base}"] = []

    # 5. 상품마다 해당 조회 기준에 맞는 검색 키를 만든다.
    for i in range(len(df)):
        k = ""
        if is_shipping:
            # use precomputed summary if exists else build from M/N (columns 12,13)
            if "가공_배송요약" in df.columns:
                k = _to_str(df.loc[i, "가공_배송요약"])
            else:
                m = _to_str(df.iloc[i,12] if df.shape[1] > 12 else "")
                n = _to_str(df.iloc[i,13] if df.shape[1] > 13 else "")
                # 배송비는 숫자만 남겨 M^N 형태의 키로 합친다.
                m = re.sub(r"[^0-9]", "", m)
                n = re.sub(r"[^0-9]", "", n)
                k = f"{m}^{n}"
        elif is_origin:
            # 원산지 작업은 I열을 국가명 정규화 함수에 전달한다.
            k = normalize_country(df.iloc[i, icol] if df.shape[1] > icol else "")
        else:
            # brand first then operator
            # 브랜드가 비어 있으면 운영사 값을 대신 사용한다.
            brand = normalize_brand(df.iloc[i, bcol] if df.shape[1] > bcol else "")
            oper  = normalize_brand(df.iloc[i, ccol] if df.shape[1] > ccol else "")
            k = brand if brand else oper

        # 6. 일치한 결과를 누적하고 값이 없으면 확인할 셀을 기록한다.
        v = kv.get(k, "")
        out_key.append(k)
        out_val.append(v)
        if v == "" or str(v).lower() == "nan":
            red.append((i, f"{job_name}_key"))
            red.append((i, f"{job_name}_value"))

        # extras (폭 규칙 적용)
        # 7. 부가 열에는 각 열의 자리수 규칙을 적용한다.
        for c in extra_cols:
            base, width = extra_specs[c]
            raw = extra_maps[c].get(k, "")
            val = _pad_with_zeros(raw, width)
            extra_out[f"{job_name}_{base}"].append(val)

    # 8. 검색 키·결과값·부가 값을 하나의 표로 반환한다.
    out_df = pd.DataFrame({f"{job_name}_key": out_key, f"{job_name}_value": out_val})
    for c in extra_cols:
        base, width = extra_specs[c]
        out_df[f"{job_name}_{base}"] = extra_out[f"{job_name}_{base}"]
    return out_df, red
