# -*- coding: utf-8 -*-
"""
Token / Cookie 配置存储

- 配置文件：同目录 config.json（含登录凭证，已在 .gitignore 中排除）
- 示例模板：config.example.json（可入库）
- 完整 Cookie 串原样透传到请求头，不解析、不改写业务字段
- QQ 音乐额外从 Cookie 中提取 uin 供 vkey 接口使用
- 每次请求都重新读取配置，GUI 保存后立刻生效（无需重启）
"""

import copy
import json
import os
import re
import threading

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
EXAMPLE_PATH = os.path.join(BASE_DIR, "config.example.json")

DEFAULTS = {
    "netease_cookie": "",
    "qq_cookie": "",
}

# 平台 -> 配置键
PLATFORM_KEYS = {
    "netease": "netease_cookie",
    "douyin": "netease_cookie",  # 抖音热歌数据源是网易云歌单
    "qq": "qq_cookie",
}

_LOCK = threading.RLock()


def _read_raw():
    """读取配置字典；文件不存在或损坏时返回默认值。"""
    if not os.path.exists(CONFIG_PATH):
        return copy.deepcopy(DEFAULTS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return copy.deepcopy(DEFAULTS)
        merged = copy.deepcopy(DEFAULTS)
        for key in DEFAULTS:
            value = data.get(key, "")
            if isinstance(value, str):
                merged[key] = value
        return merged
    except (OSError, ValueError, TypeError):
        return copy.deepcopy(DEFAULTS)


def load_config():
    """返回当前配置副本（线程安全）。"""
    with _LOCK:
        return _read_raw()


def save_config(data):
    """保存配置；返回 (ok, message)。原子写入避免半截文件。"""
    if not isinstance(data, dict):
        return False, "配置格式错误"
    merged = copy.deepcopy(DEFAULTS)
    for key in DEFAULTS:
        value = data.get(key, "")
        if not isinstance(value, str):
            return False, f"{key} 必须是字符串"
        merged[key] = normalize_cookie(value)

    tmp = CONFIG_PATH + ".tmp"
    try:
        with _LOCK:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(merged, f, ensure_ascii=False, indent=2)
                f.write("\n")
            os.replace(tmp, CONFIG_PATH)
        return True, "已保存到 config.json"
    except OSError as exc:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return False, f"保存失败：{exc}"


def normalize_cookie(raw):
    """把粘贴进来的 Cookie 规范化为 'k=v; k=v' 单行格式。

    容忍：'Cookie: ' 前缀、换行、多余空白、尾部分号。
    不改动任何 key/value 内容。
    """
    if not raw or not isinstance(raw, str):
        return ""
    text = raw.strip()
    # 去掉浏览器复制时可能带的 "Cookie:" 前缀
    text = re.sub(r"^\s*cookie\s*:\s*", "", text, flags=re.IGNORECASE)
    # 折叠换行与多余空白
    text = re.sub(r"\s+", " ", text).strip().strip(";").strip()
    return text


def get_cookie(platform):
    """按平台返回已规范化的完整 Cookie 串。"""
    key = PLATFORM_KEYS.get(platform)
    if not key:
        return ""
    return normalize_cookie(load_config().get(key, ""))


def build_headers(base_headers, platform):
    """基于基础请求头，注入当前配置的 Cookie。返回新的 dict。"""
    headers = dict(base_headers or {})
    cookie = get_cookie(platform)
    if cookie:
        headers["Cookie"] = cookie
    return headers


def get_qq_uin(cookie=None):
    """从 QQ 音乐 Cookie 提取纯数字 uin；找不到返回 ''。

    常见形式：uin=o0123456789 / uin=0123456789 / uin=123456789
    """
    text = cookie if cookie is not None else get_cookie("qq")
    if not text:
        return ""
    m = re.search(r"(?:^|;\s*)uin=([^;]+)", text, flags=re.IGNORECASE)
    if not m:
        return ""
    digits = re.sub(r"\D", "", m.group(1))
    return digits


def has_cookie(platform):
    return bool(get_cookie(platform))


def ensure_example():
    """确保示例模板存在（首次运行时生成，不含真实凭证）。"""
    if os.path.exists(EXAMPLE_PATH):
        return
    try:
        with open(EXAMPLE_PATH, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "netease_cookie": "粘贴网易云音乐登录后的完整 Cookie",
                    "qq_cookie": "粘贴 QQ 音乐登录后的完整 Cookie",
                },
                f,
                ensure_ascii=False,
                indent=2,
            )
            f.write("\n")
    except OSError:
        pass
