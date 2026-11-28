# 비즈마켓 자동 입력 모듈의 판매처 선택 화면과 상품 단위 반복 실행을 연결한다.
# 등록 양식 엑셀·판매처 설정을 읽어 로그인·상품 입력·등록을 수행하고 결과를 화면에 기록한다.
import sys
import os
import time
import threading
import tkinter as tk
from tkinter import ttk, scrolledtext, filedialog, messagebox
import keyboard
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By

from excel_reader import load_products, parse_product
from form_filler import fill_product, click_submit
from image_downloader import cleanup_temp
from mall_login import load_malls, login_to_mall


ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")

# 입력 함수의 필드 ID를 화면 진행 표시 이름과 연결하는 목록이다.
FIELD_STEPS = [
    ("category",     "카테고리"),
    ("title",        "상품명"),
    ("prdtCode",     "상품코드"),
    ("isTax",        "과/면세"),
    ("brand",        "브랜드"),
    ("image",        "이미지"),
    ("stock",        "재고"),
    ("marketPrice",  "시중가"),
    ("price",        "판매가"),
    ("originalPrice","공급가"),
    ("minOrderCnt",  "최소수량"),
    ("orderUnit",    "주문단위"),
    ("product",      "제조사"),
    ("origin",       "원산지"),
    ("gosi",         "상품정보"),
    ("content",      "상품설명"),
    ("delivery",     "배송"),
    ("option",       "옵션"),
    ("subContent",   "제안서"),
]

# 필드별 대기·입력 중·완료·오류 상태의 화면 색상을 지정한다.
STEP_COLORS = {
    "pending": ("#D5D5D5", "#666666"),
    "running": ("#64B5F6", "#FFFFFF"),
    "ok":      ("#81C784", "#FFFFFF"),
    "error":   ("#E57373", "#FFFFFF"),
}


