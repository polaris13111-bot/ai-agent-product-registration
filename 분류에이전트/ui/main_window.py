# 분류 에이전트의 파일·판매처·모델 선택 화면과 진행 표시를 구성한다.
# 화면 설정을 run_batch에 전달하고 작업 큐의 이벤트를 로그·진행률·완료 안내로 바꾼다.
# ui/main_window.py
import os
import json
import threading
from queue import Empty, Queue
import tkinter as tk
from tkinter import filedialog, ttk
from core.model_transport import DEFAULT_MODEL
from core.pipeline import run_batch

# ── 사용자 환경 저장 경로(원하면 여기만 수정) ──
# 사용자 홈의 설정 파일은 화면 선택값 보관용이며 AI 키 저장소로 사용하지 않는다.
CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".ai_classifier_6")
CONFIG_PATH = os.path.join(CONFIG_DIR, "ui_prefs.json")

# ── 모던 라이트 컬러 팔레트 ──
# 화면 색상 설정이며 분류 규칙·점수에는 관여하지 않는다.
COLORS = {
    "bg_main": "#f8f9fa",        # 메인 배경 (밝은 그레이)
    "bg_card": "#ffffff",        # 카드 배경 (순백)
    "bg_header": "#667eea",      # 헤더 그라데이션 시작 (보라-파랑)
    "accent": "#667eea",         # 포인트 컬러 (보라-파랑)
    "accent_hover": "#5a67d8",   # 포인트 호버
    "accent_secondary": "#764ba2", # 보조 포인트 (보라)
    "text_primary": "#2d3748",   # 주요 텍스트 (다크 그레이)
    "text_secondary": "#718096", # 보조 텍스트
    "text_white": "#ffffff",     # 흰색 텍스트
    "input_bg": "#ffffff",       # 입력 필드 배경
    "input_border": "#e2e8f0",   # 입력 필드 테두리
    "success": "#48bb78",        # 성공 색상
    "warning": "#ed8936",        # 경고 색상
    "error": "#f56565",          # 에러 색상
    "log_bg": "#1a202c",         # 로그 배경 (다크)
    "log_text": "#e2e8f0",       # 로그 텍스트
    "separator": "#e2e8f0",      # 구분선
    "shadow": "#cbd5e0",         # 그림자 색상
    "btn_run": "#48bb78",        # 실행 버튼 색상 (그린)
    "btn_run_hover": "#38a169",  # 실행 버튼 호버
}

