# 베네피아 양식 변환 모듈에서 원본 상품의 행 범위를 계산한다.
# 헤더 없는 표의 B·C·D열을 읽어 연속 두 빈 행을 기준으로 엑셀 행번호 목록을 만든다.

from __future__ import annotations
import math
import pandas as pd

# 셀 값을 받아 이 모듈의 빈 값 기준에 해당하는지 참·거짓으로 반환한다.
def _is_blank(v) -> bool:
    # 1. None과 공백 문자열을 빈 값으로 판단한다.
    if v is None: return True
    if isinstance(v, float) and math.isnan(v): return True
    return str(v).strip() == ""

# 헤더 없는 상품 표와 시작행을 받아 유효한 엑셀 행번호 목록을 반환한다.
def compute_valid_excel_rows(df_no_header: pd.DataFrame, start_excel_row: int = 3) -> list[int]:
    # 1. B·C·D열의 연속 빈 행을 기준으로 상품 범위를 찾는다.
    start_idx = start_excel_row - 1
    if df_no_header.shape[1] < 4: return []
    end_idx = None; consec = 0
    for i in range(start_idx, len(df_no_header)):
        b = df_no_header.iat[i,1] if df_no_header.shape[1]>1 else None
        c = df_no_header.iat[i,2] if df_no_header.shape[1]>2 else None
        d = df_no_header.iat[i,3] if df_no_header.shape[1]>3 else None
        all_blank = (_is_blank(b) and _is_blank(c) and _is_blank(d))
        if all_blank:
            consec += 1
            if consec >= 2:
                end_idx = i - 2; break
        else:
            consec = 0
    if end_idx is None: end_idx = len(df_no_header) - 1
    return list(range(start_idx + 1, end_idx + 2))
