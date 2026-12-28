"""Điểm vào của app khi chạy dev và khi đóng gói PyInstaller.

Chế độ thường: mở giao diện quản lý.
Chế độ --shop-browser: tiến trình con mở cửa sổ trình duyệt riêng
cho một shop (app chính tự gọi lại chính file exe này với tham số).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

if __name__ == "__main__":
    if "--shop-browser" in sys.argv:
        from goseller_mien_phi.shop_browser import run_shop_browser

        raise SystemExit(run_shop_browser(sys.argv[1:]))
    from goseller_mien_phi.app import main

    main()
