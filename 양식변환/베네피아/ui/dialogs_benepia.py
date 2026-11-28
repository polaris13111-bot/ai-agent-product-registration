# 베네피아 양식 변환 모듈의 환경설정 대화상자를 제공한다.
# 현재 가격 열 설정을 화면에 표시하고 사용자가 저장한 설정을 호출한 화면으로 반환한다.
from __future__ import annotations
import json
from tkinter import Toplevel, Label, Entry, Button, StringVar, Frame


# 부모 창·설정 경로·기본값을 받아 가격 열 설정창을 열고 선택한 설정을 반환한다.
def settings_dialog(master, settings_path: str, defaults: dict) -> dict:
    # 1. 저장된 설정을 읽되 실패하면 전달된 기본값을 사용한다.
    try:
        with open(settings_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        cfg = defaults.copy()

    win = Toplevel(master)
    win.title("환경설정 - 베네피아")
    win.resizable(False, False)

    # 2. 원가·판매가·소비자가격에 대응하는 원본 열 문자를 입력받는다.
    fields = [
        ("원가 열  (알파벳, 예: DB)",       "col_cost"),
        ("소비자가격 열  (알파벳, 예: S)",   "col_consumer"),
        ("판매가격 열  (알파벳, 예: DA)",    "col_price"),
    ]

    vars_ = {}
    # 3. 현재 설정값을 입력란에 채우고 열 문자 지정 방법을 안내한다.
    for i, (label, key) in enumerate(fields):
        Label(win, text=label, anchor="w").grid(row=i, column=0, padx=10, pady=5, sticky="w")
        sv = StringVar(value=str(cfg.get(key, defaults.get(key, ""))))
        Entry(win, textvariable=sv, width=12).grid(row=i, column=1, padx=10, pady=5, sticky="w")
        vars_[key] = sv

    hint_frame = Frame(win)
    hint_frame.grid(row=len(fields), column=0, columnspan=2, padx=10, pady=(0, 6), sticky="w")
    Label(
        hint_frame,
        text=(
            "※ 원본엑셀의 베네피아 열 알파벳을 입력하세요.\n"
            "   예) 9월말차 기준 → 원가=DB, 소비자가=S, 판매가=DA\n"
            "   예) 보유상품 기준 → 원가=CC, 소비자가=S, 판매가=CB"
        ),
        justify="left",
        fg="#555",
        font=("", 9),
    ).pack(anchor="w")

    result = {}

    # 설정창의 입력값을 읽어 JSON에 저장하고 창을 닫는다.
    def on_save():
        # 1. 입력 변수의 현재 값을 결과 설정에 옮긴다.
        for k, sv in vars_.items():
            result[k] = sv.get().strip().upper()
        # 2. 사용자가 입력한 열 문자를 설정 파일에 저장한다.
        with open(settings_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        win.destroy()

    Button(win, text="저장", width=12, command=on_save).grid(
        row=len(fields) + 1, column=0, columnspan=2, pady=10
    )

    win.grab_set()
    master.wait_window(win)
    return result or cfg
