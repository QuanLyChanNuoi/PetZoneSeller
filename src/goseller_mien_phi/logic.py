"""Logic thuần (không GUI, không DB) cho GoSeller miễn phí.

Mọi hàm ở đây đều test được headless: tính % giảm Flash Sale, kiểm tra
Flash Sale, hẹn giờ đẩy sản phẩm +4 giờ, điền biến mẫu tin nhắn,
CSV sản phẩm, HTML phiếu đóng gói.
"""
from __future__ import annotations

import csv
import html
import io
import re
import unicodedata
from datetime import datetime, timedelta

PLATFORMS = ["Shopee", "TikTok Shop", "Lazada", "Tiki", "Zalo", "Khác"]
SHOP_STATUSES = ["Đang hoạt động", "Tạm nghỉ", "Đã đóng"]
BUMP_STATUSES = ["Chờ đẩy", "Đã đẩy", "Bỏ qua"]
FLASH_STATUSES = ["Nháp", "Đã lên lịch", "Đang chạy", "Đã kết thúc", "Hủy"]
ORDER_STATUSES = ["Chờ xử lý", "Đang giao", "Đã giao", "Hoàn/Trả", "Đã hủy"]
PRODUCT_STATUSES = ["Đang bán", "Bản nháp", "Ngừng bán"]

# Trang quản lý chính thức của từng sàn — người dùng tự đăng nhập và
# tự xác nhận mọi thao tác trên sàn. App không lưu mật khẩu/cookie/token.
SELLER_CENTRE_URLS = {
    "Shopee": "https://banhang.shopee.vn/",
    "TikTok Shop": "https://seller-vn.tiktok.com/",
    "Lazada": "https://sellercenter.lazada.vn/",
    "Tiki": "https://sellercenter.tiki.vn/",
    "Zalo": "https://chat.zalo.me/",
}

BUMP_CYCLE_HOURS = 4
BUMP_MAX_PRODUCTS = 5

PRODUCT_CSV_FIELDS = [
    "ten", "sku", "gia", "ton_kho", "san", "ten_shop",
    "link", "anh_url", "trang_thai", "ghi_chu",
    "nganh_hang", "video_url", "sizechart",
]


def parse_money(value) -> float:
    """'1.250.000' / '1250000' / 1250000 -> 1250000.0. Rỗng -> 0."""
    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = re.sub(r"[^0-9,.\-]", "", str(value).strip())
    if not text:
        return 0.0
    # Dấu chấm là phân cách nghìn kiểu Việt khi có từ 2 nhóm trở lên,
    # hoặc nhóm cuối đúng 3 chữ số.
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".")
    elif "," in text:
        text = text.replace(",", ".")
    elif text.count(".") >= 1:
        parts = text.split(".")
        if all(len(p) == 3 for p in parts[1:]):
            text = "".join(parts)
    return float(text)


def format_money(value) -> str:
    amount = parse_money(value)
    if amount == int(amount):
        return f"{int(amount):,}".replace(",", ".") + " đ"
    return f"{amount:,.0f}".replace(",", ".") + " đ"


def discount_percent(gia_goc, gia_sale) -> float:
    """% giảm của Flash Sale, làm tròn 1 chữ số thập phân."""
    goc, sale = parse_money(gia_goc), parse_money(gia_sale)
    if goc <= 0:
        return 0.0
    return round((goc - sale) / goc * 100, 1)


def validate_flash_sale(gia_goc, gia_sale, ton_kho, ton_kho_sale,
                        bat_dau=None, ket_thuc=None) -> list[str]:
    """Trả về danh sách cảnh báo (rỗng = hợp lệ)."""
    warnings = []
    goc, sale = parse_money(gia_goc), parse_money(gia_sale)
    kho, kho_sale = int(ton_kho or 0), int(ton_kho_sale or 0)
    if goc <= 0:
        warnings.append("Chưa có giá gốc của sản phẩm.")
    if sale <= 0:
        warnings.append("Giá Flash Sale phải lớn hơn 0.")
    elif goc > 0 and sale >= goc:
        warnings.append("Giá Flash Sale đang cao hơn hoặc bằng giá gốc.")
    if kho_sale < 0:
        warnings.append("Tồn kho dành cho Flash Sale không được âm.")
    elif kho_sale > kho:
        warnings.append(
            f"Tồn kho Flash Sale ({kho_sale}) vượt tồn kho hiện có ({kho}).")
    if bat_dau and ket_thuc:
        try:
            start = parse_datetime(bat_dau)
            end = parse_datetime(ket_thuc)
            if start and end and end <= start:
                warnings.append("Giờ kết thúc phải sau giờ bắt đầu.")
        except ValueError:
            warnings.append("Ngày/giờ Flash Sale chưa đúng định dạng.")
    return warnings


