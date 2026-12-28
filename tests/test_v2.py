"""Test headless cho tính năng v2 (không GUI, không mạng, không mở
cửa sổ shop thật).

Chạy: python -m unittest discover -s tests -v
"""
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from goseller_mien_phi import image_tools, logic, shop_browser  # noqa: E402
from goseller_mien_phi import update_check  # noqa: E402


class ShopBrowserLogicTest(unittest.TestCase):
    def test_platform_default_urls(self):
        expected = {
            "Shopee": "https://banhang.shopee.vn/",
            "TikTok Shop": "https://seller-vn.tiktok.com/",
            "Lazada": "https://sellercenter.lazada.vn/",
            "Tiki": "https://sellercenter.tiki.vn/",
            "Zalo": "https://chat.zalo.me/",
        }
        for platform, url in expected.items():
            self.assertEqual(
                logic.shop_start_url({"san": platform}), url, platform)

    def test_shop_custom_link_wins(self):
        shop = {"san": "Shopee",
                "link_seller_centre": "https://banhang.shopee.vn/abc"}
        self.assertEqual(logic.shop_start_url(shop),
                         "https://banhang.shopee.vn/abc")
        self.assertEqual(logic.shop_start_url({"san": "Khác"}), "")

    def test_profile_dir_name_safe_and_stable(self):
        self.assertEqual(logic.profile_dir_name(7), "shop-7")
        # Đổi tên shop (kể cả chứa ký tự đường dẫn) không đổi thư mục.
        self.assertEqual(
            logic.profile_dir_name(7, "../../etc/passwd"), "shop-7")
        for bad in (0, -1, "abc", None, "../1"):
            with self.assertRaises(ValueError):
                logic.profile_dir_name(bad)

    def test_sanitize_path_component(self):
        self.assertEqual(
            logic.sanitize_path_component('a/b\\c:d*e?f"g<h>i|j'),
            "a-b-c-d-e-f-g-h-i-j")
        self.assertEqual(logic.sanitize_path_component("..."), "shop")
        self.assertEqual(logic.sanitize_path_component(""), "shop")

    def test_profile_dir_under_profiles_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("GOSELLER_DATA_DIR")
            os.environ["GOSELLER_DATA_DIR"] = tmp
            try:
                target = shop_browser.profile_dir_for_shop(3)
                self.assertEqual(target, Path(tmp) / "profiles" / "shop-3")
                target.mkdir(parents=True)
                (target / "Cookies").write_text("x")
                self.assertTrue(shop_browser.delete_shop_profile(3))
                self.assertFalse(target.exists())
                # Xóa lại khi không còn thư mục vẫn ổn.
                self.assertTrue(shop_browser.delete_shop_profile(3))
            finally:
                if old is None:
                    os.environ.pop("GOSELLER_DATA_DIR", None)
                else:
                    os.environ["GOSELLER_DATA_DIR"] = old

    def test_shop_browser_command_args(self):
        cmd = shop_browser.shop_browser_command(
            {"id": 5, "ten_shop": "Shop A", "san": "Lazada"})
        self.assertIn("--shop-browser", cmd)
        self.assertIn("shop-5", cmd[-1])
        self.assertIn("https://sellercenter.lazada.vn/", cmd)


