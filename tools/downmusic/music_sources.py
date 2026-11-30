# -*- coding: utf-8 -*-
"""统一音乐来源：网易云音乐、QQ 音乐、抖音热歌。"""

import collect_music
import download_music
import qq_music

SOURCE_NETEASE = "网易云音乐"
SOURCE_QQ = "QQ音乐"
SOURCE_DOUYIN = "抖音热歌"

SEARCH_SOURCES = (SOURCE_NETEASE, SOURCE_QQ, SOURCE_DOUYIN)

# 统一结果里 source 字段 -> 展示名称 / 批次内子目录
SOURCE_LABELS = {
    "netease": SOURCE_NETEASE,
    "qq": SOURCE_QQ,
    "douyin": SOURCE_DOUYIN,
}
SOURCE_FOLDERS = {
    "netease": "网易云音乐",
    "qq": "QQ音乐",
    "douyin": "抖音热歌",
}


def _tag(songs, source, url_prefix=""):
    for song in songs:
        song.setdefault("source", source)
        if not song.get("url") and url_prefix:
            song["url"] = url_prefix.format(song.get("id", ""))
    return songs


def search(source, keyword, limit=20, log=print):
    """按来源搜索歌曲，返回带 source 字段的统一列表。"""
    if source == SOURCE_QQ:
        return qq_music.search_songs(keyword, limit, log=log)

    if source == SOURCE_DOUYIN:
        songs = collect_music.collect_douyin_hot(keyword, limit)
        return _tag(
            songs, "douyin", "https://music.163.com/song?id={}"
        )

    songs = collect_music.search_netease_songs(keyword, limit)
    return _tag(songs, "netease", "https://music.163.com/song?id={}")


def download(song, out_dir, log=print):
    """按歌曲来源分发到对应下载器。"""
    if song.get("source") == "qq":
        return qq_music.download_song(song, out_dir, log=log)
    return download_music.download_song(song, out_dir, log=log)
