# -*- coding: utf-8 -*-
"""
视频下载器（图形界面）—— B站 / 抖音

功能：
  1. 粘贴视频链接（每行一条，支持分享短链），自动识别 B站 / 抖音
  2. 支持从浏览器导入 cookies 或 Netscape cookie 文件（B站高清 / 抖音登录态需要）
  3. 清晰度可选，播放器列表开关，内置 ffmpeg 免配置
  4. 批量下载、进度显示、日志、停止、打开下载目录
  5. 按平台分目录保存，文件名含标题与 ID 防重名

用法：
  python video_downloader_gui.py
  或双击同目录下的 run_gui.bat

依赖：yt-dlp（pip install yt-dlp），tkinter 为 Python 内置
"""

import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import downloader

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

BROWSERS = ["edge", "chrome", "firefox", "brave", "chromium", "opera", "vivaldi"]
COOKIE_MODES = [("不使用", "none"), ("从浏览器导入", "browser"), ("cookie 文件", "file")]

STATUS_COLORS = {
    "待下载": "#202124",
    "下载中": "#1a73e8",
    "完成": "#137333",
    "失败": "#c5221f",
    "已停止": "#9aa0a6",
}


class VideoDownloaderApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("视频下载器 - B站 / 抖音")
        self.geometry("1120x840")
        self.minsize(960, 700)

        self.videos = []
        self.ui_queue = queue.Queue()
        self.stop_event = threading.Event()
        self._downloading = False
        self._worker = None

        self.cookie_mode = tk.StringVar(value="none")
        self.browser = tk.StringVar(value="edge")
        self.quality = tk.StringVar(value="最高画质")
        self.playlist = tk.BooleanVar(value=False)
        self.out_dir = tk.StringVar(value=downloader.DOWNLOAD_DIR)
        self.cookie_file = tk.StringVar(value="")
        self.env_text = tk.StringVar(value="环境检测中...")

        self._build_ui()
        self.after(100, self._poll_queue)
        threading.Thread(target=self._detect_env, daemon=True).start()

    # ---------- 界面 ----------
    def _build_ui(self):
        default_font = tkfont.nametofont("TkDefaultFont")
        default_font.configure(family="Microsoft YaHei UI", size=10)

        # 环境状态条
        env = ttk.Frame(self, padding=(10, 6))
        env.pack(fill="x")
        ttk.Label(env, textvariable=self.env_text, foreground="#5f6368").pack(side="left")

        # 配置区
        cfg = ttk.LabelFrame(self, text="下载设置", padding=10)
        cfg.pack(fill="x", padx=10, pady=6)

        row1 = ttk.Frame(cfg)
        row1.pack(fill="x", pady=2)
        ttk.Label(row1, text="清晰度：").pack(side="left")
        ttk.Combobox(row1, textvariable=self.quality, width=12,
                     values=list(downloader.FORMAT_MAP), state="readonly").pack(side="left", padx=(0, 16))
        ttk.Label(row1, text="Cookies：").pack(side="left")
        self.cookie_combo = ttk.Combobox(row1, textvariable=self.cookie_mode, width=14,
                                         values=[x[0] for x in COOKIE_MODES], state="readonly")
        self.cookie_combo.pack(side="left", padx=(0, 6))
        self.cookie_combo.bind("<<ComboboxSelected>>", lambda e: self._on_cookie_mode())
        self.browser_combo = ttk.Combobox(row1, textvariable=self.browser, width=10,
                                          values=BROWSERS, state="disabled")
        self.browser_combo.pack(side="left", padx=(0, 6))
        self.cookie_btn = ttk.Button(row1, text="选择文件...", command=self._pick_cookie, state="disabled")
        self.cookie_btn.pack(side="left")
        ttk.Checkbutton(row1, text="下载整个播放列表/合集", variable=self.playlist).pack(side="left", padx=(16, 0))
        ttk.Label(row1, textvariable=self.cookie_file, foreground="#5f6368").pack(side="left", padx=(8, 0))

        row2 = ttk.Frame(cfg)
        row2.pack(fill="x", pady=(8, 2))
        ttk.Label(row2, text="保存目录：").pack(side="left")
        ttk.Entry(row2, textvariable=self.out_dir, width=80).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ttk.Button(row2, text="选择...", command=self._pick_dir).pack(side="left")

        # 链接输入区
        link_box = ttk.LabelFrame(self, text="视频链接（每行一条，支持 B站/抖音分享短链）", padding=10)
        link_box.pack(fill="x", padx=10, pady=6)
        self.link_text = tk.Text(link_box, height=5, wrap="none")
        self.link_text.pack(fill="x")
        btns = ttk.Frame(link_box)
        btns.pack(fill="x", pady=(6, 0))
        ttk.Button(btns, text="添加到列表", command=self._add_links).pack(side="left")
        ttk.Button(btns, text="清空输入框", command=lambda: self.link_text.delete("1.0", "end")).pack(side="left", padx=6)

        # 列表区
        list_box = ttk.LabelFrame(self, text="下载列表", padding=6)
        list_box.pack(fill="both", expand=True, padx=10, pady=6)

        cols = ("no", "platform", "title", "status", "progress")
        self.tree = ttk.Treeview(list_box, columns=cols, show="headings", height=10)
        for col, text, width, anchor in [
            ("no", "#", 44, "center"),
            ("platform", "平台", 70, "center"),
            ("title", "标题 / 链接", 560, "w"),
            ("status", "状态", 90, "center"),
            ("progress", "进度", 180, "w"),
        ]:
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor=anchor)
        for key, color in STATUS_COLORS.items():
            self.tree.tag_configure(key, foreground=color)

        scroll = ttk.Scrollbar(list_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda e: self._start_download(selected_only=True))

        # 操作按钮
        ops = ttk.Frame(self, padding=(10, 0))
        ops.pack(fill="x")
        self.btn_selected = ttk.Button(ops, text="下载选中", command=lambda: self._start_download(True))
        self.btn_selected.pack(side="left")
        self.btn_all = ttk.Button(ops, text="下载全部", command=lambda: self._start_download(False))
        self.btn_all.pack(side="left", padx=6)
        self.btn_stop = ttk.Button(ops, text="停止", command=self._stop, state="disabled")
        self.btn_stop.pack(side="left")
        self.btn_remove = ttk.Button(ops, text="移除选中", command=self._remove_selected)
        self.btn_remove.pack(side="left", padx=6)
        self.btn_clear = ttk.Button(ops, text="清空列表", command=self._clear_list)
        self.btn_clear.pack(side="left")
        ttk.Button(ops, text="打开下载目录", command=self._open_dir).pack(side="left", padx=6)

        # 日志区
        log_box = ttk.LabelFrame(self, text="日志", padding=6)
        log_box.pack(fill="both", expand=True, padx=10, pady=(6, 10))
        self.log = ScrolledText(log_box, height=9, state="disabled")
        self.log.pack(fill="both", expand=True)

    # ---------- 事件 ----------
    def _on_cookie_mode(self):
        mode = self._mode_key()
        self.browser_combo.configure(state="readonly" if mode == "browser" else "disabled")
        self.cookie_btn.configure(state="normal" if mode == "file" else "disabled")

    def _mode_key(self):
        label = self.cookie_mode.get()
        for text, key in COOKIE_MODES:
            if text == label:
                return key
        return "none"

    def _pick_cookie(self):
        p = filedialog.askopenfilename(title="选择 Netscape 格式 cookie 文件",
                                       filetypes=[("cookie 文件", "*.txt"), ("所有文件", "*.*")])
        if p:
            self.cookie_file.set(p)

    def _pick_dir(self):
        p = filedialog.askdirectory(title="选择保存目录")
        if p:
            self.out_dir.set(p)

    def _detect_env(self):
        ok, ffmpeg_path, version = downloader.check_environment()
        if not ok:
            text = "环境异常：yt-dlp 未安装，请运行 pip install yt-dlp"
        elif ffmpeg_path:
            text = f"环境就绪：yt-dlp {version} ｜ ffmpeg: {ffmpeg_path}"
        else:
            text = f"yt-dlp {version} ｜ 未找到 ffmpeg（高清视频可能无法合并音视频）"
        self.ui_queue.put(("env", text))

    def _log(self, text):
        self.ui_queue.put(("log", text))

    def _add_links(self):
        raw = self.link_text.get("1.0", "end")
        added, skipped = 0, 0
        existing = {v["url"] for v in self.videos}
        for line in raw.splitlines():
            url = line.strip()
            if not url:
                continue
            if url in existing:
                skipped += 1
                continue
            platform = downloader.detect_platform(url)
            item = {"url": url, "platform": platform, "title": url,
                    "status": "待下载", "detail": ""}
            self.videos.append(item)
            existing.add(url)
            added += 1
        self._refresh_tree()
        self.link_text.delete("1.0", "end")
        if skipped:
            self._log(f"[提示] 跳过 {skipped} 条重复链接\n")

    def _refresh_tree(self):
        self.tree.delete(*self.tree.get_children())
        for i, v in enumerate(self.videos):
            self.tree.insert("", "end", iid=str(i), values=(
                i + 1, v["platform"], v["title"], v["status"], v["detail"]
            ), tags=(v["status"],))

    def _update_row(self, idx):
        v = self.videos[idx]
        if self.tree.exists(str(idx)):
            self.tree.item(str(idx), values=(
                idx + 1, v["platform"], v["title"], v["status"], v["detail"]
            ), tags=(v["status"],))

    def _remove_selected(self):
        if self._downloading:
            messagebox.showinfo("提示", "请先停止下载")
            return
        ids = [int(x) for x in self.tree.selection()]
        for i in sorted(ids, reverse=True):
            self.videos.pop(i)
        self._refresh_tree()

    def _clear_list(self):
        if self._downloading:
            messagebox.showinfo("提示", "请先停止下载")
            return
        self.videos.clear()
        self._refresh_tree()

    def _open_dir(self):
        path = self.out_dir.get()
        os.makedirs(path, exist_ok=True)
        if os.name == "nt":
            os.startfile(path)
        else:
            import subprocess
            subprocess.Popen(["open" if os.name == "posix" and os.uname().sysname == "Darwin" else "xdg-open", path])

    def _start_download(self, selected_only=False):
        if self._downloading:
            messagebox.showinfo("提示", "正在下载中")
            return
        if selected_only:
            ids = [int(x) for x in self.tree.selection()]
            if not ids:
                messagebox.showinfo("提示", "请先选择视频")
                return
            indices = ids
        else:
            indices = list(range(len(self.videos)))
        if not indices:
            messagebox.showinfo("提示", "请先添加视频链接")
            return

        mode = self._mode_key()
        if mode == "file" and not self.cookie_file.get():
            messagebox.showinfo("提示", "请选择 cookie 文件")
            return

        config = {
            "quality": self.quality.get(),
            "cookie_mode": mode,
            "cookie_browser": self.browser.get(),
            "cookie_file": self.cookie_file.get(),
            "playlist": self.playlist.get(),
            "out_dir": self.out_dir.get(),
        }
        self.stop_event.clear()
        self._downloading = True
        self.btn_selected.configure(state="disabled")
        self.btn_all.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.btn_remove.configure(state="disabled")
        self.btn_clear.configure(state="disabled")
        self._worker = threading.Thread(target=self._download_worker,
                                        args=(indices, config), daemon=True)
        self._worker.start()

    def _stop(self):
        self.stop_event.set()
        self._log("[停止] 正在停止，等待当前任务退出...\n")

    def _download_worker(self, indices, config):
        for idx in indices:
            if self.stop_event.is_set():
                break
            if idx >= len(self.videos):
                continue
            v = self.videos[idx]
            v["status"], v["detail"] = "下载中", "准备中..."
            self.ui_queue.put(("row", idx))
            self._log(f"\n===== [{idx + 1}] {v['platform']} {v['url']} =====\n")

            task = downloader.DownloadTask(
                log_cb=self._log,
                progress_cb=lambda p, i=idx: self.ui_queue.put(("progress", i, p)),
                stop_event=self.stop_event,
            )
            ok, msg = task.run(
                v["url"], v["platform"], config["quality"],
                config["cookie_mode"], config["cookie_browser"], config["cookie_file"],
                config["playlist"], config["out_dir"],
            )
            v["status"] = "完成" if ok else ("已停止" if self.stop_event.is_set() else "失败")
            v["detail"] = msg
            self.ui_queue.put(("row", idx))
            if not ok:
                self._log(f"[失败] {msg}\n")

        self.ui_queue.put(("done",))

    # ---------- UI 队列 ----------
    def _poll_queue(self):
        try:
            while True:
                event = self.ui_queue.get_nowait()
                kind = event[0]
                if kind == "log":
                    self.log.configure(state="normal")
                    self.log.insert("end", event[1])
                    self.log.see("end")
                    self.log.configure(state="disabled")
                elif kind == "env":
                    self.env_text.set(event[1])
                elif kind == "row":
                    if 0 <= event[1] < len(self.videos):
                        self._update_row(event[1])
                elif kind == "progress":
                    idx, p = event[1], event[2]
                    if 0 <= idx < len(self.videos):
                        self.videos[idx]["title"] = p["title"] or self.videos[idx]["title"]
                        self.videos[idx]["detail"] = f"{p['percent']} {p['speed']} 剩余 {p['eta']}"
                        self._update_row(idx)
                elif kind == "done":
                    self._downloading = False
                    self.btn_selected.configure(state="normal")
                    self.btn_all.configure(state="normal")
                    self.btn_stop.configure(state="disabled")
                    self.btn_remove.configure(state="normal")
                    self.btn_clear.configure(state="normal")
                    self._log("[完成] 本轮下载结束\n")
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)


if __name__ == "__main__":
    app = VideoDownloaderApp()
    app.mainloop()
