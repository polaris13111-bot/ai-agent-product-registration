# 하향식 방식(그룹 2)의 결과 엑셀 파일을 만드는 저장 도구이다.
# 결과 표·검토 셀·영역 구분 정보를 받아 서식과 열 너비가 적용된 한 시트를 저장한다.
# excel_io.py
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Alignment, Font, Border, Side
from openpyxl.utils import get_column_letter

# 결과 표·영역 설정·표시 셀을 받아 하나의 시트에 서식을 적용해 파일로 저장한다.
def write_xlsx_one_sheet(
    out_path,
    df,
    red_marks=None,
    section_bounds=None,     # [(start_col_name, end_col_name, method), ...]
    section_styles=None,     # {"INFER":"#DDEEFF", "TRANSFORM":"#FFE5CC", ...}
    thick_border=False
):
    # 1. 선택적 표시 설정의 기본값과 새 통합 문서를 준비한다.
    red_marks = red_marks or []
    section_bounds = section_bounds or []
    section_styles = section_styles or {}

    # 2. 통합 문서와 결과 시트를 만들고 열 이름을 첫 행에 쓴다.
    wb = Workbook()
    ws = wb.active
    ws.title = "result"

    # headers
    headers = list(df.columns)
    ws.append(headers)

    # header style base
    # 3. 헤더를 강조하고 표의 상품 행을 같은 열 순서로 옮긴다.
    for j, h in enumerate(headers, start=1):
        ws.cell(row=1, column=j).font = Font(bold=True)
        ws.cell(row=1, column=j).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    # body
    for i, row in df.iterrows():
        ws.append([row.get(h, "") for h in headers])

    # red marks
    red_fill = PatternFill("solid", fgColor="FFCDD2")
    if red_marks:
        # 4. 확인할 셀의 0부터 시작하는 행번호를 엑셀 행번호로 바꿔 색을 칠한다.
        col_index = {h: idx+1 for idx, h in enumerate(headers)}
        for r, c in red_marks:
            if c in col_index:
                # 헤더 한 행과 엑셀의 1부터 시작하는 위치 때문에 원본 위치에 2를 더한다.
                ws.cell(row=2 + r, column=col_index[c]).fill = red_fill  # +1 header, +1 1-based

    # section shading + thick border
    thin = Side(style="thin", color="000000")
    thick = Side(style="thick", color="000000")

    # 빠른 이름→인덱스
    name_to_idx = {h: i+1 for i, h in enumerate(headers)}

    # 5. 처리 영역별 헤더 색상과 시작 경계선을 적용한다.
    for start_name, end_name, method in section_bounds:
        if start_name not in name_to_idx or end_name not in name_to_idx:
            continue
        c1, c2 = name_to_idx[start_name], name_to_idx[end_name]
        color = section_styles.get(method, None)
        # header shading
        if color:
            fill = PatternFill("solid", fgColor=color.replace("#", ""))
            for col in range(c1, c2+1):
                ws.cell(row=1, column=col).fill = fill

        if thick_border:
            # 시작열 좌측 굵은선 + 헤더 상단 굵은선
            max_row = ws.max_row
            for row in range(1, max_row+1):
                cell = ws.cell(row=row, column=c1)
                cell.border = Border(left=thick,
                                     right=cell.border.right or thin,
                                     top=cell.border.top or thin,
                                     bottom=cell.border.bottom or thin)
            # 헤더 상단 굵은선(해당 구간)
            for col in range(c1, c2+1):
                cell = ws.cell(row=1, column=col)
                cell.border = Border(top=thick,
                                     left=cell.border.left or thin,
                                     right=cell.border.right or thin,
                                     bottom=cell.border.bottom or thin)

    # autosize
    # 6. 앞 200개 상품의 문자열 길이를 기준으로 열 너비를 10~60 사이로 맞춘다.
    for j, h in enumerate(headers, start=1):
        maxlen = max([len(str(h))] + [len(str(df.iloc[i, j-1])) for i in range(min(len(df), 200))])
        width = min(max(10, maxlen + 2), 60)
        ws.column_dimensions[get_column_letter(j)].width = width

    # 7. 헤더를 고정하고 지정 경로에 저장한다.
    ws.freeze_panes = "A2"
    wb.save(out_path)
