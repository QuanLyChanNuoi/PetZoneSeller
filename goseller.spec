# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec — GoSeller miễn phí (Windows, onefile, không console).

Build:  pyinstaller --noconfirm goseller.spec
Kết quả: dist/GoSellerMienPhi.exe
"""
import os

from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(SPECPATH)

# pywebview (cửa sổ shop trong app, WebView2 trên Windows) nạp động
# nhiều module con + file dữ liệu (vd thư viện cầu nối .NET), nên gom
# toàn bộ gói vào bản đóng gói. Thiếu pywebview lúc build thì app vẫn
# chạy, cửa sổ shop tự chuyển sang trình duyệt hệ thống.
_webview_datas, _webview_binaries, _webview_hidden = [], [], []
try:
    _webview_datas, _webview_binaries, _webview_hidden = collect_all(
        "webview")
except Exception:
    pass
# Bộ chứng chỉ gốc certifi (cacert.pem): máy Windows thiếu/hết hạn CA
# hệ thống vẫn xác thực được HTTPS tới GitHub/Groq (v2.2.1). Thiếu
# certifi lúc build thì app quay về CA hệ thống, không tắt TLS verify.
try:
    _cert_datas, _cert_binaries, _cert_hidden = collect_all("certifi")
    _webview_datas += _cert_datas
    _webview_binaries += _cert_binaries
    _webview_hidden += _cert_hidden
except Exception:
    pass
# Cầu nối .NET của pywebview trên Windows (pythonnet/clr_loader).
for _pkg in ("clr_loader", "pythonnet"):
    try:
        _d, _b, _h = collect_all(_pkg)
        _webview_datas += _d
        _webview_binaries += _b
        _webview_hidden += _h
    except Exception:
        pass

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[os.path.join(ROOT, "src")],
    binaries=_webview_binaries,
    datas=_webview_datas,
    hiddenimports=_webview_hidden + [
        "webview.platforms.edgechromium",
        "PIL.ImageTk",
        "certifi",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="GoSellerMienPhi",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(ROOT, "assets", "icon.ico"),
    version=os.path.join(ROOT, "version_info.txt"),
)
