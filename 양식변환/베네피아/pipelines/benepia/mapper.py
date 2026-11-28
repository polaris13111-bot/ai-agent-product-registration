# 베네피아 양식 변환 모듈에서 상품 한 행의 65개 등록 값을 구성한다.
# 분류 결과·원본 상품·가격 열 설정을 읽어 양식 순서의 값 목록과 표시 정보를 반환한다.
from __future__ import annotations
import re
from datetime import date
from typing import Any, Dict, List, Tuple
from openpyxl.utils.cell import column_index_from_string
from .headers import HEADERS

# 등록 양식의 반품 안내 열에 넣는 공통 문구이다.
REFUND_TEXT = (
    "*반품안내\n"
    "반품시 반드시 판매자에게 문의요청 바랍니다.\n"
    "※고객님의 반품시 환불이 불가능 할 수 있음을 알려드립니다"
)


# ── 유틸 ──────────────────────────────────────────────────────────────────────

# 셀 값을 받아 None·문자열 nan을 빈 값으로 바꾼 문자열을 반환한다.
def _s(x) -> str:
    # 1. 문자열로 변환한 뒤 결측 표현을 제거한다.
    if x is None:
        return ""
    s = str(x).strip()
    return "" if s.lower() == "nan" else s


# 가격 값을 받아 단위·쉼표를 제외한 정수 또는 실수로 반환하며 실패하면 None을 쓴다.
def _n(x):
    """숫자 추출 (쉼표 포함 문자열 → int/float, 실패 시 None)"""
    # 1. 숫자·소수점·부호만 남긴다.
    # 가격 문자열에서 숫자·소수점·음수 부호만 남긴다.
    s = re.sub(r"[^0-9.\-]", "", str(x) if x is not None else "")
    if s in {"", "-", "."}:
        return None
    try:
        f = float(s)
        return int(f) if f.is_integer() else f
    except Exception:
        return None


# 원본 표·엑셀 행번호·열 위치를 받아 셀 값 또는 None을 반환한다.
def _get_orig(df_orig, orig_row: int, col_idx: int):
    """원본엑셀(header=1 로드) 에서 orig_row(엑셀 1-based 행) 의 col_idx(0-based) 값 반환.
    원본엑셀 구조: 행0=몰그룹, 행1=헤더, 행2~=데이터
    → pandas header=1 로드 시 iloc[0] == 엑셀 행2 == 원본행 3
    → iloc[orig_row - 3]
    """
    # 1. 헤더 두 행을 고려해 원본 행번호에서 3을 뺀 위치를 읽는다.
    try:
        return df_orig.iloc[orig_row - 3].iloc[col_idx]
    except Exception:
        return None


# 원본 표·행번호·열 문자를 받아 해당 셀 값 또는 None을 반환한다.
def _get_orig_by_letter(df_orig, orig_row: int, letter: str):
    """열 알파벳(예: 'DA')으로 원본엑셀 값 반환"""
    # 1. 열 문자를 0부터 시작하는 위치로 변환한다.
    if not letter:
        return None
    try:
        idx = column_index_from_string(letter.upper()) - 1
        return df_orig.iloc[orig_row - 3].iloc[idx]
    except Exception:
        return None


# 주소 또는 경로 문자열을 받아 마지막 파일명 부분을 반환한다.
def _extract_filename(url: str) -> str:
    """URL 또는 파일경로에서 파일명만 추출.
    예) https://.../a/b/c.jpg  →  c.jpg
    """
    # 1. 빈 값과 끝의 슬래시를 정리한다.
    s = _s(url)
    if not s:
        return ""
    return s.rstrip("/").split("/")[-1]


# 상세설명 문자열의 src 속성에서 중복 없는 이미지 파일명 목록을 반환한다.
def _extract_img_filenames(html: str) -> List[str]:
    """HTML 문자열에서 <img src="..."> URL 추출 → 파일명 리스트 (중복 제거)"""
    # 1. src 속성의 주소를 추출한다.
    s = _s(html)
    if not s:
        return []
    # src 속성의 따옴표 안 주소를 찾으며 파일명은 입력 순서대로 중복 제거한다.
    srcs = re.findall(r'src=["\']([^"\']+)["\']', s, re.IGNORECASE)
    filenames, seen = [], set()
    for src in srcs:
        fname = _extract_filename(src)
        if fname and fname not in seen:
            seen.add(fname)
            filenames.append(fname)
    return filenames


