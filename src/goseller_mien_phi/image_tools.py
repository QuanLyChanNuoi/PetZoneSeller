"""Công cụ ảnh sản phẩm (v2): chèn khung/nhãn hàng loạt, bảng size.

Chỉ dùng Pillow, xử lý file ảnh trên máy người dùng, ảnh gốc không bị
đụng vào — kết quả ghi ra file mới. Không tải ảnh từ mạng, không sao
chép ảnh của shop khác.
"""
from __future__ import annotations

import os
from pathlib import Path

# Font có dấu tiếng Việt thường có sẵn; không đóng gói font vào app.
_FONT_CANDIDATES = [
    # Windows
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\tahoma.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    # Linux (dev/test)
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    # macOS
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial.ttf",
]
_FONT_BOLD_CANDIDATES = [
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\tahomabd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
] + _FONT_CANDIDATES


def find_font_path(bold: bool = False):
    for candidate in (_FONT_BOLD_CANDIDATES if bold else _FONT_CANDIDATES):
        if os.path.isfile(candidate):
            return candidate
    return None


def load_font(size: int, bold: bool = False):
    from PIL import ImageFont

    path = find_font_path(bold)
    if path:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def parse_color(text, default=(238, 77, 45)):
    """'#ee4d2d' / 'ee4d2d' / '238,77,45' -> (238, 77, 45)."""
    if isinstance(text, (tuple, list)) and len(text) == 3:
        return tuple(max(0, min(255, int(c))) for c in text)
    raw = str(text or "").strip().lstrip("#")
    try:
        if "," in raw:
            parts = [int(p.strip()) for p in raw.split(",")]
            if len(parts) == 3:
                return tuple(max(0, min(255, c)) for c in parts)
        if len(raw) == 6:
            return tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        pass
    return default


