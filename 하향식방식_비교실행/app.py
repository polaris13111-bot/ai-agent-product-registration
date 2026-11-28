# 하향식 방식(그룹 2)의 데스크톱 실행 진입점이다.
# Tk 창과 MainWindow를 연결하고 사용자의 파일·모델 선택을 받는 화면을 시작한다.

import os, sys
from ui.main_window import MainWindow

if __name__ == "__main__":
    try:
        import tkinter as tk
    except Exception as e:
        print("[ERROR] Tkinter is required to run UI:", e)
        sys.exit(1)

    root = tk.Tk()
    root.title("AI Classifier")
    root.configure(bg="#FFFFFF")
    app = MainWindow(root)
    root.mainloop()