# 첫 옵션 문자열을 받아 구분자로 나누고 괄호 설명을 뺀 옵션값 목록을 반환한다.
def _parse_opt1_vals(text: str) -> List[str]:
    """옵션1 파싱: 쉼표 또는 파이프 구분 → 리스트.
    괄호 안 내용(예: 무광) 제거.
    """
    # 1. 빈 값과 옵션 없음 표기를 확인한다.
    s = _s(text)
    if not s or s.upper() == "X":
        return []
    # 2. 파이프가 있으면 파이프로, 없으면 쉼표로 옵션을 나눈다.
    sep = "|" if "|" in s else ","
    cleaned = []
    for it in s.split(sep):
        # 반각·전각 괄호 안 설명을 제외하고 옵션값만 남긴다.
        it = re.sub(r"\(.*?\)", "", it).strip()
        it = re.sub(r"（.*?）", "", it).strip()
        if it:
            cleaned.append(it)
    return cleaned


# 완조립 옵션 문자열을 받아 선택값 목록과 추가 가격 목록을 반환한다.
def _parse_opt2(text: str) -> Tuple[List[str], List[int]]:
    """옵션2 파싱: '완조립배송 : 40,000원' 형태 처리.
    반환: (옵션값 리스트, 원가/판매가 리스트)
    예) → (['선택안함', '완조립'], [0, 40000])
    """
    # 1. 완조립 표현이 있을 때만 가격을 추출한다.
    s = _s(text)
    if not s or s.upper() == "X" or "완조립" not in s:
        return [], []
    # 2. 원 앞의 숫자와 쉼표를 추출해 완조립 추가 가격을 만든다.
    price_match = re.search(r"([\d,]+)\s*원", s)
    price = 0
    if price_match:
        try:
            price = int(price_match.group(1).replace(",", ""))
        except Exception:
            price = 0
    return ["선택안함", "완조립"], [0, price]


# ── 옵션 처리 ─────────────────────────────────────────────────────────────────

# 분류 결과·원본 상품 행을 읽어 등록 양식의 옵션 관련 값 목록을 직접 채운다.
def _process_options(values: list, cls_row, df_orig, orig_row):
    """분류엑셀 옵션유무[공통] 기준으로 values[52~57] 채움."""
    # 1. 옵션 없음 여부와 유효한 원본 행번호를 확인한다.
    opt_flag = _s(cls_row.get("옵션유무[공통]", "")).upper()
    if opt_flag == "X" or orig_row is None:
        return  # 옵션 없음

    # 2. 원본의 첫 옵션과 완조립 옵션을 각각 해석한다.
    opt1_raw = _s(_get_orig(df_orig, orig_row, 9))   # col9: 옵션1
    opt2_raw = _s(_get_orig(df_orig, orig_row, 10))  # col10: 옵션2/규격

    opt1_vals = _parse_opt1_vals(opt1_raw)
    opt2_vals, opt2_prices = _parse_opt2(opt2_raw)

    if not opt1_vals and not opt2_vals:
        return

    # 3. 옵션종류 01은 조합형이며 값·추가 가격·재고를 같은 순서로 맞춘다.
    values[55] = "01"  # [56] 옵션종류: 조합형

    names, val_rows, cost_rows, sale_rows, stock_rows = [], [], [], [], []

    # 4. 첫 옵션은 색상으로, 완조립 옵션은 조립여부로 이름을 부여한다.
    if opt1_vals:
        n = len(opt1_vals)
        names.append("색상")
        val_rows.append("|".join(opt1_vals))
        cost_rows.append("|".join(["0"] * n))
        sale_rows.append("|".join(["0"] * n))
        stock_rows.append("|".join(["99"] * n))

    if opt2_vals:
        names.append("조립여부")
        val_rows.append("|".join(opt2_vals))
        cost_rows.append("|".join(str(p) for p in opt2_prices))
        sale_rows.append("|".join(str(p) for p in opt2_prices))
        stock_rows.append("|".join(["99"] * len(opt2_vals)))

    # 5. 옵션 종류별 줄바꿈과 옵션값 사이의 파이프 구분을 사용한다.
    values[56] = "\n".join(names)      # [57] 옵션명
    values[57] = "\n".join(val_rows)   # [58] 옵션값
    values[58] = "\n".join(cost_rows)  # [59] 원가옵션가격
    values[59] = "\n".join(sale_rows)  # [60] 판매옵션가격
    values[60] = "\n".join(stock_rows) # [61] 옵션재고수량


