"""SQLite lưu trữ cục bộ cho GoSeller miễn phí (chạy offline).

Dữ liệu nằm trên máy người dùng:
- Bản đóng gói (PyInstaller): %APPDATA%\\GoSellerMienPhi\\data.db
- Bản dev: data.db ở thư mục gốc dự án (hoặc $GOSELLER_DATA_DIR).

Không có trường mật khẩu/cookie/token/proxy ở bất kỳ bảng nào.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from . import logic

APP_DIR_NAME = "GoSellerMienPhi"

TABLES = {
    "shops": ["san", "ten_shop", "link_seller_centre", "trang_thai", "ghi_chu"],
    "products": ["ten", "sku", "gia", "ton_kho", "san", "shop_id", "ten_shop",
                 "link", "anh_url", "trang_thai", "ghi_chu"],
    "bump_schedules": ["ten_nhom", "shop_id", "ten_shop", "san",
                       "product_ids", "next_at", "last_at", "cycle_hours",
                       "trang_thai", "ghi_chu"],
    "flash_sales": ["product_id", "ten_san_pham", "gia_goc", "gia_sale",
                    "ton_kho_sale", "bat_dau", "ket_thuc", "trang_thai",
                    "ghi_chu"],
    "orders": ["ma_don", "san", "shop_id", "ten_shop", "customer_id",
               "ten_khach", "sdt", "dia_chi", "san_pham", "tong_tien",
               "trang_thai", "ngay_dat", "ghi_chu"],
    "customers": ["ten_khach", "sdt", "dia_chi", "san", "ghi_chu"],
    "message_templates": ["ten_mau", "loai", "noi_dung"],
    "review_templates": ["so_sao", "noi_dung"],
    "images": ["url", "nhan", "ghi_chu"],
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS shops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    san TEXT NOT NULL DEFAULT 'Shopee',
    ten_shop TEXT NOT NULL,
    link_seller_centre TEXT DEFAULT '',
    trang_thai TEXT DEFAULT 'Đang hoạt động',
    ghi_chu TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ten TEXT NOT NULL,
    sku TEXT DEFAULT '',
    gia REAL DEFAULT 0,
    ton_kho INTEGER DEFAULT 0,
    san TEXT DEFAULT 'Shopee',
    shop_id INTEGER,
    ten_shop TEXT DEFAULT '',
    link TEXT DEFAULT '',
    anh_url TEXT DEFAULT '',
    trang_thai TEXT DEFAULT 'Bản nháp',
    ghi_chu TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS bump_schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ten_nhom TEXT NOT NULL,
    shop_id INTEGER,
    ten_shop TEXT DEFAULT '',
    san TEXT DEFAULT 'Shopee',
    product_ids TEXT DEFAULT '[]',
    next_at TEXT DEFAULT '',
    last_at TEXT DEFAULT '',
    cycle_hours INTEGER DEFAULT 4,
    trang_thai TEXT DEFAULT 'Chờ đẩy',
    ghi_chu TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS flash_sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER,
    ten_san_pham TEXT DEFAULT '',
    gia_goc REAL DEFAULT 0,
    gia_sale REAL DEFAULT 0,
    ton_kho_sale INTEGER DEFAULT 0,
    bat_dau TEXT DEFAULT '',
    ket_thuc TEXT DEFAULT '',
    trang_thai TEXT DEFAULT 'Nháp',
    ghi_chu TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ma_don TEXT NOT NULL,
    san TEXT DEFAULT 'Shopee',
    shop_id INTEGER,
    ten_shop TEXT DEFAULT '',
    customer_id INTEGER,
    ten_khach TEXT DEFAULT '',
    sdt TEXT DEFAULT '',
    dia_chi TEXT DEFAULT '',
    san_pham TEXT DEFAULT '',
    tong_tien REAL DEFAULT 0,
    trang_thai TEXT DEFAULT 'Chờ xử lý',
    ngay_dat TEXT DEFAULT '',
    ghi_chu TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ten_khach TEXT NOT NULL,
    sdt TEXT DEFAULT '',
    dia_chi TEXT DEFAULT '',
    san TEXT DEFAULT 'Shopee',
    ghi_chu TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS message_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ten_mau TEXT NOT NULL,
    loai TEXT DEFAULT 'Chăm sóc khách',
    noi_dung TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS review_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    so_sao INTEGER NOT NULL UNIQUE,
    noi_dung TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL,
    nhan TEXT DEFAULT '',
    ghi_chu TEXT DEFAULT ''
);
"""

