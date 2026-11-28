# 비즈마켓 양식 변환 모듈의 파일 선택·변환·미리보기·저장 화면이다.
# 상품 원본과 분류 결과를 읽어 mapper의 등록 행을 만들고 saver로 엑셀 파일을 저장한다.
from __future__ import annotations
import os, json, tkinter as tk
from tkinter import ttk, filedialog, messagebox

from core.io_loader import load_with_header, load_no_header
from core.product_range import compute_valid_excel_rows
from pipelines.generic.headers import HEADERS
from pipelines.generic.mapper import build_row_values
from pipelines.generic.styler import style_row, mark_need_check
from core.saver import make_workbook_with_header, write_rows, save_as_xls, save_as_xls_clean, save_as_xls_v2
from ui.dialogs import settings_dialog, sanitize_preview_dialog

APP_TITLE = "AI-분류 병합형 업로더 (39열)"

BASE_DIR = os.path.dirname(__file__)
ASSETS = os.path.join(BASE_DIR, "assets")
CONFIG = os.path.join(BASE_DIR, "config")
os.makedirs(CONFIG, exist_ok=True)
SETTINGS_PATH = os.path.join(CONFIG, "settings.json")

# 상품 원본·분류 결과·가격 열 설정과 변환된 등록 행을 관리하는 화면 객체이다.
class App:
    # 부모 창을 받아 파일 선택·가격 열 설정·미리보기·저장 화면을 만든다.
    def __init__(self, master):
        # 1. 부모 창과 변환 결과의 초기 상태를 준비한다.
        self.master = master
        master.title(APP_TITLE)
        master.geometry("1000x760")

        # state
        self._buttons_visible = False

        # 2. 파일 선택과 가격 열 설정을 담을 화면 영역을 만든다.
        root = tk.Frame(master, padx=10, pady=10)
        root.pack(fill="both", expand=True)

        # ========== Header ==========
        hdr = tk.Frame(root)
        hdr.pack(fill="x", pady=(0,6))
        try:
            from PIL import Image, ImageTk
            img = Image.open(os.path.join(ASSETS, "logo.png")).resize((260, 90))
            self.logo_img = ImageTk.PhotoImage(img)
            tk.Label(hdr, image=self.logo_img).pack()
        except Exception:
            tk.Label(hdr, text="LOGO", font=("Arial", 22, "bold")).pack()

        # Red banner
        tk.Label(root,
                 text="※ 이 프로그램은 여러 몰의 분류를 하는 프로그램이므로, 몰별 가격열을 '환경설정'에서 반드시 지정하세요.",
                 fg="#cc0000").pack(fill="x", pady=(0,8))

        # ========== Top area: Files + Settings ==========
        top = tk.Frame(root)
        top.pack(fill="x", pady=(0,8))

        files = ttk.LabelFrame(top, text="파일 선택", padding=8)
        files.grid(row=0, column=0, sticky="nsew", padx=(0,8))
        top.grid_columnconfigure(0, weight=1)

        # 3. 원본 파일과 분류 결과 파일의 경로 입력 변수를 연결한다.
        self.path_orig = tk.StringVar()
        self.path_cls = tk.StringVar()

        tk.Label(files, text="원본엑셀").grid(row=0, column=0, sticky="e", padx=6, pady=4)
        tk.Entry(files, textvariable=self.path_orig, width=64).grid(row=0, column=1, sticky="ew", padx=6, pady=4)
        tk.Button(files, text="불러오기", command=self.pick_orig).grid(row=0, column=2, padx=6, pady=4)

        tk.Label(files, text="분류엑셀").grid(row=1, column=0, sticky="e", padx=6, pady=4)
        tk.Entry(files, textvariable=self.path_cls, width=64).grid(row=1, column=1, sticky="ew", padx=6, pady=4)
        tk.Button(files, text="불러오기", command=self.pick_cls).grid(row=1, column=2, padx=6, pady=4)

        files.grid_columnconfigure(1, weight=1)

        # Settings panel on the right
        settings_box = ttk.LabelFrame(top, text="환경설정", padding=10)
        settings_box.grid(row=0, column=1, sticky="ns", padx=(0,0))
        self.btn_settings = tk.Button(settings_box, text="환경설정 열기", width=18, command=self.open_settings)
        self.btn_settings.grid(row=0, column=0, pady=(2,4))

        self.lbl_settings_status = tk.Label(settings_box, text="가격열 미설정", fg="#bb2222")
        self.lbl_settings_status.grid(row=1, column=0, pady=(0,4))

        tk.Label(root,
                 text="※ 환경설정: '판매가격 열', '공급가격 열'을 지정합니다. (알파벳 또는 헤더명)",
                 fg="#666").pack(fill="x", pady=(0,6))

        # ========== Actions (hidden until settings saved) ==========
        # 4. 변환·미리보기·저장 단추를 각 처리 함수와 연결한다.
        self.actions = ttk.LabelFrame(root, text="작업", padding=10)
        # Buttons inside (will be shown after settings are saved)
        self.btn_run      = tk.Button(self.actions, text="분류 시작", width=14, command=self._confirm_and_run)
        self.btn_prev     = tk.Button(self.actions, text="미리보기(20행)", width=14, command=self.preview)
        self.btn_save_xls_v2 = tk.Button(self.actions, text="xls 저장 v2", width=14, command=self.save_result_xls_v2, bg="#2e7d32", fg="white", font=("Arial", 9, "bold"))
        self.btn_save_xls_clean = tk.Button(self.actions, text="강제저장(기호삭제)", width=18, command=self.save_result_xls_clean, bg="#8b0000", fg="white", font=("Arial", 9, "bold"))
        self.btn_run.grid(row=0, column=0, padx=6, pady=2)
        self.btn_prev.grid(row=0, column=1, padx=6, pady=2)
        self.btn_save_xls_v2.grid(row=0, column=2, padx=6, pady=2)
        self.btn_save_xls_clean.grid(row=0, column=3, padx=6, pady=2)
        # Not packing self.actions yet (shown after setting saved)

        # ========== Progress & Log ==========
        self.prog = ttk.Progressbar(root, maximum=100)
        self.prog.pack(fill="x", pady=(6,6))

        self.log = tk.Text(root, height=20, width=100, state="disabled")
        self.log.pack(fill="both", expand=True)

        # Data
        # 5. 결과 행·표시 정보·통합 문서 보관 상태와 저장된 설정을 초기화한다.
        self.df_orig = None
        self.df_cls = None
        self.rows = []
        self.style_meta = []
        self._wb_cache = None
        self.settings = self._load_settings()
        self._sync_settings_status(first_load=True)

    # ========== Helpers ==========
    # 앱의 설정 파일을 읽어 설정 사전을 반환하고 실패하면 빈 사전을 쓴다.
    def _load_settings(self):
        # 1. JSON 설정을 읽는 중 생기는 파일·형식 오류를 처리한다.
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {"col_sale_price": "", "col_supply_price": ""}

    # 가격 열 설정을 확인해 변환 준비 여부를 참·거짓으로 반환한다.
    def _settings_ready(self) -> bool:
        # 1. 판매가와 공급가 열이 모두 지정되었는지 확인한다.
        return bool(self.settings.get("col_sale_price")) and bool(self.settings.get("col_supply_price"))

    # 가격 열 설정 상태를 읽어 안내와 작업 단추의 표시 여부를 갱신한다.
    def _sync_settings_status(self, first_load=False):
        # 1. 가격 열이 준비된 상태인지 확인한다.
        if self._settings_ready():
            self.lbl_settings_status.config(text="가격열 설정 완료", fg="#118811")
            if not self._buttons_visible and not first_load:
                self.actions.pack(fill="x", pady=(4,6))
                self._buttons_visible = True
        else:
            self.lbl_settings_status.config(text="가격열 미설정", fg="#bb2222")
            if self._buttons_visible:
                # hide actions if settings became invalid
                self.actions.forget()
                self._buttons_visible = False

    # 메시지를 받아 양식 변환 화면의 로그 영역에 추가한다.
    def _log(self, msg):
        # 1. 로그 영역을 쓰기 가능하게 바꾼 뒤 메시지를 덧붙인다.
        self.log.config(state="normal")
        self.log.insert("end", msg + "\\n")
        self.log.see("end")
        self.log.config(state="disabled")

    # ========== UI events ==========
    # 파일 선택창에서 받은 상품 원본 경로를 화면에 설정한다.
    def pick_orig(self):
        # 1. 엑셀·CSV 원본 파일을 선택한다.
        path = filedialog.askopenfilename(filetypes=[("Excel/CSV","*.xlsx;*.xls;*.csv")])
        if path: self.path_orig.set(path)

    # 파일 선택창에서 받은 분류 결과 경로를 화면에 설정한다.
    def pick_cls(self):
        # 1. 분류 에이전트의 결과 파일을 선택한다.
        path = filedialog.askopenfilename(filetypes=[("Excel/CSV","*.xlsx;*.xls;*.csv")])
        if path: self.path_cls.set(path)

    # 현재 설정으로 대화상자를 열고 사용자가 저장한 설정을 앱에 반영한다.
    def open_settings(self):
        # 1. 기존 설정을 설정창의 기본값으로 전달한다.
        cfg = settings_dialog(self.master, SETTINGS_PATH, self._load_settings())
        self.settings = cfg
        self._log("[INFO] 환경설정 저장 완료.")
        # show actions after settings saved validly
        if self._settings_ready():
            if not self._buttons_visible:
                self.actions.pack(fill="x", pady=(4,6))
                self._buttons_visible = True
        self._sync_settings_status()

    # 사용자의 가격 열 설정 확인을 받은 뒤 양식 변환을 시작한다.
    def _confirm_and_run(self):
        # 1. 환경설정 확인창의 응답을 읽는다.
        ans = messagebox.askyesno("확인", "분류 시작 전에 환경설정에서 해당 몰의 가격열을 설정하셨나요?")
        if not ans:
            self.open_settings()
            return
        if not self._settings_ready():
            messagebox.showwarning("경고", "판매가격/공급가격 열이 비어 있습니다. 환경설정에서 지정하세요.")
            return
        self.run_pipeline()

    # ========== Core pipeline ==========
    # 화면의 원본·분류 파일과 설정을 읽어 판매처 등록 양식의 상품 행들을 만든다.
    def run_pipeline(self):
        # 1. 입력 경로와 진행 표시를 확인한 뒤 변환을 시작한다.
        try:
            self.prog['value'] = 0
            po, pc = self.path_orig.get().strip(), self.path_cls.get().strip()
            if not os.path.exists(po) or not os.path.exists(pc):
                messagebox.showerror("오류", "원본/분류 파일 경로를 확인하세요.")
                return

            self._log(f"[READ] 원본엑셀: {po}")
            # 2. 원본 표를 헤더 포함·미포함 방식으로 읽는다.
            df_orig_h = load_with_header(po)
            df_orig_nh = load_no_header(po)
            self.df_orig = df_orig_h
            self.prog['value'] = 20

            self._log(f"[READ] 분류엑셀: {pc}")
            # 3. 분류 결과에 원본행 열이 있는지 확인한다.
            df_cls = load_with_header(pc)
            if "원본행" not in df_cls.columns:
                messagebox.showerror("오류", "분류엑셀에 '원본행' 헤더가 없습니다.")
                return
            self.df_cls = df_cls
            self.prog['value'] = 40

            # 4. 원본의 유효 행번호를 계산해 로그에 표시한다. 실제 변환 반복은 아래 분류 결과 행을 따른다.
            valid_rows = compute_valid_excel_rows(df_orig_nh, start_excel_row=3)
            self._log(f"[INFO] 원본 유효행(엑셀 행번호) 예시: {valid_rows[:8]}{'...' if len(valid_rows)>8 else ''}")

            rows = []; metas = []
            # 5. 분류 결과의 각 행을 build_row_values에 전달해 등록 양식 행으로 바꾼다.
            for _, r in df_cls.iterrows():
                arr, meta = build_row_values(r, df_orig_h, self.settings)
                rows.append(arr); metas.append(meta)
            self.rows = rows; self.style_meta = metas
            self._log(f"[OK] 매핑 완료. (행수: {len(rows)})")
            self.prog['value'] = 70

            # 6. 등록 헤더와 상품 행을 새 시트에 기록해 저장용으로 보관한다.
            wb, ws = make_workbook_with_header(HEADERS)
            write_rows(ws, 2, rows)
            for i, meta in enumerate(metas):
                style_row(ws, 2 + i, meta)

            self._wb_cache = wb
            self._log("[OK] 워크북 생성 완료.")
            self.prog['value'] = 100

        except Exception as e:
            self._log(f"[ERROR] {e}")
            messagebox.showerror("실패", str(e))

    # ========== Preview / Save ==========
    # 변환된 상품 행에서 앞 20개를 읽어 열 순서대로 미리보기 창에 표시한다.
    def preview(self):
        # 1. 미리 볼 결과가 있는지 확인한다.
        if not self.rows:
            self._log("[WARN] 미리보기 데이터가 없습니다. 먼저 '분류 시작'을 실행하세요.")
            return
        # 2. 앞 20개 상품을 헤더 순서대로 표에 표시한다.
        top = tk.Toplevel(self.master); top.title("미리보기(상위 20행)")
        col_count = len(HEADERS)
        cols = [f"c{i}" for i in range(1, col_count+1)]
        tree = ttk.Treeview(top, columns=cols, show="headings", height=20)
        for i, c in enumerate(cols, start=1):
            tree.heading(c, text=f"[{i}] {HEADERS[i-1]}")
            tree.column(c, width=160, anchor="center")
        tree.pack(fill="both", expand=True)
        for row in self.rows[:20]:
            tree.insert("", "end", values=row)

    # 변환 결과 행을 읽어 사용자가 선택한 경로에 XLS로 저장한다.
    def save_result_xls(self):
        # 1. 저장할 상품 행이 있는지 확인한다.
        if not self.rows:
            self._log("[WARN] 저장할 데이터가 없습니다. 먼저 '분류 시작'을 실행하세요.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".xls", filetypes=[("Excel 97-2003", "*.xls")])
        if not path: return
        try:
            save_as_xls(self.rows, HEADERS, path)
            self._log(f"[OK] xls 저장 완료: {path}")
            messagebox.showinfo("완료", "xls 저장이 완료되었습니다.")
        except Exception as e:
            self._log(f"[ERROR] xls 저장 실패: {e}")
            messagebox.showerror("실패", str(e))

    # 변환 결과 행을 읽어 상세설명 태그 정리 방식으로 XLS를 저장한다.
    def save_result_xls_v2(self):
        # 1. 저장할 상품 행과 선택 경로를 확인한다.
        if not self.rows:
            self._log("[WARN] 저장할 데이터가 없습니다. 먼저 '분류 시작'을 실행하세요.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".xls", filetypes=[("Excel 97-2003", "*.xls")])
        if not path: return
        try:
            save_as_xls_v2(self.rows, HEADERS, path)
            self._log(f"[OK] xls v2 저장 완료 (HTML소독): {path}")
            messagebox.showinfo("완료", "xls v2 저장 완료 (HTML 소독 적용)")
        except Exception as e:
            self._log(f"[ERROR] xls v2 저장 실패: {e}")
            messagebox.showerror("실패", str(e))

    # 변환 결과의 기호 변경을 미리 보여 주고 확인한 경우 XLS로 저장한다.
    def save_result_xls_clean(self):
        # 1. 변환 결과가 있는지 확인하고 변경 미리보기를 연다.
        if not self.rows:
            self._log("[WARN] 저장할 데이터가 없습니다. 먼저 '분류 시작'을 실행하세요.")
            return
        if not sanitize_preview_dialog(self.master, self.rows, HEADERS):
            self._log("[INFO] 강제저장 취소됨.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".xls", filetypes=[("Excel 97-2003", "*.xls")])
        if not path: return
        try:
            save_as_xls_clean(self.rows, HEADERS, path)
            self._log(f"[OK] 강제저장(기호삭제) 완료: {path}")
            messagebox.showinfo("완료", "강제저장(기호삭제) 완료되었습니다.")
        except Exception as e:
            self._log(f"[ERROR] 강제저장 실패: {e}")
            messagebox.showerror("실패", str(e))

# Tk 창과 양식 변환 화면을 생성하고 사용자의 이벤트 처리를 시작한다.
def main():
    # 1. 주 창을 만들고 App을 연결한다.
    root = tk.Tk()
    App(root)
    root.mainloop()

if __name__ == "__main__":
    main()
