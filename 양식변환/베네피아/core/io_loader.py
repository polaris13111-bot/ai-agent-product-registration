# 베네피아 양식 변환 모듈의 엑셀·CSV 입력 도구이다.
# 파일 경로와 헤더 유무를 받아 원본 상품 및 분류 결과를 표로 읽어 반환한다.

from __future__ import annotations
import pandas as pd

# 파일 경로와 헤더 설정을 받아 CSV 또는 엑셀 표를 반환한다.
def _read_excel_or_csv(path: str, header):
    # 1. CSV는 여러 한글 인코딩을 순서대로 시도한다.
    if path.lower().endswith(".csv"):
        for enc in ("utf-8", "cp949", "euc-kr"):
            try:
                return pd.read_csv(path, header=header, encoding=enc)
            except Exception:
                continue
        raise
    else:
        return pd.read_excel(path, header=header)

# 파일 경로를 받아 첫 행을 열 이름으로 사용한 표를 반환한다.
def load_with_header(path: str):
    # 1. 헤더가 있는 엑셀·CSV 읽기 방식을 선택한다.
    return _read_excel_or_csv(path, header=0)

# 파일 경로를 받아 모든 행을 데이터로 읽은 표를 반환한다.
def load_no_header(path: str):
    # 1. 원본 엑셀 행번호 계산을 위해 헤더를 따로 떼지 않는다.
    return _read_excel_or_csv(path, header=None)
