# -*- coding: utf-8 -*-
"""
音乐下载器（图形界面）

功能：
  1. 支持三种来源：网易云音乐、QQ 音乐、抖音热歌（网易云歌单），可同时勾选并行搜索
  2. 输入关键词搜索，结果以列表展示（歌名 / 歌手 / 专辑 / 来源 / 状态）
  3. 支持单首下载（点行首「⬇ 下载」或双击该行）、多选下载、下载全部
  4. 每次搜索自动创建独立批次目录 downloads/时间_关键词/，
     该批 mp3、歌曲列表、每次下载的结果记录都放在这个目录里，互不混淆；
     多来源结果会按来源再分一层子目录
  5. 支持停止、进度显示、日志、打开本批目录

用法：
  python music_downloader_gui.py
  或双击同目录下的 run_gui.bat

依赖：requests（pip install requests），tkinter 为 Python 内置
"""

import os
import queue
import subprocess
import threading
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import config_store
import download_music
import music_sources

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DOWNLOAD_DIR = os.path.join(BASE_DIR, "downloads")

TAG_COLORS = {
    "pending": "#202124",
    "exists": "#5f6368",
    "downloading": "#1a73e8",
    "ok": "#137333",
    "fail": "#c5221f",
}


class MusicDownloaderApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("音乐下载器 - 网易云音乐 / QQ音乐 / 抖音热歌")
        self.geometry("1080x780")
        self.minsize(920, 640)

        self.songs = []
        self.batch_dir = None
        self.batch_keyword = ""
        self.batch_sources = []
        self.batch_multi = False
        self._searching = False
        self._downloading = False
        self._stop_event = threading.Event()
        self._queue = queue.Queue()
        self.token_var = tk.StringVar(value=self._token_summary())

        config_store.ensure_example()
        self._init_fonts()
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._poll_queue)
        self._log("就绪。勾选一个或多个来源、输入关键词后点击「搜索」。")

    # ------------------------------------------------------------ 界面 --
    def _init_fonts(self):
        families = set(tkfont.families(self))
        self.font_family = (
            "Microsoft YaHei UI" if "Microsoft YaHei UI" in families else "TkDefaultFont"
        )
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            try:
                tkfont.nametofont(name).configure(family=self.font_family, size=10)
            except tk.TclError:
                pass

        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Treeview", font=(self.font_family, 10), rowheight=28)
        style.configure("Treeview.Heading", font=(self.font_family, 10, "bold"))
        style.configure("Title.TLabel", font=(self.font_family, 16, "bold"))
        style.configure("Hint.TLabel", foreground="#6b7280")
        style.configure("Status.TLabel", foreground="#374151")

    def _build_ui(self):
        outer = ttk.Frame(self, padding=14)
        outer.pack(fill="both", expand=True)

        # 标题
        header = ttk.Frame(outer)
        header.pack(fill="x")
        ttk.Label(header, text="音乐下载器", style="Title.TLabel").pack(side="left")
        ttk.Label(
            header,
            text="可同时勾选多个来源并行搜索 → 单首或多首下载",
            style="Hint.TLabel",
        ).pack(side="left", padx=12, pady=(10, 0))

        # 搜索区
        search_box = ttk.LabelFrame(outer, text="搜索", padding=10)
        search_box.pack(fill="x", pady=(12, 4))
        search_box.columnconfigure(3, weight=1)

        ttk.Label(search_box, text="来源").grid(row=0, column=0, padx=(0, 6))
        source_frame = ttk.Frame(search_box)
        source_frame.grid(row=0, column=1, padx=(0, 14), sticky="w")
        self.source_vars = {}
        for source_name in music_sources.SEARCH_SOURCES:
            var = tk.BooleanVar(value=True)
            self.source_vars[source_name] = var
            ttk.Checkbutton(source_frame, text=source_name, variable=var).pack(
                side="left", padx=(0, 8)
            )

        ttk.Label(search_box, text="关键词").grid(row=0, column=2, padx=(0, 6))
        self.keyword_var = tk.StringVar()
        keyword_entry = ttk.Entry(search_box, textvariable=self.keyword_var)
        keyword_entry.grid(row=0, column=3, sticky="ew", padx=(0, 14))
        keyword_entry.bind("<Return>", lambda _e: self.start_search())

        ttk.Label(search_box, text="每源数量").grid(row=0, column=4, padx=(0, 6))
        self.num_var = tk.StringVar(value="20")
        ttk.Spinbox(
            search_box, from_=1, to=200, textvariable=self.num_var, width=6
        ).grid(row=0, column=5, padx=(0, 14))

        self.search_btn = ttk.Button(search_box, text="搜索", command=self.start_search)
        self.search_btn.grid(row=0, column=6)

        # 批次目录
        self.batch_var = tk.StringVar(value="本批目录：搜索成功后自动创建")
        ttk.Label(outer, textvariable=self.batch_var, style="Hint.TLabel").pack(
            fill="x", pady=(0, 6)
        )

        # 操作栏
        bar = ttk.Frame(outer)
        bar.pack(fill="x", pady=(0, 6))

        ttk.Button(bar, text="全选", command=self.select_all).pack(side="left")
        ttk.Button(bar, text="反选", command=self.invert_selection).pack(
            side="left", padx=(6, 10)
        )
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=4)
        self.download_sel_btn = ttk.Button(
            bar, text="下载选中", command=self.download_selected
        )
        self.download_sel_btn.pack(side="left", padx=(10, 6))
        self.download_all_btn = ttk.Button(
            bar, text="下载全部", command=self.download_all
        )
        self.download_all_btn.pack(side="left", padx=(0, 6))
        self.stop_btn = ttk.Button(
            bar, text="停止", command=self.stop_download, state="disabled"
        )
        self.stop_btn.pack(side="left", padx=(0, 10))
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=4)
        self.open_batch_btn = ttk.Button(
            bar, text="打开本批目录", command=self.open_batch_dir, state="disabled"
        )
        self.open_batch_btn.pack(side="left", padx=(10, 6))
        ttk.Button(bar, text="总目录", command=self.open_download_dir).pack(
            side="left", padx=(0, 10)
        )
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=4)
        ttk.Button(bar, text="设置 Token", command=self.open_token_dialog).pack(
            side="left", padx=(10, 6)
        )
        ttk.Label(bar, textvariable=self.token_var, style="Hint.TLabel").pack(
            side="left"
        )

        self.count_var = tk.StringVar(value="共 0 首")
        ttk.Label(bar, textvariable=self.count_var, style="Status.TLabel").pack(
            side="right"
        )

        # 列表
        table_wrap = ttk.Frame(outer)
        table_wrap.pack(fill="both", expand=True)
        columns = ("dl", "name", "artists", "album", "source", "status")
        self.tree = ttk.Treeview(
            table_wrap, columns=columns, show="headings", selectmode="extended"
        )
        headings = {
            "dl": "操作",
            "name": "歌名",
            "artists": "歌手",
            "album": "专辑",
            "source": "来源",
            "status": "状态",
        }
        widths = {
            "dl": 72,
            "name": 250,
            "artists": 180,
            "album": 210,
            "source": 100,
            "status": 180,
        }
        for col in columns:
            self.tree.heading(col, text=headings[col])
            anchor = "center" if col in ("dl", "source", "status") else "w"
            self.tree.column(col, width=widths[col], anchor=anchor, stretch=col == "name")

        vsb = ttk.Scrollbar(table_wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        table_wrap.rowconfigure(0, weight=1)
        table_wrap.columnconfigure(0, weight=1)

        for tag, color in TAG_COLORS.items():
            self.tree.tag_configure(tag, foreground=color)

        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<Double-1>", self._on_tree_double_click)

        # 进度
        progress_box = ttk.Frame(outer)
        progress_box.pack(fill="x", pady=(8, 4))
        self.status_var = tk.StringVar(value="就绪")
        ttk.Label(progress_box, textvariable=self.status_var, style="Status.TLabel").pack(
            fill="x"
        )
        self.progress = ttk.Progressbar(progress_box, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(4, 0))

        # 日志
        log_box = ttk.LabelFrame(outer, text="日志", padding=(8, 4))
        log_box.pack(fill="x", pady=(6, 0))
        self.log_text = ScrolledText(
            log_box,
            height=7,
            wrap="word",
            state="disabled",
            font=(self.font_family, 9),
        )
        self.log_text.pack(fill="both", expand=True)

    # ------------------------------------------------------------ Token --
    def _token_summary(self):
        """状态栏摘要：显示哪些平台已配置 Cookie（不回显 Cookie 内容）。"""
        netease = config_store.has_cookie("netease")
        qq = config_store.has_cookie("qq")
        parts = []
        parts.append("网易云✓" if netease else "网易云—")
        parts.append("QQ✓" if qq else "QQ—")
        return "Token: " + " / ".join(parts)

    def _refresh_token_status(self):
        self.token_var.set(self._token_summary())

    def open_token_dialog(self):
        """Token 设置弹窗：编辑网易云 / QQ 完整 Cookie，保存到 config.json。"""
        dialog = tk.Toplevel(self)
        dialog.title("设置 Token / Cookie")
        dialog.geometry("760x520")
        dialog.minsize(680, 460)
        dialog.transient(self)
        dialog.grab_set()

        ttk.Label(
            dialog,
            text=(
                "粘贴登录后的完整 Cookie 串，搜索与下载都会带上登录态。\n"
                "Cookie 属于敏感凭证，仅保存在本地 config.json，已加入 .gitignore，不会提交。"
            ),
            style="Hint.TLabel",
            justify="left",
        ).pack(fill="x", padx=14, pady=(12, 8))

        cfg = config_store.load_config()
        entries = {}

        def add_cookie_row(parent, label, key, platform_key, hint):
            box = ttk.LabelFrame(parent, text=label, padding=8)
            box.pack(fill="x", padx=14, pady=6)
            ttk.Label(box, text=hint, style="Hint.TLabel", wraplength=660).pack(
                fill="x", pady=(0, 6)
            )
            text = tk.Text(box, height=5, wrap="word")
            text.insert("1.0", cfg.get(key, ""))
            text.pack(fill="x")
            entries[key] = text
            if config_store.has_cookie(platform_key):
                ttk.Label(
                    box, text="状态：已配置", foreground="#137333"
                ).pack(anchor="w", pady=(4, 0))

        wrap = ttk.Frame(dialog)
        wrap.pack(fill="both", expand=True)
        add_cookie_row(
            wrap,
            "网易云音乐 Cookie",
            "netease_cookie",
            "netease",
            "浏览器登录 music.163.com → F12 → Network → 任一请求 → Headers → Cookie，复制整行。",
        )
        add_cookie_row(
            wrap,
            "QQ 音乐 Cookie",
            "qq_cookie",
            "qq",
            "浏览器登录 y.qq.com → F12 → Network → 任一 musicu.fcg 请求 → Headers → Cookie，复制整行（需含 uin 与 pskey/skey）。",
        )

        btn_bar = ttk.Frame(dialog)
        btn_bar.pack(fill="x", padx=14, pady=(6, 12))

        def do_save():
            data = {
                key: widget.get("1.0", "end") for key, widget in entries.items()
            }
            ok, msg = config_store.save_config(data)
            if ok:
                self._refresh_token_status()
                self._log(f"Token 配置已更新：{self._token_summary()}")
                messagebox.showinfo("保存成功", msg, parent=dialog)
                dialog.destroy()
            else:
                messagebox.showerror("保存失败", msg, parent=dialog)

        def clear_all():
            for widget in entries.values():
                widget.delete("1.0", "end")

        ttk.Button(btn_bar, text="保存", command=do_save).pack(side="left")
        ttk.Button(btn_bar, text="清空全部", command=clear_all).pack(side="left", padx=6)
        ttk.Button(
            btn_bar,
            text="打开配置文件",
            command=lambda: self._open_directory(config_store.BASE_DIR),
        ).pack(side="left", padx=(6, 0))
        ttk.Button(btn_bar, text="取消", command=dialog.destroy).pack(side="right")

    # ------------------------------------------------------------ 工具 --
    def _log(self, text):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"[{time.strftime('%H:%M:%S')}] {text}\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _song_source_label(self, song):
        key = song.get("source", "netease")
        return music_sources.SOURCE_LABELS.get(key, key)

    def _song_dir(self, song):
        """多来源批次按来源分目录，单来源批次直接放批次根目录。"""
        base = self.batch_dir or DOWNLOAD_DIR
        if self.batch_multi:
            folder = music_sources.SOURCE_FOLDERS.get(
                song.get("source", "netease"), "其他"
            )
            base = os.path.join(base, folder)
        return base

    def _file_path(self, song):
        filename = download_music.safe_filename(
            f"{song['name']} - {song['artists']}"
        ) + ".mp3"
        return os.path.join(self._song_dir(song), filename)

    def _initial_status(self, song):
        path = self._file_path(song)
        if os.path.exists(path) and os.path.getsize(path) > 1024:
            return "已存在"
        if song.get("source") == "qq" and song.get("payplay"):
            return "待下载（VIP可能失败）"
        return "待下载"

    def _selected_iids(self):
        return [iid for iid in self.tree.selection() if self.tree.exists(iid)]

    def _set_download_state(self, active):
        state = "disabled" if active else "normal"
        self.search_btn.configure(state=state)
        self.download_sel_btn.configure(state=state)
        self.download_all_btn.configure(state=state)
        self.stop_btn.configure(state="normal" if active else "disabled")

    # ------------------------------------------------------------ 批次 --
    def _create_batch_dir(self, keyword):
        os.makedirs(DOWNLOAD_DIR, exist_ok=True)
        label = download_music.safe_filename(keyword, 40) or "未命名"
        base = f"{time.strftime('%Y%m%d_%H%M%S')}_{label}"
        path = os.path.join(DOWNLOAD_DIR, base)
        suffix = 2
        while os.path.exists(path):
            path = os.path.join(DOWNLOAD_DIR, f"{base}_{suffix}")
            suffix += 1
        os.makedirs(path)
        return path

    def _write_song_list(self, folder, songs, keyword, sources):
        path = os.path.join(folder, "歌曲列表.txt")
        lines = [
            "音乐搜索结果",
            f"来源: {'、'.join(sources)}",
            f"关键词: {keyword}",
            f"时间: {time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"数量: {len(songs)} 首",
            "=" * 56,
            "",
        ]
        for index, song in enumerate(songs, 1):
            lines.append(
                f"{index}. [{self._song_source_label(song)}] "
                f"{song.get('name', '')} - {song.get('artists', '')}"
            )
            if song.get("album"):
                lines.append(f"   专辑: {song['album']}")
            if song.get("url"):
                lines.append(f"   链接: {song['url']}")
            lines.append("")
        with open(path, "w", encoding="utf-8-sig") as handle:
            handle.write("\n".join(lines))
        return path

    def _write_download_report(self, folder, records, keyword, sources, cancelled):
        stamp = time.strftime("%Y%m%d_%H%M%S")
        path = os.path.join(folder, f"下载结果_{stamp}.txt")
        suffix = 2
        while os.path.exists(path):
            path = os.path.join(folder, f"下载结果_{stamp}_{suffix}.txt")
            suffix += 1

        ok = sum(1 for record in records if record["status"] == "ok")
        skip = sum(1 for record in records if record["status"] == "skip")
        fail = sum(1 for record in records if record["status"] == "fail")
        lines = [
            "下载结果",
            f"来源: {'、'.join(sources)}",
            f"关键词: {keyword}",
            f"时间: {time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"结果: 成功 {ok}，已存在跳过 {skip}，失败 {fail}",
            f"状态: {'已手动停止' if cancelled else '正常结束'}",
            "=" * 56,
            "",
        ]
        for index, record in enumerate(records, 1):
            song = record["song"]
            lines.append(
                f"{index}. [{self._song_source_label(song)}] "
                f"[{record['detail']}] {song.get('name', '')} - "
                f"{song.get('artists', '')}"
            )
            if song.get("url"):
                lines.append(f"   链接: {song['url']}")
            lines.append("")
        with open(path, "w", encoding="utf-8-sig") as handle:
            handle.write("\n".join(lines))
        return path

    # ------------------------------------------------------------ 搜索 --
    def start_search(self):
        if self._searching:
            return
        if self._downloading:
            messagebox.showinfo("提示", "请等待当前下载任务结束，或先点击「停止」。")
            return

        sources = [
            name
            for name in music_sources.SEARCH_SOURCES
            if self.source_vars[name].get()
        ]
        if not sources:
            messagebox.showwarning("提示", "请至少勾选一个音乐来源。")
            return

        keyword = self.keyword_var.get().strip()
        if not keyword:
            if music_sources.SOURCE_DOUYIN in sources:
                keyword = music_sources.SOURCE_DOUYIN
            else:
                messagebox.showwarning("提示", "请输入要搜索的歌名或歌手。")
                return

        try:
            limit = int(self.num_var.get())
        except ValueError:
            messagebox.showwarning("提示", "数量必须是数字。")
            return
        limit = max(1, min(limit, 200))

        self._searching = True
        self.batch_dir = None
        self.batch_keyword = keyword
        self.batch_sources = list(sources)
        self.batch_multi = len(sources) > 1
        self.search_btn.configure(state="disabled")
        self.open_batch_btn.configure(state="disabled")
        self.tree.delete(*self.tree.get_children())
        self.songs = []
        self.count_var.set("搜索中…")
        self.batch_var.set("本批目录：搜索成功后自动创建")
        self.status_var.set("正在并行搜索…")
        self.progress.configure(value=0)
        self._log(
            f"开始并行搜索：来源={'、'.join(sources)}，关键词={keyword}，每源 {limit} 首"
        )

        def work():
            results = {}
            errors = {}
            lock = threading.Lock()

            def search_one(source_name):
                try:
                    found = music_sources.search(
                        source_name,
                        keyword,
                        limit,
                        log=lambda text, name=source_name: self._queue.put(
                            ("log", f"[{name}] {text.strip()}")
                        ),
                    )
                    with lock:
                        results[source_name] = found
                except Exception as exc:  # noqa: BLE001
                    with lock:
                        errors[source_name] = str(exc)
                    self._queue.put(("log", f"[{source_name}] 搜索失败：{exc}"))

            try:
                threads = [
                    threading.Thread(target=search_one, args=(name,), daemon=True)
                    for name in sources
                ]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join()

                songs = []
                for name in sources:
                    songs.extend(results.get(name, []))
                self._queue.put(("songs", songs, keyword, list(sources), errors))
            finally:
                self._queue.put(("search_end",))

        threading.Thread(target=work, daemon=True).start()

    def _populate_songs(self, songs, keyword, sources, errors):
        self.songs = songs
        self.batch_dir = None
        self.batch_sources = list(sources)
        self.batch_multi = len({song.get("source") for song in songs}) > 1
        self.open_batch_btn.configure(state="disabled")

        if songs:
            self.batch_dir = self._create_batch_dir(keyword)
            list_path = self._write_song_list(self.batch_dir, songs, keyword, sources)
            rel = os.path.relpath(self.batch_dir, BASE_DIR)
            self.batch_var.set(f"本批目录：{rel}")
            self.open_batch_btn.configure(state="normal")
            self._log(f"本批目录已创建：{rel}")
            self._log(f"歌曲列表已保存：{os.path.basename(list_path)}")
        else:
            self.batch_var.set("本批目录：未创建（没有搜索结果）")

        for index, song in enumerate(songs):
            iid = f"s{index}"
            status = self._initial_status(song)
            tag = "exists" if status == "已存在" else "pending"
            self.tree.insert(
                "",
                "end",
                iid=iid,
                values=(
                    "⬇ 下载",
                    song.get("name", ""),
                    song.get("artists", ""),
                    song.get("album", ""),
                    self._song_source_label(song),
                    status,
                ),
                tags=(tag,),
            )

        for name, error in errors.items():
            self._log(f"[{name}] 搜索失败：{error}")

        self.count_var.set(f"共 {len(songs)} 首（{'、'.join(sources)}）")
        self.status_var.set(f"搜索完成，共 {len(songs)} 首")
        self._log(f"搜索完成，共 {len(songs)} 首。")

    # ------------------------------------------------------------ 下载 --
    def start_download(self, iids):
        if self._downloading:
            self._log("已有下载任务进行中，请等待结束或先点击「停止」。")
            return
        if not self.songs:
            messagebox.showinfo("提示", "请先搜索歌曲。")
            return
        if not self.batch_dir:
            messagebox.showinfo("提示", "本批目录尚未创建，请重新搜索。")
            return

        seen = set()
        iids = [iid for iid in iids if iid not in seen and not seen.add(iid)]
        if not iids:
            messagebox.showinfo("提示", "请先选择要下载的歌曲（可按住 Ctrl / Shift 多选）。")
            return

        self._downloading = True
        self._stop_event.clear()
        self.progress.configure(maximum=len(iids), value=0)
        self._set_download_state(True)
        self.status_var.set(f"准备下载 {len(iids)} 首…")
        self._log(f"开始下载 {len(iids)} 首歌曲，保存到本批目录。")

        threading.Thread(
            target=self._download_worker, args=(list(iids),), daemon=True
        ).start()

    def _download_worker(self, iids):
        ok = skip = fail = 0
        total = len(iids)
        records = []
        batch_dir = self.batch_dir or DOWNLOAD_DIR
        keyword = self.batch_keyword
        sources = list(self.batch_sources)

        try:
            for index, iid in enumerate(iids, 1):
                if self._stop_event.is_set():
                    break
                try:
                    song = self.songs[int(iid[1:])]
                except (ValueError, IndexError):
                    continue

                source_label = self._song_source_label(song)
                self._queue.put(("row", iid, "下载中…", "downloading"))
                self._queue.put(
                    (
                        "status",
                        f"[{index}/{total}] [{source_label}] "
                        f"{song['name']} - {song['artists']}",
                    )
                )

                status, detail = "fail", "失败（无直链/版权受限）"
                target_dir = self._song_dir(song)
                try:
                    os.makedirs(target_dir, exist_ok=True)
                    status, _filename = music_sources.download(
                        song,
                        target_dir,
                        log=lambda text, name=source_label: self._queue.put(
                            ("log", f"[{name}] {text.strip()}")
                        ),
                    )
                except Exception as exc:  # noqa: BLE001
                    self._queue.put(("log", f"[{source_label}] 下载异常：{exc}"))

                if status == "ok":
                    ok += 1
                    path = self._file_path(song)
                    size = (
                        os.path.getsize(path) / 1024 / 1024 if os.path.exists(path) else 0
                    )
                    detail = f"完成 {size:.1f} MB"
                    self._queue.put(("row", iid, detail, "ok"))
                elif status == "skip":
                    skip += 1
                    detail = "已存在，跳过"
                    self._queue.put(("row", iid, detail, "exists"))
                else:
                    fail += 1
                    self._queue.put(("row", iid, detail, "fail"))

                records.append({"song": song, "status": status, "detail": detail})
                self._queue.put(("progress", index))
                if index < total and not self._stop_event.is_set():
                    time.sleep(0.3)  # 轻微限速
        except Exception as exc:  # noqa: BLE001
            self._queue.put(("log", f"下载线程异常：{exc}"))
        finally:
            cancelled = self._stop_event.is_set()
            if records:
                try:
                    report = self._write_download_report(
                        batch_dir, records, keyword, sources, cancelled
                    )
                    self._queue.put(
                        ("log", f"下载结果已保存：{os.path.relpath(report, BASE_DIR)}")
                    )
                except OSError as exc:
                    self._queue.put(("log", f"保存下载结果失败：{exc}"))
            self._queue.put(("download_done", ok, skip, fail, cancelled))

    def _on_download_done(self, ok, skip, fail, cancelled):
        self._downloading = False
        self._set_download_state(False)
        summary = f"下载结束：成功 {ok}，已存在跳过 {skip}，失败 {fail}"
        if cancelled:
            summary += "（已手动停止）"
        self.status_var.set(summary)
        self._log(summary)

    def download_selected(self):
        self.start_download(self._selected_iids())

    def download_all(self):
        self.start_download(list(self.tree.get_children()))

    def stop_download(self):
        if not self._downloading:
            return
        self._stop_event.set()
        self.status_var.set("正在停止（当前文件下载完成后停止）…")
        self._log("收到停止请求，将在当前歌曲完成后停止。")

    # ------------------------------------------------------------ 选择 --
    def select_all(self):
        children = self.tree.get_children()
        if children:
            self.tree.selection_set(children)

    def invert_selection(self):
        selected = set(self.tree.selection())
        others = [iid for iid in self.tree.get_children() if iid not in selected]
        self.tree.selection_set(others)

    # ------------------------------------------------------------ 事件 --
    def _on_tree_click(self, event):
        if self.tree.identify_region(event.x, event.y) != "cell":
            return
        if self.tree.identify_column(event.x) != "#1":
            return
        iid = self.tree.identify_row(event.y)
        if iid:
            self.start_download([iid])

    def _on_tree_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) != "cell":
            return
        if self.tree.identify_column(event.x) == "#1":
            return
        iid = self.tree.identify_row(event.y)
        if iid:
            self.start_download([iid])

    def _open_directory(self, path):
        os.makedirs(path, exist_ok=True)
        try:
            os.startfile(path)  # noqa: S606 - Windows 专用
        except AttributeError:
            subprocess.Popen(["xdg-open", path])
        except OSError as exc:
            messagebox.showerror("打开失败", f"无法打开目录：{exc}")

    def open_batch_dir(self):
        if self.batch_dir:
            self._open_directory(self.batch_dir)
        else:
            self.open_download_dir()

    def open_download_dir(self):
        self._open_directory(DOWNLOAD_DIR)

    def _on_close(self):
        if self._downloading:
            if not messagebox.askyesno("退出", "正在下载，确定要退出吗？"):
                return
        self._stop_event.set()
        self.destroy()

    # ------------------------------------------------------------ 队列 --
    def _poll_queue(self):
        try:
            while True:
                message = self._queue.get_nowait()
                kind = message[0]

                if kind == "songs":
                    self._populate_songs(
                        message[1], message[2], message[3], message[4]
                    )
                elif kind == "row":
                    _, iid, text, tag = message
                    if self.tree.exists(iid):
                        self.tree.set(iid, "status", text)
                        self.tree.item(iid, tags=(tag,))
                elif kind == "progress":
                    self.progress.configure(value=message[1])
                elif kind == "status":
                    self.status_var.set(message[1])
                elif kind == "log":
                    self._log(message[1])
                elif kind == "search_error":
                    self._log(f"搜索失败：{message[1]}")
                    messagebox.showerror("搜索失败", message[1])
                elif kind == "search_end":
                    self._searching = False
                    self.search_btn.configure(state="normal")
                elif kind == "download_done":
                    self._on_download_done(*message[1:])
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)


def _enable_dpi_awareness():
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass


def main():
    _enable_dpi_awareness()
    app = MusicDownloaderApp()
    app.mainloop()


if __name__ == "__main__":
    main()
