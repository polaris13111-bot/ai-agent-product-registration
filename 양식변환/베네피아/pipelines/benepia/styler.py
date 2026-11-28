# 베네피아 양식 변환 모듈에서 필수 값 누락을 엑셀 색상으로 표시한다.
# 결과 시트의 한 행과 표시 정보를 읽어 확인이 필요한 셀의 배경을 바꾼다.
from __future__ import annotations
from openpyxl.styles import PatternFill
from openpyxl.worksheet.worksheet import Worksheet

# 연빨강은 확인이 필요한 필수 셀에 사용하는 배경색이다.
FILL_RED    = PatternFill(start_color="FFE5E5", end_color="FFE5E5", fill_type="solid")
FILL_YELLOW = PatternFill(start_color="FFF9CC", end_color="FFF9CC", fill_type="solid")

# 필수 열 (1-based): 비어있으면 연빨강
# 여기 적은 번호는 1부터 시작하는 베네피아 등록 양식 열 위치이다.
REQUIRED_RED = {
    2,   # ID
    3,   # 노출 디바이스
    4,   # 카테고리
    5,   # 상품종류
    16,  # 상품명
    17,  # 제조사
    20,  # 원산지
    22,  # 원가
    23,  # 소비자가격
    24,  # 판매가격
    25,  # 과세기준
    27,  # 매출유형
    28,  # 담당MD
    29,  # 상품판매 시작일
    30,  # 상품판매 종료일
    31,  # 검색허용여부
    38,  # 주문신청방식
    39,  # 배송구분
    42,  # 배송가능지역
    43,  # 배송방법
    44,  # 배송비 설정
    45,  # 배송비
    48,  # 반품배송비
    49,  # 반품 안내
    50,  # 상품 기본 이미지
    51,  # 모바일 Main 이미지
    52,  # 웹 상품상세
    54,  # 상품정보제공고시
    55,  # 상품정보제공고시 항목
}


# 셀 값을 받아 이 모듈의 빈 값 기준에 해당하는지 참·거짓으로 반환한다.
def _is_blank(v) -> bool:
    # 1. None과 공백 문자열을 빈 값으로 판단한다.
    if v is None:
        return True
    return str(v).strip() == ""


# 결과 시트·행번호·표시 정보를 받아 필수 빈 셀과 지정 셀을 붉게 표시한다.
def style_row(ws: Worksheet, row_idx: int, meta: dict | None = None):
    # 1. 별도 표시할 열 번호와 기본 필수 열을 준비한다.
    meta = meta or {}
    force_red = set(meta.get("force_red_cols", []))

    # 2. 필수 열의 값과 강제 표시 여부를 확인해 배경을 적용한다.
    for col in REQUIRED_RED:
        cell = ws.cell(row=row_idx, column=col)
        if _is_blank(cell.value) or col in force_red:
            cell.fill = FILL_RED
