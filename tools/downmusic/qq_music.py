# -*- coding: utf-8 -*-
"""
QQ 音乐搜索与下载

说明：
  - 搜索走 y.qq.com 的 soso 接口，返回歌曲名 / 歌手 / 专辑 / 播放页链接
  - 下载通过 vkey 接口换取直链（128kbps mp3）
  - VIP / 版权受限歌曲拿不到直链，会在日志中提示

依赖：requests
"""

import json
import os
import random
import time

import requests

import config_store
from download_music import safe_filename

BASE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://y.qq.com/",
}

SEARCH_URL = "https://c.y.qq.com/soso/fcgi-bin/client_search_cp"
VKEY_URL = "https://u.y.qq.com/cgi-bin/musicu.fcg"
SONG_PAGE = "https://y.qq.com/n/ryqq/songDetail/{mid}"


def _get_json(url, params, retries=3, log=print):
    last_error = None
    for i in range(retries):
        try:
            resp = requests.get(
                url,
                params=params,
                headers=config_store.build_headers(BASE_HEADERS, "qq"),
                timeout=15,
            )
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            log(f"    请求失败，重试 {i + 1}/{retries}: {exc}")
            time.sleep(1 + i)
    raise RuntimeError(f"请求失败: {url} -> {last_error}")


def search_songs(keyword, limit=20, log=print):
    """搜索 QQ 音乐，返回统一格式的歌曲列表。"""
    collected = []
    seen = set()
    page = 1
    while len(collected) < limit and page <= 20:
        size = min(30, limit - len(collected))
        data = _get_json(
            SEARCH_URL,
            {"format": "json", "p": page, "n": size, "w": keyword},
            log=log,
        )
        items = ((data.get("data") or {}).get("song") or {}).get("list") or []
        if not items:
            break

        for item in items:
            songmid = item.get("songmid")
            if not songmid or songmid in seen:
                continue
            seen.add(songmid)
            collected.append(
                {
                    "id": songmid,
                    "name": item.get("songname") or item.get("title") or "",
                    "artists": "/".join(
                        singer.get("name", "") for singer in item.get("singer", [])
                    ),
                    "album": item.get("albumname", ""),
                    "url": SONG_PAGE.format(mid=songmid),
                    "source": "qq",
                    "media_mid": item.get("media_mid") or songmid,
                    "payplay": (item.get("pay") or {}).get("payplay", 0),
                }
            )
            if len(collected) >= limit:
                break

        page += 1
        time.sleep(0.2)

    return collected[:limit]


def get_audio_url(song, log=print):
    """用 vkey 接口换取 QQ 音乐直链；VIP/版权受限返回 None。

    配置了 QQ Cookie 时，从 Cookie 提取登录 uin 并带入 vkey 请求，
    服务端结合请求头里的 pskey/skey 识别登录态，可换取 VIP 歌曲直链。
    """
    songmid = song["id"]
    media_mid = song.get("media_mid") or songmid
    filename = "M500" + media_mid + ".mp3"

    cookie = config_store.get_cookie("qq")
    uin = config_store.get_qq_uin(cookie)
    if uin:
        log(f"    已使用 QQ 登录态 (uin={uin}) 换取直链")

    payload = {
        "req_0": {
            "module": "vkey.GetVkeyServer",
            "method": "CgiGetVkey",
            "param": {
                "guid": str(random.randint(1000000000, 9999999999)),
                "songmid": [songmid],
                "songtype": [0],
                "uin": uin or "0",
                "loginflag": 1,
                "platform": "20",
                "filename": [filename],
            },
        },
        "comm": {"uin": int(uin) if uin else 0, "format": "json", "ct": 24, "cv": 0},
    }

    try:
        data = _get_json(
            VKEY_URL, {"format": "json", "data": json.dumps(payload)}, log=log
        )
    except RuntimeError as exc:
        log(f"    获取直链失败: {exc}")
        return None

    req = data.get("req_0") or {}
    info = ((req.get("data") or {}).get("midurlinfo") or [{}])[0]
    purl = info.get("purl") or ""
    if not purl:
        log(
            f"  无直链（VIP/版权受限），跳过: {song.get('name')} - {song.get('artists')}"
        )
        return None

    sip = ((req.get("data") or {}).get("sip") or ["http://aqqmusic.tc.qq.com/"])[0]
    return sip + purl


def download_song(song, out_dir, log=print):
    """下载单首 QQ 音乐，返回 (状态, 文件名)。状态: ok / skip / fail"""
    filename = safe_filename(f"{song['name']} - {song['artists']}") + ".mp3"
    out_path = os.path.join(out_dir, filename)

    if os.path.exists(out_path) and os.path.getsize(out_path) > 1024:
        log(f"  已存在，跳过: {filename}")
        return "skip", filename

    audio_url = get_audio_url(song, log=log)
    if not audio_url:
        return "fail", filename

    try:
        with requests.get(
            audio_url,
            headers=config_store.build_headers(BASE_HEADERS, "qq"),
            timeout=60,
            stream=True,
        ) as resp:
            resp.raise_for_status()
            content_type = resp.headers.get("Content-Type", "")
            tmp_path = out_path + ".part"
            size = 0
            with open(tmp_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=64 * 1024):
                    f.write(chunk)
                    size += len(chunk)
            if size < 100 * 1024 or "html" in content_type.lower():
                os.remove(tmp_path)
                log(f"  内容异常（{size} 字节），跳过: {song['name']}")
                return "fail", filename
            os.replace(tmp_path, out_path)
            log(f"  完成: {filename} ({size / 1024 / 1024:.1f} MB)")
            return "ok", filename
    except requests.RequestException as exc:
        log(f"  下载失败: {song['name']} -> {exc}")
        return "fail", filename
