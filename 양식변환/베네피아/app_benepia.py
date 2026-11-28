# 베네피아 양식 변환 모듈의 파일 선택·변환·미리보기·저장 화면이다.
# 상품 원본과 분류 결과를 읽어 mapper의 등록 행을 만들고 saver로 엑셀 파일을 저장한다.
from __future__ import annotations
import os, json
import pandas as pd
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from core.io_loader import load_with_header          # 분류엑셀 로드 (header=0)
from core.template import make_workbook_with_header
from core.saver import write_rows, save_workbook, save_workbook_as_xls
from pipelines.benepia.headers import HEADERS, REQUIRED_ROW
from pipelines.benepia.mapper import build_row_values
from pipelines.benepia.styler import style_row
from ui.dialogs_benepia import settings_dialog

APP_TITLE = "베네피아 대량등록기 (v1)"

BASE_DIR = os.path.dirname(__file__)
ASSETS   = os.path.join(BASE_DIR, "assets")
CONFIG   = os.path.join(BASE_DIR, "config")
os.makedirs(CONFIG, exist_ok=True)
SETTINGS_PATH = os.path.join(CONFIG, "settings_benepia.json")


# 상품 원본·분류 결과·가격 열 설정과 변환된 등록 행을 관리하는 화면 객체이다.
class App:
    # 부모 창을 받아 파일 선택·가격 열 설정·미리보기·저장 화면을 만든다.
    def __init__(self, master):
        # 1. 부모 창과 변환 결과의 초기 상태를 준비한다.
        self.master = master
        master.title(APP_TITLE)
        master.geometry("1000x740")

        # 로고
        logo_path = os.path.join(ASSETS, "logo (1).png")
        try:
            from PIL import Image, ImageTk
            img = Image.open(logo_path).resize((260, 90))
            self.logo_img = ImageTk.PhotoImage(img)
            tk.Label(master, image=self.logo_img).pack(pady=8)
        except Exception:
            tk.Label(master, text=APP_TITLE, font=("Arial", 16, "bold")).pack(pady=10)

        # 파일 선택
        # 2. 원본·분류 파일 선택 영역과 실행 단추를 만든다.
        frm = tk.Frame(master)
        frm.pack(pady=4)

        self.path_orig = tk.StringVar()
        self.path_cls  = tk.StringVar()

        tk.Label(frm, text="원본엑셀 (보유상품 등):").grid(row=0, column=0, sticky="e", padx=6, pady=4)
        tk.Entry(frm, textvariable=self.path_orig, width=70).grid(row=0, column=1, padx=6, pady=4)
        tk.Button(frm, text="불러오기", command=self.pick_orig).grid(row=0, column=2, padx=6, pady=4)

        tk.Label(frm, text="분류엑셀:").grid(row=1, column=0, sticky="e", padx=6, pady=4)
        tk.Entry(frm, textvariable=self.path_cls, width=70).grid(row=1, column=1, padx=6, pady=4)
        tk.Button(frm, text="불러오기", command=self.pick_cls).grid(row=1, column=2, padx=6, pady=4)

        tk.Label(
            frm,
            text="※ 환경설정에서 원가/소비자가/판매가 열(알파벳)을 지정하세요.",
            fg="#666", anchor="w",
        ).grid(row=2, column=1, columnspan=2, sticky="w", padx=6)

        # 버튼
        btns = tk.Frame(master)
        btns.pack(pady=6)
        tk.Button(btns, text="변환 시작",       width=14, command=self.run_pipeline).grid(row=0, column=0, padx=6)
        tk.Button(btns, text="미리보기 (20행)", width=16, command=self.preview).grid(row=0, column=1, padx=6)
        tk.Button(btns, text="결과 저장 (.xlsx)", width=16, command=self.save_result).grid(row=0, column=2, padx=6)
        tk.Button(btns, text="환경설정",         width=10, command=self.open_settings).grid(row=0, column=3, padx=6)

        # 진행바
        # 3. 진행률과 로그 영역을 준비하고 가격 열 설정을 읽는다.
        self.prog = ttk.Progressbar(master, maximum=100)
        self.prog.pack(fill="x", padx=12, pady=4)

        # 로그
        self.log = tk.Text(master, height=20, width=110, state="disabled")
        self.log.pack(fill="both", expand=True, padx=12, pady=4)

        self.rows:       list = []
        self.style_meta: list = []
        self.settings = self._load_settings()

    # ── 설정 ─────────────────────────────────────────────────────────────────

    # 앱의 설정 파일을 읽어 설정 사전을 반환하고 실패하면 빈 사전을 쓴다.
    def _load_settings(self) -> dict:
        # 1. JSON 설정을 읽는 중 생기는 파일·형식 오류를 처리한다.
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {"col_cost": "", "col_consumer": "S", "col_price": ""}

    # 현재 설정으로 대화상자를 열고 사용자가 저장한 설정을 앱에 반영한다.
    def open_settings(self):
        # 1. 기존 설정을 설정창의 기본값으로 전달한다.
        self.settings = settings_dialog(self.master, SETTINGS_PATH, self._load_settings())
        self._log("[INFO] 환경설정 저장 완료.")

    # ── 파일 선택 ─────────────────────────────────────────────────────────────

    # 파일 선택창에서 받은 상품 원본 경로를 화면에 설정한다.
    def pick_orig(self):
        # 1. 엑셀·CSV 원본 파일을 선택한다.
        path = filedialog.askopenfilename(filetypes=[("Excel/CSV", "*.xlsx;*.xls;*.csv")])
        if path:
            self.path_orig.set(path)

    # 파일 선택창에서 받은 분류 결과 경로를 화면에 설정한다.
    def pick_cls(self):
        # 1. 분류 에이전트의 결과 파일을 선택한다.
        path = filedialog.askopenfilename(filetypes=[("Excel/CSV", "*.xlsx;*.xls;*.csv")])
        if path:
            self.path_cls.set(path)

    # ── 로그 ─────────────────────────────────────────────────────────────────

    # 메시지를 받아 양식 변환 화면의 로그 영역에 추가한다.
    def _log(self, msg: str):
        # 1. 로그 영역을 쓰기 가능하게 바꾼 뒤 메시지를 덧붙인다.
        self.log.config(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    # ── 파이프라인 ────────────────────────────────────────────────────────────

    # 화면의 원본·분류 파일과 설정을 읽어 판매처 등록 양식의 상품 행들을 만든다.
    def run_pipeline(self):
        # 1. 입력 경로와 진행 표시를 확인한 뒤 변환을 시작한다.
        try:
            self.prog["value"] = 0
            self.rows.clear()
            self.style_meta.clear()

            po = self.path_orig.get().strip()
            pc = self.path_cls.get().strip()

            if not os.path.exists(po) or not os.path.exists(pc):
                messagebox.showerror("오류", "원본/분류 파일 경로를 확인하세요.")
                return

            # 원본엑셀: 2행 헤더(행0=몰그룹, 행1=컬럼명) → header=1
            self._log(f"[READ] 원본엑셀: {po}")
            # 2. 원본 상품 파일은 두 번째 행을 헤더로 읽는다.
            df_orig = pd.read_excel(po, header=1)
            self._log(f"[INFO] 원본엑셀: {len(df_orig)}행 × {len(df_orig.columns)}열")
            self.prog["value"] = 20

            # 분류엑셀: header=0
            self._log(f"[READ] 분류엑셀: {pc}")
            # 3. 분류 결과는 첫 행을 헤더로 읽고 원본행 열을 확인한다.
            df_cls = load_with_header(pc)
            if "원본행" not in df_cls.columns:
                messagebox.showerror("오류", "분류엑셀에 '원본행' 헤더가 없습니다.")
                return
            self._log(f"[INFO] 분류엑셀: {len(df_cls)}행")
            self.prog["value"] = 40

            # 매핑
            rows, metas, errors = [], [], 0
            total = len(df_cls)
            # 4. 상품별로 65열 등록 값을 만들고 성공 행과 오류 수를 따로 모은다.
            for i, (_, row) in enumerate(df_cls.iterrows()):
                try:
                    arr, meta = build_row_values(row, df_orig, self.settings)
                    rows.append(arr)
                    metas.append(meta)
                except Exception as e:
                    self._log(f"[WARN] 분류엑셀 {i+1}행 처리 오류: {e}")
                    errors += 1
                # 진행바 40→90
                self.prog["value"] = 40 + int((i + 1) / total * 50)
                master = self.master
                master.update_idletasks()

            # 5. 완성된 행과 표시 정보를 저장하고 변환 완료 상태를 알린다.
            self.rows       = rows
            self.style_meta = metas
            self._log(f"[OK] 매핑 완료 — 성공: {len(rows)}행, 오류: {errors}행")
            self.prog["value"] = 100

        except Exception as e:
            self._log(f"[ERROR] {e}")
            messagebox.showerror("실패", str(e))

    # ── 미리보기 ──────────────────────────────────────────────────────────────

    # 변환된 상품 행에서 앞 20개를 읽어 열 순서대로 미리보기 창에 표시한다.
    def preview(self):
        # 1. 미리 볼 결과가 있는지 확인한다.
        if not self.rows:
            self._log("[WARN] 먼저 '변환 시작'을 실행하세요.")
            return
        # 2. 앞 20행의 변환 결과를 등록 열 순서로 미리 보여 준다.
        top = tk.Toplevel(self.master)
        top.title("미리보기 (상위 20행)")
        cols = [f"c{i}" for i in range(1, len(HEADERS) + 1)]
        tree = ttk.Treeview(top, columns=cols, show="headings", height=20)
        for i, c in enumerate(cols, start=1):
            tree.heading(c, text=f"[{i}] {HEADERS[i-1]}")
            tree.column(c, width=110, anchor="center")
        sb_x = ttk.Scrollbar(top, orient="horizontal", command=tree.xview)
        sb_y = ttk.Scrollbar(top, orient="vertical",   command=tree.yview)
        tree.configure(xscrollcommand=sb_x.set, yscrollcommand=sb_y.set)
        tree.grid(row=0, column=0, sticky="nsew")
        sb_x.grid(row=1, column=0, sticky="ew")
        sb_y.grid(row=0, column=1, sticky="ns")
        top.columnconfigure(0, weight=1)
        top.rowconfigure(0, weight=1)
        for row in self.rows[:20]:
            tree.insert("", "end", values=row)

    # ── 저장 ─────────────────────────────────────────────────────────────────

    # 변환한 상품 행과 표시 정보를 읽어 최대 50개씩 나누어 엑셀로 저장한다.
    def save_result(self):
        # 1. 저장할 결과와 사용자가 선택한 파일 형식을 확인한다.
        if not self.rows:
            self._log("[WARN] 저장할 데이터가 없습니다. 먼저 '변환 시작'을 실행하세요.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".xls",
            filetypes=[
                ("Excel 97-2003 (xls)", "*.xls"),
                ("Excel 2007+ (xlsx)", "*.xlsx"),
            ],
        )
        if not path:
            return
        use_xls = path.lower().endswith(".xls")
        try:
            # 2. 판매처 양식의 상품을 파일당 최대 50행씩 나누어 저장한다.
            MAX_ROWS = 50
            chunks      = [self.rows[i:i+MAX_ROWS]       for i in range(0, len(self.rows),       MAX_ROWS)]
            meta_chunks = [self.style_meta[i:i+MAX_ROWS] for i in range(0, len(self.style_meta), MAX_ROWS)]
            base, ext   = os.path.splitext(path)

            for idx, (chunk_rows, chunk_metas) in enumerate(zip(chunks, meta_chunks), start=1):
                # 3. 두 줄 헤더를 만들고 세 번째 행부터 상품 및 필수 값 표시를 기록한다.
                wb, ws = make_workbook_with_header(HEADERS, REQUIRED_ROW)
                write_rows(ws, 3, chunk_rows)
                for j, meta in enumerate(chunk_metas):
                    style_row(ws, 3 + j, meta)

                save_path = path if len(chunks) == 1 else f"{base}_{idx}{ext}"

                # 4. 선택한 확장자에 따라 일반 엑셀 저장 또는 Excel의 XLS 변환을 사용한다.
                if use_xls:
                    self._log(f"[INFO] Excel로 .xls 변환 중... ({idx}/{len(chunks)})")
                    self.master.update_idletasks()
                    save_workbook_as_xls(wb, save_path)
                else:
                    save_workbook(wb, save_path)

                self._log(f"[OK] 저장: {save_path} ({len(chunk_rows)}행)")

            total = len(chunks)
            msg = "저장되었습니다." if total == 1 else f"총 {total}개 파일로 분할 저장되었습니다."
            messagebox.showinfo("완료", msg)

        except Exception as e:
            self._log(f"[ERROR] 저장 실패: {e}")
            messagebox.showerror("실패", str(e))


# Tk 창과 양식 변환 화면을 생성하고 사용자의 이벤트 처리를 시작한다.
def main():
    # 1. 주 창을 만들고 App을 연결한다.
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