# ── 메인 매핑 ─────────────────────────────────────────────────────────────────

# 분류 결과 한 행·원본 표·가격 설정을 받아 65열 등록 값과 표시 정보를 반환한다.
def build_row_values(cls_row, df_orig, env: Dict[str, Any]) -> Tuple[list, dict]:
    """분류엑셀 1행 + 원본엑셀 DataFrame → 베네피아 65열 값 리스트 반환."""
    # 1. 헤더 수에 맞는 빈 값과 확인 표시 목록을 준비한다.
    values = [""] * len(HEADERS)
    meta = {"force_red_cols": set()}

    # 분류 결과 한 행에서 열 이름에 해당하는 값 또는 빈 문자열을 반환한다.
    def get_cls(key):
        # 1. 분류 결과의 해당 열을 조회한다.
        return cls_row.get(key, "")

    # 원본행 파싱
    # 2. 분류 결과의 원본행을 읽어 원본 상품 조회 위치를 정한다.
    try:
        orig_row = int(cls_row.get("원본행")) if cls_row.get("원본행") not in (None, "") else None
    except Exception:
        orig_row = None

    # 현재 상품의 원본 행에서 숫자 열 위치에 해당하는 셀 값 또는 None을 반환한다.
    def oc(col_idx):
        """원본엑셀 고정 인덱스 접근"""
        # 1. 원본 행번호가 있을 때만 조회한다.
        return _get_orig(df_orig, orig_row, col_idx) if orig_row else None

    # 현재 상품의 원본 행에서 열 문자에 해당하는 셀 값 또는 None을 반환한다.
    def ol(letter):
        """원본엑셀 열 알파벳 접근"""
        # 1. 원본 행번호가 있을 때만 열 문자 조회를 사용한다.
        return _get_orig_by_letter(df_orig, orig_row, letter) if orig_row else None

    # ── [01] 버전 → 비워둠 ──────────────────────────────────
    # values[0] = ""

    # ── [02] ID ─────────────────────────────────────────────
    # 3. 식별·노출·분류·상품종류를 채운다. 지움 표시는 공개본에서 제거된 값이다.
    values[1] = "<지움>"

    # ── [03] 노출 디바이스 ───────────────────────────────────
    values[2] = "0"

    # ── [04] 카테고리 ────────────────────────────────────────
    values[3] = _s(get_cls("표준카테고리_표준카테고리"))

    # ── [05] 상품종류 ────────────────────────────────────────
    values[4] = "1"

    # ── [06~15] 화끈딜 → 비워둠 ─────────────────────────────

    # ── [16] 상품명 : 원본엑셀 col3 제품명 ───────────────────
    # 4. 상품명·제조사·모델명·원산지를 원본 열에서 가져온다.
    values[15] = _s(oc(3))

    # ── [17] 제조사 : 원본엑셀 col7 ──────────────────────────
    values[16] = _s(oc(7))

    # ── [18] 브랜드 ID → 비워둠 ─────────────────────────────

    # ── [19] 모델명 : 원본엑셀 col4 ──────────────────────────
    values[18] = _s(oc(4))

    # ── [20] 원산지 : 원본엑셀 col8 ──────────────────────────
    values[19] = _s(oc(8))

    # ── [21] 상세 원산지명 → 비워둠 ─────────────────────────

    # ── [22] 원가 : 환경설정 열 ──────────────────────────────
    # 5. 원가·소비자가격·판매가격은 환경설정에 지정한 열에서 읽는다.
    col_cost = env.get("col_cost", "")
    if col_cost:
        n = _n(ol(col_cost))
        values[21] = "" if n is None else n

    # ── [23] 소비자가격 : 환경설정 열 ────────────────────────
    col_consumer = env.get("col_consumer", "S")
    if col_consumer:
        n = _n(ol(col_consumer))
        values[22] = "" if n is None else n

    # ── [24] 판매가격 : 환경설정 열 ──────────────────────────
    col_price = env.get("col_price", "")
    if col_price:
        n = _n(ol(col_price))
        values[23] = "" if n is None else n

    # ── [25] 과세기준 ────────────────────────────────────────
    # 6. 과세·재고·매출유형·담당MD와 판매기간 기본값을 채운다.
    values[24] = "1"

    # ── [26] 재고수량 ────────────────────────────────────────
    values[25] = "999"

    # ── [27] 매출유형 ────────────────────────────────────────
    values[26] = "1"

    # ── [28] 담당MD : 분류엑셀 MD_MD코드 ─────────────────────
    values[27] = _s(get_cls("MD_MD코드"))

    # ── [29] 상품판매 시작일 : 실행 당일 ─────────────────────
    values[28] = date.today().strftime("%Y-%m-%d")

    # ── [30] 상품판매 종료일 ─────────────────────────────────
    values[29] = "2040-12-31"

    # ── [31] 검색허용여부 ────────────────────────────────────
    values[30] = "Y"

    # ── [32] 검색키워드 : 분류엑셀 LLM 키워드 → 파이프, 최대 5개
    # 7. AI 검색키워드를 쉼표로 나누어 최대 다섯 개를 파이프로 연결한다.
    kw_raw = _s(get_cls("검색키워드[LLM]"))
    if kw_raw:
        kws = [k.strip() for k in kw_raw.split(",") if k.strip()]
        values[31] = "|".join(kws[:5])

    # ── [33~37] 구매 제한 → 비워둠 ──────────────────────────

    # ── [38] 주문신청방식 ────────────────────────────────────
    # 8. 주문·배송 기본 설정과 추가배송비를 채운다.
    values[37] = "Y"

    # ── [39] 배송구분 ────────────────────────────────────────
    values[38] = "1"

    # ── [40~41] 배송국가/기간 → 비워둠 ──────────────────────

    # ── [42] 배송가능지역 ────────────────────────────────────
    values[41] = "01"

    # ── [43] 배송방법 ────────────────────────────────────────
    values[42] = "1"

    # ── [44] 배송비 설정 ─────────────────────────────────────
    values[43] = "01"

    # ── [45] 배송비 ──────────────────────────────────────────
    values[44] = "0"

    # ── [46] 도서산간 추가배송비 : 분류엑셀 가공_제주도선료_std
    jejudo_n = _n(_s(get_cls("가공_제주도선료_std")))
    values[45] = "" if jejudo_n is None else jejudo_n

    # ── [47] 제주 추가배송비 : 동일 ──────────────────────────
    values[46] = values[45]

    # ── [48] 반품배송비 : 가공_왕복배송비_std, "반품불가" 포함 시 100000
    # 9. 반품불가 표기가 있으면 지정 금액을 쓰고 그 외에는 숫자 배송비를 사용한다.
    refund_raw = _s(get_cls("가공_왕복배송비_std"))
    if "반품불가" in refund_raw:
        values[47] = "100000"
    else:
        refund_n = _n(refund_raw)
        values[47] = "" if refund_n is None else refund_n

    # ── [49] 반품 안내 ───────────────────────────────────────
    values[48] = REFUND_TEXT

    # ── [50] 상품 기본 이미지 : 원본 col14 대표 URL → 파일명 ─
    # 10. 대표 이미지와 상세 이미지에서 업로드에 쓸 파일명을 추출한다.
    img_main = _extract_filename(_s(oc(14)))
    values[49] = img_main

    # ── [51] 모바일 Main 이미지 : [50]과 동일 ───────────────
    values[50] = img_main

    # ── [52] 웹 상품상세 : 원본 col17 상세 HTML → img 파일명들
    detail_files = _extract_img_filenames(_s(oc(17)))
    values[51] = "\n".join(detail_files)

    # ── [53] 모바일 상품상세 : [52]와 동일 ───────────────────
    values[52] = values[51]

    # ── [54] 상품정보제공고시 : 분류엑셀 정보고시코드 ──────────
    # 11. 정보고시 코드와 열두 개 항목의 기본 안내를 채운다.
    values[53] = _s(get_cls("정보고시코드_정보고시코드"))

    # ── [55] 고시 항목 : 12개 고정 ───────────────────────────
    values[54] = "\n".join(f"{i}|상세페이지 참조" for i in range(1, 13))

    # ── [56~61] 옵션 처리 ────────────────────────────────────
    # 12. 옵션 변환을 호출하고 완성된 등록 행을 반환한다.
    _process_options(values, cls_row, df_orig, orig_row)

    # ── [62~64] 농식품 바우처 → 비워둠 ──────────────────────

    # ── [65] 에러메시지 → 비워둠 ────────────────────────────

    return values, meta
