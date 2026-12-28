"""Trợ lý AI/quy tắc cho đẩy SP, Flash Sale, soạn bài, nhập từ link,
việc hôm nay và ảnh sản phẩm của mình (v2.1).

Nguyên tắc: AI (Groq, khóa của người dùng) hoặc bộ quy tắc cục bộ chỉ
CHUẨN BỊ gợi ý/nội dung/checklist để người dùng bấm xác nhận nhanh trên
Seller Centre chính thức. Module này không thao tác trên sàn, không cào
trang/ảnh/mô tả của shop khác, không né hệ thống chống gian lận.

Mọi tính năng đều chạy được bằng quy tắc khi chưa có khóa Groq/mất
mạng/hết hạn mức; kết quả luôn gắn nhãn nguồn rõ ràng.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta

from . import groq_ai, logic

SOURCE_RULE = "gợi ý theo quy tắc (chưa dùng AI)"
SOURCE_AI = "AI Groq"


def _now(value=None):
    return logic.parse_datetime(value) if value else datetime.now()


def _round_money(value, step=100):
    return float(round(logic.parse_money(value) / step) * step)


# ================================================================ bán hàng
def sales_stats(products, orders, now=None, days=30) -> dict:
    """Tốc độ bán ước lượng từ đơn đã ghi (khớp tên/SKU trong đơn)."""
    moment = _now(now)
    since = moment - timedelta(days=days)
    stats = {p.get("id"): {"orders": 0, "revenue": 0.0, "velocity": 0.0}
             for p in products or []}
    for order in orders or []:
        if order.get("trang_thai") in ("Đã hủy", "Hoàn/Trả"):
            continue
        when = logic.parse_datetime(order.get("ngay_dat"))
        if when and not (since <= when <= moment + timedelta(days=1)):
            continue
        text = str(order.get("san_pham") or "")
        folded = text.casefold()
        text_tokens = logic.normalize_vietnamese_tokens(text)
        for product in products or []:
            sku = str(product.get("sku") or "").strip()
            name = str(product.get("ten") or "").strip()
            matched = bool(sku and sku.casefold() in folded)
            if not matched and name:
                if name.casefold() in folded:
                    matched = True
                else:
                    name_tokens = logic.normalize_vietnamese_tokens(name)
                    if name_tokens and len(name_tokens & text_tokens) >= \
                            max(2, math.ceil(len(name_tokens) * 0.6)):
                        matched = True
            if matched:
                bucket = stats[product.get("id")]
                bucket["orders"] += 1
                bucket["revenue"] += logic.parse_money(
                    order.get("tong_tien"))
    for bucket in stats.values():
        bucket["velocity"] = round(bucket["orders"] / max(1, days), 4)
    return stats


def last_bump_map(schedules) -> dict:
    """product_id -> thời điểm đẩy gần nhất (last_at) đã ghi."""
    result = {}
    for sched in schedules or []:
        last = logic.parse_datetime(sched.get("last_at"))
        if not last:
            continue
        try:
            ids = json.loads(sched.get("product_ids") or "[]")
        except (ValueError, TypeError):
            ids = []
        for pid in ids:
            if pid not in result or last > result[pid]:
                result[pid] = last
    return result


def score_bump_products(products, orders, schedules=None, now=None) -> list:
    """Chấm điểm ưu tiên đẩy: tốc độ bán, tồn kho, biên lãi, lâu chưa đẩy."""
    moment = _now(now)
    stats = sales_stats(products, orders, moment)
    last_bumps = last_bump_map(schedules)
    max_velocity = max([s["velocity"] for s in stats.values()] + [0.0])
    scored = []
    for product in products or []:
        stock = int(product.get("ton_kho") or 0)
        if stock <= 0 or product.get("trang_thai") == "Ngừng bán":
            continue
        stat = stats.get(product.get("id"), {})
        velocity = stat.get("velocity", 0.0)
        reasons = []
        score = 0.0
        if max_velocity > 0:
            score += 40 * velocity / max_velocity
        if stat.get("orders"):
            reasons.append(f"bán {stat['orders']} đơn/30 ngày")
        else:
            reasons.append("chưa có đơn ghi nhận — đẩy để tăng hiển thị")
            score += 8
        # Tồn kho đủ bán nhưng không quá ế.
        score += min(20.0, math.log1p(stock) * 5)
        if stock <= 5:
            score -= 10
            reasons.append(f"tồn kho thấp ({stock})")
        elif stock >= 50:
            reasons.append(f"tồn kho nhiều ({stock}), cần đẩy hàng")
            score += 5
        gia, gia_von = logic.parse_money(product.get("gia")), \
            logic.parse_money(product.get("gia_von"))
        margin = (gia - gia_von) / gia if gia > 0 and gia_von > 0 else None
        if margin is not None:
            score += max(0.0, min(20.0, margin * 40))
            if margin >= 0.3:
                reasons.append(f"biên lãi tốt ({margin:.0%})")
            elif margin < 0.1:
                reasons.append(f"biên lãi mỏng ({margin:.0%})")
        last = last_bumps.get(product.get("id"))
        if last is None:
            score += 15
            reasons.append("chưa từng đẩy")
            hours_since = None
        else:
            hours_since = (moment - last).total_seconds() / 3600
            score += min(20.0, hours_since / 4 * 5)
            if hours_since >= 24:
                reasons.append(f"đã {int(hours_since)} giờ chưa đẩy")
            elif hours_since < logic.BUMP_CYCLE_HOURS:
                score -= 25
                reasons.append("vừa đẩy chưa đủ 4 giờ")
        if product.get("trang_thai") == "Bản nháp":
            score -= 15
            reasons.append("đang là bản nháp — đăng bán trước khi đẩy")
        scored.append({
            "product": product, "product_id": product.get("id"),
            "ten": product.get("ten", ""), "score": round(score, 2),
            "velocity": velocity, "orders_30d": stat.get("orders", 0),
            "ton_kho": stock, "margin": margin,
            "hours_since_bump": hours_since, "reasons": reasons,
        })
    return sorted(scored, key=lambda s: -s["score"])


def _ceil_half_hour(moment):
    moment = moment.replace(second=0, microsecond=0)
    add = (30 - moment.minute % 30) % 30
    return moment + timedelta(minutes=add or 30) \
        if moment.minute % 30 or True else moment


def _avoid_night(moment):
    if moment.hour < 7:
        return moment.replace(hour=7, minute=0)
    if moment.hour >= 23:
        return (moment + timedelta(days=1)).replace(hour=7, minute=0)
    return moment


def propose_bump_groups(products, orders, schedules=None, now=None,
                        shop=None, max_groups=4) -> dict:
    """Nhóm đẩy ≤5 SP, các nhóm cách nhau ≥4 giờ, kèm lý do từng SP."""
    moment = _now(now)
    pool = list(products or [])
    if shop:
        pool = [p for p in pool if p.get("shop_id") in (shop.get("id"), None)
                or p.get("ten_shop") == shop.get("ten_shop")]
    scored = score_bump_products(pool, orders, schedules, moment)
    groups = []
    slot = _avoid_night(_ceil_half_hour(moment))
    for idx in range(0, min(len(scored),
                            max_groups * logic.BUMP_MAX_PRODUCTS),
                     logic.BUMP_MAX_PRODUCTS):
        chunk = scored[idx:idx + logic.BUMP_MAX_PRODUCTS]
        if not chunk:
            break
        if groups:
            slot = _avoid_night(
                logic.parse_datetime(groups[-1]["next_at"])
                + timedelta(hours=logic.BUMP_CYCLE_HOURS))
        groups.append({
            "ten_nhom": f"Nhóm gợi ý {len(groups) + 1}"
                        + (f" — {shop['ten_shop']}" if shop else ""),
            "product_ids": [s["product_id"] for s in chunk],
            "products": chunk,
            "next_at": logic.to_iso(slot),
            "reason": "; ".join(
                f"{s['ten']}: {', '.join(s['reasons'][:2])}"
                for s in chunk),
        })
    return {"source": SOURCE_RULE, "groups": groups, "scored": scored}


def bump_checklist(group, shop=None) -> str:
    lines = [
        f"ĐẨY SẢN PHẨM — {group.get('ten_nhom', '')}",
        f"Shop: {(shop or {}).get('ten_shop', '')} "
        f"({(shop or {}).get('san', '')}) · Giờ gợi ý: "
        f"{logic.format_datetime(group.get('next_at'))}",
        "Mở Kênh Người Bán của shop, đẩy các sản phẩm sau rồi quay lại "
        "app bấm 'Đã đẩy':",
    ]
    for idx, item in enumerate(group.get("products") or [], start=1):
        lines.append(f"{idx}. {item.get('ten', '')}")
    return "\n".join(lines)


def build_bump_messages(scored, shop_name=""):
    stats = [{"product_id": s["product_id"], "ten": s["ten"],
              "don_30_ngay": s["orders_30d"], "ton_kho": s["ton_kho"],
              "bien_lai": (round(s["margin"], 3)
                           if s["margin"] is not None else None),
              "gio_chua_day": (round(s["hours_since_bump"], 1)
                               if s["hours_since_bump"] is not None
                               else None),
              "diem_quy_tac": s["score"]} for s in scored[:20]]
    system = (
        "Bạn là trợ lý vận hành gian hàng TMĐT Việt Nam. Dựa trên số "
        "liệu tổng hợp được cung cấp, xếp lại thứ tự ưu tiên đẩy sản "
        "phẩm và chia nhóm tối đa 5 sản phẩm/nhóm. Chỉ dùng product_id "
        "có trong dữ kiện, không bịa số liệu, không đề xuất thao tác tự "
        "động trên sàn. Trả JSON: {\"groups\": [{\"product_ids\": [1,2], "
        "\"reason\": \"lý do ngắn\"}], \"explanation\": \"tóm tắt\"}.")
    user = (f"Shop: {shop_name or '(không nêu)'}\nSố liệu sản phẩm:\n"
            + json.dumps(stats, ensure_ascii=False))
    return [{"role": "system", "content": system},
            {"role": "user", "content": user}]


def parse_bump_json(text, base):
    """Đọc gợi ý AI, kiểm tra id/nhóm ≤5/trùng; giữ khung giờ quy tắc."""
    try:
        start, end = text.find("{"), text.rfind("}")
        data = json.loads(text[start:end + 1])
    except (ValueError, TypeError, AttributeError) as exc:
        raise groq_ai.GroqError(
            "AI trả gợi ý đẩy không đúng định dạng.", kind="parse") from exc
    by_id = {s["product_id"]: s for s in base.get("scored") or []}
    seen, groups = set(), []
    for raw in data.get("groups") or []:
        ids = []
        for pid in raw.get("product_ids") or []:
            try:
                pid = int(pid)
            except (TypeError, ValueError):
                continue
            if pid in by_id and pid not in seen and \
                    len(ids) < logic.BUMP_MAX_PRODUCTS:
                ids.append(pid)
                seen.add(pid)
        if not ids:
            continue
        slot = base["groups"][len(groups)]["next_at"] \
            if len(groups) < len(base.get("groups") or []) else \
            logic.to_iso(_avoid_night(datetime.now()
                                      + timedelta(hours=4 * len(groups))))
        groups.append({
            "ten_nhom": f"Nhóm AI gợi ý {len(groups) + 1}",
            "product_ids": ids,
            "products": [by_id[pid] for pid in ids],
            "next_at": slot,
            "reason": str(raw.get("reason") or "").strip(),
        })
    if not groups:
        raise groq_ai.GroqError(
            "AI không trả nhóm đẩy hợp lệ.", kind="parse")
    return {"source": SOURCE_AI, "groups": groups,
            "scored": base.get("scored") or [],
            "explanation": str(data.get("explanation") or "").strip()}


def groq_rerank_bump(api_key, base, shop_name="", model=groq_ai.DEFAULT_MODEL,
                     transport=None, timeout=60.0):
    messages = build_bump_messages(base.get("scored") or [], shop_name)
    text, used = groq_ai._with_model_fallback(
        api_key, messages, model, transport, timeout, json_mode=True)
    result = parse_bump_json(text, base)
    result["model"] = used
    return result


# ================================================================ Flash Sale
def suggest_flash_items(items, products_by_id=None, orders=None, now=None,
                        margin_floor=1.05, stock_share=0.5) -> dict:
    """Gợi ý % giảm/SL/giới hạn: không dưới giá vốn, SL không vượt kho."""
    products_by_id = products_by_id or {}
    products = list(products_by_id.values())
    stats = sales_stats(products, orders or [], now) if products else {}
    floor_factor = max(1.0, float(margin_floor or 1.05))
    share = max(0.05, min(1.0, float(stock_share or 0.5)))
    suggestions = []
    for item in items or []:
        product = products_by_id.get(item.get("product_id")) or {}
        gia_goc = logic.parse_money(item.get("gia_goc")
                                    or product.get("gia"))
        gia_von = logic.parse_money(item.get("gia_von")
                                    or product.get("gia_von"))
        stock = int(product.get("ton_kho") or 0) if product else \
            int(item.get("so_luong") or 0)
        velocity = stats.get(item.get("product_id"), {}).get(
            "velocity", 0.0)
        reasons, warnings = [], []
        if velocity >= 1:
            pct = 15
            reasons.append("bán nhanh — giảm vừa để giữ biên lãi")
        elif velocity >= 0.2:
            pct = 25
            reasons.append("bán đều — giảm 25% kích cầu")
        elif stock >= 100:
            pct = 40
            reasons.append("tồn kho nhiều, bán chậm — giảm sâu xả hàng")
        elif stock >= 30:
            pct = 30
            reasons.append("tồn kho khá — giảm 30% tăng chuyển đổi")
        else:
            pct = 20
            reasons.append("mức giảm khởi điểm 20%")
        if gia_von > 0 and gia_goc > 0:
            floor_price = gia_von * floor_factor
            max_pct = math.floor((1 - floor_price / gia_goc) * 100)
            if max_pct < pct:
                pct = max(0, max_pct)
                reasons.append(
                    f"hạ % giảm để giá sale ≥ giá vốn × {floor_factor:g}")
            if gia_goc <= floor_price:
                warnings.append(
                    "Giá gốc đã sát/dưới sàn giá vốn — không nên giảm "
                    "thêm, kiểm tra lại giá vốn/giá bán.")
        elif gia_von <= 0:
            warnings.append("Chưa có giá vốn — kiểm tra biên lãi thủ công "
                            "trước khi tạo Flash Sale.")
        gia_sale = logic.flash_price(gia_goc, pct)
        if gia_von > 0 and 0 < gia_sale < gia_von:
            # Làm tròn 100đ có thể kéo xuống dưới vốn: giảm % cho an toàn.
            while pct > 0 and logic.flash_price(gia_goc, pct) < gia_von:
                pct -= 1
            gia_sale = logic.flash_price(gia_goc, pct)
        cap = int(stock * share)
        demand = int(math.ceil(velocity * 7 * 2)) if velocity else 0
        qty = min(cap, demand) if demand else min(cap, 20)
        if stock > 0:
            qty = max(1, qty)
        else:
            qty = 0
            warnings.append("Tồn kho bằng 0 — bổ sung kho trước khi chạy.")
        qty = min(qty, stock) if stock else 0
        reasons.append(
            f"SL gợi ý {qty} (tối đa {share:.0%} tồn kho {stock}"
            + (f", nhu cầu ~{demand}/tuần" if demand else "") + ")")
        limit = max(1, min(5, math.ceil(qty / 10))) if qty else 0
        suggestions.append({
            "item_id": item.get("id"), "product_id": item.get("product_id"),
            "ten_san_pham": item.get("ten_san_pham", ""),
            "old": {"phan_tram_giam": item.get("phan_tram_giam"),
                    "so_luong": item.get("so_luong"),
                    "gioi_han_dat": item.get("gioi_han_dat"),
                    "gia_sale": item.get("gia_sale")},
            "new": {"phan_tram_giam": float(pct), "so_luong": qty,
                    "gioi_han_dat": limit, "gia_sale": gia_sale},
            "gia_goc": gia_goc, "gia_von": gia_von, "ton_kho": stock,
            "velocity": velocity, "reasons": reasons,
            "warnings": warnings + logic.validate_campaign_item(
                {**item, "phan_tram_giam": pct, "gia_sale": gia_sale,
                 "so_luong": qty, "gioi_han_dat": limit}, stock),
        })
    return {"source": SOURCE_RULE, "suggestions": suggestions,
            "margin_floor": floor_factor, "stock_share": share}


def _clamp_flash_suggestion(sugg, pct, qty, limit):
    """Kẹp gợi ý AI trong sàn giá vốn + tồn kho, bất kể AI trả gì."""
    gia_goc, gia_von, stock = sugg["gia_goc"], sugg["gia_von"], \
        sugg["ton_kho"]
    pct = max(0.0, min(90.0, float(pct)))
    if gia_von > 0 and gia_goc > 0:
        while pct > 0 and logic.flash_price(gia_goc, pct) < gia_von:
            pct -= 1
    qty = max(0, min(int(qty), stock)) if stock else 0
    limit = max(0, int(limit))
    if limit and qty and limit > qty:
        limit = qty
    return {"phan_tram_giam": float(pct), "so_luong": qty,
            "gioi_han_dat": limit,
            "gia_sale": logic.flash_price(gia_goc, pct)}


def build_flash_messages(base):
    rows = [{"item_id": s["item_id"], "ten": s["ten_san_pham"],
             "gia_goc": s["gia_goc"], "gia_von": s["gia_von"] or None,
             "ton_kho": s["ton_kho"], "don_moi_ngay": s["velocity"],
             "goi_y_quy_tac": s["new"]} for s in base["suggestions"]]
    system = (
        "Bạn là trợ lý khuyến mãi TMĐT Việt Nam. Tinh chỉnh thông số "
        "Flash Sale dựa trên số liệu được cung cấp: % giảm, số lượng, "
        "giới hạn đặt hàng/khách. Tuyệt đối không đề xuất giá sale dưới "
        "giá vốn, số lượng không vượt tồn kho. Chỉ dùng item_id có "
        "trong dữ kiện. Trả JSON: {\"items\": [{\"item_id\": 1, "
        "\"phan_tram_giam\": 25, \"so_luong\": 20, \"gioi_han_dat\": 2, "
        "\"reason\": \"lý do ngắn\"}]}.")
    return [{"role": "system", "content": system},
            {"role": "user", "content": json.dumps(rows,
                                                   ensure_ascii=False)}]


def parse_flash_json(text, base):
    try:
        start, end = text.find("{"), text.rfind("}")
        data = json.loads(text[start:end + 1])
    except (ValueError, TypeError, AttributeError) as exc:
        raise groq_ai.GroqError(
            "AI trả thông số Flash Sale không đúng định dạng.",
            kind="parse") from exc
    by_id = {s["item_id"]: dict(s) for s in base["suggestions"]}
    changed = 0
    for raw in data.get("items") or []:
        try:
            item_id = int(raw.get("item_id"))
        except (TypeError, ValueError):
            continue
        if item_id not in by_id:
            continue
        sugg = by_id[item_id]
        sugg["new"] = _clamp_flash_suggestion(
            sugg, raw.get("phan_tram_giam", sugg["new"]["phan_tram_giam"]),
            raw.get("so_luong", sugg["new"]["so_luong"]),
            raw.get("gioi_han_dat", sugg["new"]["gioi_han_dat"]))
        reason = str(raw.get("reason") or "").strip()
        if reason:
            sugg["reasons"] = [reason] + sugg["reasons"]
        sugg["warnings"] = [w for w in sugg["warnings"]
                            if "thấp hơn giá vốn" not in w]
        changed += 1
    if not changed:
        raise groq_ai.GroqError(
            "AI không trả dòng Flash Sale hợp lệ.", kind="parse")
    return {**base, "source": SOURCE_AI,
            "suggestions": list(by_id.values())}


def groq_adjust_flash(api_key, base, model=groq_ai.DEFAULT_MODEL,
                      transport=None, timeout=60.0):
    text, used = groq_ai._with_model_fallback(
        api_key, build_flash_messages(base), model, transport, timeout,
        json_mode=True)
    result = parse_flash_json(text, base)
    result["model"] = used
    return result


# ================================================================ soạn bài đăng
_CATEGORY_HINTS = [
    ("Thú cưng", ["chó", "mèo", "thú cưng", "pet", "hạt", "pate",
                  "cát vệ sinh"]),
    ("Thời trang", ["áo", "quần", "váy", "giày", "dép", "túi xách",
                    "mũ", "đầm"]),
    ("Điện tử", ["tai nghe", "sạc", "cáp", "điện thoại", "loa",
                  "chuột", "bàn phím", "usb"]),
    ("Làm đẹp", ["son", "kem", "serum", "sữa rửa mặt", "dầu gội",
                  "nước hoa", "mặt nạ"]),
    ("Mẹ & Bé", ["tã", "bỉm", "sữa bột", "em bé", "trẻ em", "bình sữa"]),
    ("Gia dụng", ["nồi", "chảo", "máy xay", "đèn", "kệ", "hộp đựng",
                  "bình giữ nhiệt"]),
    ("Thể thao", ["tạ", "yoga", "xe đạp", "bóng", "găng tay tập"]),
    ("Thực phẩm", ["cà phê", "trà", "hạt điều", "mật ong", "bánh",
                   "gia vị"]),
]
_ATTRIBUTE_HINTS = {
    "Thú cưng": ["Thương hiệu", "Loại thú cưng", "Độ tuổi", "Khối lượng",
                 "Hạn sử dụng"],
    "Thời trang": ["Thương hiệu", "Chất liệu", "Size", "Màu sắc",
                   "Xuất xứ"],
    "Điện tử": ["Thương hiệu", "Model", "Bảo hành", "Kết nối",
                "Dung lượng pin"],
    "Làm đẹp": ["Thương hiệu", "Dung tích", "Loại da", "Hạn sử dụng",
                "Xuất xứ"],
    "Mẹ & Bé": ["Thương hiệu", "Độ tuổi", "Khối lượng/Số miếng",
                "Hạn sử dụng"],
    "Gia dụng": ["Thương hiệu", "Chất liệu", "Kích thước", "Bảo hành"],
    "Thể thao": ["Thương hiệu", "Chất liệu", "Size", "Màu sắc"],
    "Thực phẩm": ["Thương hiệu", "Khối lượng", "Hạn sử dụng", "Xuất xứ"],
}


def suggest_category(product, notes=""):
    if product.get("nganh_hang"):
        return product["nganh_hang"]
    haystack = (str(product.get("ten") or "") + " " + str(notes or "")
                + " " + str(product.get("ghi_chu") or "")).casefold()
    for category, keywords in _CATEGORY_HINTS:
        if any(k in haystack for k in keywords):
            return category
    return ""


def price_suggestion(product, target_margin=0.3):
    gia, gia_von = logic.parse_money(product.get("gia")), \
        logic.parse_money(product.get("gia_von"))
    margin = max(0.0, float(target_margin or 0.3))
    if gia_von > 0:
        low = _round_money(gia_von * (1 + margin), 1000)
        return {"gia_de_xuat": low, "gia_thap": low,
                "gia_cao": _round_money(low * 1.2, 1000),
                "can_cu": f"giá vốn {logic.format_money(gia_von)} + "
                          f"biên {margin:.0%}"}
    if gia > 0:
        return {"gia_de_xuat": gia, "gia_thap": gia,
                "gia_cao": _round_money(gia * 1.1, 1000),
                "can_cu": "giữ giá hiện tại (chưa có giá vốn)"}
    return {"gia_de_xuat": 0, "gia_thap": 0, "gia_cao": 0,
            "can_cu": "chưa có giá/giá vốn — tự nhập giá bán"}


def build_listing_draft(product, notes="", platform=None,
                        target_margin=0.3) -> dict:
    """Bản nháp bài đăng từ dữ liệu của chính người dùng (quy tắc)."""
    platform = platform or product.get("san") or "Shopee"
    limit = groq_ai.TITLE_LIMITS.get(platform, 120)
    title = re.sub(r"\s+", " ", str(product.get("ten") or "")).strip()
    title = re.sub(r"\s*\[[^\]]+\]\s*$", "", title)
    category = suggest_category(product, notes)
    if category and category.casefold() not in title.casefold() \
            and len(title) + len(category) + 3 <= limit:
        title = f"{title} - {category}"
    title = title[:limit].rstrip(" -")
    facts = [str(product.get("ghi_chu") or "").strip(),
             str(notes or "").strip()]
    facts = [f for f in facts if f]
    bullets = []
    for fact in facts:
        for line in re.split(r"[\n;•]+", fact):
            line = line.strip(" -")
            if line and line not in bullets:
                bullets.append(line)
    description_lines = [f"{title} — sản phẩm chính hãng tại shop, "
                         "đóng gói cẩn thận, giao hàng toàn quốc.", "",
                         "ĐIỂM NỔI BẬT"]
    description_lines += [f"• {b}" for b in bullets[:8]] or \
        ["• (bổ sung điểm nổi bật/thông số thật của sản phẩm)"]
    description_lines += ["", "THÔNG SỐ"]
    if product.get("sku"):
        description_lines.append(f"• SKU: {product['sku']}")
    if category:
        description_lines.append(f"• Ngành hàng: {category}")
    description_lines += ["• (bổ sung kích thước/khối lượng/chất liệu/"
                          "hạn sử dụng nếu có)", "",
                          "LƯU Ý: Kiểm tra sản phẩm khi nhận hàng; "
                          "nhắn shop nếu cần hỗ trợ đổi/trả theo chính "
                          "sách của sàn."]
    tokens = [t for t in logic.normalize_vietnamese_tokens(title)
              if len(t) > 2]
    price = price_suggestion(product, target_margin)
    return {
        "source": SOURCE_RULE, "platform": platform, "title": title,
        "description": "\n".join(description_lines),
        "keywords": tokens[:10], "category": category,
        "attributes": _ATTRIBUTE_HINTS.get(
            category, ["Thương hiệu", "Xuất xứ", "Kích thước/Khối lượng",
                       "Chất liệu", "Bảo hành/Hạn sử dụng"]),
        "price": price,
        "gia": price["gia_de_xuat"] or logic.parse_money(product.get("gia")),
        "ton_kho": int(product.get("ton_kho") or 0),
        "image_checklist": [
            "Ảnh bìa 1:1 nền sáng, sản phẩm chiếm 70-85% khung hình",
            "5-9 ảnh: toàn cảnh, chi tiết, kích thước/thang đo, cách dùng",
            "Ảnh thật của shop/nhà cung cấp cấp quyền — không lấy ảnh "
            "shop khác",
            "Chữ trên ảnh ngắn, đúng sự thật, không che sản phẩm",
            "Video ngắn giới thiệu nếu sàn hỗ trợ",
        ],
        "warnings": ([] if category else
                     ["Chưa đoán được ngành hàng — chọn ngành hàng đúng "
                      "trên Seller Centre."]),
    }


def paste_fields(draft) -> list:
    """Bộ nội dung để dán theo thứ tự form Seller Centre."""
    attributes = "\n".join(f"{a}: " for a in draft.get("attributes") or [])
    return [
        ("1. Tiêu đề", draft.get("title", "")),
        ("2. Ngành hàng", draft.get("category", "")),
        ("3. Mô tả", draft.get("description", "")),
        ("4. Giá bán (đ)", str(int(draft.get("gia") or 0))
         if draft.get("gia") else ""),
        ("5. Tồn kho", str(draft.get("ton_kho") or "")),
        ("6. Thuộc tính (điền tiếp)", attributes),
        ("7. Từ khóa", ", ".join(draft.get("keywords") or [])),
    ]


def build_listing_messages(product, notes="", platform="Shopee",
                           target_margin=0.3):
    limit = groq_ai.TITLE_LIMITS.get(platform, 120)
    system = (
        "Bạn là biên tập viên bài đăng TMĐT Việt Nam. Soạn bài đăng từ "
        "dữ kiện sản phẩm CỦA người bán: không bịa thông số/công dụng, "
        "không từ tuyệt đối/cam kết chữa bệnh, không nhắc sàn khác/"
        f"liên hệ ngoài. Tiêu đề tối đa {limit} ký tự. Trả JSON: "
        "{\"title\": \"\", \"description\": \"\", \"keywords\": [], "
        "\"category\": \"\", \"attributes\": [\"Tên thuộc tính\"], "
        "\"image_checklist\": []}.")
    facts = {"ten": product.get("ten", ""), "sku": product.get("sku", ""),
             "mo_ta_hien_co": product.get("ghi_chu", ""),
             "ghi_chu_them": notes, "nganh_hang": product.get("nganh_hang", ""),
             "gia": product.get("gia", ""), "gia_von": product.get("gia_von", ""),
             "san": platform, "bien_lai_muc_tieu": target_margin}
    return [{"role": "system", "content": system},
            {"role": "user", "content": json.dumps(facts,
                                                   ensure_ascii=False)}]


def parse_listing_json(text, base):
    try:
        start, end = text.find("{"), text.rfind("}")
        data = json.loads(text[start:end + 1])
    except (ValueError, TypeError, AttributeError) as exc:
        raise groq_ai.GroqError(
            "AI trả bài đăng không đúng định dạng.", kind="parse") from exc
    title = str(data.get("title") or "").strip()
    description = str(data.get("description") or "").strip()
    if not title or not description:
        raise groq_ai.GroqError(
            "AI trả thiếu tiêu đề/mô tả bài đăng.", kind="parse")
    limit = groq_ai.TITLE_LIMITS.get(base.get("platform"), 120)
    result = dict(base)
    result.update({
        "source": SOURCE_AI, "title": title[:limit],
        "description": description,
        "keywords": [str(k) for k in data.get("keywords") or []][:15]
        or base["keywords"],
        "category": str(data.get("category") or base["category"]),
        "attributes": [str(a) for a in data.get("attributes") or []]
        or base["attributes"],
        "image_checklist": [str(i) for i in
                            data.get("image_checklist") or []]
        or base["image_checklist"],
    })
    return result


def groq_listing_draft(api_key, product, notes="", platform=None,
                       target_margin=0.3, model=groq_ai.DEFAULT_MODEL,
                       transport=None, timeout=60.0):
    base = build_listing_draft(product, notes, platform, target_margin)
    text, used = groq_ai._with_model_fallback(
        api_key,
        build_listing_messages(product, notes, base["platform"],
                               target_margin),
        model, transport, timeout, json_mode=True)
    result = parse_listing_json(text, base)
    result["model"] = used
    return result


# ================================================================ nhập từ link
def _detect_foreign(text):
    if re.search(r"[\u4e00-\u9fff]", text or ""):
        return "Trung"
    words = re.findall(r"[A-Za-z]{3,}", text or "")
    viet = re.findall(r"[ăâđêôơưáàảãạéèẻẽẹíìỉĩịóòỏõọúùủũụýỳỷỹỵ]",
                      (text or "").casefold())
    if len(words) >= 8 and not viet:
        return "Anh"
    return ""


def structure_product_text(link_info=None, pasted_text="",
                           image_paths=None) -> dict:
    """Cấu trúc hóa nội dung người dùng tự dán (không cào, không chép dài).

    Mô tả được tóm thành gạch đầu dòng thông số + mẫu viết riêng, không
    sao chép nguyên văn đoạn dài của người khác.
    """
    link_info = link_info or {}
    text = str(pasted_text or "").strip()
    lines = [ln.strip(" \t-•") for ln in text.splitlines() if ln.strip()]
    foreign = _detect_foreign(text)
    title = ""
    if lines and not foreign:
        candidate = lines[0]
        if 5 <= len(candidate) <= 160 and ":" not in candidate[:30]:
            title = candidate
    title = title or link_info.get("ten_goi_y") or ""
    attributes, spec_bullets = {}, []
    price, stock = 0.0, 0
    for line in lines[1:] if title and lines and lines[0] == title else lines:
        price_match = re.search(
            r"(?:giá|price|售价|价格)\D{0,12}([\d][\d.,]{2,})", line,
            re.IGNORECASE)
        if price_match and not price:
            price = logic.parse_money(price_match.group(1))
            continue
        stock_match = re.search(
            r"(?:tồn kho|số lượng|stock|quantity|库存)\D{0,12}(\d+)",
            line, re.IGNORECASE)
        if stock_match and not stock:
            stock = int(stock_match.group(1))
            continue
        if ":" in line or "：" in line:
            key, _, value = re.split(r"[:：]", line, maxsplit=1)[0], None, \
                re.split(r"[:：]", line, maxsplit=1)[1]
            key, value = key.strip(), value.strip()
            if 0 < len(key) <= 40 and value:
                attributes[key] = value
                spec_bullets.append(f"{key}: {value}")
                continue
        if 8 <= len(line) <= 140 and len(spec_bullets) < 8 \
                and not foreign:
            spec_bullets.append(line)
    category = suggest_category({"ten": title, "ghi_chu": text})
    description = "\n".join(
        [f"{title or 'Sản phẩm'} — thông tin do shop tổng hợp từ nhà "
         "cung cấp, vui lòng kiểm tra thông số trước khi đặt.", "",
         "THÔNG SỐ / ĐẶC ĐIỂM"]
        + ([f"• {b}" for b in spec_bullets]
           or ["• (bổ sung thông số thật của sản phẩm)"])
        + ["", "Ảnh và nội dung thuộc shop/nhà cung cấp; nhắn shop để "
               "được tư vấn thêm."])
    missing = []
    if not title:
        missing.append("Tên sản phẩm")
    if not category:
        missing.append("Ngành hàng")
    if not price:
        missing.append("Giá bán")
    if not stock:
        missing.append("Tồn kho")
    if not image_paths:
        missing.append("Ảnh sản phẩm của mình")
    if foreign:
        missing.append(f"Bản dịch tiếng Việt (nội dung đang là tiếng "
                       f"{foreign} — dùng AI Groq dịch/cấu trúc)")
    warnings = [
        "App không tự lấy nội dung/ảnh từ link. Chỉ dùng nội dung của "
        "mình/nhà cung cấp cấp quyền và ảnh của mình.",
    ]
    if len(text) > 300:
        warnings.append(
            "Nội dung dán vào khá dài — app chỉ tóm thông số và viết lại "
            "khác biệt, không chép nguyên văn. Nếu đây là bài của shop "
            "khác, hãy thay bằng nội dung/ảnh của chính bạn.")
    images = list(image_paths or [])
    return {
        "source": SOURCE_RULE, "ten": title, "nganh_hang": category,
        "mo_ta": description, "thuoc_tinh": attributes,
        "gia": price, "ton_kho": stock,
        "san": link_info.get("san", ""), "link": link_info.get("link", ""),
        "sku": link_info.get("item_code", ""),
        "missing": missing, "warnings": warnings, "foreign": foreign,
        "image_plan": suggest_image_plan({"ten": title}, len(images)),
        "image_paths": images,
    }


def build_structure_messages(link_info, pasted_text):
    system = (
        "Bạn cấu trúc hóa thông tin sản phẩm do người bán tự dán (có thể "
        "là tiếng Trung/Anh của nhà cung cấp) thành dữ liệu tiếng Việt. "
        "Dịch nếu cần, viết mô tả KHÁC BIỆT bằng lời của shop, không "
        "chép nguyên văn đoạn dài, không bịa thông số/giá/tồn kho — "
        "không có dữ kiện thì để 0/rỗng và liệt kê vào missing. Trả "
        "JSON: {\"ten\": \"\", \"nganh_hang\": \"\", \"mo_ta\": \"\", "
        "\"thuoc_tinh\": {\"Tên\": \"Giá trị\"}, \"gia\": 0, "
        "\"ton_kho\": 0, \"missing\": []}.")
    user = (f"Thông tin link (chỉ mã/sàn, không có nội dung trang): "
            f"{json.dumps(link_info or {}, ensure_ascii=False)}\n"
            f"Nội dung người bán tự dán:\n{pasted_text}")
    return [{"role": "system", "content": system},
            {"role": "user", "content": user}]


def parse_structure_json(text, base):
    try:
        start, end = text.find("{"), text.rfind("}")
        data = json.loads(text[start:end + 1])
    except (ValueError, TypeError, AttributeError) as exc:
        raise groq_ai.GroqError(
            "AI trả dữ liệu sản phẩm không đúng định dạng.",
            kind="parse") from exc
    result = dict(base)
    result.update({
        "source": SOURCE_AI,
        "ten": str(data.get("ten") or base["ten"]),
        "nganh_hang": str(data.get("nganh_hang") or base["nganh_hang"]),
        "mo_ta": str(data.get("mo_ta") or base["mo_ta"]),
        "thuoc_tinh": data.get("thuoc_tinh")
        if isinstance(data.get("thuoc_tinh"), dict)
        else base["thuoc_tinh"],
        "gia": logic.parse_money(data.get("gia")) or base["gia"],
        "ton_kho": int(data.get("ton_kho") or base["ton_kho"] or 0),
        "missing": [str(m) for m in data.get("missing") or []]
        or base["missing"],
        "foreign": "",
    })
    result["missing"] = [m for m in result["missing"]
                         if "Bản dịch" not in m]
    return result


def groq_structure_product(api_key, link_info, pasted_text,
                           image_paths=None,
                           model=groq_ai.DEFAULT_MODEL, transport=None,
                           timeout=60.0):
    base = structure_product_text(link_info, pasted_text, image_paths)
    text, used = groq_ai._with_model_fallback(
        api_key, build_structure_messages(link_info, pasted_text),
        model, transport, timeout, json_mode=True)
    result = parse_structure_json(text, base)
    result["model"] = used
    return result


# ================================================================ việc hôm nay
_TASK_PRIORITY = {
    "Đơn chờ xử lý": (120, "Đơn hàng",
                      "Xử lý/đóng gói đơn chờ trước để tránh trễ hạn."),
    "Đẩy sản phẩm": (80, "Đẩy sản phẩm",
                     "Mở shop, đẩy nhóm tới hạn rồi bấm 'Đã đẩy'."),
    "Flash Sale": (75, "Flash Sale",
                   "Kiểm tra thông số và tạo Flash Sale trên Seller "
                   "Centre trước giờ chạy."),
    "Flash Sale (chiến dịch)": (75, "Flash Sale",
                                "Mở checklist chiến dịch, tạo Flash "
                                "Sale trên Seller Centre."),
    "Tồn kho thấp": (50, "Kho sản phẩm",
                     "Kiểm tra kho thật và bổ sung/điều chỉnh tồn."),
}
_DEFAULT_TASK = (60, "Việc cần làm", "Mở mục tương ứng để xử lý.")


def rank_tasks(tasks, now=None) -> dict:
    moment = _now(now)
    ranked = []
    for idx, task in enumerate(tasks or []):
        base, tab, action = _TASK_PRIORITY.get(task.get("loai"),
                                               _DEFAULT_TASK)
        score = float(base)
        due = logic.parse_datetime(task.get("han"))
        if due:
            hours = (due - moment).total_seconds() / 3600
            if hours < 0:
                score += 30
            elif hours <= 2:
                score += 25
            elif hours <= 6:
                score += 15
            elif hours <= 24:
                score += 8
        ranked.append({**task, "index": idx, "score": score,
                       "tab": tab, "action": action})
    ranked.sort(key=lambda t: -t["score"])
    if ranked:
        counts = {}
        for task in ranked:
            counts[task["loai"]] = counts.get(task["loai"], 0) + 1
        summary = "Hôm nay có " + ", ".join(
            f"{count} việc {loai.lower()}" for loai, count in
            counts.items()) + ". Ưu tiên xử lý theo thứ tự dưới đây."
    else:
        summary = "Chưa có việc nào tới hạn. Kiểm tra lịch đẩy/Flash " \
                  "Sale sắp tới hoặc bổ sung dữ liệu đơn/kho."
    return {"source": SOURCE_RULE, "summary": summary, "tasks": ranked}


def build_tasks_messages(ranked):
    rows = [{"index": t["index"], "loai": t["loai"],
             "shop": t.get("ten_shop", ""), "noi_dung": t["noi_dung"],
             "han": t.get("han", "")} for t in ranked["tasks"][:30]]
    system = (
        "Bạn là trợ lý vận hành shop. Tóm tắt việc hôm nay và viết 1 "
        "dòng hành động cụ thể cho từng việc, dựa đúng dữ kiện, không "
        "bịa. Trả JSON: {\"summary\": \"\", \"items\": [{\"index\": 0, "
        "\"action\": \"\"}]}.")
    return [{"role": "system", "content": system},
            {"role": "user", "content": json.dumps(rows,
                                                   ensure_ascii=False)}]


def parse_tasks_json(text, ranked):
    try:
        start, end = text.find("{"), text.rfind("}")
        data = json.loads(text[start:end + 1])
    except (ValueError, TypeError, AttributeError) as exc:
        raise groq_ai.GroqError(
            "AI trả tóm tắt việc không đúng định dạng.",
            kind="parse") from exc
    by_index = {t["index"]: dict(t) for t in ranked["tasks"]}
    changed = 0
    for raw in data.get("items") or []:
        try:
            index = int(raw.get("index"))
        except (TypeError, ValueError):
            continue
        action = str(raw.get("action") or "").strip()
        if index in by_index and action:
            by_index[index]["action"] = action
            changed += 1
    if not changed and not str(data.get("summary") or "").strip():
        raise groq_ai.GroqError("AI không trả tóm tắt hợp lệ.",
                                kind="parse")
    return {"source": SOURCE_AI,
            "summary": str(data.get("summary") or ranked["summary"]),
            "tasks": [by_index[t["index"]] for t in ranked["tasks"]]}


def groq_prioritize_tasks(api_key, tasks, now=None,
                          model=groq_ai.DEFAULT_MODEL, transport=None,
                          timeout=60.0):
    ranked = rank_tasks(tasks, now)
    if not ranked["tasks"]:
        return ranked
    text, used = groq_ai._with_model_fallback(
        api_key, build_tasks_messages(ranked), model, transport, timeout,
        json_mode=True)
    result = parse_tasks_json(text, ranked)
    result["model"] = used
    return result


# ================================================================ ảnh của mình
IMAGE_SOURCES = [
    "Ảnh tự chụp",
    "Nhà cung cấp cho phép dùng",
    "Hãng/thương hiệu cấp",
    "Kho ảnh có giấy phép",
]
IMAGE_SOURCE_WARNING = (
    "Chỉ dùng ảnh tự chụp hoặc ảnh được nhà cung cấp/hãng cấp quyền/"
    "kho ảnh có giấy phép. Không tách nền/ghép nền từ ảnh của shop "
    "khác, không xóa watermark/logo của người khác — ảnh shop khác có "
    "bản quyền, AI vẽ lại vẫn là phái sinh và dễ bị sàn quét trùng "
    "hình/khiếu nại.")


def validate_image_source(source, confirmed) -> list:
    warnings = []
    if source not in IMAGE_SOURCES:
        warnings.append("Hãy chọn nguồn ảnh hợp lệ: " +
                        " / ".join(IMAGE_SOURCES) + ".")
    if not confirmed:
        warnings.append("Hãy tick xác nhận bạn có quyền dùng các ảnh "
                        "này trước khi gắn vào bài đăng.")
    return warnings


def suggest_image_plan(product, image_count=0) -> list:
    name = str(product.get("ten") or "sản phẩm")
    plan = [
        ("Ảnh bìa", "Sản phẩm toàn cảnh nền sáng/trơn, chiếm 70-85% "
                     "khung, không chữ che sản phẩm",
         name[:40]),
        ("Ảnh chi tiết", "Cận cảnh chất liệu/chi tiết quan trọng nhất",
         "Chi tiết thật"),
        ("Ảnh kích thước", "Sản phẩm cạnh thước/vật tham chiếu hoặc "
                            "bảng size", "Kích thước"),
        ("Ảnh cách dùng", "Sản phẩm đang được sử dụng đúng công dụng",
         "Hướng dẫn sử dụng"),
        ("Ảnh đóng gói", "Hộp/phụ kiện đi kèm khi khách nhận hàng",
         "Đóng gói cẩn thận"),
    ]
    return [{"vai_tro": role, "mo_ta": desc, "chu_tren_anh": text,
             "trang_thai": "đã có ảnh" if idx < image_count
             else "cần chụp/bổ sung"}
            for idx, (role, desc, text) in enumerate(plan)]


def image_generation_prompt(product, style="nền trắng, ánh sáng studio"):
    """Prompt ảnh minh họa từ mô tả của mình + cảnh báo bắt buộc."""
    name = str(product.get("ten") or "sản phẩm")
    desc = str(product.get("ghi_chu") or "").strip()
    prompt = (
        f"Product illustration photo of {name}"
        + (f", {desc[:200]}" if desc else "")
        + f", {style}, square 1:1 composition, product centered, "
          "realistic colors, no text, no logo, no watermark, no brand "
          "marks of other companies")
    warning = ("Ảnh tạo bằng AI chỉ là ảnh minh họa: phải đúng sản phẩm "
               "thật bạn bán (hình dáng/màu/phụ kiện), không gây hiểu "
               "lầm cho khách, không dùng logo/thương hiệu của người "
               "khác. Ưu tiên ảnh tự chụp thật cho ảnh bìa.")
    return {"prompt": prompt, "warning": warning}


_CATEGORY_BACKGROUNDS = {
    "Thú cưng": ("#fff7ed", "pastel ấm, thân thiện"),
    "Thời trang": ("#fdf2f8", "pastel nhẹ, tôn màu trang phục"),
    "Điện tử": ("#eff6ff", "xanh nhạt công nghệ, tương phản rõ"),
    "Làm đẹp": ("#fff1f2", "hồng phấn sạch, ánh sáng mềm"),
    "Mẹ & Bé": ("#fefce8", "vàng kem dịu, an toàn"),
    "Gia dụng": ("#f0fdf4", "xanh lá nhạt, sạch sẽ"),
    "Thể thao": ("#ecfeff", "xanh ngọc năng động"),
    "Thực phẩm": ("#fffbeb", "kem ấm, gợi cảm giác ngon miệng"),
}


def suggest_background(product):
    category = suggest_category(product)
    color, style = _CATEGORY_BACKGROUNDS.get(
        category, ("#ffffff", "nền trắng sạch, an toàn cho mọi sàn"))
    return {"category": category, "color": color, "style": style,
            "source": SOURCE_RULE}


def build_image_plan_messages(product):
    system = (
        "Bạn gợi ý bộ ảnh sản phẩm cho shop Việt Nam (chỉ gợi ý bằng "
        "chữ, không xử lý ảnh): bố cục từng tấm (bìa/chi tiết/kích "
        "thước/cách dùng/đóng gói), chữ ngắn trên ảnh, màu nền hợp "
        "ngành hàng, và prompt tiếng Anh tạo ảnh minh họa từ mô tả sản "
        "phẩm của người bán (không logo/thương hiệu người khác). Trả "
        "JSON: {\"background\": {\"color\": \"#ffffff\", \"style\": \"\"}, "
        "\"shots\": [{\"vai_tro\": \"\", \"mo_ta\": \"\", "
        "\"chu_tren_anh\": \"\"}], \"prompt\": \"\"}.")
    facts = {"ten": product.get("ten", ""),
             "mo_ta": product.get("ghi_chu", ""),
             "nganh_hang": product.get("nganh_hang", "")}
    return [{"role": "system", "content": system},
            {"role": "user", "content": json.dumps(facts,
                                                   ensure_ascii=False)}]


def parse_image_plan_json(text, product):
    try:
        start, end = text.find("{"), text.rfind("}")
        data = json.loads(text[start:end + 1])
    except (ValueError, TypeError, AttributeError) as exc:
        raise groq_ai.GroqError(
            "AI trả gợi ý ảnh không đúng định dạng.", kind="parse") from exc
    shots = [{"vai_tro": str(s.get("vai_tro") or ""),
              "mo_ta": str(s.get("mo_ta") or ""),
              "chu_tren_anh": str(s.get("chu_tren_anh") or "")}
             for s in data.get("shots") or [] if isinstance(s, dict)]
    if not shots:
        raise groq_ai.GroqError("AI không trả bố cục ảnh hợp lệ.",
                                kind="parse")
    background = data.get("background") or {}
    prompt = str(data.get("prompt") or "").strip() or \
        image_generation_prompt(product)["prompt"]
    return {"source": SOURCE_AI, "shots": shots,
            "background": {
                "color": str(background.get("color") or "#ffffff"),
                "style": str(background.get("style") or "")},
            "prompt": prompt,
            "warning": image_generation_prompt(product)["warning"]}


def groq_image_plan(api_key, product, model=groq_ai.DEFAULT_MODEL,
                    transport=None, timeout=60.0):
    text, used = groq_ai._with_model_fallback(
        api_key, build_image_plan_messages(product), model, transport,
        timeout, json_mode=True)
    result = parse_image_plan_json(text, product)
    result["model"] = used
    return result


PHOTO_GUIDE = """CHỤP NHANH SẢN PHẨM BẰNG ĐIỆN THOẠI (5 phút, tách nền sẽ đẹp)
1. Nền: trải giấy/vải trơn một màu tương phản với sản phẩm (sản phẩm
   sáng → nền xám/xanh; sản phẩm tối → nền trắng/sáng). Vuốt phẳng,
   tránh nếp gấp và vật lạ trong khung.
