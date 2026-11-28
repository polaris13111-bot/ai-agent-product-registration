# 비즈마켓 양식 변환 모듈에서 원본 상품의 행 범위를 계산한다.
# 헤더 없는 표의 B·C·D열을 읽어 연속 두 빈 행을 기준으로 엑셀 행번호 목록을 만든다.
from __future__ import annotations
import pandas as pd

# 헤더 없는 상품 표와 시작행을 받아 유효한 엑셀 행번호 목록을 반환한다.
def compute_valid_excel_rows(df_no_header: "pd.DataFrame", start_excel_row: int = 3):
    # 1. B·C·D열의 연속 빈 행을 기준으로 상품 범위를 찾는다.
    cnt_blank = 0
    valid = []
    for i in range(len(df_no_header)):
        excel_row = i + 1
        if excel_row < start_excel_row:
            continue
        b = str(df_no_header.iloc[i,1]).strip() if df_no_header.shape[1] > 1 else ""
        c = str(df_no_header.iloc[i,2]).strip() if df_no_header.shape[1] > 2 else ""
        d = str(df_no_header.iloc[i,3]).strip() if df_no_header.shape[1] > 3 else ""
        if b == "" and c == "" and d == "":
            cnt_blank += 1
            if cnt_blank >= 2:
                break
        else:
            cnt_blank = 0
            valid.append(excel_row)
    return valid
