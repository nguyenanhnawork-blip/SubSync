"""Cửa sổ cài thư viện lần đầu cho SubSync.app (chạy bằng Python do uv tải về, có sẵn Tk)."""
from __future__ import annotations

import subprocess
import sys
import threading

UV, PY, REQ, STAMP, LOG = sys.argv[1:6]


def run_install(cb_line, cb_done):
    cmd = [UV, "pip", "install", "--python", PY, "-r", REQ]
    with open(LOG, "a", encoding="utf-8") as log:
        log.write("\n$ " + " ".join(cmd) + "\n")
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        for line in p.stdout:
            log.write(line)
            log.flush()
            cb_line(line.strip())
        ok = p.wait() == 0
    if ok:
        open(STAMP, "w").close()
    cb_done(ok)


def main():
    try:
        import tkinter as tk
        from tkinter import ttk
    except Exception:
        ok = []
        run_install(lambda l: None, lambda r: ok.append(r))
        sys.exit(0 if ok and ok[0] else 1)

    root = tk.Tk()
    root.title("SubSync")
    root.configure(bg="#12151d")
    root.resizable(False, False)
    w, h = 500, 190
    root.geometry(f"{w}x{h}+{(root.winfo_screenwidth() - w) // 2}+{(root.winfo_screenheight() - h) // 3}")
    tk.Label(root, text="SubSync – cài đặt lần đầu", bg="#12151d", fg="#f4c430",
             font=("Helvetica", 16, "bold")).pack(anchor="w", padx=22, pady=(20, 4))
    tk.Label(root, text="Đang tải thư viện nghe giọng đọc (~1 GB). Lần sau mở là chạy ngay.",
             bg="#12151d", fg="#c9cfdb", font=("Helvetica", 12)).pack(anchor="w", padx=22)
    style = ttk.Style(root)
    try:
        style.theme_use("default")
        style.configure("Y.Horizontal.TProgressbar", troughcolor="#1d2230", background="#f4c430", thickness=8)
    except Exception:
        pass
    bar = ttk.Progressbar(root, mode="indeterminate", length=w - 44, style="Y.Horizontal.TProgressbar")
    bar.pack(padx=22, pady=(16, 8))
    bar.start(12)
    msg = tk.StringVar(value="Đang chuẩn bị…")
    tk.Label(root, textvariable=msg, bg="#12151d", fg="#7f879a", font=("Menlo", 10),
             anchor="w", width=62).pack(anchor="w", padx=22)
    result = {"ok": None}

    def on_line(line):
        if line:
            root.after(0, msg.set, line[:80])

    def on_done(ok):
        result["ok"] = ok

        def fin():
            bar.stop()
            if ok:
                msg.set("Xong! Đang mở SubSync…")
                root.after(700, root.destroy)
            else:
                msg.set("Cài lỗi. Xem ~/Library/Logs/SubSync.log")
                bar.configure(mode="determinate", value=0)
                tk.Button(root, text="Đóng", command=root.destroy).pack(pady=6)
        root.after(0, fin)

    threading.Thread(target=run_install, args=(on_line, on_done), daemon=True).start()
    root.protocol("WM_DELETE_WINDOW", lambda: None if result["ok"] is None else root.destroy())
    root.mainloop()
    sys.exit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
