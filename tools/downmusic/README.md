# 音乐下载工具（downmusic）

支持 **网易云音乐**、**QQ 音乐**、**抖音热歌（网易云歌单）** 的搜索与下载。

## 环境准备

```powershell
pip install requests
```

## Token / Cookie 配置（下载 VIP 歌曲）

默认匿名请求，只能下载公开可播的歌曲。配置登录 Cookie 后，**搜索与下载都会带上登录态**，可下载会员/VIP 歌曲。

### 配置方式（两种方式同步）

| 方式 | 操作 |
| --- | --- |
| GUI（推荐） | 点工具栏「设置 Token」→ 粘贴 Cookie → 保存，立即生效，无需重启 |
| 配置文件 | 编辑同目录 `config.json`（首次启动会自动生成 `config.example.json` 模板） |

GUI 保存即写入 `config.json`；直接改文件后重新打开设置窗口即可看到最新内容。工具栏会显示 `Token: 网易云✓ / QQ✓` 表示已配置。

> 安全：`config.json` 已加入本目录 `.gitignore`，**不会**被 git 提交。请勿把 Cookie 发给他人或贴到公开场合。

### 如何获取 Cookie

**网易云音乐**

1. 浏览器登录 <https://music.163.com>
2. `F12` → Network（网络）→ 刷新页面
3. 点任一 `music.163.com` 请求 → Headers → 找到 `Cookie` 请求头
4. 复制整行内容，粘贴到「网易云音乐 Cookie」框

**QQ 音乐**

1. 浏览器登录 <https://y.qq.com>
2. `F12` → Network → 点任一 `musicu.fcg` 请求 → Headers → `Cookie`
3. 复制整行（**必须包含 `uin` 与 `pskey`/`skey`**，工具会从中提取 `uin` 用于 vkey 换取直链）

> Cookie 会过期。下载突然大量失败时，重新登录并更新 Cookie 即可。

### 仍需注意

- 会员/VIP 歌曲能否下载取决于你的账号权限与平台风控，工具只负责携带登录态
- 请仅下载你有权使用的音乐，注意版权

## 图形界面（推荐）

双击 `run_gui.bat`，或在当前目录运行：

```powershell
python music_downloader_gui.py
```

界面操作：

1. 勾选来源（可多选）：`网易云音乐` / `QQ音乐` / `抖音热歌`
2. 输入关键词（歌名或歌手），设置「每源数量」，点击「搜索」
   - 多个来源会同时并行搜索，结果合并到同一列表
   - 列表「来源」列会标明每首歌来自哪个平台
3. 列表里可以：
   - 单击行首「⬇ 下载」下载单首
   - 双击整行下载单首
   - 按住 `Ctrl` / `Shift` 多选后点「下载选中」
   - 点「下载全部」批量下载
4. 下载中可点「停止」（当前文件完成后停止）

## 每批独立目录

每次搜索成功都会自动创建独立目录，不会和之前的内容混在一起：

```
downloads/
  20261130_160501_周杰伦/
    歌曲列表.txt
    晴天 - 周杰伦.mp3
    下载结果_20261130_160530.txt
  20261130_161002_起风了/
    歌曲列表.txt
    网易云音乐/
      起风了 - 冯沁苑(买辣椒也用券).mp3
     QQ音乐/
      起风了 - 买辣椒也用券.mp3
    抖音热歌/
      ...
    下载结果_20261130_161010.txt
```

- 只勾选一个来源时，mp3 直接放在批次根目录
- 同时勾选多个来源且都有结果时，批次内按来源自动分目录，避免同名文件混淆
- `歌曲列表.txt`：本次搜索的来源、关键词、歌曲与链接
- `下载结果_时间.txt`：每次点击下载都会生成一个新的结果文件，记录成功/跳过/失败
- mp3 只保存在所属批次目录内，不同批次互不影响

## 下载限制

- 网易云：外链接口获取 128kbps mp3；未配置 Cookie 时 VIP/下架/版权受限无法下载，配置登录 Cookie 后取决于账号权限
- QQ 音乐：vkey 接口获取 128kbps mp3；未配置 Cookie 时只能下载公开可播歌曲，配置后以登录 `uin` 换取直链
- 抖音热歌：实际数据源是网易云上的抖音热歌歌单，下载能力同网易云
- 请仅下载你有权使用的音乐，注意版权

## 命令行用法

### 1. 收集歌曲名称与链接

```powershell
python collect_music.py search 周杰伦
python collect_music.py search 晴天 -n 5
python collect_music.py douyin -n 30
python collect_music.py douyin -k 抖音热门背景音乐
```

结果追加写入 `music_results.txt`。

### 2. 按结果文件下载

```powershell
python download_music.py
python download_music.py -f my.txt -d music
```

命令行模式仍使用原来的统一 `downloads/` 目录；需要批次隔离请使用图形界面。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `config_store.py` | Token/Cookie 配置读写（config.json）、请求头注入 |
| `config.example.json` | 配置模板（不含真实凭证，可入库） |
| `music_downloader_gui.py` | 图形界面主程序 |
| `run_gui.bat` | Windows 双击启动 |
| `music_sources.py` | 统一来源分发（网易云 / QQ / 抖音） |
| `qq_music.py` | QQ 音乐搜索与下载 |
| `collect_music.py` | 网易云搜索、抖音热歌歌单收集 |
| `download_music.py` | 网易云音频下载 |
