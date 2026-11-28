# 비즈마켓 양식 변환 모듈에서 행 서식 함수를 제공하는 파일이다.
# 현재 두 함수의 본문은 pass이므로 전달된 시트·표시 정보에 변경을 가하지 않는다.
from __future__ import annotations

# 시트·행번호·표시 정보를 받지만 현재 구현은 아무 변경 없이 None을 반환한다.
def style_row(ws, row_idx: int, meta: dict):
    # 1. 현재 원본 구현은 서식 처리를 하지 않는다.
    pass

# 시트와 확인 표시 설정을 받지만 현재 구현은 아무 변경 없이 None을 반환한다.
def mark_need_check(ws, targets=None, cols=None, replace_text="확인필요", regex=True):
    # 1. 현재 원본 구현은 확인 표시를 하지 않는다.
    pass
