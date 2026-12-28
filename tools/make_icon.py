"""Tạo icon .ico gốc cho GoSeller miễn phí (không sao chép icon hãng nào).

Thiết kế đơn giản: nền bo góc màu cam, túi mua sắm trắng + chữ G.
ICO nhiều kích thước: BMP/DIB cho cỡ < 256px, PNG chỉ ở 256px
(đúng quy ước Windows để icon nét ở mọi cỡ).

Chạy: python tools/make_icon.py  -> assets/icon.ico
"""
from __future__ import annotations

import io
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SIZES = [16, 24, 32, 48, 64, 128, 256]
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "icon.ico"


def _font(size: int):
    for name in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def draw_icon(size: int) -> Image.Image:
    scale = 4  # vẽ lớn rồi thu nhỏ cho mượt
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    radius = int(s * 0.20)
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=radius,
                        fill=(238, 77, 45, 255))          # cam
    d.rounded_rectangle([0, int(s * 0.55), s - 1, s - 1], radius=radius,
                        fill=(214, 58, 30, 255))          # cam đậm phía dưới
    # Túi mua sắm trắng
    bag = [int(s * 0.24), int(s * 0.34), int(s * 0.76), int(s * 0.82)]
    d.rounded_rectangle(bag, radius=int(s * 0.05), fill=(255, 255, 255, 255))
    # Quai túi
    d.arc([int(s * 0.36), int(s * 0.16), int(s * 0.64), int(s * 0.46)],
          start=180, end=360, fill=(255, 255, 255, 255),
          width=max(2, int(s * 0.045)))
    # Chữ G trên túi
    font = _font(int(s * 0.34))
    d.text((s / 2, s * 0.585), "G", font=font, anchor="mm",
           fill=(238, 77, 45, 255))
    return img.resize((size, size), Image.LANCZOS)


def _dib_bytes(img: Image.Image) -> bytes:
    """BITMAPINFOHEADER + pixel BGRA từ dưới lên + mặt nạ AND (rỗng)."""
    w, h = img.size
    header = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0,
                         w * h * 4, 0, 0, 0, 0)
    pixels = img.convert("RGBA").tobytes("raw", "BGRA")
    rows = [pixels[y * w * 4:(y + 1) * w * 4] for y in range(h)]
    body = b"".join(reversed(rows))
    mask_row = ((w + 31) // 32) * 4
    mask = b"\x00" * mask_row * h
    return header + body + mask


def build_ico(path: Path = OUT) -> Path:
    entries = []
    for size in SIZES:
        img = draw_icon(size)
        if size == 256:
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            data = buf.getvalue()
        else:
            data = _dib_bytes(img)
        entries.append((size, data))
    header = struct.pack("<HHH", 0, 1, len(entries))
    offset = len(header) + 16 * len(entries)
    directory = b""
    payload = b""
    for size, data in entries:
        directory += struct.pack(
            "<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32,
            len(data), offset)
        payload += data
        offset += len(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + directory + payload)
    return path


if __name__ == "__main__":
    print(f"Created {build_ico()}")
