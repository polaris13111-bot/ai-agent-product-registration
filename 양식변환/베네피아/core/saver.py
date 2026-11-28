# 베네피아 양식 변환 모듈의 결과 파일 저장을 담당한다.
# 등록 양식의 상품 행을 시트에 기록하며 XLS 저장은 설치된 Excel의 형식 변환을 이용한다.

from __future__ import annotations
import os
from typing import List


# 시트·시작행·상품 행 목록을 받아 지정 위치부터 셀 값을 기록한다.
def write_rows(ws, start_row: int, rows: List[list]):
    # 1. 상품 순서와 열 순서대로 값을 옮긴다.
    r = start_row
    for arr in rows:
        for c, v in enumerate(arr, start=1):
            ws.cell(row=r, column=c, value=v)
        r += 1


# 통합 문서와 파일 경로를 받아 엑셀 파일을 저장한다.
def save_workbook(wb, path: str):
    # 1. 지정 경로에 통합 문서를 기록한다.
    wb.save(path)


# 통합 문서와 저장 경로를 받아 설치된 Excel로 구형 XLS 파일을 만든다.
def save_workbook_as_xls(wb, xls_path: str):
    """openpyxl 워크북을 실제 Excel 앱을 통해 .xls 로 저장.
    1) 임시 .xlsx 저장 → 2) Excel COM으로 열기 → 3) .xls 로 SaveAs → 4) 임시파일 삭제
    Excel이 설치되어 있어야 동작합니다.
    """
    # 1. 임시 XLSX 파일에 통합 문서를 먼저 저장한다.
    import tempfile

    # 1) 임시 xlsx 저장
    tmp = tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False)
    tmp.close()
    tmp_path = tmp.name
    wb.save(tmp_path)

    xls_path = os.path.abspath(xls_path)

    # 2. Excel로 임시 XLSX를 열고 XLS 형식으로 저장한다.
    try:
        import win32com.client
        excel = win32com.client.Dispatch("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        try:
            wb_com = excel.Workbooks.Open(tmp_path)
            # xlExcel8 = 56 → .xls (Excel 97-2003)
            # Excel 형식 번호 56은 Excel 97~2003의 XLS 형식이다.
            wb_com.SaveAs(xls_path, FileFormat=56)
            wb_com.Close(False)
        # 3. Excel을 종료하고 임시 파일을 정리한다.
        finally:
            excel.Quit()
    finally:
        try:
            os.remove(tmp_path)
        except Exception:
            pass
