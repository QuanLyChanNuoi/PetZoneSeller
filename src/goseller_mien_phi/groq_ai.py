"""Tích hợp Groq AI (tùy chọn) cho tính năng Sao chép sản phẩm.

Mục đích: giúp người dùng tạo nội dung tiêu đề/mô tả KHÁC BIỆT, đúng quy
định sàn cho sản phẩm CỦA CHÍNH HỌ khi đăng sang shop/sàn khác (tránh bị
sàn coi là đăng trùng lặp), và dịch mô tả Trung/Anh -> Việt.

Ranh giới cứng:
- Chỉ gửi tiêu đề/mô tả/thông số sản phẩm do người dùng chọn tới
  api.groq.com, bằng khóa Groq MIỄN PHÍ của chính người dùng.
- Khóa do người dùng tự nhập, lưu mã hóa DPAPI trên máy Windows của họ
  (chỉ tài khoản Windows đó giải mã được), không nhúng khóa vào app,
  không ghi khóa ra log, không đưa khóa vào sao lưu JSON/CSV.
- Không cào trang sàn, không tự đăng bài, không né tránh hệ thống
  chống gian lận của sàn — nội dung AI tạo ra phải được người dùng kiểm
  tra trước khi tự đăng qua Seller Centre chính thức.

Dùng urllib + ctypes của thư viện chuẩn; TLS xác thực bằng bộ chứng
chỉ gốc certifi đóng kèm app (xem net_ssl.py), không tắt kiểm tra
chứng chỉ.
"""
from __future__ import annotations

import base64
import ctypes
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

from . import net_ssl
from .db import default_data_dir

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_KEYS_URL = "https://console.groq.com/keys"
DEFAULT_MODEL = "llama-3.3-70b-versatile"
# Thử lần lượt khi model chính không khả dụng với tài khoản (hạn mức
# miễn phí của Groq thay đổi theo thời gian/tài khoản).
FALLBACK_MODELS = ["llama-3.1-8b-instant", "gemma2-9b-it"]

TONES = ["Bán hàng", "Chuyên nghiệp", "Thân thiện"]
# Giới hạn ký tự tiêu đề tham khảo theo sàn (kiểm tra lại khi đăng).
TITLE_LIMITS = {"Shopee": 120, "TikTok Shop": 255, "Lazada": 255,
                "Tiki": 255, "Zalo": 120, "Khác": 120}

_KEY_FILENAME = "groq_key.bin"
_MODEL_FILENAME = "groq_model.txt"


class GroqError(Exception):
    """Lỗi Groq với thông báo tiếng Việt rõ ràng cho người dùng."""

    def __init__(self, message, kind="unknown", status=None):
        super().__init__(message)
        self.kind = kind          # auth/rate_limit/model/offline/http/parse
        self.status = status


# ---------------------------------------------------------------- khóa API
class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_ulong),
                ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi_protect(plain: bytes) -> bytes:
    """Mã hóa bằng Windows DPAPI (CryptProtectData), phạm vi người dùng."""
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf_in = (ctypes.c_ubyte * len(plain)).from_buffer_copy(plain)
    blob_in = _DataBlob(len(plain), buf_in)
    blob_out = _DataBlob()
    if not crypt32.CryptProtectData(
            ctypes.byref(blob_in), "GoSellerMienPhi Groq key", None, None,
            None, 0, ctypes.byref(blob_out)):
        raise OSError("CryptProtectData thất bại")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _dpapi_unprotect(cipher: bytes) -> bytes:
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf_in = (ctypes.c_ubyte * len(cipher)).from_buffer_copy(cipher)
    blob_in = _DataBlob(len(cipher), buf_in)
    blob_out = _DataBlob()
    if not crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None, 0,
            ctypes.byref(blob_out)):
        raise OSError("CryptUnprotectData thất bại")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


