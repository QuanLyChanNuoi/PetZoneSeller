"""SQLite lưu trữ cục bộ cho PetZoneSeller (chạy offline).

Dữ liệu nằm trên máy người dùng:
- Bản đóng gói (PyInstaller): %APPDATA%\\PetZoneSeller\\data.db
  (lần chạy đầu sau khi đổi tên, dữ liệu/hồ sơ shop/khóa Groq ở thư
  mục cũ %APPDATA%\\GoSellerMienPhi\\ được sao chép sang, không xóa
  thư mục cũ).
- Bản dev: data.db ở thư mục gốc dự án (hoặc $PETZONESELLER_DATA_DIR;
  biến cũ $GOSELLER_DATA_DIR vẫn được nhận).

Không có trường mật khẩu/cookie/token/proxy ở bất kỳ bảng nào.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from . import logic

APP_NAME = "PetZoneSeller"
APP_DIR_NAME = "PetZoneSeller"
# Tên thư mục dữ liệu của các bản trước v2.3.0 (chỉ để chuyển dữ liệu
# sang tên mới, không còn dùng cho dữ liệu mới).
LEGACY_APP_DIR_NAME = "GoSellerMienPhi"

TABLES = {
    "shops": ["san", "ten_shop", "link_seller_centre", "trang_thai", "ghi_chu",
              "proxy_host", "proxy_port", "proxy_bat"],
    "product_versions": ["product_id", "ten_phien_ban", "ten", "mo_ta",
                         "gia", "anh_url", "ghi_chu"],
    "promotions": ["loai", "ten", "ma", "muc_giam", "dieu_kien", "shop_id",
                   "ten_shop", "san", "bat_dau", "ket_thuc", "trang_thai",
                   "ghi_chu"],
    "staff": ["ten", "vai_tro", "pin_hash", "pin_salt", "trang_thai"],
    "staff_shops": ["staff_id", "shop_id"],
    "remarketing_contacts": ["customer_id", "ten_khach", "shop_id",
                             "ten_shop", "lien_he_luc", "ghi_chu"],
    "products": ["ten", "sku", "gia", "ton_kho", "san", "shop_id", "ten_shop",
                 "link", "anh_url", "trang_thai", "ghi_chu",
                 "nganh_hang", "video_url", "sizechart", "gia_von",
                 "nguon_anh", "nguon_web", "trang_thai_quyen_anh"],
    "flash_campaigns": ["shop_id", "ten_shop", "san", "ten", "trang_thai",
                        "bat_dau", "ket_thuc", "lap_lai", "ghi_chu"],
    "flash_campaign_items": ["campaign_id", "product_id", "ten_san_pham",
                             "gia_goc", "phan_tram_giam", "gia_sale",
                             "so_luong", "gioi_han_dat", "bat", "gia_von"],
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
CREATE TABLE IF NOT EXISTS product_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER,
    ten_phien_ban TEXT NOT NULL,
    ten TEXT DEFAULT '',
    mo_ta TEXT DEFAULT '',
    gia REAL DEFAULT 0,
    anh_url TEXT DEFAULT '',
    ghi_chu TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS promotions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    loai TEXT DEFAULT 'Voucher của shop',
    ten TEXT NOT NULL,
    ma TEXT DEFAULT '',
    muc_giam TEXT DEFAULT '',
    dieu_kien TEXT DEFAULT '',
    shop_id INTEGER,
    ten_shop TEXT DEFAULT '',
    san TEXT DEFAULT 'Shopee',
    bat_dau TEXT DEFAULT '',
    ket_thuc TEXT DEFAULT '',
    trang_thai TEXT DEFAULT 'Nháp',
    ghi_chu TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS staff (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ten TEXT NOT NULL,
    vai_tro TEXT DEFAULT 'Nhân viên',
    pin_hash TEXT DEFAULT '',
    pin_salt TEXT DEFAULT '',
    trang_thai TEXT DEFAULT 'Đang hoạt động'
);
CREATE TABLE IF NOT EXISTS staff_shops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    staff_id INTEGER,
    shop_id INTEGER
);
CREATE TABLE IF NOT EXISTS remarketing_contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER,
    ten_khach TEXT DEFAULT '',
    shop_id INTEGER,
    ten_shop TEXT DEFAULT '',
    lien_he_luc TEXT DEFAULT '',
    ghi_chu TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS flash_campaigns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER,
    ten_shop TEXT DEFAULT '',
    san TEXT DEFAULT 'Shopee',
    ten TEXT NOT NULL,
    trang_thai TEXT DEFAULT 'Đang dừng',
    bat_dau TEXT DEFAULT '',
    ket_thuc TEXT DEFAULT '',
    lap_lai TEXT DEFAULT 'Không lặp',
    ghi_chu TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS flash_campaign_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id INTEGER,
    product_id INTEGER,
    ten_san_pham TEXT DEFAULT '',
    gia_goc REAL DEFAULT 0,
    phan_tram_giam REAL DEFAULT 0,
    gia_sale REAL DEFAULT 0,
    so_luong INTEGER DEFAULT 0,
    gioi_han_dat INTEGER DEFAULT 0,
    bat INTEGER DEFAULT 1,
    gia_von REAL DEFAULT 0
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


def _copy_missing(src: Path, dst: Path, copied: list) -> None:
    """Sao chép src -> dst nếu dst chưa có (hoặc file rỗng); không
    ghi đè dữ liệu mới, không xóa nguồn. Lỗi từng file (vd hồ sơ
    trình duyệt đang bị khóa) thì bỏ qua file đó, không chặn app."""
    try:
        if src.is_dir():
            dst.mkdir(parents=True, exist_ok=True)
            for child in sorted(src.iterdir()):
                _copy_missing(child, dst / child.name, copied)
        elif src.is_file():
            if dst.exists() and dst.stat().st_size > 0:
                return
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied.append(str(dst))
    except OSError:
        return


def migrate_legacy_data_dir(new_dir, legacy_dir) -> list:
    """Chuyển dữ liệu bản cũ (GoSellerMienPhi) sang PetZoneSeller.

    Chỉ sao chép các mục còn thiếu ở thư mục mới: data.db (+wal/shm),
    groq_key.bin và toàn bộ profiles/ (hồ sơ đăng nhập từng shop).
    Không bao giờ xóa thư mục cũ, không ghi đè file đã có ở thư mục
    mới. Trả về danh sách đường dẫn đã sao chép.
    """
    new_dir, legacy_dir = Path(new_dir), Path(legacy_dir)
    copied: list = []
    try:
        if not legacy_dir.is_dir() or \
                legacy_dir.resolve() == new_dir.resolve():
            return copied
    except OSError:
        return copied
    new_dir.mkdir(parents=True, exist_ok=True)
    for name in ("data.db", "data.db-wal", "data.db-shm",
                 "groq_key.bin", "profiles"):
        src = legacy_dir / name
        if src.exists():
            _copy_missing(src, new_dir / name, copied)
    return copied


def default_data_dir() -> Path:
    override = os.environ.get("PETZONESELLER_DATA_DIR") or \
        os.environ.get("GOSELLER_DATA_DIR")
    if override:
        return Path(override)
    if getattr(sys, "frozen", False):
        appdata = os.environ.get("APPDATA")
        if appdata:
            new_dir = Path(appdata) / APP_DIR_NAME
            migrate_legacy_data_dir(
                new_dir, Path(appdata) / LEGACY_APP_DIR_NAME)
            return new_dir
        new_dir = Path.home() / f".{APP_DIR_NAME}"
        migrate_legacy_data_dir(
            new_dir, Path.home() / f".{LEGACY_APP_DIR_NAME}")
        return new_dir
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
        self._migrate_additive()
        self.conn.commit()
        self._seed_templates()

    def _migrate_additive(self):
        """Thêm cột mới cho DB v1 (chỉ thêm, không đổi/xóa dữ liệu cũ)."""
        cols = [r[1] for r in self.conn.execute("PRAGMA table_info(shops)")]
        for col, ddl in [("proxy_host", "TEXT DEFAULT ''"),
                         ("proxy_port", "INTEGER DEFAULT 0"),
                         ("proxy_bat", "INTEGER DEFAULT 0")]:
            if col not in cols:
                self.conn.execute(
                    f"ALTER TABLE shops ADD COLUMN {col} {ddl}")
        product_cols = [r[1] for r in self.conn.execute(
            "PRAGMA table_info(products)")]
        for col in ("nganh_hang", "video_url", "sizechart", "nguon_anh",
                    "nguon_web", "trang_thai_quyen_anh"):
            if col not in product_cols:
                self.conn.execute(
                    f"ALTER TABLE products ADD COLUMN {col} TEXT DEFAULT ''")
        if "gia_von" not in product_cols:
            self.conn.execute(
                "ALTER TABLE products ADD COLUMN gia_von REAL DEFAULT 0")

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
            "app": "PetZoneSeller",
            "version": 2,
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

    # ---------- v2 mở rộng ----------
    def bulk_duplicate_products(self, product_ids, target_platform,
                                target_shop_name="", target_shop_id=None,
                                version_id=None) -> list[int]:
        """Nhân bản hàng loạt sản phẩm CỦA MÌNH thành bản nháp sàn khác."""
        version = self.get("product_versions", version_id) \
            if version_id else None
        created = []
        for idx, product_id in enumerate(product_ids or []):
            product = self.get("products", product_id)
            if not product:
                continue
            base = logic.apply_product_version(product, version)
            draft = logic.duplicate_product_draft(
                base, target_platform, target_shop_name)
            draft["ten"] = logic.suggest_name_variant(
                base.get("ten", ""), target_platform, idx)
            draft["shop_id"] = target_shop_id
            created.append(self.insert("products", draft))
        return created

    def product_versions_of(self, product_id) -> list[dict]:
        return [v for v in self.list_all("product_versions", "id ASC")
                if v.get("product_id") == product_id]

    def clone_flash_sale_days(self, flash_id, days: int) -> list[int]:
        """Nhân bản kế hoạch Flash Sale cho các ngày tiếp theo (tuần/tháng)."""
        from datetime import timedelta

        base = self.get("flash_sales", flash_id)
        if not base:
            raise ValueError("Không tìm thấy kế hoạch Flash Sale.")
        start = logic.parse_datetime(base.get("bat_dau"))
        end = logic.parse_datetime(base.get("ket_thuc"))
        if not start:
            raise ValueError("Kế hoạch chưa có giờ bắt đầu.")
        created = []
        for offset in range(1, max(0, int(days)) + 1):
            row = {k: base.get(k, "") for k in TABLES["flash_sales"]}
            row["bat_dau"] = logic.to_iso(start + timedelta(days=offset))
            row["ket_thuc"] = logic.to_iso(
                end + timedelta(days=offset)) if end else ""
            row["trang_thai"] = "Đã lên lịch"
            created.append(self.insert("flash_sales", row))
        return created

    # ---------- Chiến dịch Flash Sale theo shop ----------
    def campaigns_of_shop(self, shop_id) -> list[dict]:
        return [c for c in self.list_all("flash_campaigns", "id ASC")
                if c.get("shop_id") == shop_id]

    def campaign_items(self, campaign_id) -> list[dict]:
        return [i for i in self.list_all("flash_campaign_items", "id ASC")
                if i.get("campaign_id") == campaign_id]

    def add_campaign_item(self, campaign_id, product_id,
                          phan_tram_giam=10, so_luong=10,
                          gioi_han_dat=0) -> int:
        product = self.get("products", product_id)
        if not product:
            raise ValueError("Không tìm thấy sản phẩm.")
        item = {
            "campaign_id": campaign_id, "product_id": product_id,
            "ten_san_pham": product.get("ten", ""),
            "gia_goc": product.get("gia", 0),
            "phan_tram_giam": phan_tram_giam,
            "gia_sale": logic.flash_price(product.get("gia"),
                                          phan_tram_giam),
            "so_luong": so_luong, "gioi_han_dat": gioi_han_dat,
            "bat": 1, "gia_von": product.get("gia_von", 0) or 0,
        }
        return self.insert("flash_campaign_items", item)

    def bulk_update_campaign_items(self, item_ids, phan_tram_giam=None,
                                   so_luong=None, gioi_han_dat=None,
                                   bat=None) -> list[dict]:
        """Chỉnh sửa hàng loạt các dòng đã chọn trong chiến dịch."""
        items = [self.get("flash_campaign_items", i) for i in item_ids]
        items = [i for i in items if i]
        updated = logic.apply_bulk_flash(
            items, phan_tram_giam=phan_tram_giam, so_luong=so_luong,
            gioi_han_dat=gioi_han_dat, bat=bat)
        for row in updated:
            self.update("flash_campaign_items", row["id"], {
                k: row[k] for k in TABLES["flash_campaign_items"]})
        return updated

    def duplicate_campaign(self, campaign_id, target_shop_id=None,
                           day_offset=0) -> int:
        """Nhân bản chiến dịch sang ngày khác và/hoặc shop khác."""
        from datetime import timedelta

        base = self.get("flash_campaigns", campaign_id)
        if not base:
            raise ValueError("Không tìm thấy chiến dịch.")
        row = {k: base.get(k, "") for k in TABLES["flash_campaigns"]}
        if target_shop_id:
            shop = self.get("shops", target_shop_id)
            if shop:
                row["shop_id"] = shop["id"]
                row["ten_shop"] = shop["ten_shop"]
                row["san"] = shop["san"]
        for key in ("bat_dau", "ket_thuc"):
            moment = logic.parse_datetime(row.get(key))
            if moment and day_offset:
                row[key] = logic.to_iso(moment + timedelta(days=day_offset))
        row["ten"] = (base.get("ten") or "Flash Sale") + " (bản sao)"
        row["trang_thai"] = "Lên lịch" if row.get("bat_dau") else "Đang dừng"
        new_id = self.insert("flash_campaigns", row)
        for item in self.campaign_items(campaign_id):
            self.insert("flash_campaign_items", {
                k: (new_id if k == "campaign_id" else item.get(k, ""))
                for k in TABLES["flash_campaign_items"]})
        return new_id

    def delete_campaign(self, campaign_id) -> None:
        for item in self.campaign_items(campaign_id):
            self.delete("flash_campaign_items", item["id"])
        self.delete("flash_campaigns", campaign_id)

    def task_list(self, now=None, low_stock_threshold: int = 5) -> list[dict]:
        """Trung tâm việc cần làm: gom từ dữ liệu đã ghi, không quét sàn."""
        from datetime import timedelta

        moment = now or datetime.now()
        tasks = []
        for sched in self.due_bumps(moment):
            tasks.append({
                "loai": "Đẩy sản phẩm", "shop_id": sched.get("shop_id"),
                "ten_shop": sched.get("ten_shop", ""),
                "san": sched.get("san", ""),
                "noi_dung": f"Nhóm '{sched['ten_nhom']}' tới hạn đẩy "
                            f"({logic.format_datetime(sched['next_at'])})",
                "han": sched.get("next_at", "")})
        soon = moment + timedelta(hours=24)
        for flash in self.list_all("flash_sales", "bat_dau ASC"):
            if flash.get("trang_thai") not in ("Đã lên lịch", "Đang chạy"):
                continue
            start = logic.parse_datetime(flash.get("bat_dau"))
            if start and moment <= start <= soon:
                tasks.append({
                    "loai": "Flash Sale", "shop_id": None,
                    "ten_shop": "", "san": "",
                    "noi_dung": f"Flash Sale '{flash['ten_san_pham']}' "
                                f"bắt đầu {logic.format_datetime(start)}",
                    "han": flash.get("bat_dau", "")})
        for campaign in self.list_all("flash_campaigns", "bat_dau ASC"):
            if campaign.get("trang_thai") == "Đang dừng":
                continue
            nxt = logic.next_campaign_start(campaign, moment)
            if nxt and moment <= nxt <= soon:
                tasks.append({
                    "loai": "Flash Sale (chiến dịch)",
                    "shop_id": campaign.get("shop_id"),
                    "ten_shop": campaign.get("ten_shop", ""),
                    "san": campaign.get("san", ""),
                    "noi_dung": f"Chiến dịch '{campaign['ten']}' chạy "
                                f"{logic.format_datetime(nxt)} — mở shop "
                                "tạo Flash Sale trên Seller Centre",
                    "han": logic.to_iso(nxt)})
        for promo in self.list_all("promotions", "bat_dau ASC"):
            if promo.get("trang_thai") not in ("Đã lên lịch", "Đang chạy"):
                continue
            start = logic.parse_datetime(promo.get("bat_dau"))
            if start and moment <= start <= soon:
                tasks.append({
                    "loai": promo.get("loai", "Khuyến mãi"),
                    "shop_id": promo.get("shop_id"),
                    "ten_shop": promo.get("ten_shop", ""),
                    "san": promo.get("san", ""),
                    "noi_dung": f"'{promo['ten']}' bắt đầu "
                                f"{logic.format_datetime(start)}",
                    "han": promo.get("bat_dau", "")})
        pending = {}
        for order in self.list_all("orders"):
            if order.get("trang_thai") == "Chờ xử lý":
                key = (order.get("shop_id"), order.get("ten_shop", ""),
                       order.get("san", ""))
                pending[key] = pending.get(key, 0) + 1
        for (shop_id, ten_shop, san), count in pending.items():
            tasks.append({
                "loai": "Đơn chờ xử lý", "shop_id": shop_id,
                "ten_shop": ten_shop, "san": san,
                "noi_dung": f"{count} đơn đang chờ xử lý", "han": ""})
        for product in self.list_all("products"):
            stock = int(product.get("ton_kho") or 0)
            if product.get("trang_thai") == "Đang bán" and \
                    stock <= low_stock_threshold:
                tasks.append({
                    "loai": "Tồn kho thấp",
                    "shop_id": product.get("shop_id"),
                    "ten_shop": product.get("ten_shop", ""),
                    "san": product.get("san", ""),
                    "noi_dung": f"'{product['ten']}' còn {stock} sản phẩm",
                    "han": ""})
        return tasks

    def remarketing_customers(self, shop_name: str = "",
                              min_days_since: int = 0,
                              now=None) -> list[dict]:
        """Khách cũ theo shop/thời gian mua gần nhất (từ đơn đã ghi)."""
        moment = now or datetime.now()
        last_order = {}
        for order in self.list_all("orders"):
            key = (str(order.get("ten_khach") or "").strip().casefold(),
                   str(order.get("sdt") or "").strip())
            when = logic.parse_datetime(order.get("ngay_dat"))
            if when and (key not in last_order
                         or when > last_order[key][0]):
                last_order[key] = (when, order)
        result = []
        for customer in self.list_all("customers", "id ASC"):
            key = (str(customer.get("ten_khach") or "").strip().casefold(),
                   str(customer.get("sdt") or "").strip())
            entry = last_order.get(key)
            # Khách chưa có đơn khớp theo tên (không xét SĐT) vẫn xét.
            if entry is None:
                for (name, _sdt), value in last_order.items():
                    if name == key[0]:
                        entry = value
                        break
            last_at = entry[0] if entry else None
            last_shop = entry[1].get("ten_shop", "") if entry else ""
            if shop_name and last_shop != shop_name:
                continue
            days = (moment - last_at).days if last_at else None
            if min_days_since and (days is None or days < min_days_since):
                continue
            contacted = [c for c in self.list_all(
                "remarketing_contacts", "id DESC")
                if c.get("customer_id") == customer["id"]]
            result.append({
                **customer,
                "lan_mua_gan_nhat": logic.to_iso(last_at) if last_at else "",
                "so_ngay_tu_lan_mua": days,
                "shop_lan_mua": last_shop,
                "da_lien_he_luc": contacted[0]["lien_he_luc"]
                if contacted else "",
            })
        return result

    def mark_remarketing_contacted(self, customer_id, ten_khach="",
                                   shop_id=None, ten_shop="") -> int:
        return self.insert("remarketing_contacts", {
            "customer_id": customer_id, "ten_khach": ten_khach,
            "shop_id": shop_id, "ten_shop": ten_shop,
            "lien_he_luc": logic.to_iso(datetime.now())})

    # ---------- Nhân viên / phân quyền cục bộ ----------
    @staticmethod
    def _hash_pin(pin: str, salt: str) -> str:
        return hashlib.pbkdf2_hmac(
            "sha256", str(pin).encode("utf-8"),
            bytes.fromhex(salt), 120_000).hex()

    def create_staff(self, ten: str, vai_tro: str, pin: str,
                     shop_ids=None) -> int:
        if vai_tro not in logic.STAFF_ROLES:
            raise ValueError("Vai trò không hợp lệ.")
        if not str(pin or "").strip():
            raise ValueError("Hãy đặt mã PIN cho tài khoản.")
        salt = secrets.token_hex(16)
        staff_id = self.insert("staff", {
            "ten": ten, "vai_tro": vai_tro,
            "pin_hash": self._hash_pin(pin, salt), "pin_salt": salt,
            "trang_thai": "Đang hoạt động"})
        self.set_staff_shops(staff_id, shop_ids or [])
        return staff_id

    def verify_staff_pin(self, staff_id, pin: str) -> bool:
        row = self.get("staff", staff_id)
        if not row or not row.get("pin_hash"):
            return False
        return hmac.compare_digest(
            self._hash_pin(pin, row["pin_salt"]), row["pin_hash"])

    def set_staff_shops(self, staff_id, shop_ids) -> None:
        self.conn.execute("DELETE FROM staff_shops WHERE staff_id = ?",
                          (staff_id,))
        self.conn.commit()
        for shop_id in shop_ids or []:
            self.insert("staff_shops",
                        {"staff_id": staff_id, "shop_id": int(shop_id)})

    def staff_shop_ids(self, staff_id) -> list[int]:
        return [r["shop_id"] for r in self.list_all("staff_shops", "id ASC")
                if r.get("staff_id") == staff_id]

    def create_drafts_from_links(self, links) -> list[dict]:
        """Tạo bản nháp từ link sản phẩm người dùng dán (không cào trang)."""
        created = []
        for link in links or []:
            link = str(link or "").strip()
            if not link:
                continue
            info = logic.parse_product_link(link)
            name = info["ten_goi_y"] or "Sản phẩm từ link (cần bổ sung)"
            note = "Bản nháp tạo từ link, cần bổ sung giá/kho/mô tả."
            if info["shop_code"] or info["item_code"]:
                note += (f" Mã shop: {info['shop_code'] or '—'}, "
                         f"mã sản phẩm: {info['item_code'] or '—'}.")
            product_id = self.insert("products", {
                "ten": name, "sku": info["item_code"],
                "san": info["san"], "link": info["link"],
                "trang_thai": "Bản nháp", "ghi_chu": note})
            created.append({**info, "id": product_id})
        return created

    def duplicate_shop_products(self, source_shop_id, target_platform,
                                target_shop_name="", target_shop_id=None,
                                product_ids=None) -> list[int]:
        """Nhân bản sản phẩm của shop nguồn (của mình) sang shop đích."""
        products = [p for p in self.list_all("products", "id ASC")
                    if p.get("shop_id") == source_shop_id]
        if product_ids is not None:
            wanted = set(product_ids)
            products = [p for p in products if p["id"] in wanted]
        return self.bulk_duplicate_products(
            [p["id"] for p in products], target_platform,
            target_shop_name, target_shop_id)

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