# 상품 목록·현재 위치·입력 결과와 브라우저를 관리하는 자동 입력 모듈 화면이다.
class App:
    # 상품 위치·브라우저·실행 상태를 초기화하고 판매처 설정을 읽어 화면을 만든다.
    def __init__(self):
        # 1. 현재 상품과 결과 목록을 빈 상태로 준비한다.
        self.driver = None
        self.raw_products = []
        self.current_idx = 0
        self.auto_running = False
        self.results = []
        self.board_products = []

        # malls.json 로드
        # 2. 판매처 설정을 읽어 초기 화면을 만든다.
        try:
            self.malls = load_malls()
        except FileNotFoundError:
            messagebox.showerror("오류", "malls.json 파일을 찾을 수 없습니다.")
            self.malls = []

        self._build_gui()

    # ── GUI 구성 ──────────────────────────────────────────────

    # 자동 입력 설정·상품 선택·실행 제어·결과 목록 화면을 구성한다.
    def _build_gui(self):
        # 1. 주 창의 제목과 크기를 정한다.
        self.root = tk.Tk()
        self.root.title("멀티몰 상품 자동등록")
        self.root.geometry("780x760")
        self.root.resizable(True, True)

        # ── 1) 몰 선택 ─────────────────────────────────────────
        # 2. 사용할 판매처를 선택할 목록을 만든다.
        mall_frame = ttk.LabelFrame(self.root, text="몰 선택", padding=8)
        mall_frame.pack(fill="x", padx=10, pady=(10, 0))

        self._selected_mall_id = tk.StringVar(value=self.malls[0]["id"] if self.malls else "")
        radio_row = ttk.Frame(mall_frame)
        radio_row.pack(fill="x")
        for m in self.malls:
            ttk.Radiobutton(
                radio_row, text=m["name"], variable=self._selected_mall_id,
                value=m["id"], command=self._on_mall_select
            ).pack(side="left", padx=(0, 12))

        # ── 2) 로그인 정보 ─────────────────────────────────────
        # 3. 선택 판매처의 로그인 ID·비밀번호·주소 표시를 구성한다.
        cred_frame = ttk.LabelFrame(self.root, text="로그인 정보 (선택된 몰)", padding=8)
        cred_frame.pack(fill="x", padx=10, pady=(6, 0))

        crow = ttk.Frame(cred_frame)
        crow.pack(fill="x")
        ttk.Label(crow, text="ID:").pack(side="left")
        self.entry_id = ttk.Entry(crow, width=15)
        self.entry_id.pack(side="left", padx=(2, 12))
        ttk.Label(crow, text="PW:").pack(side="left")
        self._pw_visible = False
        self.entry_pw = ttk.Entry(crow, width=15, show="*")
        self.entry_pw.pack(side="left", padx=(2, 8))
        ttk.Button(crow, text="PW 표시", command=self._toggle_pw).pack(side="left", padx=(0, 5))
        ttk.Button(crow, text="저장 (malls.json)", command=self._on_save_mall).pack(side="left")
        self.lbl_mall_url = ttk.Label(cred_frame, text="", foreground="#555555", font=("맑은 고딕", 8))
        self.lbl_mall_url.pack(anchor="w", pady=(3, 0))
        self._on_mall_select()

        # ── 3) 상태 (공통) ─────────────────────────────────────
        # 4. 현재 상품과 실행 상태를 보여 준다.
        top = ttk.LabelFrame(self.root, text="상태", padding=10)
        top.pack(fill="x", padx=10, pady=(8, 0))
        self.lbl_status = ttk.Label(top, text="대기 중", font=("맑은 고딕", 11, "bold"))
        self.lbl_status.pack(anchor="w")
        self.lbl_product = ttk.Label(top, text="상품: -", wraplength=720)
        self.lbl_product.pack(anchor="w", pady=(5, 0))

        # ── 4) 공통 제어 (Chrome 시작 / 등록페이지 이동 / 종료) ──
        # 5. 파일·브라우저·등록 페이지 이동 제어를 연결한다.
        common_frame = ttk.LabelFrame(self.root, text="기본 제어", padding=8)
        common_frame.pack(fill="x", padx=10, pady=(5, 0))

        crow2 = ttk.Frame(common_frame)
        crow2.pack(fill="x")
        self.btn_select_excel = ttk.Button(crow2, text="📂 엑셀 파일 선택", command=self._on_select_excel)
        self.btn_select_excel.pack(side="left", padx=(0, 5))
        self.lbl_excel = ttk.Label(crow2, text="파일 미선택", foreground="gray", font=("맑은 고딕", 8))
        self.lbl_excel.pack(side="left", padx=(0, 10))
        ttk.Separator(crow2, orient="vertical").pack(side="left", fill="y", padx=5)
        self.btn_start = ttk.Button(crow2, text="1. 시작 (Chrome + 로그인)", command=self._on_start)
        self.btn_start.pack(side="left", padx=(5, 5))
        self.btn_login_done = ttk.Button(crow2, text="2. 등록페이지 이동",
                                         command=self._on_login_done, state="disabled")
        self.btn_login_done.pack(side="left", padx=(0, 5))
        self.btn_stop = ttk.Button(crow2, text="종료", command=self._on_stop)
        self.btn_stop.pack(side="right")

        # ── 5) 모드 토글 ───────────────────────────────────────
        # 6. 자동 반복과 선택 상품 입력 모드를 전환할 단추를 만든다.
        mode_frame = ttk.LabelFrame(self.root, text="입력 모드", padding=6)
        mode_frame.pack(fill="x", padx=10, pady=(5, 0))

        self._mode = tk.StringVar(value="auto")
        ttk.Radiobutton(
            mode_frame, text="자동 모드", variable=self._mode,
            value="auto", command=self._on_mode_change
        ).pack(side="left", padx=(0, 20))
        ttk.Radiobutton(
            mode_frame, text="선택 모드", variable=self._mode,
            value="board", command=self._on_mode_change
        ).pack(side="left")

        # ── 6) 모드별 컨텐츠 영역 ──────────────────────────────
        self.auto_frame  = ttk.Frame(self.root)
        self.board_frame = ttk.Frame(self.root)

        # ── 자동 모드: 입력/자동등록/이전다음 ─────────────────
        # 7. 입력·등록·자동 반복·중지·상품 이동 제어를 배치한다.
        auto_btn_frame = ttk.LabelFrame(self.auto_frame, text="자동 제어", padding=8)
        auto_btn_frame.pack(fill="x", padx=10, pady=(5, 0))

        arow = ttk.Frame(auto_btn_frame)
        arow.pack(fill="x")
        self.btn_fill = ttk.Button(arow, text="입력", command=self._on_fill, state="disabled")
        self.btn_fill.pack(side="left", padx=(0, 5))
        self.btn_submit = ttk.Button(arow, text="확인(등록)", command=self._on_submit, state="disabled")
        self.btn_submit.pack(side="left", padx=(0, 5))
        ttk.Separator(arow, orient="vertical").pack(side="left", fill="y", padx=6)
        self.btn_auto = ttk.Button(arow, text="▶▶ 자동 등록", command=self._on_auto, state="disabled")
        self.btn_auto.pack(side="left", padx=(0, 5))
        self.btn_auto_stop = ttk.Button(arow, text="■ 중지", command=self._on_auto_stop, state="disabled")
        self.btn_auto_stop.pack(side="left", padx=(0, 10))
        ttk.Separator(arow, orient="vertical").pack(side="left", fill="y", padx=6)
        self.btn_prev = ttk.Button(arow, text="◀ 이전", command=self._on_prev, state="disabled")
        self.btn_prev.pack(side="left", padx=(0, 5))
        self.btn_next = ttk.Button(arow, text="다음 ▶", command=self._on_next, state="disabled")
        self.btn_next.pack(side="left", padx=(0, 10))
        ttk.Separator(arow, orient="vertical").pack(side="left", fill="y", padx=6)
        ttk.Label(arow, text="이동:").pack(side="left", padx=(5, 0))
        self.entry_goto = ttk.Entry(arow, width=6)
        self.entry_goto.pack(side="left", padx=5)
        self.btn_goto = ttk.Button(arow, text="이동", command=self._on_goto, state="disabled")
        self.btn_goto.pack(side="left", padx=(0, 10))
        self.lbl_progress = ttk.Label(arow, text="0 / 0", font=("맑은 고딕", 10, "bold"))
        self.lbl_progress.pack(side="left", padx=5)

        step_frame = ttk.LabelFrame(self.auto_frame, text="진행 상황", padding=6)
        step_frame.pack(fill="x", padx=10, pady=(5, 0))
        self.step_labels = {}
        cols_per_row = 7
        for i, (step_id, step_name) in enumerate(FIELD_STEPS):
            r, c = divmod(i, cols_per_row)
            lbl = tk.Label(
                step_frame, text=step_name, width=9,
                bg="#D5D5D5", fg="#666666",
                font=("맑은 고딕", 9, "bold"), relief="groove", padx=4, pady=3
            )
            lbl.grid(row=r, column=c, padx=2, pady=2, sticky="ew")
            self.step_labels[step_id] = lbl
        for c in range(cols_per_row):
            step_frame.columnconfigure(c, weight=1)

        # ── 선택 모드: 엑셀 로드 + 상품 선택 목록 ────────────
        # 8. 엑셀에서 읽은 상품을 개별 선택할 목록을 구성한다.
        board_top = ttk.Frame(self.board_frame)
        board_top.pack(fill="x", padx=10, pady=(5, 4))
        ttk.Button(board_top, text="📂 엑셀 로드", command=self._on_board_load).pack(side="left", padx=(0, 5))
        self.lbl_board_excel = ttk.Label(board_top, text="파일 미선택", foreground="gray", font=("맑은 고딕", 8))
        self.lbl_board_excel.pack(side="left", padx=(0, 14))
        ttk.Separator(board_top, orient="vertical").pack(side="left", fill="y", padx=8)
        ttk.Button(board_top, text="전체 선택", command=self._board_select_all).pack(side="left", padx=(0, 3))
        ttk.Button(board_top, text="전체 해제", command=self._board_deselect_all).pack(side="left")

        board_tree_frame = ttk.Frame(self.board_frame)
        board_tree_frame.pack(fill="both", expand=True, padx=10)

        board_cols = ("체크", "번호", "상품명")
        self.board_tree = ttk.Treeview(board_tree_frame, columns=board_cols, show="headings", selectmode="browse")
        self.board_tree.heading("체크", text="선택")
        self.board_tree.heading("번호", text="번호")
        self.board_tree.heading("상품명", text="상품명")
        self.board_tree.column("체크", width=50, anchor="center", stretch=False)
        self.board_tree.column("번호", width=55, anchor="center", stretch=False)
        self.board_tree.column("상품명", width=580, anchor="w")
        self.board_tree.tag_configure("checked", background="#d4edda", foreground="#155724")
        self.board_tree.tag_configure("done", background="#cce5ff", foreground="#004085")
        board_sb_y = ttk.Scrollbar(board_tree_frame, orient="vertical", command=self.board_tree.yview)
        self.board_tree.configure(yscrollcommand=board_sb_y.set)
        board_sb_y.pack(side="right", fill="y")
        self.board_tree.pack(fill="both", expand=True)
        self.board_tree.bind("<Button-1>", self._on_board_click)

        board_bot = ttk.Frame(self.board_frame)
        board_bot.pack(fill="x", padx=10, pady=(4, 4))
        self.lbl_board_count = ttk.Label(board_bot, text="선택: 0개", font=("맑은 고딕", 9, "bold"))
        self.lbl_board_count.pack(side="left")
        ttk.Button(board_bot, text="선택 항목 입력 시작", command=self._on_board_start).pack(side="right")

        # 초기: 자동 모드 표시
        self.auto_frame.pack(fill="x")

        # ── 7) 탭: 로그 / 결과 (항상 표시) ────────────────────
        # 9. 로그와 결과 목록을 탭으로 배치한다.
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=(5, 10))

        log_tab = ttk.Frame(self.notebook)
        self.notebook.add(log_tab, text="  로그  ")
        log_btn_row = ttk.Frame(log_tab)
        log_btn_row.pack(fill="x", anchor="e")
        ttk.Button(log_btn_row, text="로그 지우기", command=self._clear_log).pack(side="right")
        self.log_text = scrolledtext.ScrolledText(
            log_tab, height=15, font=("Consolas", 9), state="disabled", wrap="word"
        )
        self.log_text.pack(fill="both", expand=True)
        self.log_text.tag_config("error", foreground="#cc2200")
        self.log_text.tag_config("ok", foreground="#007700")
        self.log_text.tag_config("info", foreground="#555555")

        result_tab = ttk.Frame(self.notebook)
        self.notebook.add(result_tab, text="  결과  ")
        result_top = ttk.Frame(result_tab)
        result_top.pack(fill="x", pady=(4, 2), padx=4)
        self.lbl_result_summary = ttk.Label(result_top, text="아직 결과 없음", font=("맑은 고딕", 9, "bold"))
        self.lbl_result_summary.pack(side="left")
        ttk.Button(result_top, text="결과 지우기", command=self._clear_results).pack(side="right")
        ttk.Button(result_top, text="전체 다시하기", command=self._on_retry_all).pack(side="right", padx=(0, 4))
        ttk.Button(result_top, text="선택 다시하기", command=self._on_retry_selected).pack(side="right", padx=(0, 4))
        ttk.Button(result_top, text="실패 엑셀 저장", command=self._on_export_failed).pack(side="right", padx=(0, 4))

        tree_frame = ttk.Frame(result_tab)
        tree_frame.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        cols = ("번호", "상품명", "상태", "오류 메시지")
        self.result_tree = ttk.Treeview(tree_frame, columns=cols, show="headings")
        self.result_tree.heading("번호", text="번호")
        self.result_tree.heading("상품명", text="상품명")
        self.result_tree.heading("상태", text="상태")
        self.result_tree.heading("오류 메시지", text="오류 메시지")
        self.result_tree.column("번호", width=55, anchor="center", stretch=False)
        self.result_tree.column("상품명", width=280, anchor="w")
        self.result_tree.column("상태", width=85, anchor="center", stretch=False)
        self.result_tree.column("오류 메시지", width=320, anchor="w")
        sb_y = ttk.Scrollbar(tree_frame, orient="vertical", command=self.result_tree.yview)
        sb_x = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.result_tree.xview)
        self.result_tree.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)
        sb_y.pack(side="right", fill="y")
        sb_x.pack(side="bottom", fill="x")
        self.result_tree.pack(fill="both", expand=True)
        self.result_tree.tag_configure("success", background="#d4edda", foreground="#155724")
        self.result_tree.tag_configure("failed", background="#f8d7da", foreground="#721c24")
        self.result_tree.tag_configure("stopped", background="#fff3cd", foreground="#856404")
        self.result_tree.tag_configure("건너뜀", background="#e2e3e5", foreground="#383d41")

    # 선택된 입력 모드를 읽어 자동 처리 영역과 선택 목록 영역의 표시를 바꾼다.
    def _on_mode_change(self):
        """입력 모드 전환: 자동 ↔ 선택."""
        # 1. 현재 모드에 해당하는 화면을 선택한다.
        if self._mode.get() == "auto":
            self.board_frame.pack_forget()
            self.auto_frame.pack(fill="x", before=self.notebook)
        else:
            self.auto_frame.pack_forget()
            self.board_frame.pack(fill="both", expand=True, before=self.notebook)

    # ── 몰 선택 ───────────────────────────────────────────────

    # 화면에서 선택한 판매처의 설정 사전 또는 None을 반환한다.
    def _get_selected_mall(self):
        """현재 선택된 몰 dict 반환. 없으면 None."""
        # 1. 선택 ID에 대응하는 설정을 찾는다.
        mid = self._selected_mall_id.get()
        for m in self.malls:
            if m["id"] == mid:
                return m
        return None

    # 선택 판매처의 로그인 설정을 읽어 화면 입력란에 반영한다.
    def _on_mall_select(self, *_):
        """라디오버튼 변경 시 ID/PW/URL 필드 자동 업데이트."""
        # 1. 선택한 판매처가 있는지 확인한다.
        m = self._get_selected_mall()
        if not m:
            return
        self.entry_id.delete(0, "end")
        self.entry_id.insert(0, m.get("login_id", ""))
        self.entry_pw.delete(0, "end")
        self.entry_pw.insert(0, m.get("login_pw", ""))
        self.lbl_mall_url.config(
            text=f"로그인: {m['login_url']}  |  등록: {m['reg_url']}"
        )

    # 화면의 현재 로그인 정보를 읽어 선택 판매처의 설정 파일에 저장한다.
    def _on_save_mall(self):
        """현재 선택 몰의 ID/PW를 malls.json 에 저장."""
        # 1. 현재 선택된 판매처와 입력값을 확인한다.
        from mall_login import save_malls
        m = self._get_selected_mall()
        if not m:
            return
        login_id = self.entry_id.get().strip()
        login_pw = self.entry_pw.get().strip()
        if not login_id or not login_pw:
            messagebox.showwarning("없는 값", "ID와 PW를 모두 입력하세요.")
            return
        m["login_id"] = login_id
        m["login_pw"] = login_pw
        save_malls(self.malls)
        self.log(f"[설정] malls.json 저장 완료 ({m['name']} ID={login_id})")

    # 현재 비밀번호 표시 설정을 읽어 입력란의 가림 여부를 바꾼다.
    def _toggle_pw(self):
        # 1. 화면의 표시 선택값을 입력란에 반영한다.
        self._pw_visible = not self._pw_visible
        self.entry_pw.config(show="" if self._pw_visible else "*")

    # ── 로그 ──────────────────────────────────────────────────

    # 진행 메시지를 받아 오류·성공·일반 상태에 맞는 색으로 로그에 추가한다.
    def log(self, msg):
        # 1. 메시지에 포함된 상태 낱말을 확인한다.
        self.log_text.configure(state="normal")
        tag = None
        ml = msg.lower()
        if any(k in ml for k in ("오류", "실패", "error", "fail")):
            tag = "error"
        elif any(k in ml for k in ("완료", "성공", "준비")):
            tag = "ok"
        elif msg.startswith("[") and not tag:
            tag = "info"
        self.log_text.insert("end", msg + "\n", tag)
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    # 화면 로그를 비우고 다시 읽기 상태로 돌린다.
    def _clear_log(self):
        # 1. 로그 영역을 잠시 쓰기 가능하게 바꾼다.
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    # 상품 위치·제목·상태·오류를 받아 결과 표와 집계를 갱신한다.
    def _add_result_ui(self, idx, title, status, error=""):
        """결과 탭 Treeview에 행 추가 및 요약 업데이트 (메인 스레드에서 호출)."""
        # 1. 결과 목록에 이번 상품의 처리 상태를 추가한다.
        self.results.append({"idx": idx, "title": title, "status": status, "error": error})
        tag = "success" if status == "성공" else ("failed" if status == "실패" else "stopped")
        self.result_tree.insert(
            "", "end",
            values=(idx + 1, title[:60], status, error[:120]),
            tags=(tag,)
        )
        self.result_tree.yview_moveto(1.0)
        total = len(self.results)
        success = sum(1 for r in self.results if r["status"] == "성공")
        failed = sum(1 for r in self.results if r["status"] == "실패")
        stopped = sum(1 for r in self.results if r["status"] == "중지")
        parts = [f"총 {total}개", f"성공 {success}", f"실패 {failed}"]
        if stopped:
            parts.append(f"중지 {stopped}")
        self.lbl_result_summary.config(text="  |  ".join(parts))

    # 기존 결과 항목과 새 상태·오류를 받아 결과 목록과 화면 표시를 갱신한다.
    def _update_result_row(self, result_item, new_status, new_error=""):
        """결과 탭 트리뷰에서 특정 항목의 상태를 갱신."""
        # 1. 지정한 항목의 상태와 오류 내용을 바꾼다.
        result_item["status"] = new_status
        result_item["error"] = new_error
        # 트리뷰 전체 재렌더링 (항목 수가 많지 않아 간단히 처리)
        # 2. 바뀐 상태를 반영하도록 결과 표를 다시 그리고 상태별 개수를 갱신한다.
        for row_id in self.result_tree.get_children():
            vals = self.result_tree.item(row_id, "values")
            if vals and int(vals[0]) == result_item["idx"] + 1:
                tag = "success" if new_status == "성공" else ("failed" if new_status == "실패" else ("건너뜀" if new_status == "건너뜀" else "stopped"))
                self.result_tree.item(row_id, values=(vals[0], vals[1], new_status, new_error[:120]), tags=(tag,))
                break
        # 요약 숫자 갱신
        total = len(self.results)
        success = sum(1 for r in self.results if r["status"] == "성공")
        failed = sum(1 for r in self.results if r["status"] == "실패")
        stopped = sum(1 for r in self.results if r["status"] == "중지")
        parts = [f"총 {total}개", f"성공 {success}", f"실패 {failed}"]
        if stopped:
            parts.append(f"중지 {stopped}")
        self.lbl_result_summary.config(text="  |  ".join(parts))

    # 현재 결과 목록과 화면 표를 비우고 결과 안내를 초기화한다.
    def _clear_results(self):
        # 1. 보관된 처리 결과를 지운다.
        self.result_tree.delete(*self.result_tree.get_children())
        self.results.clear()
        self.lbl_result_summary.config(text="아직 결과 없음")

    # 실패 결과의 원본 상품 행만 모아 사용자가 고른 엑셀 파일로 저장한다.
    def _on_export_failed(self):
        """실패 항목만 원본 엑셀 형태로 저장."""
        # 1. 결과 목록에서 실패 항목을 고른다.
        import openpyxl
        failed = [r for r in self.results if r["status"] == "실패"]
        if not failed:
            messagebox.showinfo("없음", "실패 항목이 없습니다.")
            return
        if not self.raw_products:
            messagebox.showwarning("데이터 없음", "원본 상품 데이터가 없습니다.")
            return

        save_path = filedialog.asksaveasfilename(
            title="실패 항목 엑셀 저장",
            defaultextension=".xlsx",
            filetypes=[("Excel 파일", "*.xlsx"), ("모든 파일", "*.*")]
        )
        if not save_path:
            return

        try:
            headers = list(self.raw_products[0].keys())
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "실패항목"
            ws.append(headers)
            for r in failed:
                raw = self.raw_products[r["idx"]]
                ws.append([raw.get(h) for h in headers])
            wb.save(save_path)
            self.log(f"[내보내기] 실패 {len(failed)}개 → {os.path.basename(save_path)}")
            messagebox.showinfo("저장 완료", f"실패 {len(failed)}개 항목 저장 완료\n{save_path}")
        except Exception as e:
            messagebox.showerror("저장 실패", str(e))
            self.log(f"[내보내기 오류] {e}")

    # 상태 문자열을 받아 주 화면의 상태 문구를 바꾼다.
    def set_status(self, text):
        # 1. 상태 라벨의 표시값을 갱신한다.
        self.lbl_status.config(text=text)

    # 필드 ID와 상태를 받아 해당 진행 표시의 색을 갱신한다.
    def _update_step(self, step_id, status):
        """그리드 셀 색상 업데이트. status: 'pending'|'running'|'ok'|'error'"""
        # 1. 필드에 대응하는 라벨을 찾는다.
        lbl = self.step_labels.get(step_id)
        if lbl:
            bg, fg = STEP_COLORS.get(status, STEP_COLORS["pending"])
            lbl.config(bg=bg, fg=fg)

    # 전체 필드의 진행 표시를 대기 상태 색상으로 되돌린다.
    def _reset_steps(self):
        """모든 그리드 셀을 대기(회색)로 초기화."""
        # 1. 대기 상태의 배경색과 글자색을 읽는다.
        bg, fg = STEP_COLORS["pending"]
        for lbl in self.step_labels.values():
            lbl.config(bg=bg, fg=fg)

    # 현재 상품을 해석해 상품명과 전체 목록에서의 위치를 표시한다.
    def update_product_label(self):
        # 1. 상품 목록이 비어 있는지 먼저 확인한다.
        if not self.raw_products:
            return
        mall = self._get_selected_mall()
        data = parse_product(self.raw_products[self.current_idx], mall_id=mall["id"])
        self.lbl_product.config(text=f"상품: {data['title'][:80]}")
        self.lbl_progress.config(text=f"{self.current_idx + 1} / {len(self.raw_products)}")

    # 작업 스레드의 메시지를 받아 화면 스레드에서 로그를 추가하도록 예약한다.
    def _thread_log(self, msg):
        # 1. Tk의 after로 화면 갱신을 전달한다.
        self.root.after(0, lambda: self.log(msg))

    # 입력·이동·자동 처리 단추를 사용할 수 있는 상태로 바꾼다.
    def _enable_controls(self):
        # 1. 상품 입력에 필요한 제어 단추를 활성화한다.
        self.btn_fill.config(state="normal")
        self.btn_next.config(state="normal")
        self.btn_prev.config(state="normal")
        self.btn_goto.config(state="normal")
        self.btn_auto.config(state="normal")

    # ── 엑셀 파일 선택 ────────────────────────────────────────

    # 파일 선택창에서 받은 상품 엑셀 경로를 저장하고 화면에 표시한다.
    def _on_select_excel(self):
        # 1. 입력할 등록 양식 엑셀을 선택한다.
        path = filedialog.askopenfilename(
            title="상품 엑셀 파일 선택",
            filetypes=[("Excel 파일", "*.xlsx *.xls"), ("모든 파일", "*.*")]
        )
        if path:
            self.excel_path = path
            self.lbl_excel.config(text=os.path.basename(path), foreground="black")
            self.log(f"[엑셀] 선택: {path}")
        else:
            self.log("[엑셀] 파일 선택 취소")

    # ── 1. 시작 ───────────────────────────────────────────────

    # 시작 단추 입력을 받아 브라우저 준비 작업을 별도 스레드에서 시작한다.
    def _on_start(self):
        # 1. 시작 단추와 진행 문구를 작업 중 상태로 바꾼다.
        mall = self._get_selected_mall()
        if not mall:
            messagebox.showwarning("몰 선택 필요", "먼저 몰을 선택하세요.")
            return
        self.btn_start.config(state="disabled")
        self.set_status("로딩 중...")
        self.current_idx = 0
        threading.Thread(target=self._start_worker, daemon=True).start()

    # 선택한 엑셀과 판매처 설정을 읽어 상품 목록 및 Chrome 세션을 준비한다.
    def _start_worker(self):
        # 1. 현재 판매처와 입력 파일 선택 상태를 확인한다.
        mall = self._get_selected_mall()

        # 엑셀 선택
        # 2. 엑셀 경로가 없으면 화면에서 선택을 받고 응답을 기다린다.
        excel_path = getattr(self, "excel_path", None)
        if not excel_path:
            result = [None]
            done_event = threading.Event()
            # 화면에서 엑셀을 선택받아 작업 스레드가 읽을 결과에 저장하고 완료를 알린다.
            def ask_file():
                # 1. 파일 선택창의 응답을 공유 변수에 기록한다.
                p = filedialog.askopenfilename(
                    title="상품 엑셀 파일 선택",
                    filetypes=[("Excel 파일", "*.xlsx *.xls"), ("모든 파일", "*.*")]
                )
                result[0] = p
                if p:
                    self.excel_path = p
                    self.lbl_excel.config(text=os.path.basename(p), foreground="black")
                done_event.set()
            self.root.after(0, ask_file)
            done_event.wait()
            excel_path = result[0]
            if not excel_path:
                self._thread_log("    엑셀 파일 선택 취소. 시작 중단.")
                self.root.after(0, lambda: self.btn_start.config(state="normal"))
                return

        self._thread_log(f"[1] 엑셀 데이터 로딩 중... ({mall['name']})")
        # 3. 선택 파일을 읽어 자동 입력 대상 상품을 준비한다.
        try:
            self.raw_products = load_products(excel_path)
            self._thread_log(f"    총 {len(self.raw_products)}개 상품 로딩 완료")
        except Exception as e:
            self._thread_log(f"    엑셀 로딩 실패: {e}")
            self.root.after(0, lambda: self.btn_start.config(state="normal"))
            return

        self._thread_log(f"\n[2] Chrome 시작 → {mall['login_url']}")
        # 4. Chrome을 시작하고 판매처 로그인 준비를 한다.
        try:
            options = Options()
            options.add_experimental_option("excludeSwitches", ["enable-automation"])
            options.add_experimental_option("useAutomationExtension", False)
            options.add_argument("--disable-blink-features=AutomationControlled")
            self.driver = webdriver.Chrome(options=options)
            self.driver.maximize_window()
        except Exception as e:
            self._thread_log(f"    Chrome 시작 실패: {e}")
            self.root.after(0, lambda: self.btn_start.config(state="normal"))
            return

        # mall_login 모듈로 로그인
        self._thread_log(f"\n[3] 자동 로그인 시도... ({mall['name']})")
        # 현재 GUI entry의 값으로 mall config 업데이트 (사용자가 수정했을 수 있음)
        # 5. 화면에서 바뀐 로그인 값을 현재 판매처 설정에 반영한다.
        mall["login_id"] = self.entry_id.get().strip() or mall["login_id"]
        mall["login_pw"] = self.entry_pw.get().strip() or mall["login_pw"]

        # 6. 로그인 모듈로 폼을 제출하고 필요하면 수동 입력을 기다린다.
        try:
            from mall_login import perform_login
            ok = perform_login(self.driver, mall, self._thread_log)
            if ok:
                self._thread_log("    로그인 폼 제출 완료")
            else:
                self._thread_log("    로그인 폼 제출 실패 (수동 로그인 필요)")
        except Exception as e:
            self._thread_log(f"    자동 로그인 실패: {e}")

        # F2/F3 핫키
        # 7. 로그인 입력 단축키를 등록한 뒤 주소 변화를 감시한다.
        self._setup_hotkeys(mall)

        self.root.after(0, lambda: self.set_status("로그인 시도 중..."))
        self.root.after(0, lambda: self.btn_login_done.config(state="normal"))
        self.root.after(0, self.update_product_label)

        threading.Thread(target=self._login_watcher, daemon=True).start()

    # 판매처 설정을 받아 로그인 입력용 F2·F3 단축키 처리 함수를 등록한다.
    def _setup_hotkeys(self, mall):
        # 1. 현재 브라우저에 전달할 단축키 동작을 준비한다.
        # F2 입력을 받아 현재 판매처의 로그인 ID를 브라우저 입력 위치에 전달한다.
        def on_f2():
            # 1. 판매처 로그인 ID를 읽는다.
            try:
                active = self.driver.switch_to.active_element
                active.clear()
                active.send_keys(mall["login_id"])
                self._thread_log("[F2] ID 입력 완료")
            except Exception as e:
                self._thread_log(f"[F2] 실패: {e}")

        # F3 입력을 받아 현재 판매처의 비밀번호를 브라우저 입력 위치에 전달한다.
        def on_f3():
            # 1. 판매처 비밀번호 값을 읽는다.
            try:
                active = self.driver.switch_to.active_element
                active.clear()
                active.send_keys(mall["login_pw"])
                self._thread_log("[F3] PW 입력 완료")
            except Exception as e:
                self._thread_log(f"[F3] 실패: {e}")

        # 2. F2는 ID, F3는 비밀번호를 현재 브라우저 입력 위치에 전달하도록 등록한다.
        keyboard.on_press_key("f2", lambda _: on_f2(), suppress=True)
        keyboard.on_press_key("f3", lambda _: on_f3(), suppress=True)

    # ── 로그인 URL 감시 ─────────────────────────────────────

    # 브라우저 주소를 관찰해 로그인 페이지를 벗어나면 화면 상태를 갱신한다.
    def _login_watcher(self):
        # 1. 로그인 대기 중인 브라우저 상태를 확인한다.
        self._thread_log("[감시] 로그인 완료 감시 시작...")
        # 2. 주소에서 login이 사라지면 화면 스레드에 등록 페이지 이동을 요청한다.
        while True:
            time.sleep(0.5)
            try:
                url = self.driver.current_url
                if "login" not in url.lower() and self.btn_login_done.cget("state") != "disabled":
                    self._thread_log("[감시] 로그인 감지 → 등록페이지 자동 이동")
                    self.root.after(0, self._on_login_done)
                    break
            except Exception:
                break

    # ── 2. 등록페이지 이동 ───────────────────────────────────

    # 로그인 완료 입력을 받아 등록 페이지 이동 작업을 시작한다.
    def _on_login_done(self):
        # 1. 입력 단추와 상태 문구를 이동 중 상태로 바꾼다.
        self.btn_login_done.config(state="disabled")
        try:
            # 2. 로그인 완료 후에는 로그인용 단축키를 해제한다.
            keyboard.unhook_all()
        except Exception:
            pass
        self.set_status("등록 페이지로 이동 중...")
        threading.Thread(target=self._goto_reg_page, daemon=True).start()

    # 판매처 설정의 등록 주소로 이동하고 상품 입력 제어를 준비한다.
    def _goto_reg_page(self):
        # 1. 현재 판매처의 등록 페이지 주소를 읽는다.
        mall = self._get_selected_mall()
        reg_url = mall["reg_url"]
        # 2. 등록 페이지를 열고 입력·상품 이동 단추를 활성화한다.
        try:
            self.driver.get(reg_url)
            self._thread_log(f"\n[3] 등록 페이지 이동: {reg_url}")
            time.sleep(2)
            self._thread_log("    등록 페이지 준비 완료!")
        except Exception as e:
            self._thread_log(f"    등록 페이지 이동 실패: {e}")

        self.root.after(0, lambda: self.set_status(f"준비 완료 ({self.current_idx+1}번)"))
        self.root.after(0, self._enable_controls)
        self.root.after(0, self.update_product_label)

    # 다음 상품 입력을 위해 등록 페이지를 다시 열고 이동 시도 결과를 반환한다.
    def _goto_next_page(self):
        # 1. 현재 등록 주소와 열려 있는 알림창을 확인한다.
        mall = self._get_selected_mall()
        reg_url = mall["reg_url"]
        # 2. 남아 있는 알림창을 수락한 뒤 등록 주소로 이동한다.
        try:
            alert = self.driver.switch_to.alert
            alert.accept()
            time.sleep(0.5)
        except Exception:
            pass
        try:
            self.driver.get(reg_url)
            time.sleep(3)
            return True
        except Exception as e:
            # 3. 이동 도중 알림 때문에 실패하면 한 번 더 알림을 처리하고 이동한다.
            try:
                alert = self.driver.switch_to.alert
                self._thread_log(f"  [alert-2] 수락: {alert.text}")
                alert.accept()
                time.sleep(0.5)
                self.driver.get(reg_url)
                time.sleep(3)
                return True
            except Exception as e2:
                self._thread_log(f"  [페이지 이동 실패] {e2}")
                return False

    # ── 수동: 입력 ───────────────────────────────────────────

    # 현재 상품 입력 요청을 받아 별도 작업 스레드에서 입력을 시작한다.
    def _on_fill(self):
        # 1. 입력 중 사용할 수 없는 단추를 비활성화한다.
        self.btn_fill.config(state="disabled")
        self.btn_submit.config(state="disabled")
        self.btn_auto.config(state="disabled")
        self.set_status(f"입력 중... ({self.current_idx + 1}번)")
        threading.Thread(target=self._fill_worker, daemon=True).start()

    # 필드 입력 함수에 넘길 상태 알림 함수를 만들어 반환한다.
    def _make_step_callback(self):
        """fill_product용 step_callback 생성. 메인 스레드에서 그리드 업데이트."""
        # 1. 화면 스레드로 필드 상태를 전달하는 함수를 구성한다.
        # 필드 ID와 상태를 받아 화면에서 진행 표시를 갱신하도록 예약한다.
        def on_step(step_id, status):
            # 1. Tk의 after를 통해 상태 갱신을 전달한다.
            self.root.after(0, lambda: self._update_step(step_id, status))
        return on_step

    # 현재 상품을 입력 사전으로 바꾸어 fill_product에 전달하고 결과를 화면에 알린다.
    def _fill_worker(self):
        # 1. 현재 판매처와 상품 원본을 읽는다.
        mall = self._get_selected_mall()
        raw = self.raw_products[self.current_idx]
        data = parse_product(raw, mall_id=mall["id"])

        self.root.after(0, self._reset_steps)

        self._thread_log(f"\n{'='*50}")
        self._thread_log(f"상품 [{self.current_idx+1}/{len(self.raw_products)}] 입력 시작  [{mall['name']}]")
        self._thread_log(f"{data['title'][:60]}")
        self._thread_log(f"{'='*50}")

        # 2. 현재 상품 사전을 fill_product에 넘기고 완료 시 등록 단추를 활성화한다.
        try:
            fill_product(self.driver, data, mall_id=mall["id"],
                         log_func=self._thread_log, step_callback=self._make_step_callback())
            self._thread_log("\n  모든 필드 입력 완료!")
            self.root.after(0, lambda: self.set_status(f"입력 완료 ({self.current_idx+1}번) - [확인(등록)] 클릭"))
            self.root.after(0, lambda: self.btn_submit.config(state="normal"))
        except Exception as e:
            self._thread_log(f"\n  [오류] {e}")
            self.root.after(0, lambda: self.set_status("입력 오류"))

        # 3. 입력 작업 종료 후 입력 및 자동 처리 단추를 복원한다.
        self.root.after(0, lambda: self.btn_fill.config(state="normal"))
        self.root.after(0, lambda: self.btn_auto.config(state="normal"))

    # ── 수동: 확인(등록) ─────────────────────────────────────

    # 등록 요청을 받아 등록 단추 처리 작업을 별도 스레드에서 시작한다.
    def _on_submit(self):
        # 1. 등록 단추를 비활성화하고 작업 상태를 표시한다.
        self.btn_submit.config(state="disabled")
        self.set_status("등록 중...")
        threading.Thread(target=self._submit_worker, daemon=True).start()

    # 현재 입력 화면의 등록 함수를 호출하고 완료 또는 오류를 화면에 알린다.
    def _submit_worker(self):
        # 1. 등록 단추 처리 함수의 실행 결과를 확인한다.
        try:
            click_submit(self.driver, log_func=self._thread_log)
            self._thread_log("  등록 처리 완료")
            self.root.after(0, lambda: self.set_status(f"등록 완료 ({self.current_idx+1}번)"))
        except Exception as e:
            self._thread_log(f"  [등록 오류] {e}")
            self.root.after(0, lambda: self.set_status("등록 오류"))

    # ── 자동 등록 ────────────────────────────────────────────

    # 현재 상품부터 자동 입력·등록 반복을 시작하도록 실행 상태와 단추를 바꾼다.
    def _on_auto(self):
        # 1. 자동 실행 표시를 켜고 중지 단추를 활성화한다.
        self.auto_running = True
        self.btn_auto.config(state="disabled")
        self.btn_auto_stop.config(state="normal")
        self.btn_fill.config(state="disabled")
        self.btn_submit.config(state="disabled")
        start_n = self.current_idx + 1
        mall = self._get_selected_mall()
        self.set_status(f"자동 등록 시작 ({start_n}번부터) [{mall['name']}]")
        self.log(f"\n{'#'*50}")
        self.log(f"  ▶▶ 자동 등록 모드 시작 ({start_n}번부터) [{mall['name']}]")
        self.log(f"{'#'*50}")
        threading.Thread(target=self._auto_worker, daemon=True).start()

    # 중지 요청을 받아 자동 반복 상태를 끈다.
    def _on_auto_stop(self):
        # 1. 자동 실행 표시를 거짓으로 바꾼다.
        self.auto_running = False
        self.btn_auto_stop.config(state="disabled")
        self.log("\n  [자동 등록] 중지 요청됨. 현재 작업 완료 후 멈춤.")

    # 현재 상품 위치부터 입력·등록·결과 기록·다음 상품 이동을 반복한다.
    def _auto_worker(self):
        # 1. 현재 판매처 설정과 반복 시작 위치를 확인한다.
        mall = self._get_selected_mall()
        # 2. 중지 요청이 없고 상품이 남아 있으면 현재 상품부터 반복한다.
        while self.auto_running and self.current_idx < len(self.raw_products):
            idx = self.current_idx
            raw = self.raw_products[idx]
            # 3. 판매처 분류코드 사전을 사용해 화면 입력 사전으로 변환한다.
            data = parse_product(raw, mall_id=mall["id"])

            self._thread_log(f"\n{'='*50}")
            self._thread_log(f"[자동] 상품 [{idx+1}/{len(self.raw_products)}] [{mall['name']}]")
            self._thread_log(f"{data['title'][:60]}")
            self._thread_log(f"{'='*50}")

            # 4. 상품 위치와 필드별 진행 표시를 갱신한다.
            self.root.after(0, lambda i=idx: self.set_status(f"[자동] 입력 중... ({i+1}번)"))
            self.root.after(0, self.update_product_label)
            self.root.after(0, self._reset_steps)

            # 5. 이번 상품의 입력 오류 메시지를 별도 목록으로 수집한다.
            fill_errors = []

            # 입력 메시지를 화면 로그에 전달하면서 실패를 나타내는 메시지를 별도 목록에 모은다.
            def _tracking_log(msg, _fe=fill_errors):
                # 1. 진행 로그를 전달하고 오류 낱말 포함 여부를 검사한다.
                self._thread_log(msg)
                ml = msg.lower()
                if any(k in ml for k in ("실패", "오류", "error", "fail", "못 찾음")):
                    _fe.append(msg.strip())

            # 6. 한 상품을 fill_product로 입력하며 예외가 나면 실패 기록 후 반복을 멈춘다.
            try:
                fill_product(self.driver, data, mall_id=mall["id"],
                             log_func=_tracking_log, step_callback=self._make_step_callback())
                self._thread_log("  입력 완료")
            except Exception as e:
                self._thread_log(f"  [입력 오류] {e}")
                self.root.after(0, lambda t=data["title"], err=str(e): self._add_result_ui(idx, t, "실패", err))
                self.root.after(0, lambda: self.set_status("자동 등록 오류 - 중지됨"))
                break

            # 7. 입력 오류 로그가 있으면 등록하지 않고 실패 기록 후 다음 상품으로 이동한다.
            if fill_errors:
                err_summary = " / ".join(fill_errors[:3])
                self._thread_log(f"  ⚠ 입력 중 오류 발생 → 결과: 실패  ({err_summary})")
                self.root.after(0, lambda t=data["title"], err=err_summary: self._add_result_ui(idx, t, "실패", err))
                self.root.after(0, lambda: self.notebook.select(1))
                self.current_idx += 1
                if self.current_idx < len(self.raw_products):
                    self.root.after(0, self.update_product_label)
                    if not self._goto_next_page():
                        break
                continue

            # 8. 등록 직전 중지 요청을 다시 확인한다.
            if not self.auto_running:
                self.root.after(0, lambda t=data["title"]: self._add_result_ui(idx, t, "중지"))
                break

            # 9. click_submit으로 등록을 시도하고 알림·주소 확인 결과를 기록한다.
            self.root.after(0, lambda i=idx: self.set_status(f"[자동] 등록 중... ({i+1}번)"))
            ok = click_submit(self.driver, log_func=self._thread_log)
            if ok:
                self._thread_log(f"  [{idx+1}번] 등록 완료!")
                self.root.after(0, lambda t=data["title"]: self._add_result_ui(idx, t, "성공"))
            else:
                self._thread_log(f"  [{idx+1}번] 등록 실패 (다음 상품으로 계속)")
                self.root.after(0, lambda t=data["title"]: self._add_result_ui(idx, t, "실패", "등록 유효성 오류"))

            if not self.auto_running:
                break

            # 10. 상품 위치를 증가시키고 다음 등록 페이지를 연다.
            self.current_idx += 1
            if self.current_idx >= len(self.raw_products):
                self._thread_log("\n  모든 상품 등록 완료! 축하합니다 🎉")
                break

            self._thread_log(f"\n  다음 상품으로 이동... ({self.current_idx+1}번)")
            self.root.after(0, self.update_product_label)
            if not self._goto_next_page():
                break

        # 11. 반복 종료 후 실행 표시·단추·현재 상품 안내를 복원한다.
        self.auto_running = False
        self.root.after(0, lambda: self.btn_auto.config(state="normal"))
        self.root.after(0, lambda: self.btn_auto_stop.config(state="disabled"))
        self.root.after(0, lambda: self.btn_fill.config(state="normal"))
        end_n = self.current_idx + 1
        self.root.after(0, lambda: self.set_status(f"자동 등록 종료 (현재: {end_n}번)"))
        self.root.after(0, self.update_product_label)
        self.root.after(0, lambda: self.notebook.select(1))

    # ── 이전/다음/이동 ───────────────────────────────────────

    # 다음 상품이 있으면 현재 위치를 한 칸 늘리고 입력 페이지를 준비한다.
    def _on_next(self):
        # 1. 마지막 상품인지 확인한다.
        if self.current_idx < len(self.raw_products) - 1:
            self.current_idx += 1
            self.update_product_label()
            self.btn_submit.config(state="disabled")
            self.log(f"\n  ▶ {self.current_idx + 1}번 상품")
            self.set_status(f"대기 ({self.current_idx+1}번)")

    # 이전 상품이 있으면 현재 위치를 한 칸 줄이고 입력 페이지를 준비한다.
    def _on_prev(self):
        # 1. 첫 상품보다 앞인지 확인한다.
        if self.current_idx > 0:
            self.current_idx -= 1
            self.update_product_label()
            self.btn_submit.config(state="disabled")
            self.log(f"\n  ◀ {self.current_idx + 1}번 상품")
            self.set_status(f"대기 ({self.current_idx+1}번)")

    # 화면의 상품 번호를 읽어 범위 안에 있으면 해당 상품 위치로 이동한다.
    def _on_goto(self):
        # 1. 입력 번호가 숫자인지 확인한다.
        txt = self.entry_goto.get().strip()
        if txt.isdigit():
            idx = int(txt) - 1
            idx = max(0, min(idx, len(self.raw_products) - 1))
            self.current_idx = idx
            self.update_product_label()
            self.btn_submit.config(state="disabled")
            self.log(f"\n  → {self.current_idx + 1}번 상품")
            self.set_status(f"대기 ({self.current_idx+1}번)")

    # ── 다시하기 ─────────────────────────────────────────────

    # ── 선택 보드 ─────────────────────────────────────────────

    # 별도로 선택한 엑셀을 읽어 입력 대상 선택 목록에 상품을 표시한다.
    def _on_board_load(self):
        # 1. 선택 목록용 상품 파일을 고른다.
        path = filedialog.askopenfilename(
            title="선택 보드 - 엑셀 파일 선택",
            filetypes=[("Excel 파일", "*.xlsx *.xls"), ("모든 파일", "*.*")]
        )
        if not path:
            return
        try:
            self.board_products = load_products(path)
        except Exception as e:
            messagebox.showerror("오류", f"엑셀 로드 실패:\n{e}")
            return
        self.lbl_board_excel.config(text=os.path.basename(path), foreground="black")
        self.board_tree.delete(*self.board_tree.get_children())
        for i, raw in enumerate(self.board_products):
            title = str(raw.get("상품명") or f"상품 {i+1}")
            self.board_tree.insert("", "end", iid=str(i), values=("○", i + 1, title[:100]))
        self._update_board_count()
        self.log(f"[선택 보드] {len(self.board_products)}개 상품 로드 완료")

    # 마우스 이벤트를 받아 해당 상품의 선택 여부를 토글한다.
    def _on_board_click(self, event):
        # 1. 누른 위치의 상품 행을 찾는다.
        row_id = self.board_tree.identify_row(event.y)
        if not row_id:
            return
        vals = self.board_tree.item(row_id, "values")
        if vals[0] == "✅":   # 이미 등록 완료된 항목은 토글 불가
            return
        if vals[0] == "✓":
            self.board_tree.item(row_id, values=("○", vals[1], vals[2]), tags=())
        else:
            self.board_tree.item(row_id, values=("✓", vals[1], vals[2]), tags=("checked",))
        self._update_board_count()

    # 선택 목록에서 아직 완료되지 않은 상품을 모두 선택한다.
    def _board_select_all(self):
        # 1. 표시된 상품 행의 완료 상태를 확인한다.
        for row_id in self.board_tree.get_children():
            vals = self.board_tree.item(row_id, "values")
            if vals[0] != "✅":
                self.board_tree.item(row_id, values=("✓", vals[1], vals[2]), tags=("checked",))
        self._update_board_count()

    # 선택 목록에서 완료 표시를 제외한 상품의 선택을 해제한다.
    def _board_deselect_all(self):
        # 1. 표시된 상품 행을 순회한다.
        for row_id in self.board_tree.get_children():
            vals = self.board_tree.item(row_id, "values")
            if vals[0] != "✅":
                self.board_tree.item(row_id, values=("○", vals[1], vals[2]), tags=())
        self._update_board_count()

    # 선택 목록의 체크 상태를 읽어 선택된 상품 수를 표시한다.
    def _update_board_count(self):
        # 1. 선택 표시가 있는 행 수를 센다.
        count = sum(
            1 for rid in self.board_tree.get_children()
            if self.board_tree.item(rid, "values")[0] == "✓"
        )
        self.lbl_board_count.config(text=f"선택: {count}개")

    # 선택 목록의 상품 위치들을 모아 선택 상품 입력 작업을 시작한다.
    def _on_board_start(self):
        # 1. 선택된 상품과 브라우저 준비 여부를 확인한다.
        selected = [
            int(rid) for rid in self.board_tree.get_children()
            if self.board_tree.item(rid, "values")[0] == "✓"
        ]
        if not selected:
            messagebox.showwarning("선택 없음", "체크된 상품이 없습니다.")
            return
        if not self.driver:
            messagebox.showwarning("브라우저 없음", "먼저 Chrome을 시작하세요.")
            return
        threading.Thread(target=self._board_fill_worker, args=(selected,), daemon=True).start()

    # 선택된 상품 위치 목록을 받아 입력 후 등록 여부를 확인하고 완료 표시를 갱신한다.
    def _board_fill_worker(self, indices):
        # 1. 현재 판매처와 선택된 상품 개수를 읽는다.
        mall = self._get_selected_mall()
        total = len(indices)
        self._thread_log(f"\n{'#'*50}")
        self._thread_log(f"  ■ 선택 보드 입력 시작 ({total}개) [{mall['name']}]")
        self._thread_log(f"{'#'*50}")

        # 2. 선택한 상품 위치만 순서대로 읽어 입력 사전을 만든다.
        for i, idx in enumerate(indices):
            raw = self.board_products[idx]
            data = parse_product(raw, mall_id=mall["id"])
            title = data["title"]

            self._thread_log(f"\n{'='*50}")
            self._thread_log(f"[선택 보드 {i+1}/{total}] [{idx+1}번] {title[:50]}")
            self._thread_log(f"{'='*50}")

            self.root.after(0, self._reset_steps)
            self.root.after(0, lambda t=title: self.set_status(f"[선택 보드] 이동 중... {t[:30]}"))

            # 3. 매 상품마다 등록 페이지로 이동한다.
            if not self._goto_next_page():
                self._thread_log("  페이지 이동 실패 → 중단")
                break

            self.root.after(0, lambda t=title: self.set_status(f"[선택 보드] 입력 중... {t[:30]}"))

            fill_errors = []

            # 입력 메시지를 화면 로그에 전달하면서 실패를 나타내는 메시지를 별도 목록에 모은다.
            def _tracking_log(msg, _fe=fill_errors):
                # 1. 진행 로그를 전달하고 오류 낱말 포함 여부를 검사한다.
                self._thread_log(msg)
                if any(k in msg.lower() for k in ("실패", "오류", "error", "fail", "못 찾음")):
                    _fe.append(msg.strip())

            try:
                # 4. 상품 필드를 채우고 오류 메시지를 수집한다.
                fill_product(self.driver, data, mall_id=mall["id"],
                             log_func=_tracking_log,
                             step_callback=self._make_step_callback())
                self._thread_log("  입력 완료 → 등록 여부 확인 중...")
            except Exception as e:
                self._thread_log(f"  [입력 오류] {e}")
                continue

            # 시스템 창으로 등록 여부 확인
            # 5. 등록 여부는 화면 확인창으로 물어 응답을 기다린다.
            confirm_result = [None]
            confirm_event = threading.Event()
            err_hint = f"\n⚠ 오류: {fill_errors[0][:60]}" if fill_errors else ""
            msg_body = f"[{idx+1}번] {title[:50]}{err_hint}\n\n등록하시겠습니까?"

            # 상품 확인 문구를 받아 등록 여부 응답을 보관하고 작업 스레드에 완료를 알린다.
            def ask_confirm(_msg=msg_body):
                # 1. 확인창 응답을 공유 변수에 저장한다.
                confirm_result[0] = messagebox.askyesno("등록 확인", _msg)
                confirm_event.set()

            self.root.after(0, ask_confirm)
            confirm_event.wait()

            # 6. 동의한 상품을 등록하고 성공한 행을 완료로 표시한다.
            if confirm_result[0]:
                self.root.after(0, lambda t=title: self.set_status(f"[선택 보드] 등록 중... {t[:30]}"))
                ok = click_submit(self.driver, log_func=self._thread_log)
                if ok:
                    self._thread_log(f"  [{idx+1}번] 등록 완료!")
                    self.root.after(0, lambda rid=str(idx): self._board_mark_done(rid))
                else:
                    self._thread_log(f"  [{idx+1}번] 등록 실패")
            else:
                self._thread_log(f"  [{idx+1}번] 건너뜀")

        self._thread_log("\n  ■ 선택 보드 완료")
        self.root.after(0, lambda: self.set_status("선택 보드 완료"))

    # 상품 행 ID를 받아 해당 선택 목록 행에 완료 표시를 적용한다.
    def _board_mark_done(self, row_id):
        """등록 완료된 행을 ✅로 표시하고 파란색으로 변경."""
        # 1. 대상 행의 현재 표시값을 읽는다.
        try:
            vals = self.board_tree.item(row_id, "values")
            self.board_tree.item(row_id, values=("✅", vals[1], vals[2]), tags=("done",))
            self._update_board_count()
        except Exception:
            pass

    # ── 다시하기 ─────────────────────────────────────────────

    # 결과 표에서 선택한 상품을 찾아 재입력 작업을 시작한다.
    def _on_retry_selected(self):
        """결과 탭에서 선택된 행 1개 재시도."""
        # 1. 선택된 결과 행과 원본 상품 위치를 확인한다.
        selected = self.result_tree.selection()
        if not selected:
            messagebox.showwarning("선택 없음", "결과 목록에서 항목을 먼저 클릭하세요.")
            return
        if not self.driver:
            messagebox.showwarning("브라우저 없음", "먼저 Chrome을 시작하세요.")
            return
        row_id = selected[0]
        vals = self.result_tree.item(row_id, "values")
        idx_num = int(vals[0]) - 1  # 0-based
        target = next((r for r in self.results if r["idx"] == idx_num), None)
        if target is None:
            return
        queue = [target]
        threading.Thread(target=self._retry_worker, args=(queue,), daemon=True).start()

    # 현재 결과 목록 전체를 재입력 작업에 전달한다.
    def _on_retry_all(self):
        """결과 목록 전체 재시도."""
        # 1. 재입력할 결과가 있는지 확인한다.
        if not self.results:
            messagebox.showwarning("결과 없음", "재시도할 결과가 없습니다.")
            return
        if not self.driver:
            messagebox.showwarning("브라우저 없음", "먼저 Chrome을 시작하세요.")
            return
        queue = list(self.results)
        threading.Thread(target=self._retry_worker, args=(queue,), daemon=True).start()

    # 재입력할 결과 목록을 받아 상품별 입력 후 등록 여부를 확인하고 상태를 갱신한다.
    def _retry_worker(self, queue):
        """재시도 큐 처리: 입력만 하고 시스템 창으로 등록 여부 확인."""
        # 1. 판매처 설정과 처리할 상품 목록을 준비한다.
        mall = self._get_selected_mall()
        total = len(queue)
        self._thread_log(f"\n{'#'*50}")
        self._thread_log(f"  ↩ 다시하기 시작 ({total}개) [{mall['name']}]")
        self._thread_log(f"{'#'*50}")

        # 2. 재입력 목록을 순회하며 중지 상태와 원본 상품 위치를 확인한다.
        for i, result_item in enumerate(queue):
            if not self.auto_running and i > 0:
                break

            idx = result_item["idx"]
            raw = self.raw_products[idx]
            data = parse_product(raw, mall_id=mall["id"])
            title = data["title"]

            self._thread_log(f"\n{'='*50}")
            self._thread_log(f"[다시하기 {i+1}/{total}] [{idx+1}번] {title[:50]}")
            self._thread_log(f"{'='*50}")

            self.root.after(0, self._reset_steps)
            self.root.after(0, lambda t=title: self.set_status(f"[다시하기] 이동 중... {t[:30]}"))

            # 등록 페이지 이동
            # 3. 등록 페이지 이동이 실패하면 재입력을 멈춘다.
            if not self._goto_next_page():
                self._thread_log("  [다시하기] 페이지 이동 실패 → 중단")
                break

            self.root.after(0, lambda t=title: self.set_status(f"[다시하기] 입력 중... {t[:30]}"))

            # 폼 입력 (submit 클릭 없이)
            fill_errors = []

            # 입력 메시지를 화면 로그에 전달하면서 실패를 나타내는 메시지를 별도 목록에 모은다.
            def _tracking_log(msg, _fe=fill_errors):
                # 1. 진행 로그를 전달하고 오류 낱말 포함 여부를 검사한다.
                self._thread_log(msg)
                ml = msg.lower()
                if any(k in ml for k in ("실패", "오류", "error", "fail", "못 찾음")):
                    _fe.append(msg.strip())

            # 4. 상품 입력을 수행하고 실패하면 해당 결과를 갱신한다.
            try:
                fill_product(self.driver, data, mall_id=mall["id"],
                             log_func=_tracking_log,
                             step_callback=self._make_step_callback())
                self._thread_log("  입력 완료 → 등록 여부 확인 중...")
            except Exception as e:
                self._thread_log(f"  [입력 오류] {e}")
                self.root.after(0, lambda ri=result_item: self._update_result_row(ri, "실패", "입력 오류"))
                continue

            # 시스템 창으로 등록 여부 확인 (메인 스레드에서 실행)
            # 5. 등록 여부 확인창의 응답을 공유 변수로 전달받는다.
            confirm_result = [None]
            confirm_event = threading.Event()

            err_hint = f"\n⚠ 오류: {fill_errors[0][:60]}" if fill_errors else ""
            msg_body = f"[{idx+1}번] {title[:50]}{err_hint}\n\n등록하시겠습니까?"

            # 상품 확인 문구를 받아 등록 여부 응답을 보관하고 작업 스레드에 완료를 알린다.
            def ask_confirm(_msg=msg_body):
                # 1. 확인창 응답을 공유 변수에 저장한다.
                confirm_result[0] = messagebox.askyesno("등록 확인", _msg)
                confirm_event.set()

            self.root.after(0, ask_confirm)
            confirm_event.wait()

            # 6. 등록 또는 건너뜀 결과를 기존 결과 항목에 반영한다.
            if confirm_result[0]:
                self.root.after(0, lambda t=title: self.set_status(f"[다시하기] 등록 중... {t[:30]}"))
                ok = click_submit(self.driver, log_func=self._thread_log)
                if ok:
                    self._thread_log(f"  [{idx+1}번] 등록 완료!")
                    self.root.after(0, lambda ri=result_item: self._update_result_row(ri, "성공"))
                else:
                    self._thread_log(f"  [{idx+1}번] 등록 실패")
                    self.root.after(0, lambda ri=result_item: self._update_result_row(ri, "실패", "등록 유효성 오류"))
            else:
                self._thread_log(f"  [{idx+1}번] 건너뜀")
                self.root.after(0, lambda ri=result_item: self._update_result_row(ri, "건너뜀"))

        self._thread_log("\n  ↩ 다시하기 완료")
        self.root.after(0, lambda: self.set_status("다시하기 완료"))
        self.root.after(0, lambda: self.notebook.select(1))

    # ── 종료 ─────────────────────────────────────────────────

    # 종료 입력을 받아 자동 반복을 끄고 브라우저와 화면을 닫는다.
    def _on_stop(self):
        # 1. 자동 처리 중이면 종료 의사를 확인한다.
        if self.auto_running:
            if not messagebox.askyesno("종료", "자동 등록이 진행 중입니다.\n정말 종료하시겠습니까?"):
                return
        # 2. 자동 반복을 끄고 단축키·임시 이미지·브라우저·창을 정리한다.
        self.auto_running = False
        try:
            keyboard.unhook_all()
        except Exception:
            pass
        cleanup_temp()
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
        self.root.destroy()

    # 창 닫기 동작을 종료 처리와 연결하고 화면 이벤트 처리를 시작한다.
    def run(self):
        # 1. 종료 이벤트 처리 함수를 등록한다.
        self.root.protocol("WM_DELETE_WINDOW", self._on_stop)
        self.root.mainloop()


if __name__ == "__main__":
    app = App()
    app.run()
