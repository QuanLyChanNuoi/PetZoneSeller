"""Ngữ cảnh SSL dùng chung cho mọi lời gọi HTTPS của app (v2.2.1).

Máy Windows thiếu/hết hạn chứng chỉ gốc trong kho hệ thống khiến
urllib báo CERTIFICATE_VERIFY_FAILED dù mạng vẫn tốt. App đóng gói kèm
bộ chứng chỉ gốc của certifi và dùng nó để xác thực TLS — vẫn xác
thực đầy đủ, KHÔNG tắt kiểm tra chứng chỉ. Thiếu certifi (chạy từ
mã nguồn chưa cài) thì quay về ngữ cảnh mặc định của hệ thống.
"""
from __future__ import annotations

import os
import ssl


def certifi_cafile() -> str | None:
    """Đường dẫn file CA của certifi, hoặc None nếu không dùng được."""
    try:
        import certifi
        path = certifi.where()
    except Exception:
        return None
    return path if path and os.path.isfile(path) else None


def ssl_context() -> ssl.SSLContext:
    """Ngữ cảnh TLS xác thực bằng CA certifi, dự phòng CA hệ thống."""
    cafile = certifi_cafile()
    if cafile:
        return ssl.create_default_context(cafile=cafile)
    return ssl.create_default_context()


def _error_chain(exc: BaseException):
    seen = set()
    current = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        # URLError bọc lỗi gốc trong .reason; lỗi còn lại qua __cause__.
        current = (getattr(current, "reason", None)
                   or current.__cause__ or current.__context__)


def is_ssl_error(exc: BaseException) -> bool:
    """True nếu lỗi (hoặc lỗi gốc bên trong) là lỗi chứng chỉ/TLS."""
    for item in _error_chain(exc):
        if isinstance(item, ssl.SSLError):
            return True
        text = str(item).lower()
        if ("certificate_verify_failed" in text
                or "certificate verify failed" in text
                or "sslcertverificationerror" in text):
            return True
    return False


def friendly_network_error(exc: BaseException, service: str) -> str:
    """Thông báo tiếng Việt cho hộp thoại, không kèm repr kỹ thuật."""
    if is_ssl_error(exc):
        return (
            f"Không xác thực được kết nối bảo mật tới {service} "
            "(lỗi chứng chỉ SSL). Hãy kiểm tra ngày/giờ hệ thống có "
            "đúng không, và phần mềm diệt virus/tường lửa có đang chặn "
            "hoặc can thiệp kết nối HTTPS không, rồi thử lại.")
    return (
        f"Không kết nối được tới {service} (máy có thể đang offline "
        "hoặc máy chủ bận). Kiểm tra Internet rồi thử lại.")


def short_detail(exc: BaseException, limit: int = 160) -> str:
    """Chi tiết ngắn một dòng cho thanh trạng thái/log, không cho dialog."""
    text = " ".join(str(exc).split())
    return text[:limit]
