# 비즈마켓 양식 변환 모듈의 결과 파일 저장을 담당한다.
# 등록 양식의 상품 행을 시트에 기록하며 XLS 저장은 설치된 Excel의 형식 변환을 이용한다.
from __future__ import annotations
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment
from openpyxl.utils import get_column_letter

# 등록 양식의 열 이름을 받아 헤더가 있는 통합 문서와 시트를 반환한다.
def make_workbook_with_header(headers: list[str]):
    # 1. 새 통합 문서에 열 순서와 헤더 서식을 적용한다.
    wb = Workbook()
    ws = wb.active
    ws.title = "result"
    for i, h in enumerate(headers, start=1):
        c = ws.cell(1, i, h)
        c.font = Font(bold=True)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(i)].width = 18
    return wb, ws

# 시트·시작행·상품 행 목록을 받아 지정 위치부터 셀 값을 기록한다.
# 시작행은 엑셀의 1부터 시작하는 행번호를 받는다.
def write_rows(ws, start_row: int, rows: list[list]):
    # 1. 상품 순서와 열 순서대로 값을 옮긴다.
    r = start_row
    for arr in rows:
        for i, v in enumerate(arr, start=1):
            ws.cell(r, i, v)
        r += 1

# 통합 문서와 파일 경로를 받아 엑셀 파일을 저장한다.
def save_workbook(wb, path: str):
    # 1. 지정 경로에 통합 문서를 기록한다.
    wb.save(path)


# 상품 행·헤더·저장 경로를 받아 Excel을 통해 XLS 파일로 저장한다.
def save_as_xls(rows: list[list], headers: list[str], path: str):
    """데이터 변환 없이 win32com(실제 Excel)으로 진짜 binary .xls 저장 — OLEDB 100% 호환"""
    # 1. 임시 XLSX 파일과 워크북을 준비한다.
    import tempfile, os
    from openpyxl import Workbook as XlsxWorkbook

    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".xlsx")
    os.close(tmp_fd)
    try:
        tmp_wb = XlsxWorkbook()
        tmp_ws = tmp_wb.active
        tmp_ws.append(headers)
        # 2. 정수는 유지하고 다른 값은 문자열로 바꿔 임시 파일에 기록한다.
        for row in rows:
            safe = [v if isinstance(v, int) else ("" if v is None else str(v)) for v in row]
            tmp_ws.append(safe)
        tmp_wb.save(tmp_path)

        # 3. 별도 Excel 인스턴스를 열어 XLS 형식으로 변환한다.
        import win32com.client
        excel = win32com.client.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        try:
            wb_com = excel.Workbooks.Open(os.path.abspath(tmp_path))
            # 형식 번호 56은 Excel 97~2003의 XLS 형식이다.
            wb_com.SaveAs(os.path.abspath(path), FileFormat=56)  # 56 = xlExcel8
            wb_com.Close(False)
        # 4. Excel 인스턴스와 임시 파일을 정리한다.
        finally:
            excel.Quit()
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


# 셀 값을 받아 줄바꿈·탭·일부 기호를 정리한 값을 반환하며 정수는 그대로 둔다.
def _sanitize(v):
    """업로드 서버 오류 유발 위험 기호 제거"""
    # 1. 정수와 빈 값을 구분한 뒤 문자열을 정리한다.
    import re
    if isinstance(v, int):
        return v
    if v is None:
        return ""
    s = str(v)
    # 2. 줄바꿈·탭은 공백, 큰따옴표는 작은따옴표, &는 and로 바꾼다.
    s = s.replace(chr(13)+chr(10), " ")
    s = s.replace(chr(10), " ")
    s = s.replace(chr(13), " ")
    s = s.replace(chr(9),  " ")
    s = s.replace('"', "'")
    s = s.replace("&", "and")
    s = re.sub(r" {2,}", " ", s)
    return s.strip()


# 상품 행과 헤더를 받아 기호 정리 후 Excel을 통해 XLS 파일로 저장한다.
def save_as_xls_clean(rows: list[list], headers: list[str], path: str):
    """위험 기호 제거 후 win32com으로 .xls 저장"""
    # 1. 기호 정리를 적용할 임시 XLSX 파일을 준비한다.
    import tempfile, os
    from openpyxl import Workbook as XlsxWorkbook

    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".xlsx")
    os.close(tmp_fd)
    try:
        tmp_wb = XlsxWorkbook()
        tmp_ws = tmp_wb.active
        tmp_ws.append(headers)
        # 2. 모든 셀에 기호 정리 함수를 적용해 임시 문서를 만든다.
        for row in rows:
            safe = [_sanitize(v) for v in row]
            tmp_ws.append(safe)
        tmp_wb.save(tmp_path)

        # 3. Excel로 XLS 형식 저장을 마치고 임시 자원을 정리한다.
        import win32com.client
        excel = win32com.client.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        try:
            wb_com = excel.Workbooks.Open(os.path.abspath(tmp_path))
            wb_com.SaveAs(os.path.abspath(path), FileFormat=56)
            wb_com.Close(False)
        finally:
            excel.Quit()
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


# 셀 값과 열 위치를 받아 상세설명 열에만 태그 정리를 적용한 값을 반환한다.
def _sanitize_html_for_cell(v, col_idx: int):
    """V2 전용: 상세설명(col 18)에만 HTML 소독 적용, 나머지는 그대로"""
    # 1. 정수와 빈 값을 유지하고 상세설명 열을 구분한다.
    import re
    if isinstance(v, int):
        return v
    if v is None:
        return ""
    s = str(v)
    # 2. 0부터 시작하는 18번 열인 상품설명에만 지정 태그 제거를 적용한다.
    if col_idx == 18:  # 상세설명 열
        s = re.sub(r'</?(?:center|script|iframe|object|applet)\s*[^>]*>', '', s, flags=re.IGNORECASE)
    return s.strip() if s else ""


# 상품 행·헤더·저장 경로를 받아 상세설명 태그 정리 후 XLS 파일로 저장한다.
def save_as_xls_v2(rows: list[list], headers: list[str], path: str):
    """V2: 상세설명 HTML 소독 후 win32com으로 .xls 저장 (큰따옴표 보존)"""
    # 1. 임시 XLSX 파일을 만들고 열별 정리 함수를 적용한다.
    import tempfile, os
    from openpyxl import Workbook as XlsxWorkbook

    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".xlsx")
    os.close(tmp_fd)
    try:
        tmp_wb = XlsxWorkbook()
        tmp_ws = tmp_wb.active
        tmp_ws.append(headers)
        # 2. 상세설명 열만 태그를 정리하고 나머지 값은 보존해 기록한다.
        for row in rows:
            safe = [_sanitize_html_for_cell(v, i) for i, v in enumerate(row)]
            tmp_ws.append(safe)
        tmp_wb.save(tmp_path)

        # 3. Excel에서 XLS로 저장한 뒤 실행 인스턴스와 임시 파일을 정리한다.
        import win32com.client
        excel = win32com.client.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        try:
            wb_com = excel.Workbooks.Open(os.path.abspath(tmp_path))
            wb_com.SaveAs(os.path.abspath(path), FileFormat=56)
            wb_com.Close(False)
        finally:
            excel.Quit()
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
