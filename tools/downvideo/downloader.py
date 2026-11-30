# -*- coding: utf-8 -*-
"""
视频下载内核（yt-dlp 封装）

职责：
  1. 识别 B站 / 抖音链接
  2. 组装 cookies、清晰度、ffmpeg、输出路径等参数
  3. 以子进程方式调用 yt-dlp，逐行回传进度
  4. 支持停止（终止当前子进程）

不在本模块里做界面，也不编造 yt-dlp 参数：所有参数均来自 yt-dlp --help。
"""

import os
import re
import shutil
import subprocess
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BIN_DIR = os.path.join(BASE_DIR, "bin")
DOWNLOAD_DIR = os.path.join(BASE_DIR, "downloads")

PROGRESS_MARK = "PROG|"

# 清晰度 -> yt-dlp format selector
# 优先分离流（video+audio 合并），回退一体化流
FORMAT_MAP = {
    "最高画质": "bestvideo+bestaudio/best",
    "1080P": "bv*[height<=1080]+ba/b[height<=1080]/best",
    "720P": "bv*[height<=720]+ba/b[height<=720]/best",
    "480P": "bv*[height<=480]+ba/b[height<=480]/best",
    "360P": "bv*[height<=360]+ba/b[height<=360]/best",
}

PLATFORM_DIR = {
    "B站": "B站",
    "抖音": "抖音",
    "未知": "其他",
}

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

# 抖音网页版点开视频时是「列表页 + ?modal_id=视频ID」的形态，
# yt-dlp 的 Douyin 提取器只认 /video/{id}，必须转换，否则报 Unsupported URL。
_DOUYIN_MODAL_RE = re.compile(r"[?&]modal_id=(\d+)")
# 需要先跟随重定向拿到真实地址的短链域名
_SHORT_LINK_HOSTS = ("v.douyin.com", "b23.tv", "bili2233.cn")


def normalize_url(url):
    """把 URL 规范化成 yt-dlp 能识别的形态（纯本地字符串处理，不发网络请求）。

    - douyin.com 任意页面带 ?modal_id=123 -> https://www.douyin.com/video/123
    """
    u = (url or "").strip()
    if not u:
        return u
    if "douyin.com" in u:
        m = _DOUYIN_MODAL_RE.search(u)
        if m:
            return f"https://www.douyin.com/video/{m.group(1)}"
    return u


def resolve_short_link(url, log_cb=None, timeout=15):
    """短链（v.douyin.com / b23.tv）跟随重定向，返回最终地址。

    失败时原样返回，交由 yt-dlp 自行处理，不阻断下载。
    """
    log = log_cb or (lambda s: None)
    host = ""
    try:
        from urllib.parse import urlparse
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return url
    if host not in _SHORT_LINK_HOSTS:
        return url

    try:
        import requests
        resp = requests.get(url, headers={"User-Agent": UA},
                            timeout=timeout, allow_redirects=True, stream=True)
        final = resp.url or url
        resp.close()
        log(f"[解析] 短链 -> {final}\n")
        return final
    except Exception as exc:
        log(f"[提示] 短链解析失败（{exc}），按原链接尝试\n")
        return url


def prepare_url(url, log_cb=None):
    """下载前处理：先解开短链，再做规范化，并在转换时写日志。"""
    log = log_cb or (lambda s: None)
    original = url
    url = resolve_short_link(url, log_cb)
    norm = normalize_url(url)
    if norm != original:
        log(f"[规范化] {original} -> {norm}\n")
    return norm



def detect_platform(url):
    """根据 URL 判断平台，返回 'B站' / '抖音' / '未知'。"""
    u = (url or "").lower()
    if any(k in u for k in ("bilibili.com", "b23.tv", "bilibili.cn", "acg.tv")):
        return "B站"
    if any(k in u for k in ("douyin.com", "iesdouyin.com")):
        return "抖音"
    return "未知"


def find_ffmpeg():
    """优先使用工具内置便携版，其次系统 PATH。返回绝对路径或 None。"""
    name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    local = os.path.join(BIN_DIR, name)
    if os.path.isfile(local):
        return local
    return shutil.which("ffmpeg")