class ImageToolsTest(unittest.TestCase):
    def _make_image(self, path, size=(400, 400), color=(240, 240, 240)):
        from PIL import Image

        Image.new("RGB", size, color).save(path)

    def test_frame_and_label_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "ao-thun.jpg"
            self._make_image(src)
            out_dir = Path(tmp) / "out"
            outputs, errors = image_tools.process_image_files_report(
                [str(src)], str(out_dir), suffix="-khung",
                frame_color="#ee4d2d", frame_thickness=12,
                label_text="SALE 50%", label_position="bottom",
                label_bg="#ee4d2d", label_fg="#ffffff")
            self.assertEqual(errors, [])
            self.assertEqual(len(outputs), 1)
            dest = Path(outputs[0])
            self.assertEqual(dest.name, "ao-thun-khung.jpg")
            self.assertTrue(dest.is_file())
            from PIL import Image

            with Image.open(dest) as img:
                self.assertEqual(img.size, (400, 400))
                # Góc ảnh là màu khung cam (gần đúng sau nén JPEG).
                r, g, b = img.getpixel((2, 2))
                self.assertGreater(r, 200)
                self.assertLess(g, 120)
            # Ảnh gốc không bị đụng vào.
            with Image.open(src) as img:
                self.assertEqual(img.getpixel((2, 2)), (240, 240, 240))

    def test_label_top_and_no_label(self):
        from PIL import Image

        base = Image.new("RGB", (300, 200), (255, 255, 255))
        top = image_tools.apply_frame_and_label(
            base, frame_thickness=0, label_text="MỚI",
            label_position="top", label_bg=(0, 128, 0))
        self.assertEqual(top.getpixel((5, 5)), (0, 128, 0))
        plain = image_tools.apply_frame_and_label(
            base, frame_thickness=0, label_text="")
        self.assertEqual(plain.getpixel((5, 5)), (255, 255, 255))

    def test_parse_color(self):
        self.assertEqual(image_tools.parse_color("#ee4d2d"), (238, 77, 45))
        self.assertEqual(image_tools.parse_color("0,128,0"), (0, 128, 0))
        self.assertEqual(image_tools.parse_color("hỏng"), (238, 77, 45))

    def test_size_chart_png_created(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "bang-size.png"
            rows = image_tools.parse_size_rows(
                "Size, Cân nặng, Chiều cao\nS, 45-52, 150-158\n"
                "M, 53-60, 159-165\n")
            self.assertEqual(rows[0], ["Size", "Cân nặng", "Chiều cao"])
            image_tools.save_size_chart(rows, str(dest))
            self.assertTrue(dest.is_file())
            from PIL import Image

            with Image.open(dest) as img:
                self.assertEqual(img.format, "PNG")
                self.assertGreater(img.size[0], 300)
                self.assertGreater(img.size[1], 150)


class UpdateCheckTest(unittest.TestCase):
    def test_parse_and_compare_version(self):
        self.assertEqual(logic.parse_version("v2.0.0"), (2, 0, 0))
        self.assertEqual(logic.parse_version("2.1"), (2, 1))
        self.assertEqual(logic.parse_version("không có"), ())
        self.assertTrue(logic.is_newer_version("v2.0.0", "1.0.0"))
        self.assertTrue(logic.is_newer_version("2.0.1", "2.0.0"))
        self.assertFalse(logic.is_newer_version("v2.0.0", "2.0.0"))
        self.assertFalse(logic.is_newer_version("v1.9.9", "2.0.0"))
        self.assertFalse(logic.is_newer_version("", "2.0.0"))

    def test_parse_latest_release_fixture(self):
        payload = {
            "tag_name": "v2.1.0",
            "name": "GoSeller miễn phí v2.1.0",
            "html_url": "https://github.com/x/y/releases/tag/v2.1.0",
            "assets": [
                {"name": "source.zip",
                 "browser_download_url": "https://example.com/s.zip"},
                {"name": "GoSellerMienPhi-Setup-2.1.0.exe",
                 "browser_download_url": "https://example.com/setup.exe"},
            ],
        }
        info = logic.parse_latest_release(payload, "2.0.0")
        self.assertTrue(info["is_newer"])
        self.assertEqual(info["latest"], "2.1.0")
        self.assertEqual(info["download_url"],
                         "https://example.com/setup.exe")
        same = logic.parse_latest_release(payload, "2.1.0")
        self.assertFalse(same["is_newer"])
        empty = logic.parse_latest_release({}, "2.0.0")
        self.assertFalse(empty["is_newer"])

    def test_fetch_with_fake_opener_no_network(self):
        payload = {"tag_name": "v3.0.0", "assets": []}

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps(payload).encode("utf-8")

        def fake_opener(request, timeout=None):
            self.assertIn("api.github.com", request.full_url)
            return FakeResponse()

        info = update_check.fetch_latest_release(
            "2.0.0", opener=fake_opener)
        self.assertTrue(info["is_newer"])
        self.assertEqual(info["latest"], "3.0.0")

    def test_quiet_check_offline_returns_none(self):
        def boom(request, timeout=None):
            raise OSError("offline")

        original = update_check.fetch_latest_release
        try:
            update_check.fetch_latest_release = (
                lambda v, timeout=6.0: (_ for _ in ()).throw(
                    OSError("offline")))
            self.assertIsNone(update_check.check_for_update("2.0.0"))
        finally:
            update_check.fetch_latest_release = original


if __name__ == "__main__":
    unittest.main()