2. Ánh sáng: chụp cạnh cửa sổ ban ngày hoặc 2 đèn hai bên, tắt flash,
   tránh bóng đổ gắt và cháy sáng trên bao bì.
3. Góc chụp: ảnh bìa chụp thẳng, sản phẩm chiếm 70-85% khung; thêm
   góc 45°, cận cảnh chi tiết, cạnh thước đo kích thước, mặt sau/
   thành phần, phụ kiện đi kèm.
4. Máy: lau ống kính, chạm lấy nét vào sản phẩm, giữ máy song song,
   chụp mỗi góc 2-3 tấm rồi chọn tấm nét nhất.
5. Đưa ảnh vào app (tab Ảnh sản phẩm): tick xác nhận nguồn 'Ảnh tự
   chụp' → tách nền (chỉnh dung sai) → ghép nền trắng/pastel/màu shop
   → xuất vuông 1:1 theo sàn.
Lưu ý: bán cùng sản phẩm với shop khác vẫn không được dùng/tách/ghép
ảnh của shop đó — ảnh thuộc về người chụp/shop đó, đổi nền vẫn là ảnh
phái sinh, dễ bị sàn quét trùng hình và bị khiếu nại bản quyền."""

SUPPLIER_IMAGE_REQUEST = """Dạ em chào anh/chị, em là {ten_shop} — bên em đang bán sản phẩm {ten_san_pham} lấy từ bên mình.
Anh/chị cho em xin bộ ảnh sản phẩm gốc (ảnh bìa, ảnh chi tiết, ảnh kích thước, video nếu có) và xác nhận cấp quyền cho phép bên em dùng các ảnh này để đăng bán trên Shopee/TikTok Shop/Lazada/Tiki được không ạ?
Nếu được, anh/chị gửi giúp em qua Zalo/email và nhắn xác nhận 'đồng ý cho {ten_shop} dùng ảnh sản phẩm {ten_san_pham} đăng sàn' để em lưu hồ sơ nguồn ảnh.
Em cảm ơn anh/chị nhiều ạ!"""


def supplier_image_request(shop_name="", product_name=""):
    return SUPPLIER_IMAGE_REQUEST.format(
        ten_shop=shop_name or "shop của em",
        ten_san_pham=product_name or "của bên mình")


def image_source_record(source, granted_date="", note=""):
    """Chuỗi lưu kèm sản phẩm: nguồn ảnh + ngày được cấp quyền."""
    parts = [str(source or "").strip()]
    if granted_date:
        parts.append(f"cấp quyền {granted_date}")
    if note:
        parts.append(str(note).strip())
    return " · ".join(p for p in parts if p)


# ================================================================ tìm nguồn web
IMAGE_RIGHTS_STATUSES = ["Chưa xin quyền", "Đã được cấp quyền",
                         "Kho ảnh có giấy phép", "Ảnh tự chụp"]
WEB_SOURCE_NOTE = (
    "Chỉ tìm nguồn từ trang hãng chính thức, nhà phân phối Việt Nam, "
    "catalogue/tài liệu của hãng hoặc nhà cung cấp của bạn. App không "
    "cào web, không tự tải ảnh từ kết quả tìm kiếm và không lấy ảnh/mô "
    "tả của shop bán lẻ khác. Cần có quyền dùng ảnh (hãng/NCC cấp hoặc "
    "kho giấy phép) trước khi đăng.")


def build_web_search_queries(name="", brand="", sku="") -> list:
    """Mẫu truy vấn tìm nguồn hãng/NPP/catalogue (mở bằng trình duyệt)."""
    from urllib.parse import quote_plus

    terms = " ".join(t for t in [str(brand or "").strip(),
                                 str(name or "").strip(),
                                 str(sku or "").strip()] if t)
    if not terms:
        return []
    templates = [
        ("Trang hãng chính thức", f"{terms} official site"),
        ("Nhà phân phối Việt Nam",
         f"{terms} nhà phân phối Việt Nam chính hãng"),
        ("Catalogue / tài liệu PDF", f"{terms} catalogue filetype:pdf"),
        ("Thông số kỹ thuật của hãng",
         f"{terms} thông số kỹ thuật specifications"),
        ("Nhà cung cấp sỉ", f"{terms} nhà cung cấp sỉ đại lý"),
    ]
    return [{"label": label, "query": query,
             "url": "https://www.google.com/search?q=" + quote_plus(query)}
            for label, query in templates]


def web_source_record(url="", rights_status="Chưa xin quyền",
                      granted_date=""):
    if rights_status not in IMAGE_RIGHTS_STATUSES:
        rights_status = "Chưa xin quyền"
    parts = [f"Nguồn web: {url}" if url else "Nguồn web: (chưa lưu)",
             f"Quyền dùng ảnh: {rights_status}"]
    if granted_date:
        parts.append(f"cấp quyền {granted_date}")
    return " · ".join(parts)