def build_cookie_args(mode, browser, cookie_file):
    """生成 cookies 相关参数。

    mode: 'none' | 'browser' | 'file'
    browser: chrome / edge / firefox / brave / chromium / opera / vivaldi
    """
    if mode == "browser" and browser:
        return ["--cookies-from-browser", browser]
    if mode == "file" and cookie_file:
        return ["--cookies", cookie_file]
    return []


def build_command(url, platform, quality, cookie_mode, cookie_browser,
                  cookie_file, playlist, out_dir, ffmpeg_path):
    """构造 yt-dlp 命令行（参数均经 --help 核对）。"""
    fmt = FORMAT_MAP.get(quality, FORMAT_MAP["最高画质"])

    # 平台分目录，文件名保留标题与 ID 防重名
    subdir = os.path.join(out_dir, PLATFORM_DIR.get(platform, "其他"))
    os.makedirs(subdir, exist_ok=True)
    outtmpl = os.path.join(subdir, "%(title)s [%(id)s].%(ext)s")

    # 进度行：标记 + 百分比 + 速度 + 剩余时间 + 已下载字节 + 总字节 + 标题
    # 标题放最后，避免标题里出现 '|' 时打乱前面的数字字段
    # 字段名以 yt-dlp downloader/common.py 为准：_percent_str / _speed_str /
    # _eta_str 为字符串，downloaded_bytes / total_bytes 为数值
    template = (
        "download:" + PROGRESS_MARK
        + "%(progress._percent_str)s|%(progress._speed_str)s|"
        + "%(progress._eta_str)s|%(progress.downloaded_bytes)s|"
        + "%(progress.total_bytes)s|%(info.title)s"
    )

    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--newline",
        "--progress",
        "--progress-template", template,
        "--no-warnings",
        "--continue",                    # 断点续传：中断后重跑可接着下
        "--retries", "10",               # 分片失败自动重试
        "--fragment-retries", "10",      # DASH/HLS 分片重试
        "--socket-timeout", "30",        # 单连接 30s 无数据则重连，避免卡死
        "--no-playlist" if not playlist else "--yes-playlist",
        "--merge-output-format", "mp4",
        # 优先 H.264(avc1)：B站默认最高画质会给 AV1(av01)，部分播放器（含
        # Windows 自带播放器、旧版剪辑软件）无法解码。优先 h264 保证兼容性，
        # 无 h264 时才回退其它编码。
        "-S", "vcodec:h264,res,br",
        "-f", fmt,
        "-o", outtmpl,
    ]
    if ffmpeg_path:
        cmd += ["--ffmpeg-location", ffmpeg_path]
    cmd += build_cookie_args(cookie_mode, cookie_browser, cookie_file)
    cmd.append(normalize_url(url))
    return cmd


def parse_progress_line(line):
    """解析进度行，返回 dict 或 None。"""
    if PROGRESS_MARK not in line:
        return None
    payload = line.split(PROGRESS_MARK, 1)[1].strip()
    # 只切前 5 个分隔符，剩余部分（含 '|'）整体作为标题
    parts = payload.split("|", 5)
    if len(parts) < 6:
        return None
    percent, speed, eta, downloaded, total, title = parts[:6]
    try:
        done = int(downloaded)
    except (TypeError, ValueError):
        done = 0
    try:
        size = int(total)
    except (TypeError, ValueError):
        size = 0
    return {
        "title": title.strip(),
        "percent": percent.strip(),
        "speed": speed.strip(),
        "eta": eta.strip(),
        "downloaded": done,
        "total": size,
    }