class GroqKeyStore:
    """Lưu khóa Groq của người dùng trên máy của họ.

    Windows: mã hóa DPAPI. Ngoài Windows (chỉ để dev/test): lưu base64
    trong file cục bộ — KHÔNG an toàn, giao diện phải cảnh báo rõ.
    """

    def __init__(self, directory=None, platform=None,
                 protect=None, unprotect=None):
        self.dir = Path(directory) if directory else default_data_dir()
        self.platform = platform or sys.platform
        self._protect = protect
        self._unprotect = unprotect

    @property
    def is_windows(self) -> bool:
        return self.platform.startswith("win")

    @property
    def encrypted(self) -> bool:
        """True nếu khóa được mã hóa thật (DPAPI trên Windows)."""
        return self.is_windows

    @property
    def key_path(self) -> Path:
        return self.dir / _KEY_FILENAME

    @property
    def model_path(self) -> Path:
        return self.dir / _MODEL_FILENAME

    def save_key(self, key: str) -> None:
        key = (key or "").strip()
        if not key:
            raise ValueError("Khóa Groq đang trống.")
        self.dir.mkdir(parents=True, exist_ok=True)
        raw = key.encode("utf-8")
        if self.is_windows:
            protect = self._protect or _dpapi_protect
            self.key_path.write_bytes(b"DPAPI1" + protect(raw))
        else:
            self.key_path.write_bytes(b"B64DEV" + base64.b64encode(raw))
        try:
            os.chmod(self.key_path, 0o600)
        except OSError:
            pass

    def load_key(self) -> str:
        """Trả về khóa đã lưu, hoặc '' nếu chưa có/không đọc được."""
        try:
            data = self.key_path.read_bytes()
        except OSError:
            return ""
        try:
            if data.startswith(b"DPAPI1"):
                unprotect = self._unprotect or _dpapi_unprotect
                return unprotect(data[6:]).decode("utf-8")
            if data.startswith(b"B64DEV"):
                return base64.b64decode(data[6:]).decode("utf-8")
        except Exception:
            return ""
        return ""

    def has_key(self) -> bool:
        return bool(self.load_key())

    def delete_key(self) -> None:
        try:
            self.key_path.unlink()
        except OSError:
            pass

    def save_model(self, model: str) -> None:
        model = (model or "").strip() or DEFAULT_MODEL
        self.dir.mkdir(parents=True, exist_ok=True)
        self.model_path.write_text(model, encoding="utf-8")

    def load_model(self) -> str:
        try:
            model = self.model_path.read_text(
                encoding="utf-8").strip()
        except OSError:
            model = ""
        return model or DEFAULT_MODEL


# ---------------------------------------------------------------- prompt
def build_rewrite_messages(product: dict, tone: str = "Bán hàng",
                           shop_name: str = "", variant_index: int = 0,
                           keep_brand: bool = True,
                           platform: str = "") -> list[dict]:
    """Prompt viết lại nội dung khác biệt, đúng quy định sàn.

    Giữ nguyên thông số sự thật (thương hiệu/model/dung tích/số lượng),
    không bịa công dụng, không từ ngữ cấm/hứa hẹn quá mức.
    """
    platform = platform or product.get("san") or "Shopee"
    limit = TITLE_LIMITS.get(platform, 120)
    tone = tone if tone in TONES else TONES[0]
    system = (
        "Bạn là biên tập viên nội dung thương mại điện tử Việt Nam. "
        "Nhiệm vụ: viết lại tiêu đề và mô tả cho sản phẩm CỦA CHÍNH người "
        "bán khi đăng sang gian hàng khác, sao cho nội dung thật sự khác "
        "biệt, tự nhiên và đúng quy định của sàn (không đăng trùng lặp). "
        "Quy tắc bắt buộc:\n"
        "- Giữ nguyên mọi thông số sự thật: thương hiệu, model, dung "
        "tích/khối lượng, số lượng, xuất xứ, thành phần — không đổi số, "
        "không thêm thông số không có trong dữ kiện.\n"
        "- Không bịa công dụng; không cam kết chữa bệnh/điều trị; không "
        "dùng từ tuyệt đối như 'tốt nhất', 'số 1', '100%', 'thần kỳ', "
        "'cam kết khỏi', không so sánh hạ thấp đối thủ.\n"
        "- Không nhắc tên sàn khác, không chèn số điện thoại/link ngoài "
        "vào tiêu đề/mô tả.\n"
        f"- Tiêu đề tối đa {limit} ký tự, chứa từ khóa chính + thông số "
        "quan trọng, không viết HOA toàn bộ, không lặp từ khóa.\n"
        "- Mô tả có cấu trúc: giới thiệu ngắn, điểm nổi bật (gạch đầu "
        "dòng), thông số, hướng dẫn sử dụng/bảo quản nếu có dữ kiện, "
        "lưu ý đóng gói/giao hàng chung chung.\n"
        "- Mỗi phiên bản phải khác hẳn cách diễn đạt, thứ tự ý và mở đầu "
        "so với bản gốc và các phiên bản khác.\n"
        "Chỉ trả về JSON đúng dạng: {\"title\": \"...\", "
        "\"description\": \"...\", \"keywords\": [\"...\", \"...\"]} — không "
        "thêm lời giải thích ngoài JSON.")
    facts = {
        "ten_goc": product.get("ten", ""),
        "mo_ta_goc": product.get("ghi_chu", ""),
        "sku": product.get("sku", ""),
        "nganh_hang": product.get("nganh_hang", ""),
        "gia": product.get("gia", ""),
        "san_dich": platform,
        "shop_dich": shop_name or product.get("ten_shop", ""),
    }
    user = (
        f"Giọng văn: {tone}. "
        f"{'Giữ nguyên tên thương hiệu trong tiêu đề. ' if keep_brand else ''}"
        f"Đây là phiên bản số {variant_index + 1} cho gian hàng "
        f"'{facts['shop_dich'] or 'mới'}' — hãy diễn đạt khác biệt rõ "
        "rệt, có thể lồng tên shop một cách tự nhiên nếu phù hợp.\n"
        "Dữ kiện sản phẩm (JSON):\n"
        + json.dumps(facts, ensure_ascii=False))
    return [{"role": "system", "content": system},
            {"role": "user", "content": user}]