def parse_datetime(value):
    """Nhận datetime hoặc chuỗi 'YYYY-MM-DD HH:MM[:SS]' / ISO. None nếu rỗng."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
                "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ValueError(f"Không đọc được ngày/giờ: {value!r}")


def format_datetime(value) -> str:
    dt = parse_datetime(value)
    return dt.strftime("%d/%m/%Y %H:%M") if dt else ""


def to_iso(value) -> str:
    dt = parse_datetime(value)
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else ""


def next_bump_time(base=None, cycle_hours=BUMP_CYCLE_HOURS) -> datetime:
    """Lần đẩy tiếp theo = thời điểm gốc + chu kỳ (mặc định 4 giờ)."""
    start = parse_datetime(base) if base else datetime.now()
    return start + timedelta(hours=cycle_hours)


def is_due(next_at, now=None, status="Chờ đẩy") -> bool:
    if status != "Chờ đẩy":
        return False
    due = parse_datetime(next_at)
    if due is None:
        return False
    return due <= (now or datetime.now())


def validate_bump_group(product_ids) -> list[str]:
    warnings = []
    ids = [p for p in (product_ids or []) if p]
    if not ids:
        warnings.append("Chưa chọn sản phẩm nào để đẩy.")
    if len(ids) > BUMP_MAX_PRODUCTS:
        warnings.append(
            f"Mỗi nhóm đẩy tối đa {BUMP_MAX_PRODUCTS} sản phẩm "
            f"(đang chọn {len(ids)}).")
    if len(set(ids)) != len(ids):
        warnings.append("Có sản phẩm bị chọn trùng trong nhóm đẩy.")
    return warnings


def fill_template(template: str, **variables) -> str:
    """Điền {ten_khach} {ma_don} {ten_shop}... Biến thiếu giữ nguyên."""
    def repl(match):
        key = match.group(1)
        value = variables.get(key)
        return str(value) if value not in (None, "") else match.group(0)
    return re.sub(r"\{(\w+)\}", repl, template or "")


def products_to_csv(products: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=PRODUCT_CSV_FIELDS,
                            extrasaction="ignore")
    writer.writeheader()
    for p in products:
        row = {k: p.get(k, "") for k in PRODUCT_CSV_FIELDS}
        writer.writerow(row)
    return buf.getvalue()


def products_from_csv(text: str) -> list[dict]:
    """Đọc CSV sản phẩm (chấp nhận BOM Excel). Bỏ dòng thiếu tên."""
    if text.startswith("\ufeff"):
        text = text[1:]
    reader = csv.DictReader(io.StringIO(text))
    rows = []
    for raw in reader:
        if not raw:
            continue
        row = {(k or "").strip(): (v.strip() if isinstance(v, str) else v)
               for k, v in raw.items() if k}
        if not row.get("ten"):
            continue
        row["gia"] = parse_money(row.get("gia"))
        try:
            row["ton_kho"] = int(float(row.get("ton_kho") or 0))
        except (TypeError, ValueError):
            row["ton_kho"] = 0
        if row.get("san") not in PLATFORMS:
            row["san"] = "Shopee"
        if row.get("trang_thai") not in PRODUCT_STATUSES:
            row["trang_thai"] = "Bản nháp"
        rows.append({k: row.get(k, "") for k in PRODUCT_CSV_FIELDS})
    return rows


def duplicate_product_draft(product: dict, target_platform: str,
                            target_shop_name: str = "") -> dict:
    """Nhân bản sản phẩm CỦA MÌNH sang sàn/shop khác thành bản nháp.

    Tên được thêm hậu tố sàn đích để tránh trùng lặp khi đăng; người dùng
    tự chỉnh sửa và tự đăng trên Seller Centre chính thức.
    """
    draft = dict(product)
    draft.pop("id", None)
    draft.pop("shop_id", None)
    base_name = (product.get("ten") or "").strip()
    suffix = f" [{target_platform}]"
    draft["ten"] = base_name if base_name.endswith(suffix) else base_name + suffix
    draft["san"] = target_platform
    draft["ten_shop"] = target_shop_name or product.get("ten_shop", "")
    draft["trang_thai"] = "Bản nháp"
    draft["link"] = ""
    note = (product.get("ghi_chu") or "").strip()
    draft["ghi_chu"] = (note + " | " if note else "") + \
        f"Bản nháp nhân từ sản phẩm gốc (SKU {product.get('sku', '')})."
    return draft


def packing_slips_html(orders: list[dict], generated_at=None) -> str:
    """HTML phiếu đóng gói gộp nhiều đơn, mở bằng trình duyệt để in."""
    when = format_datetime(generated_at or datetime.now())
    cards = []
    for o in orders:
        cards.append(f"""
        <section class="slip">
          <h2>Phiếu đóng gói — {html.escape(str(o.get('ma_don', '')))}</h2>
          <table>
            <tr><th>Sàn / Shop</th><td>{html.escape(str(o.get('san', '')))} /
              {html.escape(str(o.get('ten_shop', '')))}</td></tr>
            <tr><th>Khách hàng</th><td>{html.escape(str(o.get('ten_khach', '')))}
              {html.escape(str(o.get('sdt', '')))}</td></tr>
            <tr><th>Địa chỉ</th><td>{html.escape(str(o.get('dia_chi', '')))}</td></tr>
            <tr><th>Sản phẩm</th><td>{html.escape(str(o.get('san_pham', '')))}</td></tr>
            <tr><th>Tổng tiền</th><td>{format_money(o.get('tong_tien', 0))}</td></tr>
            <tr><th>Trạng thái</th><td>{html.escape(str(o.get('trang_thai', '')))}</td></tr>
            <tr><th>Ghi chú</th><td>{html.escape(str(o.get('ghi_chu', '')))}</td></tr>
          </table>
        </section>""")
    return f"""<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8">