# yt-dlp 原始报错 -> 用户能看懂的中文指引
_ERROR_HINTS = (
    ("Fresh cookies",
     "抖音需要浏览器 cookies（不一定要登录）。请把「Cookies」选成"
     "「从浏览器导入」并选中你平时刷抖音的浏览器；若该方式报错，"
     "改用浏览器扩展导出 cookies.txt 后选「cookie 文件」。"),
    ("Could not copy Chrome cookie database",
     "读取浏览器 cookie 数据库失败：请先完全退出该浏览器"
     "（任务栏也退掉）再重试。"),
    ("Failed to decrypt with DPAPI",
     "新版 Chrome 加密无法直接读取。请用浏览器扩展（如 Get cookies.txt "
     "LOCALLY）导出 cookies.txt，再把「Cookies」选成「cookie 文件」。"),
    ("Unsupported URL",
     "这个链接形态 yt-dlp 不支持。请打开视频页面，复制地址栏里"
     "带 /video/ 或 BV 号的链接再试。"),
    ("Sign in to confirm",
     "需要登录态，请配置 cookies 后重试。"),
    ("HTTP Error 403",
     "被平台风控拦截，通常需要配置 cookies，或稍后重试。"),
)


def friendly_error(message):
    """把 yt-dlp 的英文报错转成中文可执行提示；未匹配则原样返回。"""
    if not message:
        return message
    for key, hint in _ERROR_HINTS:
        if key.lower() in message.lower():
            return f"{hint}\n（原始报错：{message}）"
    return message


def subprocess_env():
    """构造子进程环境变量。

    Windows 下子进程 stdout 被重定向到管道时，默认按系统代码页（cp936/GBK）
    输出；而本模块按 UTF-8 解码，会导致中文变成 '�' 乱码。
    显式要求子进程用 UTF-8 输出，保证两端编码一致。
    """
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


class DownloadTask:
    """一次下载任务。通过 log_cb / progress_cb 回调输出，poll 检查停止。"""

    def __init__(self, log_cb=None, progress_cb=None, stop_event=None):
        self.log_cb = log_cb or (lambda s: None)
        self.progress_cb = progress_cb or (lambda d: None)
        self.stop_event = stop_event
        self.proc = None

    def stop(self):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except OSError:
                pass

    def run(self, url, platform, quality, cookie_mode, cookie_browser,
            cookie_file, playlist, out_dir):
        """返回 (success: bool, message: str)。"""
        ffmpeg_path = find_ffmpeg()
        if not ffmpeg_path:
            self.log_cb("[提示] 未找到 ffmpeg，高清视频可能无法合并音视频\n")

        url = prepare_url(url, self.log_cb)

        cmd = build_command(
            url, platform, quality, cookie_mode, cookie_browser,
            cookie_file, playlist, out_dir, ffmpeg_path,
        )
        self.log_cb("[命令] " + " ".join(f'"{c}"' if " " in c else c for c in cmd) + "\n")

        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        try:
            self.proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=subprocess_env(),
                creationflags=creationflags,
            )
        except Exception as exc:
            return False, f"启动 yt-dlp 失败：{exc}"

        last_error = ""
        for line in self.proc.stdout:
            line = line.rstrip("\r\n")
            if not line:
                continue
            prog = parse_progress_line(line)
            if prog:
                self.progress_cb(prog)
                continue
            low = line.lower()
            if "error" in low or "failed" in low or "unable to" in low:
                last_error = line
            self.log_cb(line + "\n")
            if self.stop_event and self.stop_event.is_set():
                self.stop()
                self.log_cb("[停止] 用户中止下载\n")
                break

        self.proc.wait()
        code = self.proc.returncode
        if code == 0:
            return True, "下载完成"
        if self.stop_event and self.stop_event.is_set():
            return False, "已停止"
        return False, friendly_error(last_error) or f"yt-dlp 退出码 {code}"


def check_environment():
    """返回 (yt_dlp_ok, ffmpeg_path_or_None, version_str)。"""
    yt_ok, version = False, "未安装"
    try:
        out = subprocess.run(
            [sys.executable, "-m", "yt_dlp", "--version"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", env=subprocess_env(), timeout=20,
        )
        if out.returncode == 0:
            yt_ok, version = True, out.stdout.strip()
    except Exception:
        pass
    return yt_ok, find_ffmpeg(), version