DEFAULT_MESSAGE_TEMPLATES = [
    ("Đơn mới", "Đơn mới",
     "Dạ {ten_shop} cảm ơn {ten_khach} đã đặt đơn {ma_don}. "
     "Shop sẽ đóng gói và gửi hàng sớm nhất ạ."),
    ("Đang giao", "Đang giao",
     "Dạ đơn {ma_don} của {ten_khach} đang trên đường giao. "
     "{ten_khach} để ý điện thoại giúp shop nhé."),
    ("Đã giao", "Đã giao",
     "Dạ {ten_shop} cảm ơn {ten_khach} đã nhận đơn {ma_don}. "
     "Có vấn đề gì {ten_khach} nhắn shop hỗ trợ ngay ạ."),
    ("Xin đánh giá", "Xin đánh giá",
     "Dạ nếu hài lòng với đơn {ma_don}, {ten_khach} cho {ten_shop} "
     "xin 5 sao để shop có động lực phục vụ tốt hơn ạ."),
    ("Khuyến mãi khách cũ", "Khuyến mãi",
     "Dạ {ten_shop} gửi {ten_khach} ưu đãi riêng cho khách cũ. "
     "{ten_khach} ghé shop xem thêm sản phẩm mới nhé."),
]

DEFAULT_REVIEW_TEMPLATES = {
    5: "Cảm ơn bạn đã ủng hộ shop và cho 5 sao. Shop sẽ cố gắng phục vụ tốt hơn nữa ạ.",
    4: "Cảm ơn bạn đã đánh giá. Shop ghi nhận góp ý để cải thiện sản phẩm và dịch vụ ạ.",
    3: "Shop cảm ơn góp ý của bạn và xin lỗi vì trải nghiệm chưa trọn vẹn. Bạn nhắn shop để được hỗ trợ thêm nhé.",
    2: "Shop rất xin lỗi vì sản phẩm chưa làm bạn hài lòng. Bạn nhắn tin cho shop để được đổi/trả hoặc hỗ trợ ngay ạ.",
    1: "Shop thành thật xin lỗi về trải nghiệm không tốt này. Bạn liên hệ shop qua chat để shop xử lý đổi/trả và bồi thường thỏa đáng ạ.",
}


def default_data_dir() -> Path:
    override = os.environ.get("GOSELLER_DATA_DIR")
    if override:
        return Path(override)
    if getattr(sys, "frozen", False):
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / APP_DIR_NAME
        return Path.home() / f".{APP_DIR_NAME}"
    # Dev: thư mục gốc dự án (3 cấp trên file này: src/goseller_mien_phi/db.py)
    return Path(__file__).resolve().parents[2]


def default_db_path() -> Path:
    return default_data_dir() / "data.db"