<title>Phiếu đóng gói ({len(orders)} đơn)</title>
<style>
 body {{ font-family: Arial, sans-serif; margin: 16px; color: #111; }}
 .slip {{ border: 1px solid #333; padding: 12px 16px; margin-bottom: 16px;
         page-break-inside: avoid; }}
 h2 {{ margin: 0 0 8px; font-size: 17px; }}
 table {{ border-collapse: collapse; width: 100%; }}
 th {{ text-align: left; width: 130px; padding: 3px 8px 3px 0;
      vertical-align: top; }}
 td {{ padding: 3px 0; }}
 @media print {{ .noprint {{ display: none; }} }}
</style></head><body>
<p class="noprint">Tạo lúc {when} — nhấn Ctrl+P để in {len(orders)} phiếu.</p>
{''.join(cards)}
</body></html>"""


# ---------- v2: cửa sổ shop trong app + kiểm tra cập nhật ----------

def shop_start_url(shop: dict) -> str:
    """URL mở cho shop: link Seller Centre riêng, không có thì mặc định sàn."""
    link = str((shop or {}).get("link_seller_centre") or "").strip()
    if link:
        return link
    return SELLER_CENTRE_URLS.get((shop or {}).get("san", ""), "")


def profile_dir_name(shop_id, shop_name: str = "") -> str:
    """Tên thư mục hồ sơ đăng nhập riêng của một shop.

    Chỉ dựa vào id số (ổn định, không đổi khi đổi tên shop) nên không
    bao giờ chứa ký tự đường dẫn nguy hiểm. Tên shop chỉ để tham khảo
    trong giao diện, không đưa vào đường dẫn.
    """
    try:
        sid = int(shop_id)
    except (TypeError, ValueError):
        raise ValueError(f"id shop không hợp lệ: {shop_id!r}")
    if sid <= 0:
        raise ValueError(f"id shop không hợp lệ: {shop_id!r}")
    return f"shop-{sid}"


def sanitize_path_component(text: str) -> str:
    """Làm sạch một thành phần tên file/thư mục (bỏ / \\ : * ? \" < > |)."""
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", str(text or "")).strip()
    cleaned = cleaned.strip(". ")
    return cleaned or "shop"


def parse_version(text) -> tuple:
    """'v2.0.0' / '2.0' / '2.0.0-beta' -> (2, 0, 0). Không đọc được -> ()."""
    match = re.search(r"(\d+(?:\.\d+)*)", str(text or ""))
    if not match:
        return ()
    return tuple(int(part) for part in match.group(1).split("."))


def is_newer_version(latest, current) -> bool:
    """True nếu latest > current (so theo từng số, thiếu coi như 0)."""
    a, b = parse_version(latest), parse_version(current)
    if not a:
        return False
    size = max(len(a), len(b))
    a = a + (0,) * (size - len(a))
    b = b + (0,) * (size - len(b))
    return a > b


UPDATE_REPO = "QuanLyChanNuoi/QuanLyChanNuoi-GoSellerMienPhi"
UPDATE_API_URL = (
    f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest")
UPDATE_PAGE_URL = f"https://github.com/{UPDATE_REPO}/releases/latest"


def parse_latest_release(payload: dict, current_version: str) -> dict:
    """Đọc JSON GitHub Release mới nhất -> thông tin cập nhật.

    Trả về dict: {latest, is_newer, page_url, download_url, name}.
    Payload lỗi/thiếu trường thì is_newer=False, không ném ngoại lệ.
    """
    payload = payload or {}
    tag = str(payload.get("tag_name") or "")
    page_url = str(payload.get("html_url") or UPDATE_PAGE_URL)
    download_url = ""
    for asset in payload.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "")
        if url and name.lower().endswith(".exe"):
            download_url = url
            break
    return {
        "latest": tag.lstrip("vV"),
        "tag": tag,
        "is_newer": is_newer_version(tag, current_version),
        "page_url": page_url,
        "download_url": download_url,
        "name": str(payload.get("name") or tag),
    }


# ---------- v2 mở rộng: đa sàn / khuyến mãi / báo cáo / dịch ----------

PROMOTION_TYPES = ["Voucher của shop", "Combo khuyến mãi",
                   "Mua kèm giảm giá", "Giảm giá sản phẩm"]
PROMOTION_STATUSES = ["Nháp", "Đã lên lịch", "Đang chạy", "Đã kết thúc",
                      "Hủy"]
STAFF_ROLES = ["Chủ shop", "Nhân viên"]

# Cột file đăng hàng loạt gợi ý theo sàn (mẫu chung để điền/đối chiếu;
# người dùng kiểm tra lại mẫu chính thức hiện hành của sàn trước khi nạp).
PLATFORM_CSV_FIELDS = {
    "Shopee": ["Tên sản phẩm", "SKU", "Giá", "Tồn kho", "Mô tả",
               "Link ảnh", "Danh mục"],
    "TikTok Shop": ["Product Name", "SKU", "Price", "Stock",
                    "Description", "Image URL", "Category"],
    "Lazada": ["Product Name", "Seller SKU", "Price", "Quantity",
               "Description", "Image URL", "Category"],
    "Tiki": ["Tên sản phẩm", "SKU", "Giá bán", "Số lượng", "Mô tả",
             "Link ảnh", "Danh mục"],
}

# Nhận diện cột khi nhập CSV xuất ra từ sàn (tiêu đề linh hoạt).
_CSV_HEADER_ALIASES = {
    "ten": ["ten", "tên", "tên sản phẩm", "product name", "name",
            "product_name", "title"],
    "sku": ["sku", "seller sku", "mã sku", "ma sku", "item sku",
            "parent sku"],
    "gia": ["gia", "giá", "giá bán", "price", "retail price", "gia ban"],
    "ton_kho": ["ton_kho", "tồn kho", "số lượng", "stock", "quantity",
                "inventory", "so luong"],
    "link": ["link", "url", "product url", "link sản phẩm"],
    "anh_url": ["anh_url", "link ảnh", "image url", "image", "ảnh",
                "cover image"],
    "ghi_chu": ["ghi_chu", "ghi chú", "mô tả", "description", "mo ta"],
    "nganh_hang": ["nganh_hang", "ngành hàng", "danh mục", "category",
                   "nganh hang"],
    "video_url": ["video_url", "video", "link video", "video url"],
    "sizechart": ["sizechart", "bảng size", "size chart", "bang size"],
}


def suggest_name_variant(name: str, platform: str, index: int = 0) -> str:
    """Gợi ý biến thể tên khi nhân bản sang sàn khác để tránh trùng lặp."""
    base = re.sub(r"\s*\[[^\]]+\]\s*$", "", str(name or "")).strip()
    suffixes = [f"[{platform}]", f"- bản {platform}",
                f"({platform} chính hãng)", f"- {platform}"]
    return f"{base} {suffixes[index % len(suffixes)]}".strip()


def apply_product_version(product: dict, version: dict | None) -> dict:
    """Áp phiên bản kho (tên/mô tả/giá/ảnh) lên bản sao sản phẩm."""
    result = dict(product or {})
    if version:
        if version.get("ten"):
            result["ten"] = version["ten"]
        if version.get("gia"):
            result["gia"] = version["gia"]
        if version.get("anh_url"):
            result["anh_url"] = version["anh_url"]
        if version.get("mo_ta"):
            note = str(result.get("ghi_chu") or "").strip()
            result["ghi_chu"] = (note + " | " if note else "") + \
                str(version["mo_ta"])
    return result


def platform_products_csv(products: list[dict], platform: str) -> str:
    """Xuất CSV mẫu đăng hàng loạt theo sàn từ kho sản phẩm của mình."""
    fields = PLATFORM_CSV_FIELDS.get(platform,
                                     PLATFORM_CSV_FIELDS["Shopee"])
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(fields)
    for p in products or []:
        writer.writerow([
            p.get("ten", ""), p.get("sku", ""), p.get("gia", ""),
            p.get("ton_kho", ""), p.get("ghi_chu", ""),
            p.get("anh_url", ""), "",
        ])
    return buf.getvalue()


def products_from_platform_csv(text: str, platform: str = "Shopee") -> list[dict]:
    """Nhập CSV xuất ra từ sàn: map cột theo tiêu đề linh hoạt."""
    if text.startswith("\ufeff"):
        text = text[1:]
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return []
    header_map = {}
    normalized = {str(h or "").strip().lower(): h
                  for h in reader.fieldnames}
    for field, aliases in _CSV_HEADER_ALIASES.items():
        for alias in aliases:
            if alias in normalized:
                header_map[field] = normalized[alias]
                break
    rows = []
    for raw in reader:
        if not raw:
            continue
        row = {field: str(raw.get(header) or "").strip()
               for field, header in header_map.items()}
        if not row.get("ten"):
            continue
        row["gia"] = parse_money(row.get("gia"))
        try:
            row["ton_kho"] = int(float(row.get("ton_kho") or 0))
        except (TypeError, ValueError):
            row["ton_kho"] = 0
        row["san"] = platform if platform in PLATFORMS else "Shopee"
        row["trang_thai"] = "Bản nháp"
        row.setdefault("ten_shop", "")
        rows.append({k: row.get(k, "") for k in PRODUCT_CSV_FIELDS})
    return rows


def revenue_report(orders: list[dict], group_by: str = "ngay") -> list[dict]:
    """Doanh thu (đơn đang giao/đã giao) gom theo ngày/shop/sàn."""
    groups = {}
    for order in orders or []:
        if order.get("trang_thai") not in ("Đang giao", "Đã giao"):
            continue
        if group_by == "shop":
            key = order.get("ten_shop") or "(chưa gắn shop)"
        elif group_by == "san":
            key = order.get("san") or "(chưa rõ sàn)"
        else:
            key = str(order.get("ngay_dat") or "")[:10] or "(không ngày)"
        bucket = groups.setdefault(
            key, {"nhom": key, "so_don": 0, "doanh_thu": 0.0})
        bucket["so_don"] += 1
        bucket["doanh_thu"] += parse_money(order.get("tong_tien"))
    return [groups[k] for k in sorted(groups)]


def top_products(orders: list[dict], limit: int = 10) -> list[dict]:
    """Sản phẩm xuất hiện nhiều nhất trong đơn đã ghi (theo tên ghi đơn)."""
    counts = {}
    for order in orders or []:
        if order.get("trang_thai") in ("Đã hủy", "Hoàn/Trả"):
            continue
        name = str(order.get("san_pham") or "").strip()
        if not name:
            continue
        bucket = counts.setdefault(
            name, {"san_pham": name, "so_don": 0, "doanh_thu": 0.0})
        bucket["so_don"] += 1
        bucket["doanh_thu"] += parse_money(order.get("tong_tien"))
    return sorted(counts.values(),
                  key=lambda b: (-b["so_don"], -b["doanh_thu"]))[:limit]


def report_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Nhóm", "Số đơn", "Doanh thu"])
    for row in rows or []:
        writer.writerow([row.get("nhom", ""), row.get("so_don", 0),
                         row.get("doanh_thu", 0)])
    return buf.getvalue()


def inventory_by_sku(products: list[dict]) -> list[dict]:
    """Gom tồn kho cùng SKU trên các shop, đánh dấu lệch tồn kho."""
    groups = {}
    for p in products or []:
        sku = str(p.get("sku") or "").strip()
        if not sku:
            continue
        groups.setdefault(sku, []).append(p)
    result = []
    for sku in sorted(groups):
        items = groups[sku]
        stocks = [int(p.get("ton_kho") or 0) for p in items]
        result.append({
            "sku": sku,
            "ten": items[0].get("ten", ""),
            "shops": items,
            "tong_ton": sum(stocks),
            "lech": len(set(stocks)) > 1 and len(items) > 1,
        })
    return result


def translate_url(text: str, source: str = "zh-CN",
                  target: str = "vi") -> str:
    """Link Google Translate với văn bản điền sẵn (người dùng tự mở)."""
    from urllib.parse import quote

    return ("https://translate.google.com/?sl=" + source + "&tl=" + target
            + "&op=translate&text=" + quote(str(text or "")))


GOOGLE_LENS_URL = "https://lens.google.com/"
GOOGLE_TRANSLATE_IMAGE_URL = "https://translate.google.com/?sl=auto&tl=vi&op=images"


# Deep link trang Seller Centre theo sàn — chỉ dùng URL chắc chắn;
# sàn chưa chắc thì trả trang chủ Seller Centre của sàn đó.
SHOP_DEEP_LINKS = {
    "Shopee": {
        "don_hang": "https://banhang.shopee.vn/portal/sale/order",
        "san_pham": "https://banhang.shopee.vn/portal/product/list/all",
        "chat": "https://banhang.shopee.vn/portal/chat",
    },
}


def shop_deep_link(shop: dict, page: str) -> str:
    links = SHOP_DEEP_LINKS.get((shop or {}).get("san", ""), {})
    return links.get(page) or shop_start_url(shop or {})


def parse_product_link(url: str) -> dict:
    """Nhận diện sàn + mã shop/mã sản phẩm từ link sản phẩm.

    Chỉ đọc cấu trúc URL người dùng dán vào — không tải/cào trang của
    shop khác. Trả về {san, shop_code, item_code, link, ten_goi_y}.
    """
    from urllib.parse import unquote, urlparse

    raw = str(url or "").strip()
    parsed = urlparse(raw if "://" in raw else "https://" + raw)
    host = (parsed.hostname or "").lower()
    path = unquote(parsed.path or "")
    result = {"san": "Khác", "shop_code": "", "item_code": "",
              "link": raw, "ten_goi_y": ""}
    slug = path.rstrip("/").rsplit("/", 1)[-1]
    if "shopee" in host:
        result["san"] = "Shopee"
        match = re.search(r"-i\.(\d+)\.(\d+)", path)
        if not match:
            match = re.search(r"/product/(\d+)/(\d+)", path)
        if match:
            result["shop_code"], result["item_code"] = match.groups()
            slug = re.sub(r"-i\.\d+\.\d+.*$", "", slug)
    elif "tiktok" in host:
        result["san"] = "TikTok Shop"
        match = re.search(r"/product/(\d+)", path) or \
            re.search(r"-(\d{10,})(?:\.html)?$", path)
        if match:
            result["item_code"] = match.group(1)
    elif "lazada" in host:
        result["san"] = "Lazada"
        match = re.search(r"-i(\d+)(?:-s(\d+))?\.html", path)
        if match:
            result["item_code"] = match.group(1)
            result["shop_code"] = match.group(2) or ""
            slug = re.sub(r"-i\d+.*$", "", slug)
    elif "tiki" in host:
        result["san"] = "Tiki"
        match = re.search(r"-p(\d+)\.html", path)
        if match:
            result["item_code"] = match.group(1)
            slug = re.sub(r"-p\d+\.html$", "", slug)
    name = re.sub(r"[-_]+", " ", slug).strip()
    name = re.sub(r"\s+\d{6,}$", "", name).strip()
    result["ten_goi_y"] = name[:1].upper() + name[1:] if name else ""
    return result


# ---------- Kiểm tra nguy cơ trùng lặp nội dung (cục bộ, không AI) ----------
DUPLICATE_SUGGESTIONS = [
    "Viết tiêu đề/mô tả thật khác (dùng AI Groq viết lại rồi tự kiểm tra, "
    "giữ đúng thông số sản phẩm của bạn).",
    "Dùng ảnh bìa riêng cho từng shop (chụp lại hoặc chèn khung/nhãn "
    "khác nhau ở tab Ảnh sản phẩm).",
    "Đặt giá, tồn kho và SKU riêng cho từng shop/sàn.",
    "Điền đầy đủ thuộc tính/ngành hàng, video và sizechart nếu có.",
    "Không đăng dồn dập nhiều sản phẩm giống nhau cùng một lúc; giãn "
    "thời gian đăng giữa các shop.",
    "Đăng tay qua Seller Centre chính thức và kiểm tra lại nội dung "
    "trước khi bấm đăng.",
]


def normalize_vietnamese_tokens(text) -> set:
    """Chuẩn hóa tiếng Việt thành tập từ (bỏ dấu, thường hóa) để so sánh."""
    text = unicodedata.normalize("NFD", str(text or ""))
    text = "".join(c for c in text
                   if unicodedata.category(c) != "Mn")
    text = text.replace("đ", "d").replace("Đ", "D").casefold()
    return set(re.findall(r"[a-z0-9]+", text))


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def content_similarity(title_a, desc_a, title_b, desc_b) -> float:
    """Độ giống nội dung 0..1 (tiêu đề nặng hơn mô tả)."""
    title_score = _jaccard(normalize_vietnamese_tokens(title_a),
                           normalize_vietnamese_tokens(title_b))
    desc_score = _jaccard(normalize_vietnamese_tokens(desc_a),
                          normalize_vietnamese_tokens(desc_b))
    if not normalize_vietnamese_tokens(desc_a) or \
            not normalize_vietnamese_tokens(desc_b):
        return round(title_score, 4)
    return round(0.6 * title_score + 0.4 * desc_score, 4)


def duplicate_risk_level(score: float) -> str:
    if score >= 0.65:
        return "cao"
    if score >= 0.4:
        return "trung bình"
    return "thấp"


def duplicate_risk(product: dict, others: list[dict]) -> dict:
    """So bản nháp với các sản phẩm khác trong kho của chính người dùng.

    Trả về {score, level, matched_id, matched_name, suggestions}.
    Đây là ước lượng cục bộ để tự rà soát nội dung, không phải kết luận
    của sàn.
    """
    best = {"score": 0.0, "matched_id": None, "matched_name": ""}
    for other in others or []:
        if other.get("id") is not None and \
                other.get("id") == product.get("id"):
            continue
        score = content_similarity(
            product.get("ten", ""), product.get("ghi_chu", ""),
            other.get("ten", ""), other.get("ghi_chu", ""))
        if score > best["score"]:
            best = {"score": score, "matched_id": other.get("id"),
                    "matched_name": other.get("ten", "")}
    best["level"] = duplicate_risk_level(best["score"])
    best["suggestions"] = list(DUPLICATE_SUGGESTIONS)
    return best


# ---------- Chiến dịch Flash Sale theo shop ----------
CAMPAIGN_STATUSES = ["Đang dừng", "Lên lịch", "Đang chạy"]
CAMPAIGN_REPEATS = ["Không lặp", "Hằng ngày", "Hằng tuần"]


def flash_price(gia_goc, phan_tram_giam) -> float:
    """Giá Flash Sale từ giá gốc và % giảm (làm tròn tới 100đ)."""
    goc = parse_money(gia_goc)
    try:
        pct = float(phan_tram_giam or 0)
    except (TypeError, ValueError):
        pct = 0.0
    pct = max(0.0, min(99.0, pct))
    price = goc * (100.0 - pct) / 100.0
    return float(round(price / 100.0) * 100)


def apply_bulk_flash(items: list[dict], phan_tram_giam=None,
                     so_luong=None, gioi_han_dat=None,
                     bat=None) -> list[dict]:
    """Áp dụng chỉnh sửa hàng loạt lên các dòng chiến dịch đã chọn.

    Chỉ sửa trường được truyền vào (không None); giá Flash Sale tự tính
    lại từ giá gốc và % giảm. Trả về danh sách dict mới.
    """
    updated = []
    for item in items or []:
        row = dict(item)
        if phan_tram_giam is not None:
            try:
                pct = float(phan_tram_giam)
            except (TypeError, ValueError):
                pct = 0.0
            row["phan_tram_giam"] = max(0.0, min(99.0, pct))
        row["gia_sale"] = flash_price(row.get("gia_goc"),
                                      row.get("phan_tram_giam"))
        if so_luong is not None:
            row["so_luong"] = max(0, int(so_luong))
        if gioi_han_dat is not None:
            # 0 = không hạn mức đặt hàng mỗi khách.
            row["gioi_han_dat"] = max(0, int(gioi_han_dat))
        if bat is not None:
            row["bat"] = 1 if bat else 0
        updated.append(row)
    return updated


def validate_campaign_item(item: dict, ton_kho=None) -> list[str]:
    """Cảnh báo cho 1 dòng sản phẩm trong chiến dịch Flash Sale."""
    warnings = []
    goc, sale = parse_money(item.get("gia_goc")), \
        parse_money(item.get("gia_sale"))
    gia_von = parse_money(item.get("gia_von"))
    so_luong = int(item.get("so_luong") or 0)
    gioi_han = int(item.get("gioi_han_dat") or 0)
    if goc <= 0:
        warnings.append("Chưa có giá gốc.")
    if sale <= 0:
        warnings.append("Giá Flash Sale phải lớn hơn 0.")
    elif goc > 0 and sale >= goc:
        warnings.append("Giá Flash Sale cao hơn hoặc bằng giá gốc.")
    if gia_von > 0 and 0 < sale < gia_von:
        warnings.append(
            f"Giá Flash Sale ({format_money(sale)}) thấp hơn giá vốn "
            f"({format_money(gia_von)}) — bán sẽ lỗ.")
    if so_luong <= 0:
        warnings.append("Số lượng Flash Sale phải lớn hơn 0.")
    if ton_kho is not None and so_luong > int(ton_kho or 0):
        warnings.append(
            f"Số lượng Flash Sale ({so_luong}) vượt tồn kho "
            f"({int(ton_kho or 0)}).")
    if gioi_han < 0:
        warnings.append("Giới hạn đặt hàng không được âm "
                        "(0 = không hạn mức).")
    elif gioi_han > 0 and so_luong > 0 and gioi_han > so_luong:
        warnings.append("Giới hạn đặt hàng mỗi khách lớn hơn tổng số "
                        "lượng Flash Sale.")
    return warnings


def campaign_status_at(campaign: dict, now=None) -> str:
    """Trạng thái hiển thị theo lịch: Đang dừng/Lên lịch/Đang chạy."""
    if (campaign or {}).get("trang_thai") == "Đang dừng":
        return "Đang dừng"
    moment = now or datetime.now()
    start = parse_datetime(campaign.get("bat_dau"))
    end = parse_datetime(campaign.get("ket_thuc"))
    if start and moment < start:
        return "Lên lịch"
    if start and end and start <= moment <= end:
        return "Đang chạy"
    if end and moment > end:
        repeat = campaign.get("lap_lai") or "Không lặp"
        return "Lên lịch" if repeat != "Không lặp" else "Đang dừng"
    return campaign.get("trang_thai") or "Đang dừng"


def next_campaign_start(campaign: dict, now=None):
    """Giờ chạy kế tiếp (xét lặp hằng ngày/tuần), None nếu không còn."""
    moment = now or datetime.now()
    start = parse_datetime(campaign.get("bat_dau"))
    if not start:
        return None
    if start >= moment:
        return start
    repeat = campaign.get("lap_lai") or "Không lặp"
    if repeat == "Không lặp":
        return None
    step = timedelta(days=1 if repeat == "Hằng ngày" else 7)
    nxt = start
    while nxt < moment:
        nxt += step
    return nxt


def campaign_checklist(campaign: dict, items: list[dict]) -> str:
    """Checklist thông số để người dùng tạo Flash Sale thật trên sàn."""
    lines = [
        f"CHIẾN DỊCH FLASH SALE: {campaign.get('ten', '')}",
        f"Shop: {campaign.get('ten_shop', '')} ({campaign.get('san', '')})",
        f"Khung giờ: {format_datetime(campaign.get('bat_dau'))} → "
        f"{format_datetime(campaign.get('ket_thuc'))}"
        f" · Lặp lại: {campaign.get('lap_lai') or 'Không lặp'}",
        "",
        "Tạo trên Seller Centre chính thức với thông số sau "
        "(chỉ các sản phẩm đang Bật):",
    ]
    active = [i for i in items or [] if int(i.get("bat", 1))]
    if not active:
        lines.append("• (chưa có sản phẩm nào đang bật)")
    for idx, item in enumerate(active, start=1):
        limit = int(item.get("gioi_han_dat") or 0)
        lines.append(
            f"{idx}. {item.get('ten_san_pham', '')} — giá gốc "
            f"{format_money(item.get('gia_goc'))}, giảm "
            f"{float(item.get('phan_tram_giam') or 0):g}% → giá Flash "
            f"Sale {format_money(item.get('gia_sale'))}, số lượng "
            f"{int(item.get('so_luong') or 0)}, giới hạn đặt hàng: "
            f"{limit if limit else 'không hạn mức'}")
    lines += ["", "Kiểm tra lại giá/tồn kho trên sàn trước khi bấm tạo."]
    return "\n".join(lines)
