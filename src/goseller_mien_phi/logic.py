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
    "Zalo": "https://oa.zalo.me/",
}

BUMP_CYCLE_HOURS = 4
BUMP_MAX_PRODUCTS = 5

PRODUCT_CSV_FIELDS = [
    "ten", "sku", "gia", "ton_kho", "san", "ten_shop",
    "link", "anh_url", "trang_thai", "ghi_chu",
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
