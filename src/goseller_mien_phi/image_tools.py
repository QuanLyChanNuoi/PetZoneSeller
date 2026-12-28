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


# ---------- v2.1: ảnh sản phẩm của mình (tách nền + ghép nền) ----------
# Chỉ xử lý ảnh người dùng tự chụp / nhà cung cấp, hãng cấp quyền /
# kho ảnh có giấy phép. Không tải ảnh từ link, không biến đổi ảnh của
# shop khác, không xóa watermark/logo của người khác.

PLATFORM_IMAGE_SIZES = {
    "Shopee": (1024, 1024),
    "TikTok Shop": (1080, 1080),
    "Lazada": (1000, 1000),
    "Tiki": (1000, 1000),
    "Zalo": (1024, 1024),
}
BACKGROUND_KINDS = ["Trắng", "Màu đơn", "Gradient", "Pastel",
                    "Ảnh nền tự chọn"]
BG_REMOVAL_LIMIT_NOTE = (
    "Tách nền cục bộ bằng thuật toán flood-fill từ biên, hợp với nền "
    "tương đối đồng nhất. Nền rối/nhiều chi tiết hoặc sản phẩm trùng "
    "màu nền sẽ tách kém — nên chụp sản phẩm trên nền trơn tương phản "
    "với sản phẩm, chỉnh thanh dung sai và xem trước trước khi xuất.")


def _enhance(img, brightness=1.05, contrast=1.03, sharpness=1.2):
    from PIL import ImageEnhance

    if brightness and brightness != 1:
        img = ImageEnhance.Brightness(img).enhance(float(brightness))
    if contrast and contrast != 1:
        img = ImageEnhance.Contrast(img).enhance(float(contrast))
    if sharpness and sharpness != 1:
        img = ImageEnhance.Sharpness(img).enhance(float(sharpness))
    return img


def _watermark(img, text):
    text = str(text or "").strip()
    if not text:
        return img
    from PIL import Image, ImageDraw

    base = img.convert("RGB")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font_size = max(14, int(base.size[0] * 0.032))
    font = load_font(font_size, bold=True)
    bbox = draw.textbbox((0, 0), text, font=font)
    text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = base.size[0] - text_w - 18 - bbox[0]
    y = base.size[1] - text_h - 16 - bbox[1]
    draw.rounded_rectangle(
        [x + bbox[0] - 8, y + bbox[1] - 5,
         x + bbox[0] + text_w + 8, y + bbox[1] + text_h + 5],
        radius=8, fill=(0, 0, 0, 90))
    draw.text((x, y), text, font=font, fill=(255, 255, 255, 215))
    return Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")