def build_translate_messages(text: str,
                             source_lang: str = "Trung/Anh") -> list[dict]:
    system = (
        "Bạn là dịch giả thương mại điện tử. Dịch nội dung sản phẩm sang "
        "tiếng Việt tự nhiên, đúng thuật ngữ bán hàng; giữ nguyên thương "
        "hiệu, model, con số và đơn vị; không thêm cam kết/công dụng "
        "không có trong bản gốc. Chỉ trả về bản dịch, không giải thích.")
    return [{"role": "system", "content": system},
            {"role": "user",
             "content": f"Dịch từ tiếng {source_lang} sang tiếng Việt:\n"
                        f"{text}"}]


# ---------------------------------------------------------------- gọi API
def _default_transport(url, headers, body: bytes, timeout: float):
    request = urllib.request.Request(url, data=body, headers=headers,
                                     method="POST")
    try:
        with urllib.request.urlopen(
                request, timeout=timeout,
                context=net_ssl.ssl_context()) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        if net_ssl.is_ssl_error(exc):
            raise GroqError(
                net_ssl.friendly_network_error(exc, "Groq"),
                kind="ssl") from exc
        raise GroqError(
            "Không kết nối được tới Groq (mất mạng hoặc máy chủ bận). "
            "Kiểm tra Internet rồi thử lại.", kind="offline") from exc


def _error_from_response(status: int, payload: dict) -> GroqError:
    err = (payload or {}).get("error") or {}
    code = str(err.get("code") or "")
    message = str(err.get("message") or "")
    lowered = (code + " " + message).lower()
    if status == 401 or "invalid_api_key" in lowered:
        return GroqError(
            "Khóa Groq không đúng hoặc đã bị thu hồi. Vào "
            "console.groq.com/keys tạo khóa mới rồi dán lại vào Cài đặt.",
            kind="auth", status=status)
    if status == 429 or "rate_limit" in lowered:
        return GroqError(
            "Đã chạm hạn mức miễn phí của Groq (giới hạn lượt/phút hoặc "
            "token/ngày). Chờ ít phút rồi chạy tiếp, hoặc giảm số sản "
            "phẩm mỗi lượt.", kind="rate_limit", status=status)
    if status in (400, 404) and ("model" in lowered
                                 or "not_found" in lowered
                                 or "decommission" in lowered):
        return GroqError(
            f"Model không khả dụng với tài khoản Groq này: {message}",
            kind="model", status=status)
    return GroqError(
        f"Groq trả lỗi {status}: {message or 'không rõ nguyên nhân'}",
        kind="http", status=status)


def parse_chat_text(payload: dict) -> str:
    try:
        return payload["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise GroqError("Groq trả về dữ liệu không đọc được, thử lại sau.",
                        kind="parse") from exc


