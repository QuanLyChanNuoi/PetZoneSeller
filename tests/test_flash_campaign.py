"""Test chiến dịch Flash Sale theo shop (logic + DB, headless)."""
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from goseller_mien_phi import logic  # noqa: E402
from goseller_mien_phi.db import Database  # noqa: E402


class FlashPriceTest(unittest.TestCase):
    def test_flash_price_rounds_to_100(self):
        self.assertEqual(logic.flash_price(232000, 20), 185600)
        self.assertEqual(logic.flash_price(99999, 33), 67000)
        self.assertEqual(logic.flash_price(100000, 0), 100000)
        self.assertEqual(logic.flash_price(100000, 150), 1000)

    def test_bulk_apply_only_given_fields(self):
        items = [{"gia_goc": 100000, "phan_tram_giam": 10,
                  "gia_sale": 90000, "so_luong": 5,
                  "gioi_han_dat": 0, "bat": 1}]
        updated = logic.apply_bulk_flash(items, phan_tram_giam=30)
        self.assertEqual(updated[0]["gia_sale"], 70000)
        self.assertEqual(updated[0]["so_luong"], 5)
        updated = logic.apply_bulk_flash(
            items, so_luong=20, gioi_han_dat=2, bat=False)
        self.assertEqual(updated[0]["so_luong"], 20)
        self.assertEqual(updated[0]["gioi_han_dat"], 2)
        self.assertEqual(updated[0]["bat"], 0)
        self.assertEqual(updated[0]["phan_tram_giam"], 10)

    def test_validate_warnings(self):
        warnings = logic.validate_campaign_item(
            {"gia_goc": 100000, "gia_sale": 50000, "gia_von": 60000,
             "so_luong": 50, "gioi_han_dat": 0}, ton_kho=10)
        self.assertTrue(any("giá vốn" in w for w in warnings))
        self.assertTrue(any("vượt tồn kho" in w for w in warnings))
        warnings = logic.validate_campaign_item(
            {"gia_goc": 100000, "gia_sale": 80000, "gia_von": 0,
             "so_luong": 5, "gioi_han_dat": 9}, ton_kho=10)
        self.assertTrue(any("Giới hạn" in w for w in warnings))
        self.assertEqual(logic.validate_campaign_item(
            {"gia_goc": 100000, "gia_sale": 80000, "gia_von": 50000,
             "so_luong": 5, "gioi_han_dat": 2}, ton_kho=10), [])


class CampaignStatusTest(unittest.TestCase):
    def test_status_by_schedule(self):
        campaign = {"trang_thai": "Lên lịch",
                    "bat_dau": "2026-12-28T21:00:00",
                    "ket_thuc": "2026-12-28T23:00:00",
                    "lap_lai": "Không lặp"}
        self.assertEqual(logic.campaign_status_at(
            campaign, datetime(2026, 12, 28, 20, 0)), "Lên lịch")
        self.assertEqual(logic.campaign_status_at(
            campaign, datetime(2026, 12, 28, 22, 0)), "Đang chạy")
        self.assertEqual(logic.campaign_status_at(
            campaign, datetime(2026, 12, 29, 1, 0)), "Đang dừng")
        stopped = dict(campaign, trang_thai="Đang dừng")
        self.assertEqual(logic.campaign_status_at(
            stopped, datetime(2026, 12, 28, 22, 0)), "Đang dừng")

    def test_next_start_repeat(self):
        campaign = {"bat_dau": "2026-12-28T21:00:00",
                    "lap_lai": "Hằng ngày"}
        self.assertEqual(
            logic.next_campaign_start(campaign,
                                      datetime(2026, 12, 29, 10, 0)),
            datetime(2026, 12, 29, 21, 0))
        weekly = dict(campaign, lap_lai="Hằng tuần")
        self.assertEqual(
            logic.next_campaign_start(weekly,
                                      datetime(2026, 12, 29, 10, 0)),
            datetime(2027, 1, 4, 21, 0))
        once = dict(campaign, lap_lai="Không lặp")
        self.assertIsNone(logic.next_campaign_start(
            once, datetime(2026, 12, 29, 10, 0)))


class CampaignDbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "data.db")
        self.shop_id = self.db.insert(
            "shops", {"san": "Shopee", "ten_shop": "Shop A"})
        self.shop2_id = self.db.insert(
            "shops", {"san": "TikTok Shop", "ten_shop": "Shop B"})
        self.product_id = self.db.insert("products", {
            "ten": "Dầu tắm FAY 800ml", "gia": 232000, "ton_kho": 50,
            "san": "Shopee", "shop_id": self.shop_id,
            "ten_shop": "Shop A", "gia_von": 150000})

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def _campaign(self):
        return self.db.insert("flash_campaigns", {
            "shop_id": self.shop_id, "ten_shop": "Shop A",
            "san": "Shopee", "ten": "Flash Sale tối nay",
            "trang_thai": "Lên lịch",
            "bat_dau": "2026-12-28T21:00:00",
            "ket_thuc": "2026-12-28T23:00:00", "lap_lai": "Hằng ngày"})

    def test_add_item_and_bulk_update(self):
        campaign_id = self._campaign()
        item_id = self.db.add_campaign_item(
            campaign_id, self.product_id, phan_tram_giam=20,
            so_luong=10, gioi_han_dat=0)
        item = self.db.get("flash_campaign_items", item_id)
        self.assertEqual(item["gia_sale"], 185600)
        self.assertEqual(item["gia_von"], 150000)
        self.db.bulk_update_campaign_items(
            [item_id], phan_tram_giam=50, so_luong=5, gioi_han_dat=1,
            bat=False)
        item = self.db.get("flash_campaign_items", item_id)
        self.assertEqual(item["gia_sale"], 116000)
        self.assertEqual(item["so_luong"], 5)
        self.assertEqual(item["gioi_han_dat"], 1)
        self.assertEqual(item["bat"], 0)

    def test_duplicate_campaign_other_shop_and_day(self):
        campaign_id = self._campaign()
        self.db.add_campaign_item(campaign_id, self.product_id)
        new_id = self.db.duplicate_campaign(
            campaign_id, target_shop_id=self.shop2_id, day_offset=1)
        clone = self.db.get("flash_campaigns", new_id)
        self.assertEqual(clone["shop_id"], self.shop2_id)
        self.assertEqual(clone["san"], "TikTok Shop")
        self.assertTrue(clone["bat_dau"].startswith("2026-12-29"))
        self.assertEqual(len(self.db.campaign_items(new_id)), 1)

    def test_checklist_and_task_reminder(self):
        campaign_id = self._campaign()
        self.db.add_campaign_item(campaign_id, self.product_id,
                                  phan_tram_giam=20, so_luong=10)
        campaign = self.db.get("flash_campaigns", campaign_id)
        checklist = logic.campaign_checklist(
            campaign, self.db.campaign_items(campaign_id))
        self.assertIn("Dầu tắm FAY 800ml", checklist)
        self.assertIn("185.600", checklist)
        tasks = self.db.task_list(now=datetime(2026, 12, 28, 20, 0))
        self.assertTrue(any(t["loai"] == "Flash Sale (chiến dịch)"
                            for t in tasks))

    def test_backup_includes_campaigns(self):
        campaign_id = self._campaign()
        self.db.add_campaign_item(campaign_id, self.product_id)
        backup = self.db.backup_dict()
        self.assertEqual(len(backup["tables"]["flash_campaigns"]), 1)
        self.assertEqual(len(backup["tables"]["flash_campaign_items"]), 1)


if __name__ == "__main__":
    unittest.main()
