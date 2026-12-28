"""Cửa sổ trình duyệt riêng cho từng shop (v2).

Mỗi shop mở một tiến trình con riêng của chính app này
(``--shop-browser``) chứa một cửa sổ pywebview (WebView2 trên Windows)
với thư mục hồ sơ (profile) riêng:

    %APPDATA%\\GoSellerMienPhi\\profiles\\shop-<id>\\

Người dùng TỰ đăng nhập trên trang Seller Centre chính thức trong cửa
sổ đó. App không đọc, không lưu mật khẩu; cookie phiên đăng nhập do
trình duyệt giữ trong thư mục hồ sơ của riêng shop đó trên máy người
dùng (giống hồ sơ Chrome riêng). App không chèn mã, không tự thao tác
gì trên trang của sàn.

Mã thoát của tiến trình con:
- 0: đóng cửa sổ bình thường.
- 3: không có pywebview/WebView2 — app chính sẽ mở trình duyệt hệ
  thống thay thế và báo cho người dùng.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from . import logic
from .db import default_data_dir

EXIT_OK = 0
EXIT_WEBVIEW_UNAVAILABLE = 3

# Link tải WebView2 Runtime chính thức của Microsoft (chỉ để hướng dẫn
# khi máy thiếu; Windows 10/11 thường đã có sẵn).
WEBVIEW2_DOWNLOAD_URL = "https://developer.microsoft.com/microsoft-edge/webview2/"


def profiles_root() -> Path:
    return default_data_dir() / "profiles"


def profile_dir_for_shop(shop_id) -> Path:
    return profiles_root() / logic.profile_dir_name(shop_id)


def shop_browser_command(shop: dict, url: str | None = None) -> list[str]:
    """Lệnh mở tiến trình cửa sổ shop (bản đóng gói và bản dev)."""
    args = [
        "--shop-browser",
        "--shop-id", str(shop["id"]),
        "--title", f"{shop.get('ten_shop', 'Shop')} — {shop.get('san', '')}",
        "--url", url or logic.shop_start_url(shop),
        "--profile-dir", str(profile_dir_for_shop(shop["id"])),
    ]
    # Proxy tùy chọn theo shop (mặc định tắt, không lưu mật khẩu proxy):
    # áp dụng qua biến môi trường chính thức của WebView2 trong tiến
    # trình cửa sổ shop. Chưa kiểm chứng trên Windows thật.
    if shop.get("proxy_bat") and shop.get("proxy_host"):
        port = int(shop.get("proxy_port") or 0)
        proxy = str(shop["proxy_host"]).strip()
        if port:
            proxy = f"{proxy}:{port}"
        args += ["--proxy", proxy]
    if getattr(sys, "frozen", False):
        # Bản đóng gói: chính file exe này chạy lại với tham số.
        return [sys.executable, *args]
    main_py = Path(__file__).resolve().parents[2] / "main.py"
    return [sys.executable, str(main_py), *args]


def launch_shop_browser(shop: dict, url: str | None = None) -> subprocess.Popen:
    """Mở cửa sổ shop trong tiến trình con; trả về Popen để theo dõi."""
    profile_dir_for_shop(shop["id"]).mkdir(parents=True, exist_ok=True)
    kwargs = {}
    if sys.platform.startswith("win"):
        # Không hiện cửa sổ console đen khi mở shop.
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen(shop_browser_command(shop, url), **kwargs)


def _parse_args(argv: list[str]) -> dict:
    opts = {}
    it = iter(argv)
    for token in it:
        if token.startswith("--") and token != "--shop-browser":
            opts[token[2:].replace("-", "_")] = next(it, "")
    return opts


def run_shop_browser(argv: list[str]) -> int:
    """Chạy trong tiến trình con: mở 1 cửa sổ pywebview cho 1 shop."""
    opts = _parse_args(argv)
    title = opts.get("title") or "Shop"
    url = opts.get("url") or "about:blank"
    profile_dir = opts.get("profile_dir") or str(
        profile_dir_for_shop(opts.get("shop_id", 0)))
    Path(profile_dir).mkdir(parents=True, exist_ok=True)
    proxy = opts.get("proxy", "").strip()
    if proxy:
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
            f"--proxy-server=http://{proxy}")
    try:
        import webview  # pywebview — chỉ cần ở tiến trình cửa sổ shop
    except Exception:
        return EXIT_WEBVIEW_UNAVAILABLE
    try:
        webview.create_window(
            title, url, width=1280, height=820, min_size=(900, 600))
        # storage_path: hồ sơ riêng của shop (cookie đăng nhập ở lại đây);
        # private_mode=False để lần sau mở không phải đăng nhập lại.
        start_kwargs = {"storage_path": profile_dir, "private_mode": False}
        if sys.platform.startswith("win"):
            # Ép WebView2 (Edge Chromium); thiếu runtime sẽ ném lỗi để
            # app chính chuyển sang trình duyệt hệ thống, thay vì rơi
            # xuống nhân trình duyệt cũ không dùng được.
            start_kwargs["gui"] = "edgechromium"
        webview.start(**start_kwargs)
    except Exception:
        return EXIT_WEBVIEW_UNAVAILABLE
    return EXIT_OK


def delete_shop_profile(shop_id) -> bool:
    """Xóa thư mục hồ sơ đăng nhập của shop. True nếu đã xóa/không có."""
    import shutil

    target = profile_dir_for_shop(shop_id)
    # Chốt an toàn: chỉ xóa đúng thư mục con trực tiếp của profiles/.
    if target.parent.resolve() != profiles_root().resolve():
        raise ValueError("Đường dẫn hồ sơ không hợp lệ.")
    if not target.exists():
        return True
    shutil.rmtree(target)
    return True


def webview_available() -> bool:
    """Kiểm tra nhanh pywebview có nạp được không (không mở cửa sổ)."""
    try:
        import webview  # noqa: F401
    except Exception:
        return False
    return True
