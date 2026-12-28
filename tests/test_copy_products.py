"""Test màn hình Sao chép sản phẩm: trích mã link, nhân bản qua shop,
CSV giữ cột ngành hàng/video/sizechart."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from goseller_mien_phi import logic  # noqa: E402
from goseller_mien_phi.db import Database  # noqa: E402


class ParseLinkTest(unittest.TestCase):
    def test_shopee_link(self):
        info = logic.parse_product_link(
            "https://shopee.vn/Ao-Thun-Cotton-i.123456.7890123456"
            "?sp_atk=abc")
        self.assertEqual(info["san"], "Shopee")
        self.assertEqual(info["shop_code"], "123456")
        self.assertEqual(info["item_code"], "7890123456")
        self.assertEqual(info["ten_goi_y"], "Ao Thun Cotton")

    def test_shopee_product_path(self):
        info = logic.parse_product_link(
            "https://shopee.vn/product/111/222")
        self.assertEqual((info["shop_code"], info["item_code"]),
                         ("111", "222"))

    def test_tiktok_lazada_tiki_links(self):
        tiktok = logic.parse_product_link(
            "https://shop.tiktok.com/view/product/1729384756102938475")
        self.assertEqual(tiktok["san"], "TikTok Shop")
        self.assertEqual(tiktok["item_code"], "1729384756102938475")
        lazada = logic.parse_product_link(
            "https://www.lazada.vn/products/ao-thun-i123456789-s987654321.html")
        self.assertEqual(lazada["san"], "Lazada")
        self.assertEqual(lazada["item_code"], "123456789")
        self.assertEqual(lazada["shop_code"], "987654321")
        tiki = logic.parse_product_link(
            "https://tiki.vn/ao-thun-cotton-p12345678.html")
        self.assertEqual(tiki["san"], "Tiki")
        self.assertEqual(tiki["item_code"], "12345678")
        self.assertEqual(tiki["ten_goi_y"], "Ao thun cotton")

    def test_unknown_link(self):
        info = logic.parse_product_link("https://example.com/x")
        self.assertEqual(info["san"], "Khác")
        self.assertEqual(info["item_code"], "")


class CopyDatabaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "data.db")

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_create_drafts_from_links(self):
        created = self.db.create_drafts_from_links([
            "https://shopee.vn/Ao-Thun-i.111.222",
            "",
            "https://tiki.vn/quan-jean-p333.html",
        ])
        self.assertEqual(len(created), 2)
        draft = self.db.get("products", created[0]["id"])
        self.assertEqual(draft["trang_thai"], "Bản nháp")
        self.assertEqual(draft["sku"], "222")
        self.assertIn("Mã shop: 111", draft["ghi_chu"])
        self.assertEqual(draft["link"],
                         "https://shopee.vn/Ao-Thun-i.111.222")

    def test_duplicate_shop_products_all_and_selected(self):
        source = self.db.insert("shops", {
            "san": "Shopee", "ten_shop": "Shop nguồn",
            "trang_thai": "Đang hoạt động"})
        target = self.db.insert("shops", {
            "san": "Lazada", "ten_shop": "Shop đích",
            "trang_thai": "Đang hoạt động"})
        ids = []
        for name in ("Áo", "Quần", "Váy"):
            ids.append(self.db.insert("products", {
                "ten": name, "gia": 100000, "ton_kho": 10,
                "san": "Shopee", "shop_id": source,
                "ten_shop": "Shop nguồn", "trang_thai": "Đang bán",
                "nganh_hang": "Thời trang", "video_url": "https://v",
                "sizechart": "bang-size.png"}))
        created = self.db.duplicate_shop_products(
            source, "Lazada", "Shop đích", target)
        self.assertEqual(len(created), 3)
        draft = self.db.get("products", created[0])
        self.assertEqual(draft["shop_id"], target)
        self.assertEqual(draft["nganh_hang"], "Thời trang")
        self.assertEqual(draft["video_url"], "https://v")
        selected = self.db.duplicate_shop_products(
            source, "Tiki", "", None, product_ids=[ids[1]])
        self.assertEqual(len(selected), 1)

    def test_csv_round_trip_new_columns(self):
        products = [{
            "ten": "Áo thun", "sku": "AT", "gia": 150000, "ton_kho": 50,
            "san": "Shopee", "ten_shop": "Shop A", "link": "",
            "anh_url": "https://x/a.jpg", "trang_thai": "Đang bán",
            "ghi_chu": "cotton", "nganh_hang": "Thời trang nam",
            "video_url": "https://x/v.mp4", "sizechart": "size.png",
        }]
        rows = logic.products_from_csv(logic.products_to_csv(products))
        self.assertEqual(rows[0]["nganh_hang"], "Thời trang nam")
        self.assertEqual(rows[0]["video_url"], "https://x/v.mp4")
        self.assertEqual(rows[0]["sizechart"], "size.png")
        # Nhập CSV từ sàn có cột ngành hàng/video/sizechart.
        foreign = ("Tên sản phẩm,SKU,Giá,Tồn kho,Ngành hàng,Video,"
                   "Sizechart\nÁo,AT,150000,50,Thời trang,https://v,s.png\n")
        imported = logic.products_from_platform_csv(foreign, "Shopee")
        self.assertEqual(imported[0]["nganh_hang"], "Thời trang")
        self.assertEqual(imported[0]["video_url"], "https://v")
        self.assertEqual(imported[0]["sizechart"], "s.png")


if __name__ == "__main__":
    unittest.main()
