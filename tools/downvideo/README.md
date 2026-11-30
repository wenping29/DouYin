# 视频下载工具（downvideo）

基于 **yt-dlp** 的图形界面视频下载器，聚焦 **B站** 与 **抖音**。支持粘贴分享链接批量下载、清晰度选择、cookies 登录态、进度显示与一键打开目录。

> 仅用于下载你有权保存的公开视频，请遵守平台服务条款与版权法规。

> **下载中断？** 关闭窗口重开，重新下载同一条链接即可**断点续传**（已下载的 `.part` 部分会接着下，不会重头来）。偶尔失败是网络抖动，重跑一次通常即可。

> **能下不能播？** B站默认最高画质优先给 AV1 编码，Windows 自带播放器 / 旧版剪辑软件可能无法解码。本工具已默认**优先选 H.264（avc1）**，下载下来即为通用格式。若个别视频只有 AV1，用 `bin/ffmpeg.exe` 转码即可：
> ```
> bin\ffmpeg.exe -i "输入.mp4" -c:v libx264 -crf 20 -c:a aac "输出.mp4"
> ```

## 环境

| 依赖 | 状态 | 说明 |
| --- | --- | --- |
| Python 3.8+ | 必需 | 需带 tkinter（官方安装包默认勾选 tcl/Tk） |
| yt-dlp | 必需 | `pip install yt-dlp` |
| ffmpeg | 高清必需 | 工具 `bin/` 下已放便携版；也支持系统 PATH |

> 本机注意：WorkBuddy 内置 Python 3.13 没有 tkinter；系统 Python 3.14（`D:\promgram\python314`）已装 tkinter 与 yt-dlp。
> `run_gui.bat` 会自动探测并优先使用可用的解释器，无需手动指定。

检查环境：

```powershell
py -3.14 -m yt_dlp --version
py -3.14 -m yt_dlp --list-extractors | findstr /i "BiliBili Douyin"
```

## 启动

双击 `run_gui.bat`，或在本目录运行：

```powershell
python video_downloader_gui.py
```

窗口顶部状态条会显示 yt-dlp 版本与 ffmpeg 路径。

## 界面操作

1. 在「下载设置」里选清晰度、cookies 方式、保存目录
2. 把视频链接粘贴到输入框，**每行一条**（支持 `bilibili.com`、`b23.tv`、`douyin.com`、抖音分享短链）
3. 点「添加到列表」，工具自动识别平台
4. 点「下载全部」，或选中若干行后点「下载选中」（也可双击某行下载该条）
5. 下载中可点「停止」，当前文件完成后退出

## Cookies（重要）

**抖音必须配 cookies**（不一定要登录，但需要浏览器里刷过抖音的新鲜 cookie），否则会报
`Fresh cookies (not necessarily logged in) are needed`。B站 1080P 以上也需要登录态。
两种做法：

### 方式 A：从浏览器导入（推荐）

1. 先在 Edge/Chrome 里登录 B站 或抖音（至少打开过 douyin.com）
2. 界面「Cookies」选「从浏览器导入」，右侧选对应浏览器
3. **必须完全退出该浏览器**（Edge 默认开启后台常驻/启动加速，关窗口不算退出）：
   任务管理器里结束所有 `msedge.exe`，否则会报
   `Could not copy Chrome cookie database`

对应 yt-dlp 参数：`--cookies-from-browser edge`

> Chrome 127+ 启用了 App-Bound 加密，导入可能报 `Failed to decrypt with DPAPI`，
> 此时请改用方式 B。

### 方式 B：cookie 文件

1. 安装浏览器扩展 **Get cookies.txt LOCALLY**
2. 登录目标站点后，点扩展 → 导出当前站点 cookies（Netscape 格式）
3. 界面「Cookies」选「cookie 文件」→ 点「选择文件...」

对应 yt-dlp 参数：`--cookies cookie.txt`

> 手动找 B站 `SESSDATA`：登录 bilibili.com → F12 → Network → 刷新 → 任取请求 → Headers → Cookie 中复制 `SESSDATA=...`。

### 抖音链接形态

抖音网页版点开视频时地址栏是 `douyin.com/jingxuan?modal_id=123456` 这类形态，
yt-dlp 只认 `/video/{id}`。工具会**自动转换**，直接粘贴原地址即可：

```
https://www.douyin.com/jingxuan?modal_id=7705827398658313512
        ↓ 自动规范化
https://www.douyin.com/video/7705827398658313512
```

分享短链 `v.douyin.com/xxx` 与 B站短链 `b23.tv/xxx` 也会自动跟随重定向解析。

## 保存结构

```
downloads/
  B站/
    视频标题 [BV1xx411c7mD].mp4
  抖音/
    视频标题 [7234xxxxxxxx].mp4
```

文件名含标题和 ID，避免重名覆盖；按平台分目录，不混放。

## 参数说明

| 选项 | 作用 |
| --- | --- |
| 清晰度 | 最高画质 / 1080P / 720P / 480P / 360P，优先 H.264(avc1) 保证兼容，再按分辨率与码率 |
| 下载整个播放列表 | 关：只下当前视频（`--no-playlist`）；开：下载合集（`--yes-playlist`） |
| 断点续传 | 默认开启（`--continue`）；下载中断后重新下载会自动接着下，不会重头来 |
| 失败重试 | 分片/请求失败自动重试 10 次（`--retries` / `--fragment-retries`），单连接 30s 无数据自动重连（`--socket-timeout`） |
| Cookies | 决定是否带登录态请求 |
| 保存目录 | 默认 `tools/downvideo/downloads`，可改 |

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `video_downloader_gui.py` | GUI 主程序 |
| `downloader.py` | yt-dlp 封装：平台识别、参数组装、进度解析、停止控制 |
| `run_gui.bat` | Windows 双击启动 |
| `bin/ffmpeg.exe` | 内置便携版 ffmpeg（用于音视频合并，体积较大不入库） |

## 迁移到新机器

`bin/ffmpeg.exe` 体积约 80MB，未纳入 git。新机器可执行：

```powershell
mkdir -p bin
curl -L -o bin/_ffmpeg.zip "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
python -c "import zipfile,os; z=zipfile.ZipFile(r'bin/_ffmpeg.zip'); [open(os.path.join('bin',os.path.basename(n)),'wb').write(z.read(n)) for n in z.namelist() if os.path.basename(n) in ('ffmpeg.exe','ffprobe.exe')]"
del bin\_ffmpeg.zip
```

或直接安装系统 ffmpeg 并加入 PATH，工具会自动检测。