# 분류표·상품 파일·판매처·모델을 선택하고 분류 진행률과 결과 로그를 보여 주는 화면이다.
class MainWindow:
    # 부모 Tk 창을 받아 분류 설정·판매처 목록·진행률·로그 화면을 구성한다.
    def __init__(self, master):
        # 1. 부모 창의 크기와 기본 표시 상태를 정한다.
        self.master = master
        self.master.geometry("900x720")
        self.master.configure(bg=COLORS["bg_main"])
        self.master.title("AI 통합분류기 6")
        self.avail_models = {}  # 라벨 -> 모델ID
        self._last_scanned_dir = None  # 최근 스캔 경로 기억(중복 스캔 방지용)

        # ───────────── 모던 스타일 설정 ─────────────
        # 2. 입력창·단추·선택 목록에 사용할 공통 화면 서식을 정한다.
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass

        # 메인 프레임 스타일
        style.configure("Main.TFrame", background=COLORS["bg_main"])

        # 카드 스타일 프레임
        style.configure("Card.TFrame", background=COLORS["bg_card"])

        # 헤더 스타일
        style.configure("Header.TFrame", background=COLORS["bg_header"])
        style.configure("Header.TLabel", background=COLORS["bg_header"], foreground=COLORS["text_white"])

        # 라벨 스타일
        style.configure("Main.TLabel", background=COLORS["bg_main"], foreground=COLORS["text_primary"], font=("Segoe UI", 10))
        style.configure("Card.TLabel", background=COLORS["bg_card"], foreground=COLORS["text_primary"], font=("Segoe UI", 10))
        style.configure("Title.TLabel", background=COLORS["bg_card"], foreground=COLORS["accent"], font=("Segoe UI", 11, "bold"))

        # Labelframe 스타일
        style.configure("Card.TLabelframe", background=COLORS["bg_card"], foreground=COLORS["text_primary"])
        style.configure("Card.TLabelframe.Label", background=COLORS["bg_card"], foreground=COLORS["accent"], font=("Segoe UI", 10, "bold"))

        # 버튼 스타일
        style.configure("Accent.TButton",
                       padding=(16, 8),
                       font=("Segoe UI", 9),
                       background=COLORS["accent"])
        style.map("Accent.TButton",
                 background=[("active", COLORS["accent_hover"])])

        style.configure("Run.TButton",
                       padding=(24, 10),
                       font=("Segoe UI", 10, "bold"),
                       background=COLORS["btn_run"])
        style.map("Run.TButton",
                 background=[("active", COLORS["btn_run_hover"])])

        # 체크박스 스타일
        style.configure("Card.TCheckbutton",
                       background=COLORS["bg_card"],
                       foreground=COLORS["text_primary"],
                       font=("Segoe UI", 9))

        # 콤보박스 스타일
        style.configure("Card.TCombobox",
                       fieldbackground=COLORS["input_bg"],
                       background=COLORS["bg_card"],
                       font=("Segoe UI", 9))

        # 구분선 스타일
        style.configure("Gray.TSeparator", background=COLORS["separator"])

        PAD = {"padx": 16, "pady": 10}

        # ───────────── 메인 컨테이너 ─────────────
        # 3. 주 화면의 컨테이너와 로고·제목 영역을 만든다.
        main_container = tk.Frame(master, bg=COLORS["bg_main"])
        main_container.pack(fill="both", expand=True, padx=16, pady=12)

        # ───────────── 헤더 카드 (로고 + 타이틀) ─────────────
        base_dir = os.path.dirname(__file__)

        # 앱 폴더에서 표시할 로고 파일을 찾아 경로 또는 None을 반환한다.
        def _find_logo_path():
            # 1. 우선 파일명을 찾은 뒤 logo로 시작하는 PNG를 확인한다.
            preferred = ["logo.png", "Logo.png", "LOGO.png"]
            for name in preferred:
                p = os.path.join(base_dir, name)
                if os.path.isfile(p):
                    return p
            for fn in os.listdir(base_dir):
                if fn.lower().endswith(".png"):
                    return os.path.join(base_dir, fn)
            return None

        # 헤더 카드
        header_card = tk.Frame(main_container, bg=COLORS["bg_header"], height=72)
        header_card.pack(fill="x", pady=(0, 6))
        header_card.pack_propagate(False)

        header_inner = tk.Frame(header_card, bg=COLORS["bg_header"])
        header_inner.pack(expand=True, fill="both", padx=20, pady=10)

        self._logo_photo = None
        _logo_path = _find_logo_path()
        if _logo_path:
            try:
                self._logo_photo = tk.PhotoImage(file=_logo_path)
            except Exception:
                self._logo_photo = None

        if self._logo_photo:
            logo_label = tk.Label(header_inner, image=self._logo_photo, bg=COLORS["bg_header"])
            logo_label.pack(side="left", padx=(0, 16))

        title_frame = tk.Frame(header_inner, bg=COLORS["bg_header"])
        title_frame.pack(side="left", fill="y")

        tk.Label(
            title_frame,
            text="NEWFACE INTERNATIONAL",
            bg=COLORS["bg_header"],
            fg=COLORS["text_white"],
            font=("Segoe UI", 18, "bold"),
        ).pack(anchor="w")

        tk.Label(
            title_frame,
            text="AI 카테고리 자동 분류 시스템",
            bg=COLORS["bg_header"],
            fg="#d0d0ff",
            font=("Segoe UI", 10),
        ).pack(anchor="w")

        # ───────────── 입력 폼 카드 ─────────────
        form_card = tk.Frame(main_container, bg=COLORS["bg_card"], highlightbackground=COLORS["separator"], highlightthickness=1)
        form_card.pack(fill="x", pady=(0, 7))

        form_inner = tk.Frame(form_card, bg=COLORS["bg_card"])
        form_inner.pack(fill="x", padx=16, pady=4)

        # 섹션 타이틀
        tk.Label(
            form_inner,
            text="📁 파일 설정",
            bg=COLORS["bg_card"],
            fg=COLORS["accent"],
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w", pady=(0, 7))

        # 입력 필드들
        # 4. 분류표 폴더와 상품 원본 파일을 선택할 입력란을 구성한다.
        form_grid = tk.Frame(form_inner, bg=COLORS["bg_card"])
        form_grid.pack(fill="x")
        for c in range(3):
            form_grid.columnconfigure(c, weight=1 if c == 1 else 0)

        # 매핑 폴더
        tk.Label(form_grid, text="매핑 폴더", bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=("Segoe UI", 10)).grid(row=0, column=0, sticky="w", padx=(0, 12), pady=4)
        self.map_entry = tk.Entry(form_grid, width=55, font=("Segoe UI", 10), bg=COLORS["input_bg"], fg=COLORS["text_primary"], relief="solid", bd=1, highlightthickness=0)
        self.map_entry.grid(row=0, column=1, sticky="ew", pady=4, ipady=2)

        map_btn = tk.Button(form_grid, text="찾기", font=("Segoe UI", 9), bg=COLORS["accent"], fg=COLORS["text_white"],
                           relief="flat", cursor="hand2", padx=16, pady=4, command=self._choose_map)
        map_btn.grid(row=0, column=2, sticky="e", padx=(12, 0), pady=4)
        map_btn.bind("<Enter>", lambda e: e.widget.config(bg=COLORS["accent_hover"]))
        map_btn.bind("<Leave>", lambda e: e.widget.config(bg=COLORS["accent"]))

        self.map_entry.bind("<FocusOut>", lambda e: self._auto_scan_if_ready())
        self.map_entry.bind("<Return>",  lambda e: self._auto_scan_if_ready())

        # 입력 엑셀
        tk.Label(form_grid, text="입력 엑셀", bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=("Segoe UI", 10)).grid(row=1, column=0, sticky="w", padx=(0, 12), pady=4)
        self.in_entry = tk.Entry(form_grid, width=55, font=("Segoe UI", 10), bg=COLORS["input_bg"], fg=COLORS["text_primary"], relief="solid", bd=1, highlightthickness=0)
        self.in_entry.grid(row=1, column=1, sticky="ew", pady=4, ipady=2)

        in_btn = tk.Button(form_grid, text="찾기", font=("Segoe UI", 9), bg=COLORS["accent"], fg=COLORS["text_white"],
                          relief="flat", cursor="hand2", padx=16, pady=4, command=self._choose_input)
        in_btn.grid(row=1, column=2, sticky="e", padx=(12, 0), pady=4)
        in_btn.bind("<Enter>", lambda e: e.widget.config(bg=COLORS["accent_hover"]))
        in_btn.bind("<Leave>", lambda e: e.widget.config(bg=COLORS["accent"]))

        # 모델 선택
        # 5. 실행 모델과 분류 방식·입력 열 조합·검토 자료 선택을 연결한다.
        tk.Label(form_grid, text="AI 모델", bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=("Segoe UI", 10)).grid(row=2, column=0, sticky="w", padx=(0, 12), pady=4)
        self.model_var = tk.StringVar(value="")
        self.model_combo = ttk.Combobox(form_grid, textvariable=self.model_var, values=[], state="readonly", width=35, style="Card.TCombobox", font=("Segoe UI", 10))
        self.model_combo.grid(row=2, column=1, sticky="w", pady=4)
        self.model_combo.bind("<<ComboboxSelected>>", lambda e: self._save_prefs())

        tk.Label(form_grid, text="분류 방식", bg=COLORS["bg_card"],
                 fg=COLORS["text_primary"], font=("Segoe UI", 10)).grid(
                     row=3, column=0, sticky="w", padx=(0, 12), pady=4)
        self.mode_var = tk.StringVar(value="2way")
        mode_combo = ttk.Combobox(form_grid, textvariable=self.mode_var, values=["1way", "2way", "의미 탐색+후보 비교"],
                                  state="readonly", width=20, style="Card.TCombobox")
        mode_combo.grid(row=3, column=1, sticky="w", pady=4)
        mode_combo.bind("<<ComboboxSelected>>", lambda event: self._save_prefs())

        tk.Label(form_grid, text="베네피아·비즈마켓\n상품 카테고리 입력", bg=COLORS["bg_card"]).grid(row=4, column=0, sticky="w")
        self.input_profile_var = tk.StringVar(value="매핑 레시피")
        profile_combo = ttk.Combobox(form_grid, textvariable=self.input_profile_var,
                                     values=["매핑 레시피", "A+B+D"], state="readonly", width=16)
        profile_combo.grid(row=4, column=1, sticky="w", pady=4)
        profile_combo.bind("<<ComboboxSelected>>", lambda event: self._save_prefs())

        tk.Label(form_grid, text="검토 완료 CSV (선택)", bg=COLORS["bg_card"]).grid(row=5, column=0, sticky="w")
        self.reviewed_var = tk.StringVar()
        ttk.Entry(form_grid, textvariable=self.reviewed_var).grid(row=5, column=1, sticky="ew", pady=4)
        ttk.Button(form_grid, text="찾기", command=self._choose_reviewed).grid(row=5, column=2, sticky="e")

        # ───────────── 몰 선택 카드 ─────────────
        # 6. 판매처 목록을 스크롤 가능한 선택 영역에 배치한다.
        mall_card = tk.Frame(main_container, bg=COLORS["bg_card"], highlightbackground=COLORS["separator"], highlightthickness=1)
        mall_card.pack(fill="x", pady=(0, 7))

        mall_inner = tk.Frame(mall_card, bg=COLORS["bg_card"])
        mall_inner.pack(fill="x", padx=16, pady=4)

        # 몰 선택 헤더
        mall_header = tk.Frame(mall_inner, bg=COLORS["bg_card"])
        mall_header.pack(fill="x", pady=(0, 7))

        tk.Label(
            mall_header,
            text="🏪 몰 선택",
            bg=COLORS["bg_card"],
            fg=COLORS["accent"],
            font=("Segoe UI", 11, "bold"),
        ).pack(side="left")

        scan_btn = tk.Button(mall_header, text="폴더 스캔", font=("Segoe UI", 9), bg=COLORS["text_secondary"], fg=COLORS["text_white"],
                            relief="flat", cursor="hand2", padx=12, pady=2, command=self._scan_malls)
        scan_btn.pack(side="right")
        scan_btn.bind("<Enter>", lambda e: e.widget.config(bg=COLORS["accent"]))
        scan_btn.bind("<Leave>", lambda e: e.widget.config(bg=COLORS["text_secondary"]))

        # 스크롤 가능한 몰 선택 영역
        mall_scroll_container = tk.Frame(mall_inner, bg=COLORS["bg_card"])
        mall_scroll_container.pack(fill="x")

        # Canvas와 Scrollbar 생성
        self.mall_canvas = tk.Canvas(mall_scroll_container, bg=COLORS["bg_card"], height=86, highlightthickness=0)
        mall_scrollbar = tk.Scrollbar(mall_scroll_container, orient="vertical", command=self.mall_canvas.yview)
        self.mall_frame = tk.Frame(self.mall_canvas, bg=COLORS["bg_card"])

        # Canvas 설정
        self.mall_canvas.configure(yscrollcommand=mall_scrollbar.set)

        # 레이아웃
        mall_scrollbar.pack(side="right", fill="y")
        self.mall_canvas.pack(side="left", fill="both", expand=True)

        # Canvas에 Frame 추가
        self.mall_canvas_window = self.mall_canvas.create_window((0, 0), window=self.mall_frame, anchor="nw")

        # Frame 크기 변경 시 Canvas 스크롤 영역 업데이트
        self.mall_frame.bind("<Configure>", lambda e: self.mall_canvas.configure(scrollregion=self.mall_canvas.bbox("all")))

        # Canvas 너비 변경 시 내부 Frame 너비도 조정
        self.mall_canvas.bind("<Configure>", lambda e: self.mall_canvas.itemconfig(self.mall_canvas_window, width=e.width))

        # 마우스 휠 스크롤 지원
        # 마우스 휠 이벤트를 받아 판매처 목록의 세로 위치를 이동한다.
        def _on_mousewheel(event):
            # 1. 휠 변화량을 화면의 스크롤 단위로 바꾼다.
            self.mall_canvas.yview_scroll(int(-1*(event.delta/120)), "units")
        self.mall_canvas.bind_all("<MouseWheel>", _on_mousewheel)

        self.mall_vars = {}

        # ───────────── 실행 버튼 ─────────────
        # 7. 실행 단추를 분류 시작 함수에 연결한다.
        btn_frame = tk.Frame(main_container, bg=COLORS["bg_main"])
        btn_frame.pack(fill="x", pady=(2, 7))

        self.run_btn = tk.Button(btn_frame, text="▶  분류 실행", font=("Segoe UI", 12, "bold"),
                           bg=COLORS["btn_run"], fg=COLORS["text_white"],
                           relief="flat", cursor="hand2", padx=28, pady=8, command=self._run)
        self.run_btn.pack(side="right")
        self.run_btn.bind("<Enter>", lambda e: e.widget.config(bg=COLORS["btn_run_hover"]))
        self.run_btn.bind("<Leave>", lambda e: e.widget.config(bg=COLORS["btn_run"]))

        # ───────────── 진행률 바 ─────────────
        # 8. 진행률 막대와 상태 문구를 구성한다.
        progress_card = tk.Frame(main_container, bg=COLORS["bg_card"], highlightbackground=COLORS["separator"], highlightthickness=1)
        progress_card.pack(fill="x", pady=(0, 7))

        progress_inner = tk.Frame(progress_card, bg=COLORS["bg_card"])
        progress_inner.pack(fill="x", padx=16, pady=8)

        progress_header = tk.Frame(progress_inner, bg=COLORS["bg_card"])
        progress_header.pack(fill="x", pady=(0, 6))

        tk.Label(
            progress_header,
            text="📊 진행 상황",
            bg=COLORS["bg_card"],
            fg=COLORS["accent"],
            font=("Segoe UI", 11, "bold"),
        ).pack(side="left")

        self.progress_label = tk.Label(
            progress_header,
            text="대기 중",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=("Segoe UI", 9),
        )
        self.progress_label.pack(side="right")

        # 프로그레스 바 스타일
        style.configure("Custom.Horizontal.TProgressbar",
                       troughcolor=COLORS["separator"],
                       background=COLORS["accent"],
                       thickness=20)

        self.progress_var = tk.DoubleVar(value=0)
        self.progress_bar = ttk.Progressbar(
            progress_inner,
            variable=self.progress_var,
            maximum=100,
            mode="determinate",
            style="Custom.Horizontal.TProgressbar"
        )
        self.progress_bar.pack(fill="x", pady=(0, 4))

        # ───────────── 로그 카드 ─────────────
        # 9. 작업 로그 영역을 만들고 저장된 설정을 복원한다.
        log_card = tk.Frame(main_container, bg=COLORS["bg_card"], highlightbackground=COLORS["separator"], highlightthickness=1)
        log_card.pack(fill="both", expand=True)

        log_inner = tk.Frame(log_card, bg=COLORS["bg_card"])
        log_inner.pack(fill="both", expand=True, padx=16, pady=4)

        tk.Label(
            log_inner,
            text="📋 활동 로그",
            bg=COLORS["bg_card"],
            fg=COLORS["accent"],
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w", pady=(0, 7))

        # 로그 텍스트 (다크 테마)
        log_container = tk.Frame(log_inner, bg=COLORS["log_bg"], highlightbackground=COLORS["separator"], highlightthickness=1)
        log_container.pack(fill="both", expand=True)

        self.log = tk.Text(log_container, height=5, bg=COLORS["log_bg"], fg=COLORS["log_text"],
                          relief="flat", font=("Consolas", 9), insertbackground=COLORS["log_text"],
                          padx=8, pady=6)
        self.log.pack(fill="both", expand=True)

        # 로그 스크롤바
        scrollbar = tk.Scrollbar(self.log, command=self.log.yview, bg=COLORS["log_bg"])
        scrollbar.pack(side="right", fill="y")
        self.log.config(yscrollcommand=scrollbar.set)

        # 시작 시: 모델 탐색 → 설정 불러오기 → 자동 스캔
        # 10. 사용할 모델을 확인한 뒤 이전 설정의 분류표 폴더를 탐색한다.
        self._discover_models()
        self._load_prefs()
        self._auto_scan_if_ready()  # ← 저장된 폴더가 유효하면 즉시 스캔

    # ───────────── (추가) 환경 저장/불러오기 ─────────────
    # 현재 분류 화면 설정을 읽어 다음 실행을 위한 JSON 파일에 저장한다.
    def _save_prefs(self):
        """매핑 폴더/모델 라벨을 간단히 JSON으로 저장"""
        # 1. 설정 폴더와 저장할 값을 준비한다.
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            data = {
                "mapping_dir": self.map_entry.get().strip(),
                "mode": "retrieval" if self.mode_var.get() == "의미 탐색+후보 비교" else self.mode_var.get(),
                "input_profile": self.input_profile_var.get(),
                "reviewed_csv": self.reviewed_var.get().strip(),
                "model_label": self.model_var.get().strip(),
            }
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            self._logln(f"[WARN] 설정 저장 실패: {e}")

    # 저장된 분류 설정을 읽어 유효한 값만 화면에 복원한다.
    def _load_prefs(self):
        """저장된 설정이 있으면 UI에 반영(없는 값은 무시)"""
        # 1. 설정 파일 존재와 JSON 형식을 확인한다.
        try:
            if not os.path.isfile(CONFIG_PATH):
                return
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            # 2. 유효한 폴더와 지원하는 분류 방식·모델 선택만 복원한다.
            # 매핑 폴더 복원
            mdir = str(data.get("mapping_dir", "")).strip()
            if mdir:
                self.map_entry.delete(0, "end")
                self.map_entry.insert(0, mdir)
            if data.get("mode") in {"1way", "2way", "retrieval"}:
                self.mode_var.set("의미 탐색+후보 비교" if data["mode"] == "retrieval" else data["mode"])
            if data.get("input_profile") in {"매핑 레시피", "A+B+D"}:
                self.input_profile_var.set(data["input_profile"])
            self.reviewed_var.set(str(data.get("reviewed_csv", "")))
            # 모델 라벨 복원(현재 사용가능/UI 노출 대상일 때만)
            label = str(data.get("model_label", "")).strip()
            if label and (label in self.avail_models) and (label != "Gemini(무료)"):
                values = list(self.model_combo["values"])
                if label in values:
                    self.model_var.set(label)
        except Exception as e:
            self._logln(f"[WARN] 설정 불러오기 실패: {e}")

    # 화면의 분류표 경로가 유효하면 판매처 목록을 다시 구성한다.
    def _auto_scan_if_ready(self):
        """입력된 매핑 폴더가 유효하면 자동 스캔(중복 스캔 최소화)"""
        # 1. 현재 폴더의 존재 여부를 확인한다.
        mapping_dir = self.map_entry.get().strip()
        if mapping_dir and os.path.isdir(mapping_dir):
            if mapping_dir != self._last_scanned_dir:
                self._scan_malls()
        # else: 유효하지 않으면 스킵(에러는 _scan_malls 내부 버튼 클릭 시 안내)

    # 실행 환경에서 선택 가능한 모델 목록을 구성해 화면에 반영한다.
    def _discover_models(self):
        # 1. 기본 모델과 OpenAI 키의 설정 여부를 확인한다.
        self.avail_models = {DEFAULT_MODEL: DEFAULT_MODEL}
        if os.getenv("OPENAI_API_KEY", "").strip():
            self.avail_models.update({"GPT-5.1": "gpt-5.1", "GPT-3.5 Turbo": "gpt-3.5-turbo"})
        self.model_combo["values"] = list(self.avail_models)
        self.model_var.set(DEFAULT_MODEL)

    # ───────────── UI 핸들러 ─────────────
    # 파일 선택창에서 받은 검토 완료 CSV 경로를 화면 설정에 저장한다.
    def _choose_reviewed(self):
        # 1. 검토 결과 CSV 선택창을 연다.
        filename = filedialog.askopenfilename(title="검토 완료 CSV 선택", filetypes=[("CSV", "*.csv")])
        if filename:
            self.reviewed_var.set(filename)
            self._save_prefs()

    # 폴더 선택창에서 받은 분류표 경로로 화면과 판매처 목록을 갱신한다.
    def _choose_map(self):
        # 1. 선택한 폴더가 있으면 기존 경로를 교체한다.
        d = filedialog.askdirectory(title="매핑 폴더 선택")
        if d:
            self.map_entry.delete(0, "end")
            self.map_entry.insert(0, d)
            self._save_prefs()
            self._auto_scan_if_ready()  # ← 선택 즉시 자동 스캔

    # 파일 선택창에서 받은 상품 원본 경로를 입력란에 표시한다.
    def _choose_input(self):
        # 1. 엑셀·CSV 상품 파일을 선택한다.
        f = filedialog.askopenfilename(title="입력 엑셀 선택", filetypes=[("Excel/CSV","*.xlsx *.xls *.csv")])
        if f:
            self.in_entry.delete(0, "end")
            self.in_entry.insert(0, f)

    # 분류표 폴더의 하위 폴더를 읽어 선택 가능한 판매처 목록을 만든다.
    def _scan_malls(self):
        # 이미 같은 폴더를 스캔했다면 생략(버튼으로 강제 스캔 원하면 아래 두 줄을 주석 처리)
        # 1. 직전에 읽은 폴더와 같으면 중복 탐색을 생략한다.
        mapping_dir = self.map_entry.get().strip()
        if mapping_dir == self._last_scanned_dir and self.mall_vars:
            return

        # 2. 기존 판매처 선택 항목을 비우고 공통 폴더를 제외한 하위 폴더를 찾는다.
        for w in self.mall_frame.winfo_children():
            w.destroy()
        self.mall_vars = {}

        if not mapping_dir or not os.path.isdir(mapping_dir):
            self._logln("[ERROR] 매핑 폴더 경로가 유효하지 않습니다.")
            return

        subs = [n for n in os.listdir(mapping_dir) if os.path.isdir(os.path.join(mapping_dir, n))]
        subs = [s for s in subs if s.lower() != "common"]
        if not subs:
            self._logln("[WARN] 하위 몰 폴더가 없습니다.")

        # 3. 판매처별 선택 항목을 만들고 탐색한 폴더를 기억한다.
        for i, m in enumerate(sorted(subs)):
            var = tk.BooleanVar(value=False)
            cb = tk.Checkbutton(self.mall_frame, text=m, variable=var,
                               bg=COLORS["bg_card"], fg=COLORS["text_primary"],
                               selectcolor=COLORS["bg_card"], activebackground=COLORS["bg_card"],
                               font=("Segoe UI", 9), cursor="hand2")
            cb.grid(row=i//6, column=i%6, sticky="w", padx=10, pady=6)
            self.mall_vars[m] = var

        self._last_scanned_dir = mapping_dir  # ← 최신 스캔 경로 기억
        self._logln(f"[INFO] 몰 감지: {', '.join(sorted(subs)) or '(없음)'}")

    # 화면의 파일·판매처·모델 설정을 확인한 뒤 분류 작업을 시작한다.
    def _run(self):
        # 1. 분류표 폴더와 상품 파일 및 선택 판매처를 읽는다.
        mapping_dir = self.map_entry.get().strip()
        input_path = self.in_entry.get().strip()
        malls = [m for m, v in self.mall_vars.items() if v.get()]
        # 2. 입력 경로와 판매처 선택이 유효한지 검사한다.
        if not mapping_dir or not os.path.isdir(mapping_dir):
            self._logln("[ERROR] 매핑 폴더가 유효하지 않습니다.")
            return
        if not input_path or not os.path.isfile(input_path):
            self._logln("[ERROR] 입력 엑셀 파일이 유효하지 않습니다.")
            return
        if not malls:
            self._logln("[ERROR] 몰을 하나 이상 선택하세요.")
            return

        # 3. 화면 모델 이름을 실제 모델 ID와 대응시킨다.
        sel_label = self.model_var.get().strip()
        if sel_label not in self.avail_models:
            self._logln(f"[ERROR] 선택한 모델이 현재 사용 불가: {sel_label}")
            return
        model_id = self.avail_models[sel_label]

        mode = "retrieval" if self.mode_var.get() == "의미 탐색+후보 비교" else self.mode_var.get()
        input_recipe = "abd" if self.input_profile_var.get() == "A+B+D" else None
        reviewed_csv = self.reviewed_var.get().strip() if mode == "retrieval" else None
        self._save_prefs()
        # 4. 실행 단추를 잠시 비활성화하고 작업 이벤트 큐를 준비한다.
        self.run_btn.config(state="disabled")
        self._update_progress(0, 100, "분류 시작...")
        events = Queue()

        # 선택한 설정으로 run_batch를 호출하고 진행·완료·오류를 화면용 큐에 전달한다.
        def worker():
            # 1. 분류 실행의 결과 또는 예외를 이벤트로 전달한다.
            try:
                out_paths = run_batch(
                    mapping_dir, input_path, malls, sel_label, model=model_id, mode=mode,
                    input_recipe=input_recipe, reviewed_csv=reviewed_csv,
                    logger=lambda message: events.put(("log", message)),
                    progress_callback=lambda *progress: events.put(("progress", progress)),
                )
                events.put(("done", out_paths))
            except Exception as error:
                events.put(("error", str(error)))

        # 작업 큐의 이벤트를 읽어 로그·진행률·완료 상태를 화면에 반영한다.
        def poll():
            # 1. 현재 대기 중인 이벤트를 순서대로 꺼낸다.
            while True:
                try:
                    event, value = events.get_nowait()
                except Empty:
                    self.master.after(75, poll)
                    return
                if event == "log":
                    self._logln(value)
                elif event == "progress":
                    self._update_progress(*value)
                else:
                    self.run_btn.config(state="normal")
                    if event == "done":
                        for path in value:
                            self._logln(f"[SAVE] {path}")
                    else:
                        self._logln(f"[ERROR] {value}")
                        self._update_progress(0, 100, "오류 발생")
                    return

        # 5. 작업 스레드를 시작하고 화면 스레드에서 큐를 주기적으로 읽는다.
        threading.Thread(target=worker, daemon=True).start()
        self.master.after(75, poll)

    # 로그 메시지를 받아 화면 끝에 추가하고 최신 내용을 보이게 한다.
    def _logln(self, s):
        # 1. 문자열과 줄바꿈을 로그 영역에 추가한다.
        self.log.insert("end", str(s) + "\n")
        self.log.see("end")
        self.master.update_idletasks()

    # 현재값·전체값·상태 설명을 받아 진행률 표시를 갱신한다.
    def _update_progress(self, current, total, status_text=None):
        """진행률 바 업데이트"""
        # 1. 전체값이 양수일 때 백분율을 계산한다.
        if total > 0:
            percent = (current / total) * 100
            self.progress_var.set(percent)
            if status_text:
                self.progress_label.config(text=status_text)
            else:
                self.progress_label.config(text=f"{current}/{total} ({percent:.1f}%)")
        else:
            self.progress_var.set(0)
            self.progress_label.config(text=status_text or "대기 중")
        self.master.update_idletasks()

    # 분류 진행률을 0과 대기 상태로 되돌린다.
    def _reset_progress(self):
        """진행률 초기화"""
        # 1. 진행률 값과 설명을 초기화한다.
        self.progress_var.set(0)
        self.progress_label.config(text="대기 중")
        self.master.update_idletasks()
