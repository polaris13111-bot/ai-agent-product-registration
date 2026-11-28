# 하향식 방식(그룹 2)의 입력 파일 읽기와 유효 상품 행 범위를 담당한다.
# 엑셀·CSV를 표로 읽고 실제 원본 행번호를 attrs에 남겨 후속 모듈에 전달한다.
# core/utils/io.py
import os, pandas as pd

# CSV 인코딩을 순서대로 시도하며 어느 것도 읽히지 않으면 마지막 오류를 전달한다.
READ_TRY_ENCODINGS = [None, "utf-8", "utf-8-sig", "cp949", "euc-kr", "mbcs", "latin1"]

# 파일 경로를 받아 엑셀 또는 CSV를 표로 읽어 반환한다.
def read_table(path):
    # 1. 확장자로 읽기 방식을 고르고 CSV는 인코딩을 순서대로 시도한다.
    ext = os.path.splitext(path)[1].lower()
    if ext in [".xlsx", ".xls"]:
        return pd.read_excel(path, engine="openpyxl")
    if ext == ".csv":
        last_err = None
        for enc in READ_TRY_ENCODINGS:
            try:
                return pd.read_csv(path, encoding=enc)
            except Exception as e:
                last_err = e
                continue
        raise last_err
    # default try excel
    return pd.read_excel(path, engine="openpyxl")

# 입력 표를 받아 시작행과 연속 빈 행 기준으로 자른 표를 원본 행번호와 함께 반환한다.
def get_valid_rows(df):
    """
    시작행을 환경변수 APP_START_ROW(기본 3)로 고정(1-based)하고,
    A열 기준으로 연속 2행 공백이 나오면 첫 공백 행 직전까지만 사용.
    마지막에 index 리셋.
    """
    # 1. 빈 표인지 확인하고 시작행을 정한다.
    if df is None or not hasattr(df, "shape") or df.shape[0] == 0:
        return df.iloc[0:0].copy()

    # 1-based 시작행 → 0-based 인덱스
    # 2. 엑셀 기준 시작행을 읽고 헤더 한 행을 고려해 표의 위치로 바꾼다.
    try:
        start_row = int(os.getenv("APP_START_ROW", "3"))
    except Exception:
        start_row = 3
    start_idx = max(0, start_row - 2)

    if df.shape[0] <= start_idx:
        return df.iloc[0:0].copy()

    # 시작행부터 자르기
    # 3. 시작행 이후 데이터를 복사하고 엑셀의 1부터 시작하는 행번호를 붙인다.
    data = df.iloc[start_idx:].copy()

    # 각 행의 원본 1-based 행번호를 보존
    data["_row_1based"] = list(range(start_row, start_row + len(data)))

    if data.shape[1] == 0:
        out = data.reset_index(drop=True)
        out.attrs["source_rows"] = out["_row_1based"].tolist()
        return out.drop(columns=["_row_1based"])

    # A열 기준
    a = data.iloc[:, 0]

    # 셀 값을 받아 None·NaN·빈 문자열인지 참·거짓으로 반환한다.
    def is_blank(x):
        # 1. 결측값과 공백 문자열을 같은 빈 값으로 판단한다.
        if x is None: return True
        if isinstance(x, float) and pd.isna(x): return True
        s = str(x).strip().lower()
        return (s == "" or s == "nan")

    # 연속 2행 공백 시, 첫 공백행 직전까지 사용
    end_idx = None
    blanks = 0
    # 4. A열의 빈 행이 연속 두 번 나오면 첫 빈 행 앞에서 종료한다.
    for i in range(len(data)):
        a0 = is_blank(a.iloc[i])
        if a0:
            blanks += 1
            if blanks >= 2:
                end_idx = i - 1  # 첫 공백 행의 인덱스
                break
        else:
            blanks = 0

    # 5. 종료 위치까지 자르되 중간의 단일 빈 행은 이 함수에서 제거하지 않는다.
    res = data if end_idx is None else data.iloc[:end_idx]

    # ⚠️ (중요) A열 공백행 “일괄 제거”는 하지 않음
    #    → 첫 데이터 행의 A열이 비어 있어도 유지되도록.

    # 원본행 정보 attrs로 넘겨주고 보조 컬럼 제거
    # 6. 보조 열을 없애고 원본 행번호 목록을 표의 속성으로 옮긴다.
    src_rows = res["_row_1based"].tolist()
    res = res.drop(columns=["_row_1based"]).reset_index(drop=True)
    res.attrs["source_rows"] = src_rows
    return res
