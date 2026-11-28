# 비즈마켓 양식 변환 모듈에서 상품 한 행의 등록 값을 구성한다.
# 분류 결과·원본 상품·가격 열 설정을 읽어 HEADERS 순서의 값 목록과 표시 정보를 반환한다.
from __future__ import annotations
import re
import pandas as pd
from .headers import HEADERS

# 셀 값을 받아 None이면 빈 문자열, 나머지는 앞뒤 공백을 뺀 문자열로 반환한다.
def _as_str(x):
    # 1. 결측값을 먼저 구분한다.
    return "" if x is None else str(x).strip()

# 상세설명 HTML을 받아 지정된 태그만 제거한 문자열을 반환한다.
def _sanitize_html(html: str) -> str:
    """상세설명 HTML을 안전하게 정제 (WAF 차단 방지)
    - <center> : 닫히지 않으면 파서 무한루프 / WAF 차단 유발
    - <script>, <iframe>, <object>, <applet> : XSS 의심 → WAF 즉시 차단
    - 큰따옴표(")는 img src="" 등 레거시 서버 호환을 위해 보존
    """
    # 1. 빈 설명을 처리하고 삭제 대상 태그를 찾는다.
    if not html:
        return ""
    s = str(html)
    # 위험 태그 제거 (여는 태그 + 닫는 태그 모두, 대소문자 무시)
    # 태그 이름만 보고 제거하므로 일반적인 HTML 전체 검증을 수행하는 함수는 아니다.
    s = re.sub(r'</?(?:center|script|iframe|object|applet)\s*[^>]*>', '', s, flags=re.IGNORECASE)
    return s.strip()

# 원본 표와 엑셀 행번호를 받아 해당 위치의 상품 행 또는 None을 반환한다.
def _get_src_row(df_orig_h: "pd.DataFrame", excel_row: int):
    # 1. 행번호에서 2·3을 뺀 위치를 차례로 확인한다.
    for off in (2, 3):
        idx = excel_row - off
        if 0 <= idx < len(df_orig_h):
            return df_orig_h.iloc[idx]
    return None

# 상품 행과 헤더·열 위치 후보를 받아 처음 찾은 비어 있지 않은 값을 반환한다.
def pick_by_header_or_letter(df_row: "pd.Series", df_hdr: "pd.DataFrame", *, headers: list[str] = None, letter: str|None = None, fallback_col: int|None=None):
    # 1. 헤더 이름으로 먼저 찾고 열 문자·숫자 위치를 보조 기준으로 쓴다.
    if headers:
        for h in headers:
            if h in df_hdr.columns:
                v = df_row.get(h, "")
                if str(v) != "nan":
                    s = _as_str(v)
                    if s != "":
                        return s
    # 2. 이름으로 못 찾으면 열 문자, 그다음 1부터 시작하는 열 번호를 확인한다.
    if letter:
        import string
        letters = list(string.ascii_uppercase)
        try:
            col_idx = letters.index(letter.upper())
            if col_idx < len(df_row):
                return _as_str(df_row.iloc[col_idx])
        except Exception:
            pass
    if fallback_col is not None:
        i = fallback_col - 1
        if 0 <= i < len(df_row):
            return _as_str(df_row.iloc[i])
    return ""

# 엑셀 열 문자를 받아 0부터 시작하는 열 위치로 반환한다.
def _excel_col_to_idx(col: str) -> int:
    """엑셀 열 문자 → 0-based 인덱스.  A→0, Z→25, AA→26, AP→41"""
    # 1. A~Z 자릿값을 26진수 방식으로 누적한다.
    idx = 0
    # 2. 두 글자 이상의 열 문자도 자릿값을 누적해 변환한다.
    for c in col.upper():
        idx = idx * 26 + (ord(c) - ord('A') + 1)
    return idx - 1

# 상품 행과 가격 열 설정을 받아 지정한 열의 문자열 값을 반환한다.
def _get_price_by_setting(df_row: "pd.Series", df_hdr: "pd.DataFrame", settings: dict, key: str):
    # 1. 설정이 헤더 이름인지 열 문자인지 구분한다.
    val = settings.get(key, "").strip()
    if not val:
        return ""
    # 2. 설정과 같은 헤더를 우선하고 영문 열 문자이면 위치로 읽는다.
    if val in df_hdr.columns:
        return _as_str(df_row.get(val, ""))
    if re.fullmatch(r"[A-Za-z]{1,3}", val):
        try:
            col_idx = _excel_col_to_idx(val)
            if col_idx < len(df_row):
                return _as_str(df_row.iloc[col_idx])
        except Exception:
            pass
    return ""