def parse_rewrite_json(text: str) -> dict:
    """Đọc JSON {title, description, keywords} từ câu trả lời AI."""
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
        cleaned = cleaned.strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start >= 0 and end > start:
        cleaned = cleaned[start:end + 1]
    try:
        data = json.loads(cleaned)
    except (ValueError, TypeError) as exc:
        raise GroqError(
            "AI trả nội dung không đúng định dạng, bấm chạy lại giúp "
            "app.", kind="parse") from exc
    title = str(data.get("title") or "").strip()
    description = str(data.get("description") or "").strip()
    keywords = data.get("keywords") or []
    if isinstance(keywords, str):
        keywords = [k.strip() for k in keywords.split(",") if k.strip()]
    keywords = [str(k).strip() for k in keywords if str(k).strip()][:15]
    if not title or not description:
        raise GroqError(
            "AI trả thiếu tiêu đề/mô tả, bấm chạy lại giúp app.",
            kind="parse")
    return {"title": title, "description": description,
            "keywords": keywords}


def chat_completion(api_key: str, messages: list[dict],
                    model: str = DEFAULT_MODEL, transport=None,
                    timeout: float = 60.0, json_mode: bool = False) -> str:
    """Gọi Groq chat completions, trả về nội dung text của AI."""
    if not (api_key or "").strip():
        raise GroqError(
            "Chưa nhập khóa Groq. Vào Cài đặt → AI Groq để dán khóa "
            "miễn phí của bạn (tạo tại console.groq.com/keys).",
            kind="auth")
    body_dict = {"model": model, "messages": messages,
                 "temperature": 0.8, "max_tokens": 1200}
    if json_mode:
        body_dict["response_format"] = {"type": "json_object"}
    body = json.dumps(body_dict).encode("utf-8")
    headers = {"Authorization": f"Bearer {api_key.strip()}",
               "Content-Type": "application/json",
               "User-Agent": "GoSellerMienPhi"}
    send = transport or _default_transport
    status, raw = send(GROQ_API_URL, headers, body, timeout)
    try:
        payload = json.loads(raw.decode("utf-8")) if raw else {}
    except (ValueError, UnicodeDecodeError):
        payload = {}
    if status != 200:
        raise _error_from_response(status, payload)
    return parse_chat_text(payload)


def _with_model_fallback(api_key, messages, model, transport, timeout,
                         json_mode):
    """Thử model chính, model không khả dụng thì tự chuyển model dự phòng."""
    models = [model or DEFAULT_MODEL]
    for fallback in FALLBACK_MODELS:
        if fallback not in models:
            models.append(fallback)
    last_error = None
    for candidate in models:
        try:
            text = chat_completion(api_key, messages, model=candidate,
                                   transport=transport, timeout=timeout,
                                   json_mode=json_mode)
            return text, candidate
        except GroqError as exc:
            last_error = exc
            if exc.kind != "model":
                raise
    raise last_error


def rewrite_product(api_key: str, product: dict, tone: str = "Bán hàng",
                    shop_name: str = "", variant_index: int = 0,
                    keep_brand: bool = True, platform: str = "",
                    model: str = DEFAULT_MODEL, transport=None,
                    timeout: float = 60.0) -> dict:
    """Viết lại 1 phiên bản nội dung khác biệt cho sản phẩm của người dùng.

    Trả về {title, description, keywords, model}.
    """
    messages = build_rewrite_messages(
        product, tone=tone, shop_name=shop_name,
        variant_index=variant_index, keep_brand=keep_brand,
        platform=platform)
    text, used_model = _with_model_fallback(
        api_key, messages, model, transport, timeout, json_mode=True)
    result = parse_rewrite_json(text)
    result["model"] = used_model
    return result


def translate_text(api_key: str, text: str,
                   source_lang: str = "Trung/Anh",
                   model: str = DEFAULT_MODEL, transport=None,
                   timeout: float = 60.0) -> str:
    if not (text or "").strip():
        raise GroqError("Chưa có văn bản để dịch.", kind="parse")
    messages = build_translate_messages(text, source_lang)
    translated, _model = _with_model_fallback(
        api_key, messages, model, transport, timeout, json_mode=False)
    return translated.strip()


def test_key(api_key: str, model: str = DEFAULT_MODEL, transport=None,
             timeout: float = 30.0) -> str:
    """Kiểm tra khóa + model bằng 1 lượt gọi nhỏ. Trả về model dùng được."""
    _text, used_model = _with_model_fallback(
        api_key, [{"role": "user", "content": "Trả lời đúng 1 từ: OK"}],
        model, transport, timeout, json_mode=False)
    return used_model
