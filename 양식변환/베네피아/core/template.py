# 베네피아 양식 변환 모듈의 등록 양식 틀을 만든다.
# 열 이름과 필수·선택 안내를 받아 헤더 두 행과 고정 위치가 설정된 통합 문서를 반환한다.

from __future__ import annotations
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from openpyxl.styles import Alignment, Font, PatternFill

# 필수·선택 안내 행에 적용할 회색 배경이다.
_FILL_HEADER2 = PatternFill(start_color="D9D9D9", end_color="D9D9D9", fill_type="solid")


# 등록 양식의 열 이름을 받아 헤더가 있는 통합 문서와 시트를 반환한다.
def make_workbook_with_header(headers, required_row=None):
    # 1. 새 통합 문서에 열 순서와 헤더 서식을 적용한다.
    wb = Workbook(); ws = wb.active; ws.title = "대량등록"
    for i, name in enumerate(headers, start=1):
        col = get_column_letter(i)
        ws[f"{col}1"] = name
        ws[f"{col}1"].alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws[f"{col}1"].font = Font(bold=True)
        ws.column_dimensions[col].width = 18
    ws.row_dimensions[1].height = 28

    # 2. 안내 자료가 있으면 두 번째 행에 각 열의 필수 여부를 기록한다.
    if required_row:
        for i, val in enumerate(required_row, start=1):
            col = get_column_letter(i)
            cell = ws[f"{col}2"]
            cell.value = val
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.fill = _FILL_HEADER2
        ws.row_dimensions[2].height = 28

    # 3. 첫 두 행을 고정해 상품 데이터를 스크롤해도 헤더가 보이게 한다.
    ws.freeze_panes = 'A3'
    return wb, ws
