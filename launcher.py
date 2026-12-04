"""Double-click launcher: choose a directory and remember it via app.py."""
import subprocess
import sys
from pathlib import Path
import tkinter as tk
from tkinter import filedialog
import json

def main():
    project = Path(__file__).resolve().parent
    initial = project / 'uploads'
    try:
        initial = Path(json.loads((project / 'settings.json').read_text(encoding='utf-8'))['upload_dir'])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    root = tk.Tk()
    root.withdraw()
    try:
        chosen = filedialog.askdirectory(title='選擇照片儲存資料夾（取消則不啟動）', initialdir=str(initial if initial.is_dir() else project))
    finally:
        root.destroy()
    if not chosen:
        return 0
    try:
        return subprocess.call([sys.executable, str(project / 'app.py'), '--upload-dir', chosen, '--open-browser'], cwd=project)
    except KeyboardInterrupt:
        return 0

if __name__ == '__main__':
    raise SystemExit(main())
