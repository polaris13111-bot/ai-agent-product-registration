# 비즈마켓 양식 변환 모듈의 엑셀·CSV 입력 도구이다.
# 파일 경로와 헤더 유무를 받아 원본 상품 및 분류 결과를 표로 읽어 반환한다.
from __future__ import annotations
import pandas as pd

# 파일 경로와 헤더 위치를 받아 문자열 자료형으로 읽은 엑셀 표를 반환한다.
def _try_read_excel(path: str, header=0):
    # 1. 열의 분류코드와 문자열 표기를 유지하며 읽는다.
    return pd.read_excel(path, header=header, dtype=str)

# 파일 경로·헤더·인코딩을 받아 문자열 자료형으로 읽은 CSV 표를 반환한다.
def _try_read_csv(path: str, header=0, encoding=None):
    # 1. 지정 인코딩과 헤더 설정을 CSV 읽기에 전달한다.
    return pd.read_csv(path, header=header, dtype=str, encoding=encoding)

# 파일 경로를 받아 첫 행을 열 이름으로 사용한 표를 반환한다.
def load_with_header(path: str):
    # 1. 헤더가 있는 엑셀·CSV 읽기 방식을 선택한다.
    if path.lower().endswith((".xlsx",".xls")):
        return _try_read_excel(path, header=0).fillna("")
    for enc in ("utf-8-sig","cp949","euc-kr","utf-8"):
        try:
            return _try_read_csv(path, header=0, encoding=enc).fillna("")
        except Exception:
            pass
    raise ValueError("CSV/Excel 로딩 실패")

# 파일 경로를 받아 모든 행을 데이터로 읽은 표를 반환한다.
def load_no_header(path: str):
    # 1. 원본 엑셀 행번호 계산을 위해 헤더를 따로 떼지 않는다.
    if path.lower().endswith((".xlsx",".xls")):
        return _try_read_excel(path, header=None).fillna("")
    for enc in ("utf-8-sig","cp949","euc-kr","utf-8"):
        try:
            return _try_read_csv(path, header=None, encoding=enc).fillna("")
        except Exception:
            pass
    raise ValueError("CSV/Excel 로딩 실패")
