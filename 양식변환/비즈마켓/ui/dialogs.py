# 비즈마켓 양식 변환 모듈의 환경설정 대화상자를 제공한다.
# 현재 가격 열 설정을 화면에 표시하고 사용자가 저장한 설정을 호출한 화면으로 반환한다.
from __future__ import annotations
import json
from tkinter import Toplevel, Label, Entry, Button, StringVar, Frame
import tkinter as tk
from tkinter import ttk


# 부모 창·설정 경로·기본값을 받아 가격 열 설정창을 열고 선택한 설정을 반환한다.
def settings_dialog(master, settings_path: str, defaults: dict) -> dict:
    # 1. 저장된 설정을 읽되 실패하면 전달된 기본값을 사용한다.
    try:
        with open(settings_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        cfg = defaults.copy()

    win = Toplevel(master); win.title("환경설정")

    vars = {}
    # 2. 판매가·공급가를 원본 헤더 이름 또는 열 문자로 지정한다.
    fields = [
        ("판매가격 열(알파벳 또는 헤더명)", "col_sale_price", "해당 몰의 판매가를 넣어주세요"),
        ("공급가격 열(알파벳 또는 헤더명)", "col_supply_price", "해당 몰의 공급가를 넣어주세요"),
    ]
    for i, (label, key, hint) in enumerate(fields):
        Label(win, text=label, anchor="w").grid(row=2*i, column=0, padx=6, pady=(8,2), sticky="w")
        sv = StringVar(value=str(cfg.get(key, defaults.get(key, ""))))
        Entry(win, textvariable=sv, width=36).grid(row=2*i, column=1, padx=6, pady=(8,2), sticky="w")
        Label(win, text=hint, fg="#118811").grid(row=2*i+1, column=1, padx=6, pady=(0,4), sticky="w")
        vars[key] = sv

    result = {}
    # 설정창의 입력값을 읽어 JSON에 저장하고 창을 닫는다.
    def on_save():
        # 1. 입력 변수의 현재 값을 결과 설정에 옮긴다.
        for k, sv in vars.items():
            result[k] = sv.get().strip()
        # 2. 선택한 가격 열을 JSON 파일에 기록하고 창을 닫는다.
        with open(settings_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        win.destroy()

    Button(win, text="저장", command=on_save).grid(row=2*len(fields), column=0, columnspan=2, pady=10)
    win.grab_set(); master.wait_window(win)
    return result or cfg


# 상품 행과 헤더를 받아 기호 변경 예시를 보여 주고 저장 계속 여부를 반환한다.
def sanitize_preview_dialog(master, rows: list, headers: list) -> bool:
    """강제저장 전 변경 규칙 및 샘플 미리보기. 저장 계속=True, 취소=False"""
    # 1. 변경 규칙과 실제 변경될 셀 표본을 준비한다.
    from core.saver import _sanitize

    # 2. 기호 삭제 저장에 적용할 치환 규칙을 안내한다.
    RULES = [
        (r"줄바꿈 (\n \r \t)", "공백 1개"),
        ('쌍따옴표 (")',        "홑따옴표 (')"),
        ("& 기호",             "and"),
        ("연속 공백",           "공백 1개"),
    ]

    # 변경된 셀이 있는 행에서 샘플 수집 (최대 5행, 행당 최대 3셀)
    samples = []
    found_rows = 0
    # 3. 실제로 값이 달라지는 셀에서 최대 다섯 상품 행을 표본으로 모은다.
    for row in rows:
        if found_rows >= 5:
            break
        diffs = []
        for col_idx, val in enumerate(row):
            before = "" if val is None else str(val)
            after  = _sanitize(val)
            if isinstance(after, int):
                after = str(after)
            if before != after and len(diffs) < 3:
                hdr = headers[col_idx] if col_idx < len(headers) else f"열{col_idx+1}"
                diffs.append((hdr, before, after))
        if diffs:
            samples.extend(diffs)
            found_rows += 1

    # ── 다이얼로그 ──
    # 4. 변경 규칙과 표본을 창에 표시하고 사용자 확인을 기다린다.
    win = Toplevel(master)
    win.title("강제저장(기호삭제) — 적용 규칙 확인")
    win.resizable(False, False)
    win.grab_set()

    # 경고 헤더
    Label(win,
          text="⚠  강제저장(기호삭제)  ⚠",
          font=("Arial", 13, "bold"), fg="#8b0000").pack(pady=(14, 2))
    Label(win,
          text="아래 규칙으로 데이터가 자동 변경되어 저장됩니다.\n원본 파일은 변경되지 않습니다.",
          justify="center", fg="#444").pack(pady=(0, 10))

    # 규칙 테이블
    rule_frame = ttk.LabelFrame(win, text="적용 규칙", padding=8)
    rule_frame.pack(fill="x", padx=14, pady=(0, 8))

    rule_tree = ttk.Treeview(rule_frame, columns=("before", "after"), show="headings", height=len(RULES))
    rule_tree.heading("before", text="변경 전")
    rule_tree.heading("after",  text="변경 후")
    rule_tree.column("before", width=200, anchor="center")
    rule_tree.column("after",  width=200, anchor="center")
    for b, a in RULES:
        rule_tree.insert("", "end", values=(b, a))
    rule_tree.pack(fill="x")

    # 샘플 테이블
    sample_frame = ttk.LabelFrame(win, text="실제 변경 샘플 (최대 5행)", padding=8)
    sample_frame.pack(fill="both", expand=True, padx=14, pady=(0, 8))

    if samples:
        s_tree = ttk.Treeview(sample_frame, columns=("hdr", "before", "after"),
                               show="headings", height=min(len(samples), 8))
        s_tree.heading("hdr",    text="헤더")
        s_tree.heading("before", text="변경 전")
        s_tree.heading("after",  text="변경 후")
        s_tree.column("hdr",    width=120, anchor="w")
        s_tree.column("before", width=240, anchor="w")
        s_tree.column("after",  width=240, anchor="w")

        sb = ttk.Scrollbar(sample_frame, orient="vertical", command=s_tree.yview)
        s_tree.configure(yscrollcommand=sb.set)
        s_tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        for hdr, bef, aft in samples:
            bef_show = bef[:80] + "..." if len(bef) > 80 else bef
            aft_show = aft[:80] + "..." if len(aft) > 80 else aft
            s_tree.insert("", "end", values=(hdr, bef_show, aft_show))
    else:
        Label(sample_frame,
              text="변경사항 없음 — 위험 기호가 발견되지 않았습니다.",
              fg="#118811", font=("Arial", 10)).pack(pady=12)

    # 버튼
    btn_frame = Frame(win)
    btn_frame.pack(pady=(4, 14))

    # 5. 기본 결과는 취소로 두고 저장 계속을 눌렀을 때만 참으로 바꾼다.
    confirmed = [False]
    # 기호 정리 미리보기에서 확인 선택을 기록하고 창을 닫는다.
    def on_confirm():
        # 1. 계속 진행 표시를 참으로 바꾼다.
        confirmed[0] = True
        win.destroy()
    # 기호 정리 미리보기 창을 닫아 기본 취소 결과를 유지한다.
    def on_cancel():
        # 1. 확인 표시를 바꾸지 않고 창을 닫는다.
        win.destroy()

    Button(btn_frame, text="저장 계속", width=14, bg="#8b0000", fg="white",
           font=("Arial", 10, "bold"), command=on_confirm).pack(side="left", padx=8)
    Button(btn_frame, text="취소", width=10,
           font=("Arial", 10), command=on_cancel).pack(side="left", padx=8)

    master.wait_window(win)
    return confirmed[0]