def remove_background(image, tolerance=32, feather=2):
    """Tách nền bằng flood-fill từ biên (Pillow thuần, không model).

    - Ảnh đã có kênh alpha trong suốt: giữ nguyên.
    - Màu nền ước lượng từ 4 góc; loang từ mọi pixel biên có màu gần
      màu nền trong ngưỡng `tolerance` (0-120, chênh lệch kênh lớn nhất).
    - `feather` làm mềm viền alpha (Gaussian blur mặt nạ).
    Trả về ảnh RGBA, vùng nền alpha=0. Giới hạn: xem BG_REMOVAL_LIMIT_NOTE.
    """
    from collections import deque

    from PIL import Image, ImageFilter

    img = image.convert("RGBA")
    alpha = img.getchannel("A")
    if alpha.getextrema()[0] < 250:
        return img.copy()  # đã tách nền sẵn
    width, height = img.size
    # Ảnh rất lớn: tính mặt nạ ở cỡ nhỏ rồi phóng alpha lên cho nhanh.
    scale = 1.0
    work = img
    if max(width, height) > 1600:
        scale = 1600 / max(width, height)
        work = img.resize((max(1, int(width * scale)),
                           max(1, int(height * scale))), Image.LANCZOS)
    w, h = work.size
    rgb = work.convert("RGB")
    pixels = rgb.load()
    corners = [pixels[0, 0], pixels[w - 1, 0], pixels[0, h - 1],
               pixels[w - 1, h - 1]]
    bg = tuple(sorted(c[i] for c in corners)[len(corners) // 2]
               for i in range(3))
    tol = max(0, min(120, int(tolerance)))

    def is_bg(x, y):
        r, g, b = pixels[x, y]
        return max(abs(r - bg[0]), abs(g - bg[1]), abs(b - bg[2])) <= tol

    visited = bytearray(w * h)
    queue = deque()
    for x in range(w):
        for y in (0, h - 1):
            if is_bg(x, y) and not visited[y * w + x]:
                visited[y * w + x] = 1
                queue.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if is_bg(x, y) and not visited[y * w + x]:
                visited[y * w + x] = 1
                queue.append((x, y))
    while queue:
        x, y = queue.popleft()
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h and not visited[ny * w + nx] \
                    and is_bg(nx, ny):
                visited[ny * w + nx] = 1
                queue.append((nx, ny))
    mask = Image.new("L", (w, h), 255)
    mask_pixels = mask.load()
    for y in range(h):
        row = y * w
        for x in range(w):
            if visited[row + x]:
                mask_pixels[x, y] = 0
    if scale != 1.0:
        mask = mask.resize((width, height), Image.BILINEAR)
    if feather:
        mask = mask.filter(ImageFilter.GaussianBlur(
            radius=max(0.5, float(feather))))
    result = img.copy()
    result.putalpha(mask)
    return result


def make_background(size, kind="Trắng", color=(255, 255, 255),
                    color2=None, image=None):
    """Tạo nền: trắng/màu đơn/gradient/pastel/ảnh nền người dùng chọn."""
    from PIL import Image

    width, height = int(size[0]), int(size[1])
    if kind == "Ảnh nền tự chọn" and image is not None:
        bg = image.convert("RGB")
        # Phủ kín khung (crop giữa) để không méo nền.
        scale = max(width / bg.size[0], height / bg.size[1])
        bg = bg.resize((max(width, int(bg.size[0] * scale)),
                         max(height, int(bg.size[1] * scale))),
                       Image.LANCZOS)
        left = (bg.size[0] - width) // 2
        top = (bg.size[1] - height) // 2
        return bg.crop((left, top, left + width, top + height))
    base = parse_color(color, (255, 255, 255))
    if kind in ("Gradient", "Pastel"):
        top_color = base
        if color2:
            bottom_color = parse_color(color2, (255, 255, 255))
        elif kind == "Pastel":
            bottom_color = tuple(min(255, c + 28) for c in base)
        else:
            bottom_color = tuple(max(0, c - 45) for c in base)
        gradient = Image.new("RGB", (1, height))
        for y in range(height):
            ratio = y / max(1, height - 1)
            gradient.putpixel((0, y), tuple(
                int(top_color[i] + (bottom_color[i] - top_color[i]) * ratio)
                for i in range(3)))
        return gradient.resize((width, height))
    return Image.new("RGB", (width, height), base)


def compose_product_image(image, size=(1024, 1024), bg_kind="Trắng",
                          bg_color=(255, 255, 255), bg_color2=None,
                          bg_image=None, tolerance=32, feather=2,
                          product_scale=0.85, shadow=True,
                          brightness=1.05, contrast=1.03, sharpness=1.2,
                          frame_color=(238, 77, 45), frame_thickness=0,
                          label_text="", label_position="bottom",
                          label_bg=(238, 77, 45),
                          label_fg=(255, 255, 255), watermark_text=""):
    """Tách nền ảnh của mình rồi ghép nền mới, vuông, bóng đổ mềm."""
    from PIL import Image, ImageFilter

    size = (int(size[0]), int(size[1]))
    cut = remove_background(image, tolerance=tolerance, feather=feather)
    bbox = cut.getchannel("A").getbbox()
    if bbox:
        cut = cut.crop(bbox)
    scale = max(0.2, min(1.0, float(product_scale or 0.85)))
    max_w, max_h = int(size[0] * scale), int(size[1] * scale)
    ratio = min(max_w / cut.size[0], max_h / cut.size[1])
    new_size = (max(1, int(cut.size[0] * ratio)),
                max(1, int(cut.size[1] * ratio)))
    cut = cut.resize(new_size, Image.LANCZOS)
    # Tăng sáng/nét phần sản phẩm (giữ alpha).
    alpha = cut.getchannel("A")
    rgb = _enhance(cut.convert("RGB"), brightness, contrast, sharpness)
    cut = rgb.convert("RGBA")
    cut.putalpha(alpha)
    canvas = make_background(size, bg_kind, bg_color, bg_color2,
                             bg_image).convert("RGBA")
    x = (size[0] - new_size[0]) // 2
    y = (size[1] - new_size[1]) // 2
    if shadow:
        silhouette = Image.new("RGBA", new_size, (0, 0, 0, 0))
        shadow_alpha = cut.getchannel("A").point(lambda a: int(a * 0.35))
        silhouette.putalpha(shadow_alpha)
        black = Image.new("RGBA", new_size, (0, 0, 0, 255))
        black.putalpha(shadow_alpha)
        black = black.filter(ImageFilter.GaussianBlur(
            radius=max(4, size[0] // 90)))
        canvas.alpha_composite(black, (x + size[0] // 70,
                                       y + size[1] // 45))
    canvas.alpha_composite(cut, (x, y))
    result = canvas.convert("RGB")
    if frame_thickness or label_text:
        result = apply_frame_and_label(
            result, frame_color=frame_color,
            frame_thickness=frame_thickness, label_text=label_text,
            label_position=label_position, label_bg=label_bg,
            label_fg=label_fg)
    return _watermark(result, watermark_text)


def prepare_product_image(image, size=(1024, 1024), mode="pad",
                          background=(255, 255, 255), brightness=1.05,
                          contrast=1.03, sharpness=1.2,
                          frame_color=(238, 77, 45), frame_thickness=0,
                          label_text="", label_position="bottom",
                          label_bg=(238, 77, 45),
                          label_fg=(255, 255, 255), watermark_text=""):
    """Chuẩn hóa ảnh của mình: vuông 1:1 (đệm nền/cắt giữa) + tăng nét."""
    from PIL import Image

    size = (int(size[0]), int(size[1]))
    img = _enhance(image.convert("RGB"), brightness, contrast, sharpness)
    if mode == "crop":
        side = min(img.size)
        left = (img.size[0] - side) // 2
        top = (img.size[1] - side) // 2
        result = img.crop((left, top, left + side, top + side)) \
            .resize(size, Image.LANCZOS)
    else:
        result = make_background(size, "Màu đơn", background)
        fitted = img.copy()
        fitted.thumbnail(size, Image.LANCZOS)
        result.paste(fitted, ((size[0] - fitted.size[0]) // 2,
                              (size[1] - fitted.size[1]) // 2))
    if frame_thickness or label_text:
        result = apply_frame_and_label(
            result, frame_color=frame_color,
            frame_thickness=frame_thickness, label_text=label_text,
            label_position=label_position, label_bg=label_bg,
            label_fg=label_fg)
    return _watermark(result, watermark_text)


def export_product_images(paths, out_dir, platforms=("Shopee",),
                          compose=True, fmt="jpg", bg_image_path=None,
                          **style):
    """Xuất hàng loạt nhiều ảnh cùng một nền, nhiều kích thước theo sàn.

    Trả về (outputs, errors). Ảnh gốc không bị đụng vào.
    """
    from PIL import Image

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    bg_image = None
    if bg_image_path:
        with Image.open(bg_image_path) as opened:
            bg_image = opened.convert("RGB").copy()
    outputs, errors = [], []
    ext = ".png" if str(fmt).lower() == "png" else ".jpg"
    for raw in paths or []:
        src = Path(raw)
        try:
            with Image.open(src) as image:
                original = image.copy()
            for platform in platforms or ("Shopee",):
                size = PLATFORM_IMAGE_SIZES.get(platform, (1024, 1024))
                if compose:
                    result = compose_product_image(
                        original, size=size, bg_image=bg_image, **style)
                else:
                    result = prepare_product_image(
                        original, size=size, **style)
                slug = platform.replace(" ", "-").lower()
                dest = out / (f"{src.stem}-{slug}-{size[0]}x{size[1]}"
                              f"{ext}")
                if dest.resolve() == src.resolve():
                    dest = out / (f"{src.stem}-{slug}-{size[0]}x"
                                  f"{size[1]}-moi{ext}")
                if ext == ".jpg":
                    result.save(dest, "JPEG", quality=92)
                else:
                    result.save(dest, "PNG")
                outputs.append(str(dest))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{src.name}: {exc}")
    return outputs, errors