def apply_frame_and_label(image, frame_color=(238, 77, 45),
                          frame_thickness=12, label_text="",
                          label_position="bottom",
                          label_bg=(238, 77, 45), label_fg=(255, 255, 255)):
    """Trả về ảnh mới đã chèn khung + nhãn; ảnh gốc không đổi.

    Khung vẽ quanh mép trong của ảnh; nhãn là dải màu ở trên/dưới với
    chữ căn giữa, cỡ chữ tự co theo chiều rộng ảnh.
    """
    from PIL import Image, ImageDraw

    img = image.convert("RGB").copy()
    width, height = img.size
    draw = ImageDraw.Draw(img)
    thickness = max(0, int(frame_thickness or 0))
    if thickness:
        for i in range(min(thickness, width // 2, height // 2)):
            draw.rectangle([i, i, width - 1 - i, height - 1 - i],
                           outline=parse_color(frame_color))
    text = str(label_text or "").strip()
    if text:
        band_h = max(28, int(height * 0.09))
        if label_position == "top":
            band = [0, 0, width, band_h]
        else:
            band = [0, height - band_h, width, height]
        draw.rectangle(band, fill=parse_color(label_bg))
        # Cỡ chữ: bắt đầu theo chiều cao dải, co lại nếu chữ quá dài.
        font_size = max(14, int(band_h * 0.62))
        while font_size > 10:
            font = load_font(font_size, bold=True)
            bbox = draw.textbbox((0, 0), text, font=font)
            if bbox[2] - bbox[0] <= width - 16:
                break
            font_size -= 2
        font = load_font(font_size, bold=True)
        bbox = draw.textbbox((0, 0), text, font=font)
        text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
        x = (width - text_w) / 2 - bbox[0]
        y = band[1] + (band_h - text_h) / 2 - bbox[1]
        draw.text((x, y), text, font=font, fill=parse_color(label_fg))
    return img


def process_image_files(paths, out_dir, suffix="-khung", **style) -> list:
    """Xử lý hàng loạt: ghi file mới vào out_dir, giữ nguyên ảnh gốc.

    Trả về danh sách đường dẫn file kết quả. File lỗi bị bỏ qua và
    ghi vào danh sách lỗi kèm theo qua thuộc tính `errors` của kết quả
    dạng (outputs, errors) khi gọi process_image_files_report.
    """
    outputs, _errors = process_image_files_report(
        paths, out_dir, suffix=suffix, **style)
    return outputs


def process_image_files_report(paths, out_dir, suffix="-khung", **style):
    from PIL import Image

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    outputs, errors = [], []
    for raw in paths or []:
        src = Path(raw)
        try:
            with Image.open(src) as image:
                result = apply_frame_and_label(image, **style)
            ext = src.suffix.lower()
            if ext not in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
                ext = ".jpg"
            dest = out / f"{src.stem}{suffix}{ext}"
            if dest.resolve() == src.resolve():
                dest = out / f"{src.stem}{suffix}-moi{ext}"
            if ext in (".jpg", ".jpeg"):
                result.save(dest, "JPEG", quality=92)
            elif ext == ".png":
                result.save(dest, "PNG")
            elif ext == ".webp":
                result.save(dest, "WEBP", quality=92)
            else:
                result.save(dest)
            outputs.append(str(dest))
        except Exception as exc:  # noqa: BLE001 - báo từng file lỗi
            errors.append(f"{src.name}: {exc}")
    return outputs, errors


def parse_size_rows(text: str) -> list[list[str]]:
    """Đọc bảng size từ text: mỗi dòng các cột cách nhau bởi , ; hoặc tab.

    Dòng đầu là tiêu đề. Bỏ dòng trống.
    """
    rows = []
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        for sep in ("\t", ";", ","):
            if sep in line:
                rows.append([c.strip() for c in line.split(sep)])
                break
        else:
            rows.append([line])
    return rows


def make_size_chart_image(rows, title="BẢNG QUY ĐỔI KÍCH CỠ",
                          header_bg=(238, 77, 45), header_fg=(255, 255, 255),
                          cell_w=170, cell_h=52, title_h=72):
    """Vẽ ảnh PNG bảng size từ rows (dòng đầu = tiêu đề cột)."""
    from PIL import Image, ImageDraw

    rows = [[str(c) for c in row] for row in (rows or []) if row]
    if not rows:
        rows = [["Size", "Cân nặng", "Chiều cao"]]
    cols = max(len(r) for r in rows)
    rows = [r + [""] * (cols - len(r)) for r in rows]
    width = cols * cell_w + 2
    height = title_h + len(rows) * cell_h + 2
    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    title_font = load_font(30, bold=True)
    bbox = draw.textbbox((0, 0), title, font=title_font)
    draw.text(((width - (bbox[2] - bbox[0])) / 2 - bbox[0],
               (title_h - (bbox[3] - bbox[1])) / 2 - bbox[1]),
              title, font=title_font, fill=(30, 30, 30))
    header_font = load_font(22, bold=True)
    cell_font = load_font(22)
    for r_idx, row in enumerate(rows):
        y0 = title_h + r_idx * cell_h
        is_header = r_idx == 0
        if is_header:
            draw.rectangle([0, y0, width, y0 + cell_h],
                           fill=parse_color(header_bg))
        elif r_idx % 2 == 0:
            draw.rectangle([0, y0, width, y0 + cell_h], fill=(248, 248, 248))
        font = header_font if is_header else cell_font
        color = parse_color(header_fg) if is_header else (30, 30, 30)
        for c_idx, cell in enumerate(row):
            x0 = c_idx * cell_w
            draw.rectangle([x0, y0, x0 + cell_w, y0 + cell_h],
                           outline=(210, 210, 210))
            bbox = draw.textbbox((0, 0), cell, font=font)
            draw.text((x0 + (cell_w - (bbox[2] - bbox[0])) / 2 - bbox[0],
                       y0 + (cell_h - (bbox[3] - bbox[1])) / 2 - bbox[1]),
                      cell, font=font, fill=color)
    return img


def save_size_chart(rows, dest_path, title="BẢNG QUY ĐỔI KÍCH CỠ") -> str:
    img = make_size_chart_image(rows, title=title)
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, "PNG")
    return str(dest)
