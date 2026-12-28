"""Kiểm tra cập nhật từ repo GitHub của chính người dùng (v2).

Chỉ đọc thông tin Release mới nhất qua GitHub API công khai, không gửi
dữ liệu gì đi, không tự tải/cài đặt — có bản mới thì báo và mở trang
tải để người dùng tự quyết định.
"""
from __future__ import annotations

import json
import urllib.request

from . import logic


def fetch_latest_release(current_version: str, timeout: float = 6.0,
                         opener=None) -> dict:
    """Trả về dict của logic.parse_latest_release; lỗi mạng -> ném lỗi.

    `opener` cho phép test bơm dữ liệu giả (không gọi mạng trong test).
    """
    request = urllib.request.Request(
        logic.UPDATE_API_URL,
        headers={"Accept": "application/vnd.github+json",
                 "User-Agent": "GoSellerMienPhi"})
    open_fn = opener or urllib.request.urlopen
    with open_fn(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return logic.parse_latest_release(payload, current_version)


def check_for_update(current_version: str, timeout: float = 6.0):
    """Bản yên lặng: lỗi mạng/offline trả về None, không làm phiền."""
    try:
        return fetch_latest_release(current_version, timeout=timeout)
    except Exception:
        return None