# 분류 결과 한 행·원본 표·설정을 받아 비즈마켓 등록 양식의 값 목록과 표시 정보를 반환한다.
def build_row_values(cls_row: "pd.Series", df_orig_h: "pd.DataFrame", settings: dict) -> tuple[list, dict]:
    # 1. 원본행으로 상품을 찾아 출력 열 수만큼 빈 값을 준비한다.
    excel_row = int(float(str(cls_row.get("원본행","0")).strip() or "0"))
    src = _get_src_row(df_orig_h, excel_row)
    meta = {"flags": []}
    out = [""] * len(HEADERS)

    # 현재 원본 행에서 헤더·열 문자·숫자 위치로 찾은 값을 반환한다.
    def get_src(headers=None, letter=None, col=None):
        # 1. 원본 행이 없으면 빈 문자열을 반환한다.
        return pick_by_header_or_letter(src, df_orig_h, headers=headers, letter=letter, fallback_col=col) if src is not None else ""

    # 2. 상품명·분류코드·관리코드·이미지·브랜드를 지정 열 순서에 배치한다.
    out[0] = get_src(headers=["상품명","제품명"], col=4)                                     # A
    out[1] = _as_str(cls_row.get("카테고리_분류코드",""))                                   # B
    out[2] = get_src(headers=["업체상품관리코드","상품관리코드"])                           # C
    out[3] = get_src(headers=["상품이미지URL","이미지","이미지URL"], col=15)               # D
    out[4] = get_src(headers=["브랜드","브랜드명"], col=2)                                  # E

    # 3. 재고가 없으면 99를 사용하고 시장가격은 공란으로 둔다.
    stk = get_src(headers=["재고수량","재고"])
    out[5] = stk if stk else "99"                                                          # F

    out[6] = ""  # 시장가격: 요구사항에 따라 항상 공란으로 둠

    # 4. 가격은 설정한 원본 열을 우선하고 없으면 판매가격·공급가격 헤더를 찾는다.
    out[7] = _get_price_by_setting(src, df_orig_h, settings, "col_sale_price") or get_src(headers=["판매가격","판매가"]) # H
    out[8] = _get_price_by_setting(src, df_orig_h, settings, "col_supply_price") or get_src(headers=["공급가격","공급가"]) # I

    out[9]  = get_src(headers=["제조사","제조사명"], col=8)                                # J
    out[10] = get_src(headers=["생산지","생산지명","원산지"], col=9)                        # K

    # 5. 배송방법·배송비·과세·상품상태는 원본값 또는 정해진 기본 코드를 쓴다.
    out[11] = get_src(headers=["배송방법"]) or "101"                                        # L
    out[12] = get_src(headers=["배송비"]) or "0"                                            # M
    out[13] = get_src(headers=["과/면세구분","과세구분","부가세"]) or "1"                   # N
    out[14] = get_src(headers=["상품상태"]) or "100"                                        # O

    # 6. 옵션 유무 O를 옵션타입 100에 대응시키고 유형과 값을 |로 합친다.
    opt_flag = _as_str(cls_row.get("옵션유무[공통]","")).upper()
    out[15] = "100" if opt_flag == "O" else "000"                                          # P

    opt_type = _as_str(cls_row.get("옵션유형[LLM]",""))
    opt_vals = _as_str(cls_row.get("옵션[공통]",""))
    out[16] = (opt_type + "|" + opt_vals).strip("|")                                       # Q

    out[17] = ""                                                                            # R

    # 7. 상세설명의 지정 태그를 제거하고 최소 수량·주문 단위를 채운다.
    raw_desc = get_src(headers=["상품설명","상세설명","상세페이지","상품상세"], letter="R")
    out[18] = _sanitize_html(raw_desc)                                                      # S
    out[19] = get_src(headers=["최소구매수량"]) or "1"                                      # T
    out[20] = get_src(headers=["주문수량단위"]) or "1"                                      # U
    out[21] = get_src(headers=["상품 제안서 / 견적서 설명","제안서설명","견적서설명"])        # V

    # 8. 분류 에이전트의 정보고시 코드를 옮기고 나머지 고시 항목은 기본 안내로 채운다.
    out[22] = _as_str(cls_row.get("정보고시_정보고시 코드",""))                              # W

    for i in range(23, len(HEADERS)):                                                       # X~AM
        out[i] = "상세페이지 참조"

    return out, meta