class Database:
    def __init__(self, path=None):
        self.path = Path(path) if path else default_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(_SCHEMA)
        self.conn.commit()
        self._seed_templates()

    def close(self):
        self.conn.close()

    # ---------- CRUD chung ----------
    def _check_table(self, table):
        if table not in TABLES:
            raise ValueError(f"Bảng không hợp lệ: {table}")

    def insert(self, table: str, data: dict) -> int:
        self._check_table(table)
        cols = [c for c in TABLES[table] if c in data]
        if not cols:
            raise ValueError("Không có dữ liệu để lưu.")
        sql = (f"INSERT INTO {table} ({', '.join(cols)}) "
               f"VALUES ({', '.join('?' for _ in cols)})")
        cur = self.conn.execute(sql, [data[c] for c in cols])
        self.conn.commit()
        return cur.lastrowid

    def update(self, table: str, row_id: int, data: dict) -> None:
        self._check_table(table)
        cols = [c for c in TABLES[table] if c in data]
        if not cols:
            return
        sql = (f"UPDATE {table} SET {', '.join(c + ' = ?' for c in cols)} "
               f"WHERE id = ?")
        self.conn.execute(sql, [data[c] for c in cols] + [row_id])
        self.conn.commit()

    def delete(self, table: str, row_id: int) -> None:
        self._check_table(table)
        self.conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))
        self.conn.commit()

    def get(self, table: str, row_id: int):
        self._check_table(table)
        row = self.conn.execute(
            f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
        return dict(row) if row else None

    def list_all(self, table: str, order_by: str = "id DESC") -> list[dict]:
        self._check_table(table)
        rows = self.conn.execute(
            f"SELECT * FROM {table} ORDER BY {order_by}").fetchall()
        return [dict(r) for r in rows]

    def count(self, table: str) -> int:
        self._check_table(table)
        return self.conn.execute(
            f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    # ---------- Mẫu mặc định ----------
    def _seed_templates(self):
        if self.count("message_templates") == 0:
            for ten, loai, noi_dung in DEFAULT_MESSAGE_TEMPLATES:
                self.insert("message_templates",
                            {"ten_mau": ten, "loai": loai, "noi_dung": noi_dung})
        if self.count("review_templates") == 0:
            for sao, noi_dung in DEFAULT_REVIEW_TEMPLATES.items():
                self.insert("review_templates",
                            {"so_sao": sao, "noi_dung": noi_dung})

    # ---------- Sản phẩm ----------
    def search_products(self, keyword: str = "", platform: str = "") -> list[dict]:
        rows = self.list_all("products")
        if platform and platform != "Tất cả":
            rows = [r for r in rows if r.get("san") == platform]
        if keyword:
            # SQLite LIKE không phân biệt hoa/thường với tiếng Việt có dấu,
            # nên lọc bằng casefold trong Python.
            needle = keyword.casefold()
            rows = [r for r in rows if needle in " ".join(
                str(r.get(k) or "") for k in ("ten", "sku", "ten_shop")
            ).casefold()]
        return rows

    def duplicate_product(self, product_id: int, target_platform: str,
                          target_shop_name: str = "",
                          target_shop_id=None) -> int:
        product = self.get("products", product_id)
        if not product:
            raise ValueError("Không tìm thấy sản phẩm gốc.")
        draft = logic.duplicate_product_draft(
            product, target_platform, target_shop_name)
        draft["shop_id"] = target_shop_id
        return self.insert("products", draft)

    def import_products_csv(self, text: str) -> int:
        rows = logic.products_from_csv(text)
        for row in rows:
            self.insert("products", row)
        return len(rows)

    def export_products_csv(self) -> str:
        return logic.products_to_csv(self.list_all("products", "id ASC"))

    # ---------- Đẩy sản phẩm ----------
    def create_bump_schedule(self, ten_nhom, product_ids, shop=None,
                             next_at=None, ghi_chu="") -> int:
        warnings = logic.validate_bump_group(product_ids)
        if warnings:
            raise ValueError(" ".join(warnings))
        shop = shop or {}
        when = logic.to_iso(next_at) if next_at else \
            logic.to_iso(datetime.now())
        return self.insert("bump_schedules", {
            "ten_nhom": ten_nhom,
            "shop_id": shop.get("id"),
            "ten_shop": shop.get("ten_shop", ""),
            "san": shop.get("san", "Shopee"),
            "product_ids": json.dumps(list(product_ids)),
            "next_at": when,
            "cycle_hours": logic.BUMP_CYCLE_HOURS,
            "trang_thai": "Chờ đẩy",
            "ghi_chu": ghi_chu,
        })

    def mark_bumped(self, schedule_id: int, now=None) -> str:
        """Đánh dấu đã đẩy, tự hẹn lần kế tiếp + chu kỳ (4 giờ)."""
        sched = self.get("bump_schedules", schedule_id)
        if not sched:
            raise ValueError("Không tìm thấy lịch đẩy.")
        moment = now or datetime.now()
        next_at = logic.next_bump_time(
            moment, sched.get("cycle_hours") or logic.BUMP_CYCLE_HOURS)
        self.update("bump_schedules", schedule_id, {
            "last_at": logic.to_iso(moment),
            "next_at": logic.to_iso(next_at),
            "trang_thai": "Chờ đẩy",
        })
        return logic.to_iso(next_at)

    def due_bumps(self, now=None) -> list[dict]:
        moment = now or datetime.now()
        return [s for s in self.list_all("bump_schedules", "next_at ASC")
                if logic.is_due(s.get("next_at"), moment,
                                s.get("trang_thai", "Chờ đẩy"))]

    # ---------- Tổng quan ----------
    def dashboard(self, now=None) -> dict:
        moment = now or datetime.now()
        today = moment.strftime("%Y-%m-%d")
        orders = self.list_all("orders")
        revenue = sum(logic.parse_money(o.get("tong_tien")) for o in orders
                      if o.get("trang_thai") in ("Đã giao", "Đang giao"))
        due_today = 0
        for s in self.list_all("bump_schedules"):
            if s.get("trang_thai") == "Chờ đẩy" and \
                    str(s.get("next_at", "")).startswith(today):
                due_today += 1
        for f in self.list_all("flash_sales"):
            if f.get("trang_thai") in ("Đã lên lịch", "Đang chạy") and \
                    str(f.get("bat_dau", "")).startswith(today):
                due_today += 1
        return {
            "shops": self.count("shops"),
            "products": self.count("products"),
            "pending_orders": sum(1 for o in orders
                                  if o.get("trang_thai") == "Chờ xử lý"),
            "revenue": revenue,
            "due_today": due_today,
            "due_now": len(self.due_bumps(moment)),
        }

    # ---------- Sao lưu / khôi phục JSON ----------
    def backup_dict(self) -> dict:
        return {
            "app": "GoSellerMienPhi",
            "version": 1,
            "exported_at": logic.to_iso(datetime.now()),
            "tables": {t: self.list_all(t, "id ASC") for t in TABLES},
        }

    def backup_json(self) -> str:
        return json.dumps(self.backup_dict(), ensure_ascii=False, indent=2)

    def restore_json(self, text: str) -> dict:
        data = json.loads(text)
        tables = data.get("tables")
        if not isinstance(tables, dict):
            raise ValueError("File sao lưu không đúng định dạng.")
        counts = {}
        with self.conn:
            for table, cols in TABLES.items():
                self.conn.execute(f"DELETE FROM {table}")
                rows = tables.get(table) or []
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    use = [c for c in cols if c in row]
                    if not use:
                        continue
                    id_col = ["id"] if row.get("id") else []
                    all_cols = id_col + use
                    sql = (f"INSERT INTO {table} ({', '.join(all_cols)}) "
                           f"VALUES ({', '.join('?' for _ in all_cols)})")
                    self.conn.execute(sql, [row[c] for c in all_cols])
                counts[table] = len(rows)
        self._seed_templates()
        return counts

    # ---------- Dữ liệu mẫu (minh họa, xóa được) ----------
    def seed_sample_data(self) -> None:
        shop_id = self.insert("shops", {
            "san": "Shopee", "ten_shop": "Shop Mẫu (minh họa)",
            "link_seller_centre": logic.SELLER_CENTRE_URLS["Shopee"],
            "trang_thai": "Đang hoạt động",
            "ghi_chu": "Dữ liệu mẫu — xóa khi dùng thật."})
        p1 = self.insert("products", {
            "ten": "Sản phẩm mẫu A", "sku": "MAU-A", "gia": 150000,
            "ton_kho": 50, "san": "Shopee", "shop_id": shop_id,
            "ten_shop": "Shop Mẫu (minh họa)", "trang_thai": "Đang bán"})
        self.insert("products", {
            "ten": "Sản phẩm mẫu B", "sku": "MAU-B", "gia": 89000,
            "ton_kho": 120, "san": "Shopee", "shop_id": shop_id,
            "ten_shop": "Shop Mẫu (minh họa)", "trang_thai": "Đang bán"})
        self.create_bump_schedule(
            "Nhóm mẫu", [p1],
            shop={"id": shop_id, "ten_shop": "Shop Mẫu (minh họa)",
                  "san": "Shopee"},
            next_at=datetime.now())
        self.insert("orders", {
            "ma_don": "MAU-001", "san": "Shopee", "shop_id": shop_id,
            "ten_shop": "Shop Mẫu (minh họa)", "ten_khach": "Khách Mẫu",
            "san_pham": "Sản phẩm mẫu A x1", "tong_tien": 150000,
            "trang_thai": "Chờ xử lý",
            "ngay_dat": logic.to_iso(datetime.now())})
