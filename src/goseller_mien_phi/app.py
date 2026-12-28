"""Giao diện Tkinter tiếng Việt cho PetZoneSeller (bản PC).

Dữ liệu SQLite trên máy người dùng. App không đọc/lưu mật khẩu, không
tự đăng nhập hay tự thao tác trên sàn — người dùng tự đăng nhập và tự
xác nhận mọi thao tác trên trang Seller Centre chính thức. Cửa sổ shop
trong app (v2) dùng hồ sơ trình duyệt riêng cho từng shop trên máy
người dùng, giống hồ sơ Chrome riêng; cookie đăng nhập chỉ nằm trong
thư mục hồ sơ của shop đó.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path

import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk

from . import (ai_assist, groq_ai, image_tools, logic, net_ssl,
               shop_browser, update_check)
from .db import Database, default_data_dir

VERSION = "2.3.0"
APP_TITLE = f"PetZoneSeller {VERSION} — Quản lý bán hàng đa kênh"


class ToolTip:
    """Tooltip nhỏ cho nút biểu tượng (Tkinter không có sẵn)."""

    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip = None
        widget.bind("<Enter>", self._show, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _show(self, _event=None):
        if self.tip is not None or not self.text:
            return
        x = self.widget.winfo_rootx() + 8
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        tk.Label(self.tip, text=self.text, bg="#111827", fg="white",
                 font=("Segoe UI", 8), padx=7, pady=3,
                 wraplength=320, justify="left").pack()

    def _hide(self, _event=None):
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None


def add_tooltip(widget, text):
    widget._tooltip = ToolTip(widget, text)
    return widget


class CrudTab(ttk.Frame):
    """Tab CRUD dùng chung: bảng + biểu mẫu + nút Lưu/Xóa/Thêm mới."""

    table = ""
    columns = []          # [(key, tiêu đề, độ rộng)]
    fields = []           # [(key, nhãn, loại, lựa chọn)] loại: entry/combo/text

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app
        self.db: Database = app.db
        self.selected_id = None
        self.vars = {}
        self._build()
        self.refresh()

    # ----- dựng giao diện -----
    def _build(self):
        self.build_toolbar()
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        self.tree = ttk.Treeview(
            left, columns=[c[0] for c in self.columns],
            show="headings", selectmode="extended")
        for key, title, width in self.columns:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor="w")
        scroll = ttk.Scrollbar(left, orient="vertical",
                               command=self.tree.yview)
        hscroll = ttk.Scrollbar(left, orient="horizontal",
                                command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll.set,
                            xscrollcommand=hscroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        hscroll.grid(row=1, column=0, sticky="ew")
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        form = ttk.LabelFrame(body, text="Chi tiết", padding=8)
        form.pack(side="right", fill="y", padx=(8, 0))
        self.form = form
        row = 0
        for key, label, kind, options in self.fields:
            ttk.Label(form, text=label).grid(
                row=row, column=0, sticky="w", pady=2)
            if kind == "combo":
                var = tk.StringVar(value=options[0] if options else "")
                widget = ttk.Combobox(form, textvariable=var,
                                      values=options, width=24)
            elif kind == "text":
                var = tk.StringVar()
                widget = tk.Text(form, width=24, height=4, wrap="word")
                widget.bind("<KeyRelease>",
                            lambda _e, k=key, w=widget:
                            self.vars[k].set(w.get("1.0", "end-1c")))
                self.text_widgets = getattr(self, "text_widgets", {})
                self.text_widgets[key] = widget
            else:
                var = tk.StringVar()
                widget = ttk.Entry(form, textvariable=var, width=24)
            self.vars[key] = var
            widget.grid(row=row, column=1, sticky="ew", pady=2)
            row += 1
        form.columnconfigure(1, weight=1)
        self.build_extra(form, row)
        buttons = ttk.Frame(self)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(buttons, text="Thêm mới (xóa biểu mẫu)",
                   command=self.clear_form).pack(side="left")
        ttk.Button(buttons, text="Lưu", command=self.save).pack(
            side="left", padx=6)
        ttk.Button(buttons, text="Xóa dòng đã chọn",
                   command=self.delete).pack(side="left")
        self.build_actions(buttons)

    def build_toolbar(self):
        pass

    def build_extra(self, form, row):
        pass

    def build_actions(self, buttons):
        pass

    # ----- dữ liệu -----
    def rows(self):
        return self.db.list_all(self.table)

    def display_row(self, row):
        return [row.get(c[0], "") for c in self.columns]

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for row in self.rows():
            self.tree.insert("", "end", iid=str(row["id"]),
                             values=self.display_row(row))

    def _on_select(self, _event=None):
        sel = self.tree.selection()
        if not sel:
            return
        self.selected_id = int(sel[0])
        row = self.db.get(self.table, self.selected_id)
        if row:
            self.load_row(row)

    def load_row(self, row):
        for key, _label, kind, _opt in self.fields:
            value = row.get(key, "")
            self.vars[key].set("" if value is None else str(value))
            if kind == "text":
                widget = self.text_widgets[key]
                widget.delete("1.0", "end")
                widget.insert("1.0", str(value or ""))

    def clear_form(self):
        self.selected_id = None
        self.tree.selection_remove(self.tree.selection())
        for key, _label, kind, options in self.fields:
            self.vars[key].set(options[0] if kind == "combo" and options
                               else "")
            if kind == "text":
                self.text_widgets[key].delete("1.0", "end")

    def collect(self):
        return {key: self.vars[key].get().strip()
                for key, _l, _k, _o in self.fields}

    def validate(self, data):
        return []

    def save(self):
        data = self.collect()
        errors = self.validate(data)
        if errors:
            messagebox.showwarning("Chưa lưu được", "\n".join(errors))
            return
        if self.selected_id:
            self.db.update(self.table, self.selected_id, data)
        else:
            self.selected_id = self.db.insert(self.table, data)
        self.refresh()
        self.app.refresh_dashboard()

    def delete(self):
        if self.app.is_staff():
            messagebox.showwarning(
                "Không có quyền",
                "Tài khoản nhân viên không được xóa dữ liệu. "
                "Hãy nhờ chủ shop.")
            return
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Chưa chọn", "Hãy chọn dòng cần xóa.")
            return
        if not messagebox.askyesno(
                "Xóa?", f"Xóa {len(sel)} dòng đã chọn? Không khôi phục được."):
            return
        for iid in sel:
            self.db.delete(self.table, int(iid))
        self.clear_form()
        self.refresh()
        self.app.refresh_dashboard()

    def selected_row(self):
        sel = self.tree.selection()
        if not sel:
            return None
        return self.db.get(self.table, int(sel[0]))


def open_url(url):
    if url:
        webbrowser.open(url)

def copy_text(widget, text, label="Đã sao chép"):
    widget.clipboard_clear()
    widget.clipboard_append(text or "")
    widget.update()
    messagebox.showinfo(label, "Đã sao chép vào bộ nhớ tạm — dán "
                               "(Ctrl+V) vào Seller Centre.")


def groq_key_or_none():
    store = groq_ai.GroqKeyStore()
    key = store.load_key()
    return (store, key) if key else (store, "")


def run_groq_async(parent, work, on_done, status_var=None):
    """Chạy Groq ở luồng nền; lỗi thì báo và giữ kết quả quy tắc."""
    result_queue = queue.Queue()

    def worker():
        try:
            result_queue.put(("done", work()))
        except groq_ai.GroqError as exc:
            result_queue.put(("error", str(exc)))
        except Exception as exc:  # noqa: BLE001
            result_queue.put(("error", f"Không gọi được AI: {exc}"))

    def poll():
        try:
            kind, payload = result_queue.get_nowait()
        except queue.Empty:
            if parent.winfo_exists():
                parent.after(200, poll)
            return
        if kind == "done":
            on_done(payload)
        else:
            if status_var is not None:
                status_var.set("AI chưa dùng được — giữ "
                               + ai_assist.SOURCE_RULE + ".")
            messagebox.showwarning(
                "AI Groq chưa dùng được",
                payload + "\n\nApp giữ nguyên "
                + ai_assist.SOURCE_RULE + " để bạn dùng tiếp.")
    if status_var is not None:
        status_var.set("Đang nhờ AI Groq…")
    threading.Thread(target=worker, daemon=True).start()
    parent.after(200, poll)


def show_paste_kit(parent, draft):
    """Bộ nội dung để dán: từng trường một nút Sao chép, đúng thứ tự sàn."""
    dialog = tk.Toplevel(parent)
    dialog.title("Bộ nội dung để dán lên Seller Centre")
    dialog.transient(parent.winfo_toplevel())
    ttk.Label(dialog, text="Mở form đăng sản phẩm của shop, dán lần lượt "
                           "từng mục theo thứ tự dưới đây rồi kiểm tra/"
                           "bấm đăng. App không tự đăng bài.",
              wraplength=640).pack(anchor="w", padx=10, pady=8)
    canvas = tk.Canvas(dialog, width=680, height=520)
    scroll = ttk.Scrollbar(dialog, orient="vertical",
                           command=canvas.yview)
    canvas.configure(yscrollcommand=scroll.set)
    canvas.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    body = ttk.Frame(canvas)
    window_id = canvas.create_window((0, 0), window=body, anchor="nw")
    body.bind("<Configure>",
              lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>",
                lambda e: canvas.itemconfigure(window_id, width=e.width))
    for label, value in ai_assist.paste_fields(draft):
        frame = ttk.LabelFrame(body, text=label, padding=6)
        frame.pack(fill="x", padx=10, pady=4)
        text = tk.Text(frame, height=min(8, max(2, value.count("\n") + 2)),
                       wrap="word")
        text.insert("1.0", value)
        text.pack(fill="x")
        ttk.Button(frame, text=f"Sao chép {label}",
                   command=lambda t=text: copy_text(
                       dialog, t.get("1.0", "end-1c"))).pack(
                           anchor="e", pady=4)
    ttk.Label(body, text="Ảnh: " + "\n".join(
        "• " + item for item in draft.get("image_checklist") or []),
        wraplength=640).pack(anchor="w", padx=10, pady=8)


def show_listing_dialog(parent, app, product, draft, notes=""):
    """Xem trước/sửa bài đăng AI/quy tắc, lưu phiên bản, xuất CSV, dán."""
    db = app.db
    state = {"draft": draft}
    dialog = tk.Toplevel(parent)
    dialog.title(f"AI soạn bài đăng — {product.get('ten', '')}")
    dialog.transient(parent.winfo_toplevel())
    dialog.grab_set()
    source_var = tk.StringVar()
    ttk.Label(dialog, textvariable=source_var, wraplength=760,
              font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10,
                                                  pady=8)
    title_var = tk.StringVar()
    category_var = tk.StringVar()
    price_var = tk.StringVar()
    for label, var in [("Tiêu đề", title_var),
                       ("Ngành hàng", category_var),
                       ("Giá bán gợi ý (đ)", price_var)]:
        row = ttk.Frame(dialog)
        row.pack(fill="x", padx=10, pady=3)
        ttk.Label(row, text=label, width=20).pack(side="left")
        ttk.Entry(row, textvariable=var).pack(side="left", fill="x",
                                              expand=True)
    ttk.Label(dialog, text="Mô tả (sửa trực tiếp được):").pack(
        anchor="w", padx=10, pady=(8, 2))
    desc_text = tk.Text(dialog, width=92, height=14, wrap="word")
    desc_text.pack(fill="both", expand=True, padx=10)
    info_var = tk.StringVar()
    ttk.Label(dialog, textvariable=info_var, wraplength=760).pack(
        anchor="w", padx=10, pady=6)

    def render():
        current = state["draft"]
        source_var.set("Nguồn gợi ý: " + current.get("source", "")
                       + f" · Sàn {current.get('platform', '')} · "
                       + current.get("price", {}).get("can_cu", ""))
        title_var.set(current.get("title", ""))
        category_var.set(current.get("category", ""))
        price_var.set(str(int(current.get("gia") or 0)))
        desc_text.delete("1.0", "end")
        desc_text.insert("1.0", current.get("description", ""))
        info_var.set(
            "Từ khóa: " + ", ".join(current.get("keywords") or [])
            + "\nThuộc tính cần điền: "
            + ", ".join(current.get("attributes") or [])
            + ("\n⚠ " + " ".join(current.get("warnings") or [])
               if current.get("warnings") else ""))

    def edited():
        current = dict(state["draft"])
        current["title"] = title_var.get().strip()
        current["category"] = category_var.get().strip()
        current["description"] = desc_text.get("1.0", "end-1c").strip()
        current["gia"] = logic.parse_money(price_var.get())
        return current

    def refine_groq():
        store, key = groq_key_or_none()
        if not key:
            if messagebox.askyesno(
                    "Chưa có khóa Groq",
                    "Chưa nhập khóa Groq — bản hiện tại là "
                    + ai_assist.SOURCE_RULE
                    + ".\nMở Cài đặt (tab Sao lưu) để dán khóa?"):
                dialog.destroy()
                app.show_tab("Sao lưu")
            return
        run_groq_async(
            dialog,
            lambda: ai_assist.groq_listing_draft(
                key, product, notes=notes,
                platform=state["draft"].get("platform"),
                model=store.load_model()),
            lambda result: (state.update(draft=result), render()),
            status_var=source_var)

    def save_version():
        current = edited()
        db.insert("product_versions", {
            "product_id": product["id"],
            "ten_phien_ban": "Bài đăng " + current.get("source", ""),
            "ten": current["title"], "mo_ta": current["description"],
            "gia": current["gia"],
            "anh_url": product.get("anh_url", ""),
            "ghi_chu": "Ngành hàng: " + current["category"]
                       + " · Từ khóa: "
                       + ", ".join(current.get("keywords") or [])})
        messagebox.showinfo("Đã lưu", "Đã lưu bài đăng thành phiên bản "
                                      "của sản phẩm.")

    def apply_draft():
        current = edited()
        db.update("products", product["id"], {
            "ten": current["title"], "ghi_chu": current["description"],
            "nganh_hang": current["category"], "gia": current["gia"]})
        app.refresh_all()
        messagebox.showinfo("Đã áp dụng", "Đã cập nhật vào sản phẩm "
                                          "trong kho (bản nháp).")

    def export_csv():
        current = edited()
        row = dict(product, ten=current["title"],
                   ghi_chu=current["description"],
                   gia=current["gia"], san=current.get("platform"))
        path = filedialog.asksaveasfilename(
            title="Xuất CSV đăng hàng loạt", defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialfile="bai-dang-san-pham.csv")
        if path:
            Path(path).write_text(
                "\ufeff" + logic.platform_products_csv(
                    [row], current.get("platform") or "Shopee"),
                encoding="utf-8")
            messagebox.showinfo("Đã xuất", path)

    btns = ttk.Frame(dialog)
    btns.pack(pady=10)
    for text, cmd in [
            ("Nhờ AI Groq soạn lại", refine_groq),
            ("Lưu thành phiên bản", save_version),
            ("Áp dụng vào sản phẩm", apply_draft),
            ("Xuất CSV đăng hàng loạt", export_csv),
            ("Bộ nội dung để dán…", lambda: show_paste_kit(dialog,
                                                           edited()))]:
        ttk.Button(btns, text=text, command=cmd).pack(side="left", padx=4)
    render()
    return dialog


class ShopsTab(CrudTab):
    table = "shops"
    columns = [("san", "Sàn", 100), ("ten_shop", "Tên shop", 190),
               ("trang_thai", "Trạng thái", 120),
               ("cua_so", "Cửa sổ shop", 110), ("ghi_chu", "Ghi chú", 200)]
    fields = [
        ("san", "Sàn", "combo", logic.PLATFORMS),
        ("ten_shop", "Tên shop *", "entry", None),
        ("link_seller_centre", "Link Seller Centre", "entry", None),
        ("trang_thai", "Trạng thái", "combo", logic.SHOP_STATUSES),
        ("proxy_host", "Proxy host (tùy chọn)", "entry", None),
        ("proxy_port", "Proxy port", "entry", None),
        ("proxy_bat", "Bật proxy (1/0)", "combo", ["0", "1"]),
        ("ghi_chu", "Ghi chú", "text", None),
    ]

    def validate(self, data):
        return [] if data["ten_shop"] else ["Hãy nhập tên shop."]

    def collect(self):
        data = super().collect()
        try:
            data["proxy_port"] = int(data["proxy_port"] or 0)
        except ValueError:
            data["proxy_port"] = 0
        data["proxy_bat"] = 1 if str(data["proxy_bat"]) == "1" else 0
        return data

    def rows(self):
        rows = super().rows()
        allowed = self.app.allowed_shop_ids()
        if allowed is not None:
            rows = [r for r in rows if r["id"] in allowed]
        return rows

    def display_row(self, row):
        values = super().display_row(row)
        values[3] = "🟢 Đang mở" if self.app.shop_is_open(row["id"]) \
            else "Đã đóng"
        return values

    def build_toolbar(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Button(bar, text="Mở shop trong app",
                   command=self.open_in_app).pack(side="left")
        ttk.Button(bar, text="Mở tất cả shop đang hoạt động",
                   command=self.open_all_active).pack(side="left", padx=6)
        ttk.Button(bar, text="Đóng cửa sổ shop",
                   command=self.close_window).pack(side="left")
        ttk.Button(bar, text="Xóa hồ sơ đăng nhập shop này",
                   command=self.delete_profile).pack(side="left", padx=6)
        ttk.Label(self, text="Mỗi shop mở một cửa sổ riêng trong app với hồ "
                             "sơ đăng nhập riêng trên máy của bạn — đăng nhập "
                             "một lần, lần sau mở là vào thẳng. Bạn tự đăng "
                             "nhập trên trang chính thức của sàn; app không "
                             "đọc/lưu mật khẩu, cookie chỉ nằm trong thư mục "
                             "hồ sơ của shop đó. Proxy theo shop mặc định tắt; "
                             "khi bật, app truyền host:port cho WebView2 của "
                             "cửa sổ shop đó (không lưu mật khẩu proxy) — "
                             "hiệu quả thực tế phụ thuộc WebView2 trên máy.",
                  wraplength=1080).pack(anchor="w", pady=(0, 8))

    def build_actions(self, buttons):
        ttk.Button(buttons, text="Mở Seller Centre bằng trình duyệt ngoài",
                   command=self.open_centre).pack(side="left", padx=6)

    def open_centre(self):
        url = self.vars["link_seller_centre"].get().strip()
        if not url:
            url = logic.SELLER_CENTRE_URLS.get(self.vars["san"].get(), "")
        if url:
            open_url(url)
        else:
            messagebox.showinfo("Chưa có link",
                                "Hãy nhập link Seller Centre của shop.")

    def _require_shop(self):
        row = self.selected_row()
        if not row:
            messagebox.showinfo("Chưa chọn shop",
                                "Hãy chọn một shop trong danh sách trước.")
        return row

    def open_in_app(self):
        row = self._require_shop()
        if row:
            self.app.open_shop_window(row)

    def open_all_active(self):
        shops = [s for s in self.db.list_all("shops", "id ASC")
                 if s.get("trang_thai") == "Đang hoạt động"]
        if not shops:
            messagebox.showinfo("Chưa có shop",
                                "Chưa có shop nào đang hoạt động.")
            return
        for shop in shops:
            self.app.open_shop_window(shop, quiet=True)
        self.refresh()

    def close_window(self):
        row = self._require_shop()
        if row and not self.app.close_shop_window(row["id"]):
            messagebox.showinfo("Chưa mở",
                                "Cửa sổ của shop này chưa được mở.")

    def delete_profile(self):
        row = self._require_shop()
        if not row:
            return
        if self.app.shop_is_open(row["id"]):
            messagebox.showwarning(
                "Cửa sổ đang mở",
                "Hãy đóng cửa sổ của shop này trước khi xóa hồ sơ "
                "đăng nhập.")
            return
        if not messagebox.askyesno(
                "Xóa hồ sơ đăng nhập?",
                f"Xóa hồ sơ đăng nhập của shop '{row['ten_shop']}'?\n"
                "Lần mở sau bạn sẽ phải đăng nhập lại. Dữ liệu quản lý "
                "trong app không bị ảnh hưởng."):
            return
        try:
            shop_browser.delete_shop_profile(row["id"])
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Không xóa được", str(exc))
            return
        messagebox.showinfo("Đã xóa",
                            "Đã xóa hồ sơ đăng nhập của shop.")


class ProductsTab(CrudTab):
    table = "products"
    columns = [("ten", "Tên sản phẩm", 260), ("sku", "SKU", 100),
               ("gia", "Giá", 100), ("ton_kho", "Tồn kho", 70),
               ("san", "Sàn", 100), ("ten_shop", "Shop", 150),
               ("trang_thai", "Trạng thái", 100)]
    fields = [
        ("ten", "Tên sản phẩm *", "entry", None),
        ("sku", "SKU", "entry", None),
        ("gia", "Giá (đ)", "entry", None),
        ("ton_kho", "Tồn kho", "entry", None),
        ("san", "Sàn", "combo", logic.PLATFORMS),
        ("ten_shop", "Tên shop", "entry", None),
        ("link", "Link sản phẩm", "entry", None),
        ("anh_url", "URL ảnh", "entry", None),
        ("trang_thai", "Trạng thái", "combo", logic.PRODUCT_STATUSES),
        ("nganh_hang", "Ngành hàng", "entry", None),
        ("video_url", "Link video", "entry", None),
        ("sizechart", "Sizechart", "entry", None),
        ("gia_von", "Giá vốn (đ)", "entry", None),
        ("nguon_anh", "Nguồn ảnh + ngày cấp quyền", "entry", None),
        ("ghi_chu", "Ghi chú / Mô tả", "text", None),
    ]

    def build_toolbar(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="Tìm:").pack(side="left")
        self.search_var = tk.StringVar()
        entry = ttk.Entry(bar, textvariable=self.search_var, width=30)
        entry.pack(side="left", padx=4)
        entry.bind("<Return>", lambda _e: self.refresh())
        ttk.Label(bar, text="Sàn:").pack(side="left")
        self.filter_var = tk.StringVar(value="Tất cả")
        ttk.Combobox(bar, textvariable=self.filter_var, width=14,
                     values=["Tất cả"] + logic.PLATFORMS).pack(
                         side="left", padx=4)
        ttk.Button(bar, text="Tìm / Lọc", command=self.refresh).pack(
            side="left")
        self.build_extra_actions()

    def rows(self):
        return self.db.search_products(self.search_var.get().strip(),
                                       self.filter_var.get())

    def display_row(self, row):
        values = super().display_row(row)
        values[2] = logic.format_money(row.get("gia"))
        return values

    def validate(self, data):
        return [] if data["ten"] else ["Hãy nhập tên sản phẩm."]

    def collect(self):
        data = super().collect()
        data["gia"] = logic.parse_money(data["gia"])
        data["gia_von"] = logic.parse_money(data.get("gia_von"))
        try:
            data["ton_kho"] = int(float(data["ton_kho"] or 0))
        except ValueError:
            data["ton_kho"] = 0
        return data

    def build_actions(self, buttons):
        ttk.Button(buttons, text="Nhân bản sang sàn/shop khác (bản nháp)",
                   command=self.duplicate).pack(side="left", padx=6)
        ttk.Button(buttons, text="Xuất CSV",
                   command=self.export_csv).pack(side="left")
        ttk.Button(buttons, text="Nhập CSV",
                   command=self.import_csv).pack(side="left", padx=6)
        ttk.Button(buttons, text="Mở link sản phẩm",
                   command=lambda: open_url(
                       self.vars["link"].get().strip())).pack(side="left")

    def build_extra_actions(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Button(bar, text="Nhân bản hàng loạt đã chọn…",
                   command=self.bulk_duplicate).pack(side="left")
        ttk.Button(bar, text="Xuất CSV đăng hàng loạt theo sàn…",
                   command=self.export_platform_csv).pack(side="left", padx=6)
        ttk.Button(bar, text="Nhập CSV từ sàn…",
                   command=self.import_platform_csv).pack(side="left")
        ttk.Button(bar, text="Phiên bản kho của sản phẩm…",
                   command=self.product_versions).pack(side="left", padx=6)
        ttk.Button(bar, text="Đồng bộ tồn kho theo SKU…",
                   command=self.inventory_sync).pack(side="left")
        ttk.Button(bar, text="AI soạn bài đăng…",
                   command=self.ai_listing).pack(side="left", padx=6)
        ttk.Button(bar, text="Bộ nội dung để dán…",
                   command=self.paste_kit).pack(side="left")

    def _selected_product(self):
        row = self.selected_row()
        if not row:
            messagebox.showinfo("Chưa chọn sản phẩm",
                                "Hãy chọn một sản phẩm trong bảng.")
        return row

    def ai_listing(self):
        product = self._selected_product()
        if not product:
            return
        dialog = tk.Toplevel(self)
        dialog.title("AI soạn bài đăng")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        ttk.Label(dialog, text="Ghi chú thêm cho bài đăng (thông số, "
                               "điểm nổi bật thật của sản phẩm):",
                  wraplength=520).pack(anchor="w", padx=10, pady=8)
        notes = tk.Text(dialog, width=64, height=5, wrap="word")
        notes.pack(fill="x", padx=10)
        row = ttk.Frame(dialog)
        row.pack(fill="x", padx=10, pady=8)
        ttk.Label(row, text="Sàn đích:").pack(side="left")
        platform_var = tk.StringVar(value=product.get("san") or "Shopee")
        ttk.Combobox(row, textvariable=platform_var,
                     values=logic.PLATFORMS, state="readonly",
                     width=16).pack(side="left", padx=6)
        ttk.Label(row, text="Biên lãi mục tiêu %:").pack(side="left")
        margin_var = tk.StringVar(value="30")
        ttk.Entry(row, textvariable=margin_var, width=8).pack(
            side="left", padx=6)

        def confirm():
            try:
                margin = float(margin_var.get() or 30) / 100
            except ValueError:
                margin = 0.3
            note_text = notes.get("1.0", "end-1c").strip()
            draft = ai_assist.build_listing_draft(
                product, notes=note_text, platform=platform_var.get(),
                target_margin=margin)
            self._last_draft = draft
            dialog.destroy()
            show_listing_dialog(self, self.app, product, draft,
                                notes=note_text)
        ttk.Button(dialog, text="Soạn bài (quy tắc, AI tinh chỉnh sau)",
                   command=confirm).pack(pady=10)

    def paste_kit(self):
        product = self._selected_product()
        if not product:
            return
        draft = getattr(self, "_last_draft", None) or \
            ai_assist.build_listing_draft(product)
        show_paste_kit(self, draft)

    def _target_shop_dialog(self, title):
        dialog = tk.Toplevel(self)
        dialog.title(title)
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        ttk.Label(dialog, text="Sàn đích:").grid(
            row=0, column=0, sticky="w", padx=8, pady=6)
        platform_var = tk.StringVar(value="TikTok Shop")
        ttk.Combobox(dialog, textvariable=platform_var,
                     values=logic.PLATFORMS, width=24).grid(
                         row=0, column=1, padx=8, pady=6)
        shops = self.db.list_all("shops", "id ASC")
        labels = ["(không gắn shop)"] + [
            f"{s['id']} - {s['ten_shop']} ({s['san']})" for s in shops]
        ttk.Label(dialog, text="Shop đích:").grid(
            row=1, column=0, sticky="w", padx=8, pady=6)
        shop_var = tk.StringVar(value=labels[0])
        ttk.Combobox(dialog, textvariable=shop_var, values=labels,
                     width=36).grid(row=1, column=1, padx=8, pady=6)
        return dialog, platform_var, shop_var

    @staticmethod
    def _parse_shop_label(label):
        if " - " in label:
            return int(label.split(" - ")[0])
        return None

    def bulk_duplicate(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo(
                "Chưa chọn sản phẩm",
                "Giữ Ctrl chọn nhiều sản phẩm của bạn cần nhân bản.")
            return
        dialog, platform_var, shop_var = self._target_shop_dialog(
            "Nhân bản hàng loạt thành bản nháp")
        ttk.Label(dialog, text=f"Sẽ tạo {len(sel)} bản nháp trong kho của "
                               "bạn, tên được gợi ý biến thể để tránh "
                               "trùng lặp. Bạn tự kiểm tra và tự đăng trên "
                               "Seller Centre chính thức.",
                  wraplength=380).grid(row=2, column=0, columnspan=2,
                                       padx=8, pady=6)

        def confirm():
            shop_id = self._parse_shop_label(shop_var.get())
            shop = self.db.get("shops", shop_id) if shop_id else None
            created = self.db.bulk_duplicate_products(
                [int(i) for i in sel], platform_var.get(),
                shop["ten_shop"] if shop else "", shop_id)
            dialog.destroy()
            self.refresh()
            self.app.refresh_dashboard()
            messagebox.showinfo(
                "Đã nhân bản", f"Đã tạo {len(created)} bản nháp.")
        ttk.Button(dialog, text="Tạo bản nháp", command=confirm).grid(
            row=3, column=1, sticky="e", padx=8, pady=8)

    def export_platform_csv(self):
        sel = self.tree.selection()
        products = [self.db.get("products", int(i)) for i in sel] \
            if sel else self.rows()
        if not products:
            messagebox.showinfo("Chưa có sản phẩm",
                                "Kho chưa có sản phẩm để xuất.")
            return
        dialog = tk.Toplevel(self)
        dialog.title("Xuất CSV đăng hàng loạt")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        ttk.Label(dialog, text="Sàn:").grid(row=0, column=0, padx=8, pady=6)
        platform_var = tk.StringVar(value="Shopee")
        ttk.Combobox(dialog, textvariable=platform_var,
                     values=list(logic.PLATFORM_CSV_FIELDS),
                     width=24).grid(row=0, column=1, padx=8, pady=6)
        ttk.Label(dialog, text="File mẫu chung để điền/đối chiếu — kiểm "
                               "tra lại mẫu đăng hàng loạt chính thức "
                               "hiện hành của sàn trước khi nạp.",
                  wraplength=360).grid(row=1, column=0, columnspan=2,
                                       padx=8, pady=6)

        def confirm():
            platform = platform_var.get()
            path = filedialog.asksaveasfilename(
                title="Lưu CSV đăng hàng loạt", defaultextension=".csv",
                filetypes=[("CSV", "*.csv")],
                initialfile=f"dang-hang-loat-{platform}.csv")
            if not path:
                return
            Path(path).write_text(
                "\ufeff" + logic.platform_products_csv(products, platform),
                encoding="utf-8")
            dialog.destroy()
            messagebox.showinfo(
                "Đã xuất", f"Đã xuất {len(products)} sản phẩm:\n{path}")
        ttk.Button(dialog, text="Xuất CSV", command=confirm).grid(
            row=2, column=1, sticky="e", padx=8, pady=8)

    def import_platform_csv(self):
        path = filedialog.askopenfilename(
            title="Nhập CSV xuất ra từ sàn",
            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        platform = self.filter_var.get()
        if platform == "Tất cả":
            platform = "Shopee"
        rows = logic.products_from_platform_csv(
            Path(path).read_text(encoding="utf-8-sig"), platform)
        for row in rows:
            self.db.insert("products", row)
        self.refresh()
        self.app.refresh_dashboard()
        messagebox.showinfo(
            "Đã nhập", f"Đã nhập {len(rows)} sản phẩm dạng bản nháp "
                       f"({platform}). Kiểm tra lại trước khi đăng.")

    def product_versions(self):
        row = self.selected_row()
        if not row:
            messagebox.showinfo("Chưa chọn sản phẩm",
                                "Hãy chọn sản phẩm cần phiên bản kho.")
            return
        dialog = tk.Toplevel(self)
        dialog.title(f"Phiên bản kho — {row['ten']}")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        tree = ttk.Treeview(
            dialog, columns=("ten_pb", "ten", "gia"),
            show="headings", height=6)
        for key, title, width in [("ten_pb", "Phiên bản", 150),
                                  ("ten", "Tên dùng cho shop", 280),
                                  ("gia", "Giá", 100)]:
            tree.heading(key, text=title)
            tree.column(key, width=width)
        tree.pack(fill="x", padx=8, pady=8)
        vars_ = {}
        for label, key in [("Tên phiên bản *", "ten_phien_ban"),
                           ("Tên sản phẩm", "ten"), ("Mô tả", "mo_ta"),
                           ("Giá (đ)", "gia"), ("URL ảnh", "anh_url")]:
            frame = ttk.Frame(dialog)
            frame.pack(fill="x", padx=8, pady=2)
            ttk.Label(frame, text=label, width=18).pack(side="left")
            var = tk.StringVar()
            vars_[key] = var
            ttk.Entry(frame, textvariable=var).pack(
                side="left", fill="x", expand=True)

        def reload_versions():
            tree.delete(*tree.get_children())
            for v in self.db.product_versions_of(row["id"]):
                tree.insert("", "end", iid=str(v["id"]),
                            values=(v["ten_phien_ban"], v["ten"],
                                    logic.format_money(v["gia"])))

        def save_version():
            data = {k: v.get().strip() for k, v in vars_.items()}
            if not data["ten_phien_ban"]:
                messagebox.showwarning("Thiếu tên",
                                       "Hãy đặt tên phiên bản.")
                return
            data["product_id"] = row["id"]
            data["gia"] = logic.parse_money(data["gia"])
            self.db.insert("product_versions", data)
            reload_versions()

        def duplicate_with_version():
            sel = tree.selection()
            if not sel:
                messagebox.showinfo("Chưa chọn phiên bản",
                                    "Hãy chọn một phiên bản.")
                return
            version_id = int(sel[0])
            dialog.destroy()
            target, platform_var, shop_var = self._target_shop_dialog(
                "Nhân bản theo phiên bản kho")

            def confirm():
                shop_id = self._parse_shop_label(shop_var.get())
                shop = self.db.get("shops", shop_id) if shop_id else None
                self.db.bulk_duplicate_products(
                    [row["id"]], platform_var.get(),
                    shop["ten_shop"] if shop else "", shop_id,
                    version_id=version_id)
                target.destroy()
                self.refresh()
                messagebox.showinfo("Đã nhân bản",
                                    "Đã tạo bản nháp theo phiên bản.")
            ttk.Button(target, text="Tạo bản nháp", command=confirm).grid(
                row=3, column=1, sticky="e", padx=8, pady=8)

        btns = ttk.Frame(dialog)
        btns.pack(fill="x", padx=8, pady=8)
        ttk.Button(btns, text="Lưu phiên bản mới",
                   command=save_version).pack(side="left")
        ttk.Button(btns, text="Nhân bản theo phiên bản đã chọn…",
                   command=duplicate_with_version).pack(side="left", padx=6)
        reload_versions()

    def inventory_sync(self):
        groups = logic.inventory_by_sku(self.db.list_all("products"))
        dialog = tk.Toplevel(self)
        dialog.title("Đồng bộ tồn kho thủ công theo SKU")
        dialog.transient(self.winfo_toplevel())
        text = tk.Text(dialog, width=96, height=24, wrap="word")
        text.pack(fill="both", expand=True, padx=8, pady=8)
        lines = []
        for group in groups:
            flag = "⚠ LỆCH TỒN KHO" if group["lech"] else "khớp"
            lines.append(f"SKU {group['sku']} — {group['ten']} — "
                         f"tổng {group['tong_ton']} ({flag})")
            for p in group["shops"]:
                lines.append(
                    f"    {p.get('san')} / {p.get('ten_shop')} — "
                    f"tồn {p.get('ton_kho')} — {p.get('link') or ''}")
        text.insert("1.0", "\n".join(lines) if lines else
                    "Chưa có sản phẩm nào có SKU để đối chiếu.")
        ttk.Label(dialog, text="App chỉ đối chiếu số bạn đã ghi; sửa tồn "
                               "kho thật trên Seller Centre của từng shop "
                               "(tab Gian hàng → Mở shop trong app).",
                  wraplength=640).pack(anchor="w", padx=8, pady=(0, 8))

    def duplicate(self):
        row = self.selected_row()
        if not row:
            messagebox.showinfo("Chưa chọn",
                                "Hãy chọn sản phẩm của bạn cần nhân bản.")
            return
        dialog = tk.Toplevel(self)
        dialog.title("Nhân bản thành bản nháp")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        ttk.Label(dialog, text="Sàn đích:").grid(row=0, column=0,
                                                 sticky="w", padx=8, pady=6)
        platform_var = tk.StringVar(value="TikTok Shop")
        ttk.Combobox(dialog, textvariable=platform_var,
                     values=logic.PLATFORMS, width=24).grid(
                         row=0, column=1, padx=8, pady=6)
        shops = self.db.list_all("shops", "id ASC")
        shop_labels = ["(không gắn shop)"] + [
            f"{s['id']} - {s['ten_shop']} ({s['san']})" for s in shops]
        ttk.Label(dialog, text="Shop đích:").grid(row=1, column=0,
                                                  sticky="w", padx=8, pady=6)
        shop_var = tk.StringVar(value=shop_labels[0])
        ttk.Combobox(dialog, textvariable=shop_var, values=shop_labels,
                     width=34).grid(row=1, column=1, padx=8, pady=6)
        ttk.Label(dialog, text="Bản sao là BẢN NHÁP trong kho của bạn; "
                               "bạn tự chỉnh sửa và tự đăng trên Seller "
                               "Centre chính thức.",
                  wraplength=360).grid(row=2, column=0, columnspan=2,
                                       padx=8, pady=6)

        def confirm():
            label = shop_var.get()
            shop_id, shop_name = None, ""
            if " - " in label:
                shop_id = int(label.split(" - ")[0])
                shop = self.db.get("shops", shop_id)
                shop_name = shop["ten_shop"] if shop else ""
            self.db.duplicate_product(row["id"], platform_var.get(),
                                      shop_name, shop_id)
            dialog.destroy()
            self.refresh()
            self.app.refresh_dashboard()
            messagebox.showinfo("Đã nhân bản",
                                "Đã tạo bản nháp ở sàn/shop đích.")
        ttk.Button(dialog, text="Tạo bản nháp", command=confirm).grid(
            row=3, column=1, sticky="e", padx=8, pady=8)

    def export_csv(self):
        path = filedialog.asksaveasfilename(
            title="Xuất sản phẩm CSV", defaultextension=".csv",
            filetypes=[("CSV", "*.csv")], initialfile="san-pham.csv")
        if path:
            Path(path).write_text("\ufeff" + self.db.export_products_csv(),
                                  encoding="utf-8")
            messagebox.showinfo("Đã xuất", f"Đã xuất CSV:\n{path}")

    def import_csv(self):
        path = filedialog.askopenfilename(
            title="Nhập sản phẩm CSV", filetypes=[("CSV", "*.csv")])
        if path:
            count = self.db.import_products_csv(
                Path(path).read_text(encoding="utf-8-sig"))
            self.refresh()
            self.app.refresh_dashboard()
            messagebox.showinfo("Đã nhập", f"Đã nhập {count} sản phẩm.")


class BumpTab(CrudTab):
    table = "bump_schedules"
    columns = [("ten_nhom", "Nhóm đẩy", 180), ("san", "Sàn", 100),
               ("ten_shop", "Shop", 150), ("next_at", "Lần đẩy kế tiếp", 150),
               ("trang_thai", "Trạng thái", 100)]
    fields = [
        ("ten_nhom", "Tên nhóm *", "entry", None),
        ("shop_label", "Shop", "combo", ["(chưa gắn shop)"]),
        ("next_at", "Giờ đẩy kế tiếp", "entry", None),
        ("trang_thai", "Trạng thái", "combo", logic.BUMP_STATUSES),
        ("ghi_chu", "Ghi chú", "text", None),
    ]

    def build_extra(self, form, row):
        ttk.Label(form, text=f"Sản phẩm (chọn tối đa "
                             f"{logic.BUMP_MAX_PRODUCTS}, giữ Ctrl):").grid(
            row=row, column=0, sticky="nw", pady=2)
        self.product_list = tk.Listbox(form, selectmode="multiple",
                                       height=7, width=34,
                                       exportselection=False)
        self.product_list.grid(row=row, column=1, sticky="ew", pady=2)
        ttk.Label(form, text="Giờ nhập dạng 2026-12-28 21:30. "
                             "Chu kỳ đẩy: 4 giờ.",
                  wraplength=260).grid(row=row + 1, column=1, sticky="w")

    def refresh(self):
        super().refresh()
        shops = self.db.list_all("shops", "id ASC")
        self.shop_labels = ["(chưa gắn shop)"] + [
            f"{s['id']} - {s['ten_shop']} ({s['san']})" for s in shops]
        # Cập nhật danh sách shop trong combobox của biểu mẫu.
        for child in self.form.winfo_children():
            if isinstance(child, ttk.Combobox) and \
                    str(child.cget("textvariable")) == \
                    str(self.vars["shop_label"]):
                child.configure(values=self.shop_labels)
        self.products = self.db.list_all("products", "id ASC")
        self.product_list.delete(0, "end")
        for p in self.products:
            self.product_list.insert(
                "end", f"{p['id']} - {p['ten']} ({p['san']})")

    def display_row(self, row):
        values = super().display_row(row)
        values[3] = logic.format_datetime(row.get("next_at"))
        if logic.is_due(row.get("next_at"), status=row.get("trang_thai")):
            values[4] = "⏰ Tới hạn đẩy"
        return values

    def load_row(self, row):
        super().load_row(row)
        if row.get("shop_id"):
            shop = self.db.get("shops", row["shop_id"])
            if shop:
                self.vars["shop_label"].set(
                    f"{shop['id']} - {shop['ten_shop']} ({shop['san']})")
        self.vars["next_at"].set(
            (row.get("next_at") or "")[:16])
        try:
            ids = json.loads(row.get("product_ids") or "[]")
        except json.JSONDecodeError:
            ids = []
        self.product_list.selection_clear(0, "end")
        for idx, p in enumerate(self.products):
            if p["id"] in ids:
                self.product_list.selection_set(idx)

    def clear_form(self):
        super().clear_form()
        self.product_list.selection_clear(0, "end")
        self.vars["next_at"].set(datetime.now().strftime("%Y-%m-%d %H:%M"))

    def collect(self):
        data = super().collect()
        label = data.pop("shop_label", "")
        shop_id, shop_name, platform = None, "", "Shopee"
        if " - " in label:
            shop_id = int(label.split(" - ")[0])
            shop = self.db.get("shops", shop_id)
            if shop:
                shop_name, platform = shop["ten_shop"], shop["san"]
        product_ids = [self.products[i]["id"]
                       for i in self.product_list.curselection()]
        data.update({
            "shop_id": shop_id, "ten_shop": shop_name, "san": platform,
            "product_ids": json.dumps(product_ids),
            "cycle_hours": logic.BUMP_CYCLE_HOURS,
            "next_at": logic.to_iso(data["next_at"]) if data["next_at"]
                       else logic.to_iso(datetime.now()),
        })
        return data

    def validate(self, data):
        errors = []
        if not data["ten_nhom"]:
            errors.append("Hãy nhập tên nhóm đẩy.")
        errors += logic.validate_bump_group(
            json.loads(data["product_ids"]))
        return errors

    def build_actions(self, buttons):
        ttk.Button(buttons, text="Mở Kênh Người Bán để đẩy",
                   command=self.open_centre).pack(side="left", padx=6)
        ttk.Button(buttons, text="Đã đẩy → hẹn +4 giờ",
                   command=self.mark_done).pack(side="left")
        ttk.Button(buttons, text="Bỏ qua lượt này",
                   command=self.skip).pack(side="left", padx=6)
        ttk.Button(buttons, text="AI gợi ý lịch đẩy…",
                   command=self.ai_bump_suggest).pack(side="left")
        ttk.Button(buttons, text="Mở shop để đẩy…",
                   command=self.open_shop_to_bump).pack(side="left", padx=6)

    def open_centre(self):
        row = self.selected_row()
        url = ""
        if row and row.get("shop_id"):
            shop = self.db.get("shops", row["shop_id"])
            if shop:
                url = shop.get("link_seller_centre") or ""
        if not url:
            platform = row.get("san") if row else "Shopee"
            url = logic.SELLER_CENTRE_URLS.get(platform, "")
        open_url(url)

    def mark_done(self):
        row = self.selected_row()
        if not row:
            messagebox.showinfo("Chưa chọn", "Hãy chọn lịch đẩy.")
            return
        next_at = self.db.mark_bumped(row["id"])
        self.refresh()
        self.app.refresh_dashboard()
        messagebox.showinfo(
            "Đã ghi nhận",
            f"Đã đẩy lúc {logic.format_datetime(datetime.now())}.\n"
            f"Lần đẩy kế tiếp: {logic.format_datetime(next_at)}.")

    def skip(self):
        row = self.selected_row()
        if row:
            self.db.update(self.table, row["id"], {"trang_thai": "Bỏ qua"})
            self.refresh()
            self.app.refresh_dashboard()

    def _form_shop(self):
        label = self.vars["shop_label"].get()
        if " - " in label:
            return self.db.get("shops", int(label.split(" - ")[0]))
        return None

    def ai_bump_suggest(self):
        shop = self._form_shop()
        products = self.db.list_all("products", "id ASC")
        allowed = self.app.allowed_shop_ids()
        if allowed is not None:
            products = [p for p in products
                        if p.get("shop_id") in allowed
                        or p.get("shop_id") is None]
        result = ai_assist.propose_bump_groups(
            products, self.db.list_all("orders"),
            self.db.list_all("bump_schedules"), shop=shop)
        if not result["groups"]:
            messagebox.showinfo(
                "Chưa gợi ý được",
                "Chưa có sản phẩm còn tồn kho để đẩy. Bổ sung kho sản "
                "phẩm (tồn kho > 0) rồi thử lại.")
            return
        state = {"result": result}
        dialog = tk.Toplevel(self)
        dialog.title("AI gợi ý lịch đẩy sản phẩm")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        source_var = tk.StringVar()
        ttk.Label(dialog, textvariable=source_var, wraplength=760,
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10,
                                                      pady=8)
        text = tk.Text(dialog, width=96, height=20, wrap="word")
        text.pack(fill="both", expand=True, padx=10)

        def render():
            current = state["result"]
            source_var.set(
                "Nguồn gợi ý: " + current.get("source", "")
                + " · Nhóm tối đa 5 SP, cách nhau ≥4 giờ. App không tự "
                  "đẩy — bạn mở shop bấm đẩy, xong bấm 'Đã đẩy'.")
            lines = []
            if current.get("explanation"):
                lines += [current["explanation"], ""]
            for group in current["groups"]:
                lines.append(
                    f"{group['ten_nhom']} — "
                    f"{logic.format_datetime(group['next_at'])}")
                for item in group["products"]:
                    lines.append(
                        f"  • {item['ten']} (điểm {item['score']:.0f}): "
                        + "; ".join(item["reasons"]))
                if group.get("reason"):
                    lines.append("  Lý do nhóm: " + group["reason"])
                lines.append("")
            text.delete("1.0", "end")
            text.insert("1.0", "\n".join(lines))

        def refine():
            store, key = groq_key_or_none()
            if not key:
                if messagebox.askyesno(
                        "Chưa có khóa Groq",
                        "Bản hiện tại là " + ai_assist.SOURCE_RULE
                        + ".\nMở Cài đặt (tab Sao lưu) để dán khóa?"):
                    dialog.destroy()
                    self.app.show_tab("Sao lưu")
                return
            run_groq_async(
                dialog,
                lambda: ai_assist.groq_rerank_bump(
                    key, state["result"],
                    shop_name=shop["ten_shop"] if shop else "",
                    model=store.load_model()),
                lambda res: (state.update(result=res), render()),
                status_var=source_var)

        def apply_groups():
            created = []
            for group in state["result"]["groups"]:
                created.append(self.db.create_bump_schedule(
                    group["ten_nhom"], group["product_ids"], shop=shop,
                    next_at=group["next_at"],
                    ghi_chu=group.get("reason", "")))
            dialog.destroy()
            self.refresh()
            self.app.refresh_dashboard()
            messagebox.showinfo(
                "Đã áp dụng gợi ý",
                f"Đã tạo {len(created)} lịch đẩy. Mục Việc cần làm sẽ "
                "nhắc khi tới giờ; mở shop bấm đẩy rồi bấm 'Đã đẩy'.")

        def open_shop():
            group = state["result"]["groups"][0]
            checklist = ai_assist.bump_checklist(group, shop)
            if shop:
                self.app.open_shop_window(shop)
            else:
                open_url(logic.SELLER_CENTRE_URLS.get("Shopee", ""))
            copy_text(dialog, checklist, "Checklist đẩy sản phẩm")

        btns = ttk.Frame(dialog)
        btns.pack(pady=10)
        for label, cmd in [("Nhờ AI Groq xếp lại", refine),
                           ("Áp dụng gợi ý", apply_groups),
                           ("Mở shop để đẩy + sao chép checklist",
                            open_shop)]:
            ttk.Button(btns, text=label, command=cmd).pack(side="left",
                                                           padx=4)
        render()

    def open_shop_to_bump(self):
        row = self.selected_row()
        if not row:
            messagebox.showinfo("Chưa chọn lịch đẩy",
                                "Hãy chọn một lịch đẩy trong bảng.")
            return
        shop = self.db.get("shops", row["shop_id"]) \
            if row.get("shop_id") else None
        try:
            ids = json.loads(row.get("product_ids") or "[]")
        except json.JSONDecodeError:
            ids = []
        group = {"ten_nhom": row.get("ten_nhom", ""),
                 "next_at": row.get("next_at", ""),
                 "products": [{"ten": (self.db.get("products", pid)
                                       or {}).get("ten", f"SP {pid}")}
                              for pid in ids]}
        if shop:
            self.app.open_shop_window(shop)
        else:
            self.open_centre()
        copy_text(self, ai_assist.bump_checklist(group, shop),
                  "Checklist đẩy sản phẩm")


class FlashCampaignTab(ttk.Frame):
    """Màn hình chiến dịch Flash Sale theo shop.

    Bố cục chức năng: chọn shop -> chiến dịch của shop, thanh chỉnh sửa
    hàng loạt (% Giảm / Số Lượng / Giới Hạn Đặt Hàng), tab Sản Phẩm |
    Thiết Lập FlashSale. App chỉ lập kế hoạch/lưu cục bộ/nhắc việc;
    tạo Flash Sale thật do người dùng bấm trên Seller Centre chính thức
    (nút "Lưu & Mở Seller Centre để tạo" + checklist thông số).
    """

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app
        self.db = app.db
        self.checked = set()
        self.items = []

        head = ttk.Frame(self)
        head.pack(fill="x", pady=(0, 6))
        ttk.Label(head, text="Shop:", font=("Segoe UI", 10, "bold")).pack(
            side="left")
        self.shop_var = tk.StringVar()
        self.shop_combo = ttk.Combobox(head, textvariable=self.shop_var,
                                       width=36, state="readonly")
        self.shop_combo.pack(side="left", padx=6)
        self.shop_combo.bind("<<ComboboxSelected>>",
                             lambda _e: self._on_shop_change())
        ttk.Label(head, text="Chiến dịch:").pack(side="left")
        self.campaign_var = tk.StringVar()
        self.campaign_combo = ttk.Combobox(
            head, textvariable=self.campaign_var, width=34,
            state="readonly")
        self.campaign_combo.pack(side="left", padx=6)
        self.campaign_combo.bind("<<ComboboxSelected>>",
                                 lambda _e: self.refresh())
        ttk.Button(head, text="＋ Chiến dịch mới",
                   command=self.new_campaign).pack(side="left", padx=4)
        ttk.Button(head, text="Nhân bản chiến dịch…",
                   command=self.duplicate_campaign).pack(side="left")
        self.status_var = tk.StringVar(value="Trạng thái: —")
        ttk.Label(head, textvariable=self.status_var,
                  font=("Segoe UI", 10, "bold"),
                  foreground="#b45309").pack(side="right")

        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=(0, 6))
        ttk.Button(actions, text="Thêm Sản Phẩm",
                   command=self.add_products).pack(side="left")
        ttk.Button(actions, text="Tải Lại Thông Tin Chiến Dịch",
                   command=self.refresh).pack(side="left", padx=6)
        ttk.Button(actions, text="Xóa chiến dịch",
                   command=self.delete_campaign).pack(side="left")
        ttk.Button(actions, text="AI gợi ý thông số…",
                   command=self.ai_suggest_flash).pack(side="left", padx=6)
        ttk.Label(actions, text="Sàn biên lãi %:").pack(side="left")
        self.margin_floor_var = tk.StringVar(value="5")
        ttk.Entry(actions, textvariable=self.margin_floor_var,
                  width=6).pack(side="left", padx=4)
        ttk.Label(actions, text="Dùng tối đa % tồn kho:").pack(side="left")
        self.stock_share_var = tk.StringVar(value="50")
        ttk.Entry(actions, textvariable=self.stock_share_var,
                  width=6).pack(side="left", padx=4)
        ttk.Button(actions, text="Lưu & Mở Seller Centre để tạo",
                   command=self.save_and_open).pack(side="right")

        bulk = ttk.LabelFrame(self, text="Chỉnh Sửa Hàng Loạt", padding=8)
        bulk.pack(fill="x", pady=(0, 6))
        self.bulk_count_var = tk.StringVar(value="0 SP Đã Chọn")
        ttk.Label(bulk, textvariable=self.bulk_count_var,
                  font=("Segoe UI", 10, "bold")).grid(
                      row=0, column=0, padx=6)
        ttk.Label(bulk, text="Khuyến Mãi % Giảm").grid(row=0, column=1,
                                                       padx=6)
        self.bulk_pct_var = tk.StringVar()
        ttk.Entry(bulk, textvariable=self.bulk_pct_var, width=10).grid(
            row=1, column=1, padx=6, pady=4)
        ttk.Label(bulk, text="SL Sản Phẩm FlashSale").grid(row=0, column=2,
                                                           padx=6)
        self.bulk_qty_var = tk.StringVar()
        ttk.Entry(bulk, textvariable=self.bulk_qty_var, width=12).grid(
            row=1, column=2, padx=6, pady=4)
        ttk.Label(bulk, text="Giới Hạn Đặt Hàng (0 = Không Hạn Mức)").grid(
            row=0, column=3, padx=6)
        self.bulk_limit_var = tk.StringVar()
        ttk.Entry(bulk, textvariable=self.bulk_limit_var, width=16).grid(
            row=1, column=3, padx=6, pady=4)
        ttk.Button(bulk, text="Cập Nhật Hàng Loạt",
                   command=self.bulk_update).grid(row=1, column=4, padx=6)
        ttk.Button(bulk, text="Bật",
                   command=lambda: self.bulk_toggle(True)).grid(
                       row=1, column=5, padx=2)
        ttk.Button(bulk, text="Tắt",
                   command=lambda: self.bulk_toggle(False)).grid(
                       row=1, column=6, padx=2)
        ttk.Label(bulk, text="Để trống ô nào thì giữ nguyên giá trị đó. "
                             "Giá Flash Sale tự tính từ giá gốc và % giảm.",
                  foreground="#666666").grid(row=2, column=0, columnspan=7,
                                             sticky="w", padx=6)

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)
        products_page = ttk.Frame(self.notebook, padding=6)
        setup_page = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(products_page, text="Sản Phẩm")
        self.notebook.add(setup_page, text="Thiết Lập FlashSale")

        self.tree = ttk.Treeview(
            products_page,
            columns=("chon", "ten", "gia_goc", "pct", "gia_sale",
                     "so_luong", "gioi_han", "bat", "canh_bao"),
            show="headings", selectmode="browse")
        for key, title, width in [
                ("chon", "☑", 36), ("ten", "Sản phẩm", 280),
                ("gia_goc", "Giá gốc", 100), ("pct", "% giảm", 70),
                ("gia_sale", "Giá Flash Sale", 120),
                ("so_luong", "SL Flash Sale", 100),
                ("gioi_han", "Giới hạn/khách", 110),
                ("bat", "Bật/Tắt", 70), ("canh_bao", "Cảnh báo", 260)]:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width,
                             anchor="center" if key != "ten" else "w")
        scroll = ttk.Scrollbar(products_page, orient="vertical",
                               command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<Double-1>", lambda _e: self.edit_item())

        # ----- Thiết Lập FlashSale -----
        ttk.Label(setup_page, text="Khung giờ chạy (dạng 2026-12-28 21:30):",
                  font=("Segoe UI", 10, "bold")).grid(
                      row=0, column=0, sticky="w", pady=4)
        self.start_var, self.end_var = tk.StringVar(), tk.StringVar()
        ttk.Label(setup_page, text="Bắt đầu:").grid(row=1, column=0,
                                                    sticky="w", pady=4)
        ttk.Entry(setup_page, textvariable=self.start_var, width=22).grid(
            row=1, column=1, sticky="w", pady=4)
        ttk.Label(setup_page, text="Kết thúc:").grid(row=2, column=0,
                                                     sticky="w", pady=4)
        ttk.Entry(setup_page, textvariable=self.end_var, width=22).grid(
            row=2, column=1, sticky="w", pady=4)
        ttk.Label(setup_page, text="Lặp lại:").grid(row=3, column=0,
                                                    sticky="w", pady=4)
        self.repeat_var = tk.StringVar(value=logic.CAMPAIGN_REPEATS[0])
        ttk.Combobox(setup_page, textvariable=self.repeat_var,
                     values=logic.CAMPAIGN_REPEATS, state="readonly",
                     width=20).grid(row=3, column=1, sticky="w", pady=4)
        ttk.Label(setup_page, text="Trạng thái chiến dịch:").grid(
            row=4, column=0, sticky="w", pady=4)
        self.campaign_status_var = tk.StringVar(
            value=logic.CAMPAIGN_STATUSES[0])
        ttk.Combobox(setup_page, textvariable=self.campaign_status_var,
                     values=logic.CAMPAIGN_STATUSES, state="readonly",
                     width=20).grid(row=4, column=1, sticky="w", pady=4)
        setup_btns = ttk.Frame(setup_page)
        setup_btns.grid(row=5, column=0, columnspan=2, sticky="w", pady=10)
        ttk.Button(setup_btns, text="Lưu thiết lập",
                   command=self.save_setup).pack(side="left")
        ttk.Button(setup_btns, text="Nhân bản sang ngày khác/shop khác…",
                   command=self.duplicate_campaign).pack(side="left", padx=6)
        ttk.Label(setup_page, text="Chiến dịch lưu cục bộ trên máy; mục "
                                   "'Việc cần làm' sẽ nhắc trước giờ chạy. "
                                   "App không tự tạo Flash Sale trên sàn "
                                   "— bạn bấm tạo trên Seller Centre với "
                                   "checklist thông số app chuẩn bị.",
                  wraplength=720).grid(row=6, column=0, columnspan=2,
                                       sticky="w", pady=8)
        self.refresh()

    # ----- chọn shop/chiến dịch -----
    def _shops(self):
        shops = self.db.list_all("shops", "id ASC")
        allowed = self.app.allowed_shop_ids()
        if allowed is not None:
            shops = [s for s in shops if s["id"] in allowed]
        return shops

    def _parse_label_id(self, label):
        return int(label.split(" - ")[0]) if " - " in (label or "") else None

    def current_shop(self):
        shop_id = self._parse_label_id(self.shop_var.get())
        return self.db.get("shops", shop_id) if shop_id else None

    def current_campaign(self):
        campaign_id = self._parse_label_id(self.campaign_var.get())
        return self.db.get("flash_campaigns", campaign_id) \
            if campaign_id else None

    def _on_shop_change(self):
        self.campaign_var.set("")
        self.checked = set()
        self.refresh()

    def refresh(self):
        shops = self._shops()
        labels = [f"{s['id']} - {s['ten_shop']} ({s['san']})"
                  for s in shops]
        self.shop_combo.configure(values=labels)
        if labels and self.shop_var.get() not in labels:
            self.shop_var.set(labels[0])
        shop = self.current_shop()
        campaigns = self.db.campaigns_of_shop(shop["id"]) if shop else []
        campaign_labels = [f"{c['id']} - {c['ten']}" for c in campaigns]
        self.campaign_combo.configure(values=campaign_labels)
        if campaign_labels and \
                self.campaign_var.get() not in campaign_labels:
            self.campaign_var.set(campaign_labels[0])
        if not campaign_labels:
            self.campaign_var.set("")
        campaign = self.current_campaign()
        self.items = self.db.campaign_items(campaign["id"]) \
            if campaign else []
        self.checked &= {i["id"] for i in self.items}
        self.tree.delete(*self.tree.get_children())
        for item in self.items:
            product = self.db.get("products", item.get("product_id")) \
                if item.get("product_id") else None
            warnings = logic.validate_campaign_item(
                item, product.get("ton_kho") if product else None)
            limit = int(item.get("gioi_han_dat") or 0)
            self.tree.insert("", "end", iid=str(item["id"]), values=(
                "☑" if item["id"] in self.checked else "☐",
                item.get("ten_san_pham", ""),
                logic.format_money(item.get("gia_goc")),
                f"{float(item.get('phan_tram_giam') or 0):g}%",
                logic.format_money(item.get("gia_sale")),
                int(item.get("so_luong") or 0),
                limit if limit else "Không hạn mức",
                "Bật" if int(item.get("bat", 1)) else "Tắt",
                "⚠ " + "; ".join(warnings) if warnings else ""))
        self.bulk_count_var.set(f"{len(self.checked)} SP Đã Chọn")
        if campaign:
            self.status_var.set(
                "Trạng thái: " + logic.campaign_status_at(campaign))
            self.start_var.set((campaign.get("bat_dau") or "")[:16])
            self.end_var.set((campaign.get("ket_thuc") or "")[:16])
            self.repeat_var.set(campaign.get("lap_lai")
                                or logic.CAMPAIGN_REPEATS[0])
            self.campaign_status_var.set(
                campaign.get("trang_thai") or logic.CAMPAIGN_STATUSES[0])
        else:
            self.status_var.set("Trạng thái: chưa có chiến dịch")

    def _on_click(self, event):
        if self.tree.identify_column(event.x) != "#1":
            return
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        item_id = int(iid)
        if item_id in self.checked:
            self.checked.discard(item_id)
        else:
            self.checked.add(item_id)
        self.refresh()
        if self.tree.exists(iid):
            self.tree.selection_set(iid)

    # ----- chiến dịch -----
    def new_campaign(self):
        shop = self.current_shop()
        if not shop:
            messagebox.showinfo("Chưa có shop",
                                "Hãy thêm shop ở tab Gian hàng trước.")
            return
        dialog = tk.Toplevel(self)
        dialog.title("Chiến dịch Flash Sale mới")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        ttk.Label(dialog, text=f"Shop: {shop['ten_shop']} ({shop['san']})",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10,
                                                      pady=8)
        ttk.Label(dialog, text="Tên chiến dịch:").pack(anchor="w", padx=10)
        name_var = tk.StringVar(
            value=f"Flash Sale {shop['ten_shop']}")
        ttk.Entry(dialog, textvariable=name_var, width=44).pack(
            padx=10, pady=4)

        def confirm():
            name = name_var.get().strip()
            if not name:
                messagebox.showwarning("Thiếu tên",
                                       "Hãy đặt tên chiến dịch.")
                return
            campaign_id = self.db.insert("flash_campaigns", {
                "shop_id": shop["id"], "ten_shop": shop["ten_shop"],
                "san": shop["san"], "ten": name,
                "trang_thai": "Đang dừng", "lap_lai": "Không lặp"})
            dialog.destroy()
            self.campaign_var.set(f"{campaign_id} - {name}")
            self.refresh()
        ttk.Button(dialog, text="Tạo chiến dịch", command=confirm).pack(
            pady=10)

    def delete_campaign(self):
        campaign = self.current_campaign()
        if not campaign:
            messagebox.showinfo("Chưa chọn chiến dịch",
                                "Hãy chọn chiến dịch cần xóa.")
            return
        if messagebox.askyesno(
                "Xóa chiến dịch?",
                f"Xóa chiến dịch '{campaign['ten']}' và các sản phẩm "
                "trong đó?"):
            self.db.delete_campaign(campaign["id"])
            self.campaign_var.set("")
            self.checked = set()
            self.refresh()

    def duplicate_campaign(self):
        campaign = self.current_campaign()
        if not campaign:
            messagebox.showinfo("Chưa chọn chiến dịch",
                                "Hãy chọn chiến dịch cần nhân bản.")
            return
        shops = self._shops()
        dialog = tk.Toplevel(self)
        dialog.title("Nhân bản chiến dịch")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        ttk.Label(dialog, text="Dời ngày chạy (số ngày, 0 = giữ nguyên):"
                  ).grid(row=0, column=0, sticky="w", padx=8, pady=6)
        offset_var = tk.StringVar(value="1")
        ttk.Entry(dialog, textvariable=offset_var, width=10).grid(
            row=0, column=1, padx=8, pady=6)
        ttk.Label(dialog, text="Shop đích:").grid(
            row=1, column=0, sticky="w", padx=8, pady=6)
        labels = ["(giữ shop hiện tại)"] + [
            f"{s['id']} - {s['ten_shop']} ({s['san']})" for s in shops]
        target_var = tk.StringVar(value=labels[0])
        ttk.Combobox(dialog, textvariable=target_var, values=labels,
                     width=38).grid(row=1, column=1, padx=8, pady=6)

        def confirm():
            try:
                offset = int(offset_var.get() or 0)
            except ValueError:
                offset = 0
            new_id = self.db.duplicate_campaign(
                campaign["id"],
                target_shop_id=self._parse_label_id(target_var.get()),
                day_offset=offset)
            dialog.destroy()
            new_campaign = self.db.get("flash_campaigns", new_id)
            if new_campaign and new_campaign.get("shop_id") == \
                    (self.current_shop() or {}).get("id"):
                self.campaign_var.set(
                    f"{new_id} - {new_campaign['ten']}")
            self.refresh()
            messagebox.showinfo(
                "Đã nhân bản",
                "Đã tạo chiến dịch bản sao (kèm sản phẩm). "
                "Kiểm tra lại giá/tồn kho trước khi chạy.")
        ttk.Button(dialog, text="Nhân bản", command=confirm).grid(
            row=2, column=1, sticky="e", padx=8, pady=10)

    def save_setup(self):
        campaign = self.current_campaign()
        if not campaign:
            messagebox.showinfo("Chưa chọn chiến dịch",
                                "Hãy tạo/chọn chiến dịch trước.")
            return
        start = logic.to_iso(self.start_var.get().strip()) \
            if self.start_var.get().strip() else ""
        end = logic.to_iso(self.end_var.get().strip()) \
            if self.end_var.get().strip() else ""
        start_dt, end_dt = logic.parse_datetime(start), \
            logic.parse_datetime(end)
        if start_dt and end_dt and end_dt <= start_dt:
            messagebox.showwarning("Khung giờ chưa đúng",
                                   "Giờ kết thúc phải sau giờ bắt đầu.")
            return
        self.db.update("flash_campaigns", campaign["id"], {
            "bat_dau": start, "ket_thuc": end,
            "lap_lai": self.repeat_var.get(),
            "trang_thai": self.campaign_status_var.get()})
        self.refresh()
        messagebox.showinfo("Đã lưu thiết lập",
                            "Đã lưu khung giờ/lặp lại/trạng thái chiến "
                            "dịch. Việc cần làm sẽ nhắc trước giờ chạy.")

    # ----- sản phẩm trong chiến dịch -----
    def add_products(self):
        campaign = self.current_campaign()
        shop = self.current_shop()
        if not campaign or not shop:
            messagebox.showinfo("Chưa có chiến dịch",
                                "Hãy chọn shop và tạo chiến dịch trước.")
            return
        products = [p for p in self.db.list_all("products", "id ASC")
                    if p.get("shop_id") in (shop["id"], None)]
        if not products:
            messagebox.showinfo(
                "Kho trống",
                "Chưa có sản phẩm nào của shop này trong kho.")
            return
        dialog = tk.Toplevel(self)
        dialog.title("Thêm Sản Phẩm vào chiến dịch")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        listbox = tk.Listbox(dialog, selectmode="extended", width=76,
                             height=14)
        listbox.pack(fill="both", expand=True, padx=10, pady=8)
        for p in products:
            listbox.insert(
                "end", f"{p['id']} - {p['ten']} "
                       f"({logic.format_money(p['gia'])}, "
                       f"kho {p['ton_kho']})")
        row = ttk.Frame(dialog)
        row.pack(fill="x", padx=10)
        ttk.Label(row, text="% giảm mặc định:").pack(side="left")
        pct_var = tk.StringVar(value="10")
        ttk.Entry(row, textvariable=pct_var, width=8).pack(side="left",
                                                           padx=4)
        ttk.Label(row, text="Số lượng:").pack(side="left")
        qty_var = tk.StringVar(value="10")
        ttk.Entry(row, textvariable=qty_var, width=8).pack(side="left",
                                                           padx=4)
        ttk.Label(row, text="Giới hạn/khách (0 = không hạn mức):").pack(
            side="left")
        limit_var = tk.StringVar(value="0")
        ttk.Entry(row, textvariable=limit_var, width=8).pack(side="left",
                                                             padx=4)

        def confirm():
            selected = listbox.curselection()
            if not selected:
                messagebox.showinfo("Chưa chọn sản phẩm",
                                    "Hãy chọn ít nhất một sản phẩm.")
                return
            def num(var, cast=float):
                try:
                    return cast(var.get() or 0)
                except ValueError:
                    return cast(0)
            for idx in selected:
                self.db.add_campaign_item(
                    campaign["id"], products[idx]["id"],
                    phan_tram_giam=num(pct_var),
                    so_luong=num(qty_var, int),
                    gioi_han_dat=num(limit_var, int))
            dialog.destroy()
            self.refresh()
        ttk.Button(dialog, text="Thêm vào chiến dịch",
                   command=confirm).pack(pady=10)

    def edit_item(self):
        sel = self.tree.selection()
        if not sel:
            return
        item = self.db.get("flash_campaign_items", int(sel[0]))
        if not item:
            return
        dialog = tk.Toplevel(self)
        dialog.title(f"Thiết lập Flash Sale — {item['ten_san_pham']}")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        fields = [("Giá gốc (đ)", "gia_goc"), ("% giảm", "phan_tram_giam"),
                  ("Số lượng Flash Sale", "so_luong"),
                  ("Giới hạn đặt hàng/khách (0 = không hạn mức)",
                   "gioi_han_dat"),
                  ("Giá vốn (đ, để cảnh báo lỗ)", "gia_von")]
        vars_ = {}
        for label, key in fields:
            row = ttk.Frame(dialog)
            row.pack(fill="x", padx=10, pady=3)
            ttk.Label(row, text=label, width=42).pack(side="left")
            var = tk.StringVar(value=str(item.get(key) or 0))
            vars_[key] = var
            ttk.Entry(row, textvariable=var, width=18).pack(side="left")
        bat_var = tk.BooleanVar(value=bool(int(item.get("bat", 1))))
        ttk.Checkbutton(dialog, text="Bật sản phẩm này trong chiến dịch",
                        variable=bat_var).pack(anchor="w", padx=10, pady=6)

        def save():
            def num(key, cast=float):
                try:
                    return cast(vars_[key].get() or 0)
                except ValueError:
                    return cast(0)
            data = {"gia_goc": num("gia_goc"),
                    "phan_tram_giam": num("phan_tram_giam"),
                    "so_luong": num("so_luong", int),
                    "gioi_han_dat": num("gioi_han_dat", int),
                    "gia_von": num("gia_von"),
                    "bat": 1 if bat_var.get() else 0}
            data["gia_sale"] = logic.flash_price(
                data["gia_goc"], data["phan_tram_giam"])
            self.db.update("flash_campaign_items", item["id"], data)
            dialog.destroy()
            self.refresh()
        btns = ttk.Frame(dialog)
        btns.pack(pady=10)
        ttk.Button(btns, text="Lưu", command=save).pack(side="left", padx=6)
        ttk.Button(btns, text="Xóa khỏi chiến dịch",
                   command=lambda: (self.db.delete(
                       "flash_campaign_items", item["id"]),
                       dialog.destroy(), self.refresh())).pack(side="left")

    # ----- chỉnh sửa hàng loạt -----
    def _bulk_kwargs(self):
        kwargs = {}
        if self.bulk_pct_var.get().strip():
            kwargs["phan_tram_giam"] = float(self.bulk_pct_var.get())
        if self.bulk_qty_var.get().strip():
            kwargs["so_luong"] = int(float(self.bulk_qty_var.get()))
        if self.bulk_limit_var.get().strip():
            kwargs["gioi_han_dat"] = int(float(self.bulk_limit_var.get()))
        return kwargs

    def bulk_update(self):
        if not self.checked:
            messagebox.showinfo("Chưa chọn sản phẩm",
                                "Hãy tích chọn sản phẩm cần cập nhật.")
            return
        try:
            kwargs = self._bulk_kwargs()
        except ValueError:
            messagebox.showwarning("Số chưa đúng",
                                   "Các ô % Giảm / Số Lượng / Giới Hạn "
                                   "phải là số.")
            return
        if not kwargs:
            messagebox.showinfo("Chưa nhập thông số",
                                "Nhập ít nhất một ô % Giảm / Số Lượng / "
                                "Giới Hạn rồi bấm Cập Nhật Hàng Loạt.")
            return
        self.db.bulk_update_campaign_items(sorted(self.checked), **kwargs)
        self.refresh()

    def bulk_toggle(self, bat):
        if not self.checked:
            messagebox.showinfo("Chưa chọn sản phẩm",
                                "Hãy tích chọn sản phẩm cần Bật/Tắt.")
            return
        self.db.bulk_update_campaign_items(sorted(self.checked), bat=bat)
        self.refresh()

    # ----- lưu & mở Seller Centre -----
    def ai_suggest_flash(self):
        campaign = self.current_campaign()
        if not campaign or not self.items:
            messagebox.showinfo(
                "Chưa có sản phẩm",
                "Hãy chọn chiến dịch và thêm sản phẩm trước.")
            return
        items = [i for i in self.items if i["id"] in self.checked] \
            or list(self.items)
        products_by_id = {}
        for item in items:
            product = self.db.get("products", item.get("product_id")) \
                if item.get("product_id") else None
            if product:
                products_by_id[product["id"]] = product
        try:
            margin_floor = 1 + float(self.margin_floor_var.get() or 5) / 100
        except ValueError:
            margin_floor = 1.05
        try:
            stock_share = float(self.stock_share_var.get() or 50) / 100
        except ValueError:
            stock_share = 0.5
        result = ai_assist.suggest_flash_items(
            items, products_by_id, self.db.list_all("orders"),
            margin_floor=margin_floor, stock_share=stock_share)
        state = {"result": result}
        dialog = tk.Toplevel(self)
        dialog.title("AI gợi ý thông số Flash Sale")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        source_var = tk.StringVar()
        ttk.Label(dialog, textvariable=source_var, wraplength=900,
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10,
                                                      pady=8)
        tree = ttk.Treeview(
            dialog, columns=("ten", "cu", "moi", "ly_do"),
            show="headings", selectmode="extended", height=12)
        for key, title, width in [
                ("ten", "Sản phẩm", 220),
                ("cu", "Thông số cũ (% / SL / giới hạn)", 220),
                ("moi", "Gợi ý mới (% / SL / giới hạn / giá sale)", 280),
                ("ly_do", "Lý do / cảnh báo", 380)]:
            tree.heading(key, text=title)
            tree.column(key, width=width)
        tree.pack(fill="both", expand=True, padx=10)

        def render():
            current = state["result"]
            source_var.set(
                "Nguồn gợi ý: " + current.get("source", "")
                + f" · Giá sale không dưới giá vốn × "
                  f"{current.get('margin_floor', 1.05):g}, SL không vượt "
                  "tồn kho. Chọn dòng rồi Áp dụng đã chọn, hoặc Áp dụng "
                  "tất cả. Tạo thật trên Seller Centre sau khi lưu.")
            tree.delete(*tree.get_children())
            for sugg in current["suggestions"]:
                old, new = sugg["old"], sugg["new"]
                tree.insert("", "end", iid=str(sugg["item_id"]), values=(
                    sugg["ten_san_pham"],
                    f"{float(old.get('phan_tram_giam') or 0):g}% / "
                    f"{int(old.get('so_luong') or 0)} / "
                    f"{int(old.get('gioi_han_dat') or 0)}",
                    f"{new['phan_tram_giam']:g}% / {new['so_luong']} / "
                    f"{new['gioi_han_dat']} / "
                    f"{logic.format_money(new['gia_sale'])}",
                    "; ".join(sugg["reasons"])
                    + (" ⚠ " + "; ".join(sugg["warnings"])
                       if sugg["warnings"] else "")))

        def refine():
            store, key = groq_key_or_none()
            if not key:
                if messagebox.askyesno(
                        "Chưa có khóa Groq",
                        "Bản hiện tại là " + ai_assist.SOURCE_RULE
                        + ".\nMở Cài đặt (tab Sao lưu) để dán khóa?"):
                    dialog.destroy()
                    self.app.show_tab("Sao lưu")
                return
            run_groq_async(
                dialog,
                lambda: ai_assist.groq_adjust_flash(
                    key, state["result"], model=store.load_model()),
                lambda res: (state.update(result=res), render()),
                status_var=source_var)

        def apply_suggestions(selected_only=False):
            chosen = {int(i) for i in tree.selection()} \
                if selected_only else None
            if selected_only and not chosen:
                messagebox.showinfo("Chưa chọn dòng",
                                    "Hãy chọn dòng cần áp dụng.")
                return
            applied = 0
            for sugg in state["result"]["suggestions"]:
                if chosen is not None and sugg["item_id"] not in chosen:
                    continue
                new = sugg["new"]
                self.db.update("flash_campaign_items", sugg["item_id"], {
                    "phan_tram_giam": new["phan_tram_giam"],
                    "gia_sale": new["gia_sale"],
                    "so_luong": new["so_luong"],
                    "gioi_han_dat": new["gioi_han_dat"]})
                applied += 1
            dialog.destroy()
            self.refresh()
            messagebox.showinfo(
                "Đã áp dụng",
                f"Đã áp dụng gợi ý cho {applied} sản phẩm. Bấm 'Lưu & "
                "Mở Seller Centre để tạo' khi sẵn sàng.")

        btns = ttk.Frame(dialog)
        btns.pack(pady=10)
        for label, cmd in [
                ("Nhờ AI Groq tinh chỉnh", refine),
                ("Áp dụng đã chọn", lambda: apply_suggestions(True)),
                ("Áp dụng tất cả", lambda: apply_suggestions(False))]:
            ttk.Button(btns, text=label, command=cmd).pack(side="left",
                                                           padx=4)
        render()

    def save_and_open(self):
        campaign = self.current_campaign()
        shop = self.current_shop()
        if not campaign or not shop:
            messagebox.showinfo("Chưa có chiến dịch",
                                "Hãy chọn shop và tạo chiến dịch trước.")
            return
        self.save_setup_quiet(campaign)
        campaign = self.current_campaign()
        items = self.db.campaign_items(campaign["id"])
        checklist = logic.campaign_checklist(campaign, items)
        dialog = tk.Toplevel(self)
        dialog.title("Checklist tạo Flash Sale trên Seller Centre")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        text = tk.Text(dialog, width=88, height=20, wrap="word")
        text.pack(fill="both", expand=True, padx=10, pady=8)
        text.insert("1.0", checklist)
        btns = ttk.Frame(dialog)
        btns.pack(pady=10)

        def copy_checklist():
            self.clipboard_clear()
            self.clipboard_append(checklist)
            messagebox.showinfo("Đã sao chép",
                                "Đã sao chép checklist thông số.")
        ttk.Button(btns, text="Sao chép checklist",
                   command=copy_checklist).pack(side="left", padx=6)
        ttk.Button(btns, text="Mở shop trong app",
                   command=lambda: self.app.open_shop_window(shop)).pack(
                       side="left")
        ttk.Button(btns, text="Đóng", command=dialog.destroy).pack(
            side="left", padx=6)
        self.refresh()

    def save_setup_quiet(self, campaign):
        start = logic.to_iso(self.start_var.get().strip()) \
            if self.start_var.get().strip() else campaign.get("bat_dau", "")
        end = logic.to_iso(self.end_var.get().strip()) \
            if self.end_var.get().strip() else campaign.get("ket_thuc", "")
        status = self.campaign_status_var.get()
        if status == "Đang dừng" and start:
            status = "Lên lịch"
            self.campaign_status_var.set(status)
        self.db.update("flash_campaigns", campaign["id"], {
            "bat_dau": start, "ket_thuc": end,
            "lap_lai": self.repeat_var.get(), "trang_thai": status})

class OrdersTab(CrudTab):
    table = "orders"
    columns = [("ma_don", "Mã đơn", 130), ("san", "Sàn", 100),
               ("ten_shop", "Shop", 140), ("ten_khach", "Khách", 150),
               ("tong_tien", "Tổng tiền", 110),
               ("trang_thai", "Trạng thái", 110),
               ("ngay_dat", "Ngày đặt", 130)]
    fields = [
        ("ma_don", "Mã đơn *", "entry", None),
        ("san", "Sàn", "combo", logic.PLATFORMS),
        ("ten_shop", "Tên shop", "entry", None),
        ("ten_khach", "Tên khách", "entry", None),
        ("sdt", "Số điện thoại", "entry", None),
        ("dia_chi", "Địa chỉ", "entry", None),
        ("san_pham", "Sản phẩm", "text", None),
        ("tong_tien", "Tổng tiền (đ)", "entry", None),
        ("trang_thai", "Trạng thái", "combo", logic.ORDER_STATUSES),
        ("ngay_dat", "Ngày đặt", "entry", None),
        ("ghi_chu", "Ghi chú", "text", None),
    ]

    def build_toolbar(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="Trạng thái:").pack(side="left")
        self.status_var = tk.StringVar(value="Tất cả")
        ttk.Combobox(bar, textvariable=self.status_var, width=16,
                     values=["Tất cả"] + logic.ORDER_STATUSES).pack(
                         side="left", padx=4)
        ttk.Label(bar, text="Sàn:").pack(side="left")
        self.platform_var = tk.StringVar(value="Tất cả")
        ttk.Combobox(bar, textvariable=self.platform_var, width=14,
                     values=["Tất cả"] + logic.PLATFORMS).pack(
                         side="left", padx=4)
        ttk.Button(bar, text="Lọc", command=self.refresh).pack(side="left")

    def rows(self):
        rows = self.db.list_all(self.table)
        if self.status_var.get() != "Tất cả":
            rows = [r for r in rows
                    if r["trang_thai"] == self.status_var.get()]
        if self.platform_var.get() != "Tất cả":
            rows = [r for r in rows if r["san"] == self.platform_var.get()]
        return rows

    def display_row(self, row):
        values = super().display_row(row)
        values[4] = logic.format_money(row.get("tong_tien"))
        values[6] = logic.format_datetime(row.get("ngay_dat"))
        return values

    def validate(self, data):
        return [] if data["ma_don"] else ["Hãy nhập mã đơn."]

    def collect(self):
        data = super().collect()
        data["tong_tien"] = logic.parse_money(data["tong_tien"])
        data["ngay_dat"] = logic.to_iso(data["ngay_dat"]) \
            if data["ngay_dat"] else logic.to_iso(datetime.now())
        return data

    def load_row(self, row):
        super().load_row(row)
        self.vars["ngay_dat"].set((row.get("ngay_dat") or "")[:16])

    def build_actions(self, buttons):
        ttk.Button(buttons, text="In phiếu đóng gói (đơn đã chọn)",
                   command=self.print_slips).pack(side="left", padx=6)
        ttk.Label(buttons, text="Giữ Ctrl để chọn nhiều đơn.").pack(
            side="left")

    def print_slips(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Chưa chọn đơn",
                                "Hãy chọn các đơn cần in phiếu.")
            return
        orders = [self.db.get("orders", int(iid)) for iid in sel]
        html_text = logic.packing_slips_html(orders)
        out_dir = Path(tempfile.gettempdir()) / "PetZoneSeller"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"phieu-dong-goi-{datetime.now():%Y%m%d-%H%M%S}.html"
        path.write_text(html_text, encoding="utf-8")
        webbrowser.open(path.as_uri())


class CustomersTab(ttk.Frame):
    """Khách hàng + mẫu tin nhắn chăm sóc (sao chép để tự gửi)."""

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app
        self.db = app.db
        left = ttk.LabelFrame(self, text="Khách hàng", padding=8)
        left.pack(side="left", fill="both", expand=True)
        self.cust_tree = ttk.Treeview(
            left, columns=("ten", "sdt", "san"), show="headings", height=8)
        for key, title, width in [("ten", "Tên khách", 160),
                                  ("sdt", "SĐT", 110), ("san", "Sàn", 100)]:
            self.cust_tree.heading(key, text=title)
            self.cust_tree.column(key, width=width)
        self.cust_tree.pack(fill="both", expand=True)
        self.cust_tree.bind("<<TreeviewSelect>>", self._cust_select)
        self.cust_vars = {}
        for label, key in [("Tên khách *", "ten_khach"), ("SĐT", "sdt"),
                           ("Địa chỉ", "dia_chi"), ("Ghi chú", "ghi_chu")]:
            row = ttk.Frame(left)
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=label, width=12).pack(side="left")
            var = tk.StringVar()
            self.cust_vars[key] = var
            ttk.Entry(row, textvariable=var).pack(side="left", fill="x",
                                                  expand=True)
        row = ttk.Frame(left)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="Sàn", width=12).pack(side="left")
        self.cust_vars["san"] = tk.StringVar(value="Shopee")
        ttk.Combobox(row, textvariable=self.cust_vars["san"],
                     values=logic.PLATFORMS).pack(side="left", fill="x",
                                                   expand=True)
        btns = ttk.Frame(left)
        btns.pack(fill="x", pady=6)
        ttk.Button(btns, text="Lưu khách", command=self.save_customer).pack(
            side="left")
        ttk.Button(btns, text="Xóa khách",
                   command=self.delete_customer).pack(side="left", padx=6)
        ttk.Button(btns, text="Thêm mới",
                   command=self.clear_customer).pack(side="left")

        right = ttk.LabelFrame(self, text="Mẫu tin nhắn chăm sóc", padding=8)
        right.pack(side="right", fill="both", expand=True, padx=(8, 0))
        self.tpl_tree = ttk.Treeview(
            right, columns=("ten", "loai"), show="headings", height=6)
        self.tpl_tree.heading("ten", text="Tên mẫu")
        self.tpl_tree.heading("loai", text="Loại")
        self.tpl_tree.pack(fill="x")
        self.tpl_tree.bind("<<TreeviewSelect>>", self._tpl_select)
        self.tpl_name = tk.StringVar()
        self.tpl_type = tk.StringVar(value="Chăm sóc khách")
        for label, var in [("Tên mẫu", self.tpl_name),
                           ("Loại", self.tpl_type)]:
            row = ttk.Frame(right)
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=label, width=12).pack(side="left")
            ttk.Entry(row, textvariable=var).pack(side="left", fill="x",
                                                  expand=True)
        ttk.Label(right, text="Nội dung mẫu — biến: {ten_khach} {ma_don} "
                              "{ten_shop}").pack(anchor="w", pady=(4, 2))
        self.tpl_text = tk.Text(right, height=5, wrap="word")
        self.tpl_text.pack(fill="x")
        self.fill_vars = {}
        for label, key in [("Tên khách", "ten_khach"), ("Mã đơn", "ma_don"),
                           ("Tên shop", "ten_shop")]:
            row = ttk.Frame(right)
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=label, width=12).pack(side="left")
            var = tk.StringVar()
            self.fill_vars[key] = var
            ttk.Entry(row, textvariable=var).pack(side="left", fill="x",
                                                  expand=True)
        ttk.Label(right, text="Nội dung sau khi điền biến:").pack(
            anchor="w", pady=(4, 2))
        self.preview = tk.Text(right, height=4, wrap="word")
        self.preview.pack(fill="x")
        btns = ttk.Frame(right)
        btns.pack(fill="x", pady=6)
        ttk.Button(btns, text="Lưu mẫu", command=self.save_template).pack(
            side="left")
        ttk.Button(btns, text="Điền biến + Sao chép",
                   command=self.copy_filled).pack(side="left", padx=6)
        ttk.Label(right, text="Sao chép rồi tự dán gửi trên sàn/Zalo — app "
                              "không gửi tin hàng loạt.",
                  wraplength=380).pack(anchor="w")
        self.selected_customer = None
        self.selected_template = None
        self.refresh()

    def refresh(self):
        self.cust_tree.delete(*self.cust_tree.get_children())
        for c in self.db.list_all("customers"):
            self.cust_tree.insert("", "end", iid=str(c["id"]),
                                  values=(c["ten_khach"], c["sdt"],
                                          c["san"]))
        self.tpl_tree.delete(*self.tpl_tree.get_children())
        for t in self.db.list_all("message_templates", "id ASC"):
            self.tpl_tree.insert("", "end", iid=str(t["id"]),
                                 values=(t["ten_mau"], t["loai"]))

    def _cust_select(self, _e=None):
        sel = self.cust_tree.selection()
        if not sel:
            return
        self.selected_customer = int(sel[0])
        row = self.db.get("customers", self.selected_customer)
        for key, var in self.cust_vars.items():
            var.set(str(row.get(key) or ""))
        self.fill_vars["ten_khach"].set(row.get("ten_khach") or "")

    def clear_customer(self):
        self.selected_customer = None
        for key, var in self.cust_vars.items():
            var.set("Shopee" if key == "san" else "")

    def save_customer(self):
        data = {k: v.get().strip() for k, v in self.cust_vars.items()}
        if not data["ten_khach"]:
            messagebox.showwarning("Thiếu tên", "Hãy nhập tên khách.")
            return
        if self.selected_customer:
            self.db.update("customers", self.selected_customer, data)
        else:
            self.selected_customer = self.db.insert("customers", data)
        self.refresh()

    def delete_customer(self):
        if self.selected_customer and messagebox.askyesno(
                "Xóa khách?", "Xóa khách hàng đã chọn?"):
            self.db.delete("customers", self.selected_customer)
            self.clear_customer()
            self.refresh()

    def _tpl_select(self, _e=None):
        sel = self.tpl_tree.selection()
        if not sel:
            return
        self.selected_template = int(sel[0])
        row = self.db.get("message_templates", self.selected_template)
        self.tpl_name.set(row["ten_mau"])
        self.tpl_type.set(row["loai"])
        self.tpl_text.delete("1.0", "end")
        self.tpl_text.insert("1.0", row["noi_dung"])

    def save_template(self):
        data = {"ten_mau": self.tpl_name.get().strip(),
                "loai": self.tpl_type.get().strip(),
                "noi_dung": self.tpl_text.get("1.0", "end-1c").strip()}
        if not data["ten_mau"] or not data["noi_dung"]:
            messagebox.showwarning("Thiếu nội dung",
                                   "Hãy nhập tên mẫu và nội dung.")
            return
        if self.selected_template:
            self.db.update("message_templates", self.selected_template, data)
        else:
            self.selected_template = self.db.insert("message_templates",
                                                    data)
        self.refresh()

    def copy_filled(self):
        template = self.tpl_text.get("1.0", "end-1c").strip()
        filled = logic.fill_template(
            template, **{k: v.get().strip()
                         for k, v in self.fill_vars.items()})
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", filled)
        self.clipboard_clear()
        self.clipboard_append(filled)
        messagebox.showinfo("Đã sao chép",
                            "Đã sao chép nội dung tin nhắn.")


class ReviewTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app
        self.db = app.db
        ttk.Label(self, text="Mẫu trả lời đánh giá theo số sao — chọn mức "
                             "sao, sửa nội dung, sao chép để tự trả lời "
                             "trên sàn.").pack(anchor="w", pady=(0, 8))
        self.tree = ttk.Treeview(self, columns=("sao", "noi_dung"),
                                 show="headings", height=6)
        self.tree.heading("sao", text="Số sao")
        self.tree.heading("noi_dung", text="Nội dung mẫu")
        self.tree.column("sao", width=80)
        self.tree.column("noi_dung", width=760)
        self.tree.pack(fill="x")
        self.tree.bind("<<TreeviewSelect>>", self._select)
        self.text = tk.Text(self, height=5, wrap="word")
        self.text.pack(fill="x", pady=8)
        btns = ttk.Frame(self)
        btns.pack(fill="x")
        ttk.Button(btns, text="Lưu mẫu", command=self.save).pack(side="left")
        ttk.Button(btns, text="Sao chép nội dung",
                   command=self.copy).pack(side="left", padx=6)
        self.selected_id = None
        self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for row in self.db.list_all("review_templates", "so_sao DESC"):
            self.tree.insert("", "end", iid=str(row["id"]),
                             values=(f"{row['so_sao']} ★", row["noi_dung"]))

    def _select(self, _e=None):
        sel = self.tree.selection()
        if sel:
            self.selected_id = int(sel[0])
            row = self.db.get("review_templates", self.selected_id)
            self.text.delete("1.0", "end")
            self.text.insert("1.0", row["noi_dung"])

    def save(self):
        if not self.selected_id:
            messagebox.showinfo("Chưa chọn", "Hãy chọn mức sao.")
            return
        self.db.update("review_templates", self.selected_id,
                       {"noi_dung": self.text.get("1.0", "end-1c").strip()})
        self.refresh()

    def copy(self):
        content = self.text.get("1.0", "end-1c").strip()
        if content:
            self.clipboard_clear()
            self.clipboard_append(content)
            messagebox.showinfo("Đã sao chép", "Đã sao chép mẫu trả lời.")


class ImagesTab(CrudTab):
    table = "images"
    columns = [("nhan", "Nhãn", 220), ("url", "URL ảnh", 480),
               ("ghi_chu", "Ghi chú", 200)]
    fields = [
        ("url", "URL ảnh *", "entry", None),
        ("nhan", "Nhãn", "entry", None),
        ("ghi_chu", "Ghi chú", "text", None),
    ]

    def build_toolbar(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="Tìm theo nhãn/URL:").pack(side="left")
        self.search_var = tk.StringVar()
        entry = ttk.Entry(bar, textvariable=self.search_var, width=34)
        entry.pack(side="left", padx=4)
        entry.bind("<Return>", lambda _e: self.refresh())
        ttk.Button(bar, text="Tìm", command=self.refresh).pack(side="left")

    def rows(self):
        keyword = self.search_var.get().strip().lower()
        rows = self.db.list_all(self.table)
        if keyword:
            rows = [r for r in rows
                    if keyword in (r["nhan"] + r["url"]).lower()]
        return rows

    def validate(self, data):
        return [] if data["url"] else ["Hãy nhập URL ảnh."]

    def build_actions(self, buttons):
        ttk.Button(buttons, text="Sao chép URL",
                   command=self.copy_url).pack(side="left", padx=6)
        ttk.Button(buttons, text="Mở ảnh",
                   command=lambda: open_url(
                       self.vars["url"].get().strip())).pack(side="left")

    def copy_url(self):
        url = self.vars["url"].get().strip()
        if url:
            self.clipboard_clear()
            self.clipboard_append(url)
            messagebox.showinfo("Đã sao chép", "Đã sao chép URL ảnh.")


class ImageToolsTab(ttk.Frame):
    """Chèn khung/nhãn ảnh hàng loạt + tạo ảnh bảng quy đổi kích cỡ."""

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app
        self.db = app.db
        self.image_paths = []
        self._preview_photo = None

        left = ttk.LabelFrame(self, text="Chèn khung / nhãn cho ảnh sản phẩm",
                              padding=8)
        left.pack(side="left", fill="both", expand=True)
        btns = ttk.Frame(left)
        btns.pack(fill="x")
        ttk.Button(btns, text="Chọn ảnh…", command=self.choose_images).pack(
            side="left")
        ttk.Button(btns, text="Xóa danh sách",
                   command=self.clear_images).pack(side="left", padx=6)
        self.file_list = tk.Listbox(left, height=6, exportselection=False)
        self.file_list.pack(fill="x", pady=6)
        self.file_list.bind("<<ListboxSelect>>", self._preview_selected)

        self.vars = {
            "frame_color": tk.StringVar(value="#ee4d2d"),
            "thickness": tk.StringVar(value="12"),
            "label_text": tk.StringVar(value="SALE 50%"),
            "label_position": tk.StringVar(value="Dưới"),
            "label_bg": tk.StringVar(value="#ee4d2d"),
            "label_fg": tk.StringVar(value="#ffffff"),
            "suffix": tk.StringVar(value="-khung"),
            "out_dir": tk.StringVar(value=""),
        }
        rows = [
            ("Màu khung", "frame_color", True),
            ("Độ dày khung (px)", "thickness", False),
            ("Chữ nhãn (để trống = không nhãn)", "label_text", False),
            ("Màu nền nhãn", "label_bg", True),
            ("Màu chữ nhãn", "label_fg", True),
            ("Hậu tố tên file kết quả", "suffix", False),
        ]
        for label, key, is_color in rows:
            row = ttk.Frame(left)
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=label, width=34).pack(side="left")
            ttk.Entry(row, textvariable=self.vars[key], width=18).pack(
                side="left")
            if is_color:
                ttk.Button(row, text="Chọn màu",
                           command=lambda k=key: self._pick_color(k)).pack(
                               side="left", padx=6)
        row = ttk.Frame(left)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="Vị trí nhãn", width=34).pack(side="left")
        ttk.Combobox(row, textvariable=self.vars["label_position"],
                     values=["Dưới", "Trên"], width=16,
                     state="readonly").pack(side="left")
        row = ttk.Frame(left)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="Thư mục lưu kết quả", width=34).pack(side="left")
        ttk.Entry(row, textvariable=self.vars["out_dir"]).pack(
            side="left", fill="x", expand=True)
        ttk.Button(row, text="Chọn…", command=self._choose_out_dir).pack(
            side="left", padx=6)
        ttk.Button(left, text="Xử lý hàng loạt (giữ nguyên ảnh gốc)",
                   command=self.process).pack(anchor="w", pady=8)
        ttk.Label(left, text="Ảnh sản phẩm của mình (tự chụp / NCC, hãng "
                             "cấp quyền / kho giấy phép):",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=4)
        for label, cmd in [
                ("Tách nền & ghép nền mới…", self.compose_dialog),
                ("AI gợi ý bộ ảnh + chữ + prompt…", self.ai_image_plan),
                ("Hướng dẫn chụp nhanh + mẫu xin ảnh NCC…",
                 self.photo_guide)]:
            ttk.Button(left, text=label, command=cmd).pack(
                anchor="w", pady=2)
        ttk.Label(left, text=ai_assist.IMAGE_SOURCE_WARNING,
                  wraplength=430, foreground="#b45309").pack(
                      anchor="w", pady=6)
        ttk.Label(left, text="Xem trước (ảnh đầu tiên đã chọn):").pack(
            anchor="w")
        self.preview_label = ttk.Label(left, text="(chưa chọn ảnh)")
        self.preview_label.pack(anchor="w", pady=4)

        right = ttk.LabelFrame(self, text="Tạo ảnh bảng quy đổi kích cỡ",
                               padding=8)
        right.pack(side="right", fill="both", expand=True, padx=(8, 0))
        ttk.Label(right, text="Tiêu đề:").pack(anchor="w")
        self.chart_title = tk.StringVar(value="BẢNG QUY ĐỔI KÍCH CỠ")
        ttk.Entry(right, textvariable=self.chart_title).pack(
            fill="x", pady=(2, 6))
        ttk.Label(right, text="Mỗi dòng một hàng, các cột cách nhau bằng "
                              "dấu phẩy. Dòng đầu là tiêu đề cột:").pack(
                                  anchor="w")
        self.chart_text = tk.Text(right, height=12, wrap="word")
        self.chart_text.pack(fill="both", expand=True, pady=4)
        self.chart_text.insert(
            "1.0",
            "Size, Cân nặng (kg), Chiều cao (cm), Vòng ngực (cm)\n"
            "S, 45-52, 150-158, 84\n"
            "M, 53-60, 159-165, 88\n"
            "L, 61-68, 166-172, 92\n"
            "XL, 69-76, 173-178, 96\n")
        ttk.Button(right, text="Tạo ảnh bảng size (PNG)…",
                   command=self.make_chart).pack(anchor="w", pady=6)
        ttk.Label(right, text="Ảnh tạo ra lưu trên máy của bạn để đăng kèm "
                              "sản phẩm trên sàn.",
                  wraplength=420).pack(anchor="w")

    def refresh(self):
        pass

    def _pick_color(self, key):
        _rgb, hex_color = colorchooser.askcolor(
            color=self.vars[key].get(), title="Chọn màu")
        if hex_color:
            self.vars[key].set(hex_color)

    def _choose_out_dir(self):
        folder = filedialog.askdirectory(title="Thư mục lưu ảnh kết quả")
        if folder:
            self.vars["out_dir"].set(folder)

    def choose_images(self):
        paths = filedialog.askopenfilenames(
            title="Chọn ảnh sản phẩm",
            filetypes=[("Ảnh", "*.jpg *.jpeg *.png *.webp *.bmp"),
                       ("Tất cả", "*.*")])
        for path in paths:
            if path not in self.image_paths:
                self.image_paths.append(path)
                self.file_list.insert("end", Path(path).name)
        if self.image_paths and not self.vars["out_dir"].get():
            self.vars["out_dir"].set(
                str(Path(self.image_paths[0]).parent / "anh-da-xu-ly"))
        self._preview_selected()

    def clear_images(self):
        self.image_paths = []
        self.file_list.delete(0, "end")
        self.preview_label.configure(image="", text="(chưa chọn ảnh)")
        self._preview_photo = None

    def _style(self):
        try:
            thickness = int(self.vars["thickness"].get() or 0)
        except ValueError:
            thickness = 12
        return {
            "frame_color": image_tools.parse_color(
                self.vars["frame_color"].get()),
            "frame_thickness": thickness,
            "label_text": self.vars["label_text"].get(),
            "label_position": "top"
            if self.vars["label_position"].get() == "Trên" else "bottom",
            "label_bg": image_tools.parse_color(self.vars["label_bg"].get()),
            "label_fg": image_tools.parse_color(
                self.vars["label_fg"].get(), (255, 255, 255)),
        }

    def _preview_selected(self, _event=None):
        if not self.image_paths:
            return
        sel = self.file_list.curselection()
        path = self.image_paths[sel[0] if sel else 0]
        try:
            from PIL import Image, ImageTk

            with Image.open(path) as image:
                preview = image_tools.apply_frame_and_label(
                    image, **self._style())
            preview.thumbnail((300, 300))
            self._preview_photo = ImageTk.PhotoImage(preview)
            self.preview_label.configure(image=self._preview_photo, text="")
        except Exception as exc:  # noqa: BLE001
            self.preview_label.configure(
                image="", text=f"Không xem trước được: {exc}")

    def process(self):
        if not self.image_paths:
            messagebox.showinfo("Chưa chọn ảnh",
                                "Hãy chọn các ảnh sản phẩm trước.")
            return
        out_dir = self.vars["out_dir"].get().strip()
        if not out_dir:
            messagebox.showinfo("Chưa có thư mục lưu",
                                "Hãy chọn thư mục lưu ảnh kết quả.")
            return
        outputs, errors = image_tools.process_image_files_report(
            self.image_paths, out_dir,
            suffix=self.vars["suffix"].get().strip() or "-khung",
            **self._style())
        message = f"Đã xử lý {len(outputs)} ảnh, lưu tại:\n{out_dir}"
        if errors:
            message += "\n\nFile lỗi:\n" + "\n".join(errors)
        messagebox.showinfo("Xong", message)

    def _source_controls(self, dialog):
        row = ttk.Frame(dialog)
        row.pack(fill="x", padx=10, pady=4)
        ttk.Label(row, text="Nguồn ảnh:").pack(side="left")
        source_var = tk.StringVar(value=ai_assist.IMAGE_SOURCES[0])
        ttk.Combobox(row, textvariable=source_var,
                     values=ai_assist.IMAGE_SOURCES, state="readonly",
                     width=28).pack(side="left", padx=6)
        ttk.Label(row, text="Ngày cấp quyền:").pack(side="left")
        granted_var = tk.StringVar()
        ttk.Entry(row, textvariable=granted_var, width=14).pack(
            side="left", padx=6)
        confirmed_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            dialog, variable=confirmed_var,
            text="Tôi xác nhận có quyền dùng các ảnh này (không phải "
                 "ảnh của shop khác)").pack(anchor="w", padx=10, pady=4)
        products = self.db.list_all("products", "id ASC")
        labels = ["(không gắn sản phẩm)"] + [
            f"{p['id']} - {p['ten']}" for p in products]
        row = ttk.Frame(dialog)
        row.pack(fill="x", padx=10, pady=4)
        ttk.Label(row, text="Gắn nguồn vào sản phẩm:").pack(side="left")
        product_var = tk.StringVar(value=labels[0])
        ttk.Combobox(row, textvariable=product_var, values=labels,
                     width=42).pack(side="left", padx=6)
        return source_var, granted_var, confirmed_var, product_var

    def _save_image_source(self, source_var, granted_var, product_var):
        label = product_var.get()
        if " - " in label:
            product_id = int(label.split(" - ")[0])
            self.db.update("products", product_id, {
                "nguon_anh": ai_assist.image_source_record(
                    source_var.get(), granted_var.get().strip()),
                "trang_thai_quyen_anh": source_var.get()})

    def compose_dialog(self):
        if not self.image_paths:
            messagebox.showinfo(
                "Chưa chọn ảnh",
                "Hãy chọn ảnh sản phẩm của mình ở danh sách bên trái "
                "trước (tự chụp/NCC cấp quyền).")
            return
        dialog = tk.Toplevel(self)
        dialog.title("Tách nền & ghép nền mới — ảnh sản phẩm của mình")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        ttk.Label(dialog, text=image_tools.BG_REMOVAL_LIMIT_NOTE,
                  wraplength=820, foreground="#b45309").pack(
                      anchor="w", padx=10, pady=8)
        source_var, granted_var, confirmed_var, product_var = \
            self._source_controls(dialog)
        controls = ttk.Frame(dialog)
        controls.pack(fill="x", padx=10, pady=4)
        bg_kind_var = tk.StringVar(value="Trắng")
        bg_color_var = tk.StringVar(value="#fff7ed")
        bg_color2_var = tk.StringVar(value="#ffffff")
        watermark_var = tk.StringVar()
        bg_image_path = {"path": None}
        ttk.Label(controls, text="Nền mới:").grid(row=0, column=0,
                                                  sticky="w", pady=3)
        ttk.Combobox(controls, textvariable=bg_kind_var,
                     values=image_tools.BACKGROUND_KINDS,
                     state="readonly", width=20).grid(row=0, column=1,
                                                      padx=6)
        ttk.Label(controls, text="Màu nền/thương hiệu:").grid(
            row=0, column=2, sticky="w")
        ttk.Entry(controls, textvariable=bg_color_var, width=12).grid(
            row=0, column=3, padx=6)
        ttk.Label(controls, text="Màu gradient 2:").grid(row=1, column=2,
                                                         sticky="w")
        ttk.Entry(controls, textvariable=bg_color2_var, width=12).grid(
            row=1, column=3, padx=6)

        def pick_bg_image():
            path = filedialog.askopenfilename(
                title="Chọn ảnh nền của mình",
                filetypes=[("Ảnh", "*.jpg *.jpeg *.png *.webp *.bmp")])
            if path:
                bg_image_path["path"] = path
                bg_kind_var.set("Ảnh nền tự chọn")
                messagebox.showinfo("Đã chọn nền", Path(path).name)
        ttk.Button(controls, text="Chọn ảnh nền của mình…",
                   command=pick_bg_image).grid(row=1, column=1, padx=6)
        ttk.Label(controls, text="Dấu tên shop:").grid(row=2, column=0,
                                                       sticky="w", pady=3)
        ttk.Entry(controls, textvariable=watermark_var, width=24).grid(
            row=2, column=1, padx=6)
        ttk.Label(controls, text="Chữ nhãn (dùng ô nhãn bên trái):").grid(
            row=2, column=2, sticky="w")
        tolerance_var = tk.IntVar(value=32)
        scale_var = tk.IntVar(value=85)
        shadow_var = tk.BooleanVar(value=True)
        for row_idx, (label, var, low, high) in enumerate([
                ("Dung sai tách nền", tolerance_var, 0, 120),
                ("Tỉ lệ sản phẩm %", scale_var, 40, 100)], start=3):
            ttk.Label(controls, text=label).grid(row=row_idx, column=0,
                                                 sticky="w", pady=3)
            ttk.Scale(controls, from_=low, to=high, variable=var,
                      orient="horizontal", length=220).grid(
                          row=row_idx, column=1, padx=6)
            ttk.Label(controls, textvariable=var).grid(row=row_idx,
                                                       column=2)
        ttk.Checkbutton(controls, variable=shadow_var,
                        text="Bóng đổ mềm dưới sản phẩm").grid(
                            row=5, column=0, columnspan=2, sticky="w")
        platform_vars = {}
        plat_row = ttk.Frame(dialog)
        plat_row.pack(fill="x", padx=10, pady=4)
        ttk.Label(plat_row, text="Xuất vuông 1:1 cho:").pack(side="left")
        for platform in image_tools.PLATFORM_IMAGE_SIZES:
            var = tk.BooleanVar(value=platform in ("Shopee", "TikTok Shop"))
            platform_vars[platform] = var
            ttk.Checkbutton(plat_row, variable=var, text=platform).pack(
                side="left", padx=4)
        fmt_var = tk.StringVar(value="jpg")
        ttk.Combobox(plat_row, textvariable=fmt_var, values=["jpg", "png"],
                     state="readonly", width=8).pack(side="left", padx=8)
        previews = ttk.Frame(dialog)
        previews.pack(fill="both", expand=True, padx=10, pady=6)
        before_label = ttk.Label(previews, text="Trước")
        before_label.pack(side="left", padx=8)
        after_label = ttk.Label(previews, text="Sau (bấm Xem trước)")
        after_label.pack(side="left", padx=8)
        photos = {}

        def style_kwargs():
            style = self._style()
            return {
                "bg_kind": bg_kind_var.get(),
                "bg_color": image_tools.parse_color(bg_color_var.get(),
                                                    (255, 255, 255)),
                "bg_color2": image_tools.parse_color(bg_color2_var.get(),
                                                     (255, 255, 255)),
                "tolerance": int(tolerance_var.get()),
                "feather": 2,
                "product_scale": int(scale_var.get()) / 100,
                "shadow": shadow_var.get(),
                "frame_color": style["frame_color"],
                "frame_thickness": style["frame_thickness"],
                "label_text": style["label_text"],
                "label_position": style["label_position"],
                "label_bg": style["label_bg"],
                "label_fg": style["label_fg"],
                "watermark_text": watermark_var.get().strip(),
            }

        def preview():
            try:
                from PIL import Image, ImageTk

                with Image.open(self.image_paths[0]) as image:
                    before = image.convert("RGB").copy()
                    bg_image = None
                    if bg_image_path["path"]:
                        with Image.open(bg_image_path["path"]) as opened:
                            bg_image = opened.convert("RGB").copy()
                    after = image_tools.compose_product_image(
                        image, size=(640, 640), bg_image=bg_image,
                        **style_kwargs())
                before.thumbnail((300, 300))
                after.thumbnail((300, 300))
                photos["before"] = ImageTk.PhotoImage(before)
                photos["after"] = ImageTk.PhotoImage(after)
                before_label.configure(image=photos["before"], text="")
                after_label.configure(image=photos["after"], text="")
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("Không xem trước được", str(exc))

        def export():
            warnings = ai_assist.validate_image_source(
                source_var.get(), confirmed_var.get())
            if warnings:
                messagebox.showwarning("Nguồn ảnh", "\n".join(warnings))
                return
            platforms = [p for p, v in platform_vars.items() if v.get()]
            if not platforms:
                messagebox.showinfo("Chưa chọn sàn",
                                    "Hãy chọn ít nhất một kích thước.")
                return
            out_dir = self.vars["out_dir"].get().strip() or str(
                Path(self.image_paths[0]).parent / "anh-ghep-nen")
            outputs, errors = image_tools.export_product_images(
                self.image_paths, out_dir, platforms=platforms,
                compose=True, fmt=fmt_var.get(),
                bg_image_path=bg_image_path["path"], **style_kwargs())
            self._save_image_source(source_var, granted_var, product_var)
            message = (f"Đã xuất {len(outputs)} ảnh ghép nền tại:\n"
                       f"{out_dir}\nNguồn ảnh đã ghi kèm sản phẩm "
                       "(nếu đã chọn).")
            if errors:
                message += "\n\nFile lỗi:\n" + "\n".join(errors)
            messagebox.showinfo("Đã xuất ảnh", message)

        btns = ttk.Frame(dialog)
        btns.pack(pady=10)
        ttk.Button(btns, text="Xem trước trước/sau",
                   command=preview).pack(side="left", padx=4)
        ttk.Button(btns, text="Xuất hàng loạt cùng một nền",
                   command=export).pack(side="left", padx=4)
        preview()

    def ai_image_plan(self):
        products = self.db.list_all("products", "id ASC")
        dialog = tk.Toplevel(self)
        dialog.title("AI gợi ý bộ ảnh sản phẩm của mình")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        ttk.Label(dialog, text="Groq chỉ gợi ý bằng chữ (bố cục, màu "
                               "nền, chữ trên ảnh, prompt minh họa) — "
                               "không xử lý ảnh. Ảnh dùng thật phải là "
                               "ảnh của mình/NCC cấp quyền.",
                  wraplength=720).pack(anchor="w", padx=10, pady=8)
        labels = [f"{p['id']} - {p['ten']}" for p in products] or \
            ["(chưa có sản phẩm)"]
        product_var = tk.StringVar(value=labels[0])
        ttk.Combobox(dialog, textvariable=product_var, values=labels,
                     width=56).pack(fill="x", padx=10, pady=4)
        source_var = tk.StringVar()
        ttk.Label(dialog, textvariable=source_var, wraplength=720,
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10)
        text = tk.Text(dialog, width=92, height=20, wrap="word")
        text.pack(fill="both", expand=True, padx=10, pady=6)
        state = {}

        def current_product():
            label = product_var.get()
            if " - " in label:
                return self.db.get("products",
                                   int(label.split(" - ")[0])) or {}
            return {"ten": label}

        def render_rule():
            product = current_product()
            plan = ai_assist.suggest_image_plan(
                product, len(self.image_paths))
            background = ai_assist.suggest_background(product)
            prompt = ai_assist.image_generation_prompt(product)
            state["prompt"] = prompt["prompt"]
            source_var.set("Nguồn gợi ý: " + ai_assist.SOURCE_RULE)
            lines = [f"Nền gợi ý: {background['color']} — "
                     f"{background['style']}", ""]
            for shot in plan:
                lines.append(f"• {shot['vai_tro']} ({shot['trang_thai']}): "
                             f"{shot['mo_ta']} · Chữ trên ảnh: "
                             f"{shot['chu_tren_anh']}")
            lines += ["", "Prompt tạo ảnh minh họa (dùng công cụ bên "
                          "ngoài nếu muốn):", prompt["prompt"], "",
                      "⚠ " + prompt["warning"]]
            text.delete("1.0", "end")
            text.insert("1.0", "\n".join(lines))

        def refine():
            store, key = groq_key_or_none()
            if not key:
                if messagebox.askyesno(
                        "Chưa có khóa Groq",
                        "Bản hiện tại là " + ai_assist.SOURCE_RULE
                        + ".\nMở Cài đặt (tab Sao lưu) để dán khóa?"):
                    dialog.destroy()
                    self.app.show_tab("Sao lưu")
                return
            product = current_product()

            def done(result):
                state["prompt"] = result["prompt"]
                source_var.set("Nguồn gợi ý: " + ai_assist.SOURCE_AI)
                lines = [f"Nền gợi ý: {result['background']['color']} — "
                         f"{result['background']['style']}", ""]
                for shot in result["shots"]:
                    lines.append(f"• {shot['vai_tro']}: {shot['mo_ta']} "
                                 f"· Chữ trên ảnh: "
                                 f"{shot['chu_tren_anh']}")
                lines += ["", "Prompt tạo ảnh minh họa:",
                          result["prompt"], "", "⚠ " + result["warning"]]
                text.delete("1.0", "end")
                text.insert("1.0", "\n".join(lines))
            run_groq_async(
                dialog,
                lambda: ai_assist.groq_image_plan(
                    key, product, model=store.load_model()),
                done, status_var=source_var)

        btns = ttk.Frame(dialog)
        btns.pack(pady=10)
        ttk.Button(btns, text="Gợi ý theo quy tắc",
                   command=render_rule).pack(side="left", padx=4)
        ttk.Button(btns, text="Nhờ AI Groq gợi ý",
                   command=refine).pack(side="left", padx=4)
        ttk.Button(btns, text="Sao chép prompt minh họa",
                   command=lambda: copy_text(
                       dialog, state.get("prompt", ""))).pack(
                           side="left", padx=4)
        render_rule()

    def photo_guide(self):
        dialog = tk.Toplevel(self)
        dialog.title("Chụp nhanh sản phẩm + xin ảnh nhà cung cấp")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        guide = tk.Text(dialog, width=92, height=18, wrap="word")
        guide.insert("1.0", ai_assist.PHOTO_GUIDE)
        guide.pack(fill="both", expand=True, padx=10, pady=8)
        row = ttk.Frame(dialog)
        row.pack(fill="x", padx=10, pady=4)
        ttk.Label(row, text="Tên shop:").pack(side="left")
        shop_var = tk.StringVar()
        ttk.Entry(row, textvariable=shop_var, width=24).pack(
            side="left", padx=6)
        ttk.Label(row, text="Sản phẩm:").pack(side="left")
        product_var = tk.StringVar()
        ttk.Entry(row, textvariable=product_var, width=30).pack(
            side="left", padx=6)
        template = tk.Text(dialog, width=92, height=9, wrap="word")
        template.pack(fill="x", padx=10, pady=6)

        def render_template():
            template.delete("1.0", "end")
            template.insert("1.0", ai_assist.supplier_image_request(
                shop_var.get().strip(), product_var.get().strip()))
        btns = ttk.Frame(dialog)
        btns.pack(pady=10)
        ttk.Button(btns, text="Điền mẫu tin xin ảnh NCC",
                   command=render_template).pack(side="left", padx=4)
        ttk.Button(btns, text="Sao chép mẫu tin",
                   command=lambda: copy_text(
                       dialog, template.get("1.0", "end-1c"))).pack(
                           side="left", padx=4)
        render_template()

    def make_chart(self):
        rows = image_tools.parse_size_rows(
            self.chart_text.get("1.0", "end-1c"))
        if len(rows) < 2:
            messagebox.showwarning(
                "Chưa đủ dữ liệu",
                "Hãy nhập dòng tiêu đề và ít nhất một dòng size.")
            return
        path = filedialog.asksaveasfilename(
            title="Lưu ảnh bảng size", defaultextension=".png",
            filetypes=[("PNG", "*.png")], initialfile="bang-size.png")
        if not path:
            return
        try:
            image_tools.save_size_chart(
                rows, path, title=self.chart_title.get().strip()
                or "BẢNG QUY ĐỔI KÍCH CỠ")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Không tạo được ảnh", str(exc))
            return
        messagebox.showinfo("Đã tạo", f"Đã tạo ảnh bảng size:\n{path}")


class PrintFilesTab(ttk.Frame):
    """Quản lý file in đơn: liệt kê PDF trong thư mục, mở/in hàng loạt."""

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app
        self.db = app.db
        self.pdf_paths = []
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="Thư mục file in (PDF):").pack(side="left")
        self.folder_var = tk.StringVar(value="")
        ttk.Entry(bar, textvariable=self.folder_var).pack(
            side="left", fill="x", expand=True, padx=6)
        ttk.Button(bar, text="Chọn thư mục…",
                   command=self.choose_folder).pack(side="left")
        ttk.Button(bar, text="Làm mới", command=self.refresh).pack(
            side="left", padx=6)
        self.tree = ttk.Treeview(
            self, columns=("ten", "kich_thuoc", "sua_luc"),
            show="headings", selectmode="extended")
        for key, title, width in [("ten", "Tên file PDF", 520),
                                  ("kich_thuoc", "Dung lượng", 120),
                                  ("sua_luc", "Sửa lúc", 160)]:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width)
        self.tree.pack(fill="both", expand=True)
        btns = ttk.Frame(self)
        btns.pack(fill="x", pady=8)
        ttk.Button(btns, text="Mở file đã chọn",
                   command=self.open_selected).pack(side="left")
        ttk.Button(btns, text="In file đã chọn",
                   command=lambda: self.print_files(selected_only=True)).pack(
                       side="left", padx=6)
        ttk.Button(btns, text="In tất cả trong thư mục",
                   command=lambda: self.print_files(
                       selected_only=False)).pack(side="left")
        if self._pdf_lib() is not None:
            ttk.Button(btns, text="Gộp PDF đã chọn…",
                       command=self.merge_selected).pack(side="left", padx=6)
        ttk.Label(self, text="Giữ Ctrl để chọn nhiều file. In dùng máy in "
                             "mặc định của Windows; nếu máy chưa cài phần "
                             "mềm đọc PDF, app sẽ báo để bạn mở file in "
                             "thủ công.",
                  wraplength=1000).pack(anchor="w")

    @staticmethod
    def _pdf_lib():
        for name in ("pypdf", "PyPDF2"):
            try:
                __import__(name)
                return name
            except Exception:
                continue
        return None

    def choose_folder(self):
        folder = filedialog.askdirectory(title="Thư mục chứa file in PDF")
        if folder:
            self.folder_var.set(folder)
            self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        self.pdf_paths = []
        folder = self.folder_var.get().strip()
        if not folder or not Path(folder).is_dir():
            return
        files = sorted(Path(folder).glob("*.pdf"),
                       key=lambda p: p.stat().st_mtime, reverse=True)
        files += sorted(Path(folder).glob("*.PDF"),
                        key=lambda p: p.stat().st_mtime, reverse=True)
        seen = set()
        for path in files:
            if str(path) in seen:
                continue
            seen.add(str(path))
            stat = path.stat()
            self.pdf_paths.append(str(path))
            self.tree.insert(
                "", "end", iid=str(len(self.pdf_paths) - 1),
                values=(path.name,
                        f"{stat.st_size / 1024:.0f} KB",
                        datetime.fromtimestamp(
                            stat.st_mtime).strftime("%d/%m/%Y %H:%M")))

    def _selected_paths(self):
        return [self.pdf_paths[int(iid)] for iid in self.tree.selection()]

    def open_selected(self):
        paths = self._selected_paths()
        if not paths:
            messagebox.showinfo("Chưa chọn file",
                                "Hãy chọn file PDF cần mở.")
            return
        for path in paths:
            self._open_file(path)

    @staticmethod
    def _open_file(path):
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa: S606 - mở file của người dùng
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])

    def print_files(self, selected_only=True):
        paths = self._selected_paths() if selected_only else self.pdf_paths
        if not paths:
            messagebox.showinfo(
                "Chưa có file",
                "Hãy chọn thư mục/file PDF cần in trước.")
            return
        if not sys.platform.startswith("win"):
            messagebox.showinfo(
                "In thủ công",
                "In trực tiếp chỉ hỗ trợ trên Windows. App sẽ mở file "
                "để bạn in bằng Ctrl+P.")
            for path in paths:
                self._open_file(path)
            return
        failed = []
        for path in paths:
            try:
                os.startfile(path, "print")  # noqa: S606
            except OSError as exc:
                failed.append(f"{Path(path).name}: {exc}")
        if failed:
            messagebox.showwarning(
                "Một số file chưa in được",
                "Máy có thể chưa cài phần mềm đọc PDF/máy in mặc định.\n"
                + "\n".join(failed)
                + "\nHãy mở file và in thủ công bằng Ctrl+P.")
        else:
            messagebox.showinfo(
                "Đã gửi lệnh in",
                f"Đã gửi {len(paths)} file tới máy in mặc định.")

    def merge_selected(self):
        paths = self._selected_paths()
        if len(paths) < 2:
            messagebox.showinfo("Chưa đủ file",
                                "Hãy chọn ít nhất 2 file PDF để gộp.")
            return
        dest = filedialog.asksaveasfilename(
            title="Lưu PDF đã gộp", defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf")], initialfile="don-da-gop.pdf")
        if not dest:
            return
        lib = self._pdf_lib()
        module = __import__(lib)
        writer = module.PdfWriter()
        for path in paths:
            reader = module.PdfReader(path)
            for page in reader.pages:
                writer.add_page(page)
        with open(dest, "wb") as fh:
            writer.write(fh)
        messagebox.showinfo("Đã gộp", f"Đã gộp {len(paths)} file:\n{dest}")


class TasksTab(ttk.Frame):
    """Trung tâm việc cần làm + AI tóm tắt & ưu tiên (không quét sàn)."""

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app
        self.db = app.db
        self.tasks = []
        self.ranked = {"source": ai_assist.SOURCE_RULE, "summary": "",
                       "tasks": []}
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Button(bar, text="Làm mới", command=self.refresh).pack(
            side="left")
        ttk.Button(bar, text="AI tóm tắt & ưu tiên",
                   command=self.ai_prioritize).pack(side="left", padx=6)
        ttk.Button(bar, text="Mở việc đã chọn (tab + shop)",
                   command=self.open_task_shop).pack(side="left")
        ttk.Label(bar, text="Việc tới hạn đẩy/Flash Sale, đơn chờ, tồn "
                            "kho thấp — bấm đúp là nhảy tới tab/shop để "
                            "bạn xác nhận.").pack(side="left", padx=8)
        self.summary_var = tk.StringVar()
        ttk.Label(self, textvariable=self.summary_var, wraplength=1100,
                  font=("Segoe UI", 10, "bold")).pack(anchor="w",
                                                      pady=(0, 6))
        self.tree = ttk.Treeview(
            self, columns=("loai", "shop", "noi_dung", "hanh_dong"),
            show="headings", selectmode="browse")
        for key, title, width in [("loai", "Loại việc", 150),
                                  ("shop", "Sàn / Shop", 200),
                                  ("noi_dung", "Nội dung", 420),
                                  ("hanh_dong", "Hành động gợi ý", 360)]:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda _e: self.open_task_shop())
        self.refresh()

    def refresh(self):
        tasks = self.db.task_list()
        allowed = self.app.allowed_shop_ids()
        if allowed is not None:
            tasks = [t for t in tasks if t.get("shop_id") in allowed
                     or t.get("shop_id") is None]
        self.ranked = ai_assist.rank_tasks(tasks)
        self._render()

    def _render(self):
        self.tasks = self.ranked.get("tasks") or []
        self.summary_var.set(
            f"[{self.ranked.get('source', '')}] "
            + self.ranked.get("summary", ""))
        self.tree.delete(*self.tree.get_children())
        for idx, task in enumerate(self.tasks):
            self.tree.insert(
                "", "end", iid=str(idx),
                values=(task["loai"],
                        f"{task.get('san', '')} / "
                        f"{task.get('ten_shop', '')}",
                        task["noi_dung"], task.get("action", "")))

    def ai_prioritize(self):
        if not self.tasks:
            messagebox.showinfo("Chưa có việc",
                                "Chưa có việc nào để ưu tiên.")
            return
        store, key = groq_key_or_none()
        if not key:
            if messagebox.askyesno(
                    "Chưa có khóa Groq",
                    "Danh sách hiện tại là " + ai_assist.SOURCE_RULE
                    + ".\nMở Cài đặt (tab Sao lưu) để dán khóa?"):
                self.app.show_tab("Sao lưu")
            return
        raw_tasks = [{k: v for k, v in t.items()
                      if k not in ("score", "tab", "action", "index")}
                     for t in self.tasks]
        run_groq_async(
            self,
            lambda: ai_assist.groq_prioritize_tasks(
                key, raw_tasks, model=store.load_model()),
            lambda result: (setattr(self, "ranked", result),
                            self._render()),
            status_var=self.summary_var)

    def open_task_shop(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Chưa chọn việc",
                                "Hãy chọn một việc trong danh sách.")
            return
        task = self.tasks[int(sel[0])]
        if task.get("tab"):
            self.app.show_tab(task["tab"])
        shop = self.db.get("shops", task["shop_id"]) \
            if task.get("shop_id") else None
        if shop:
            self.app.open_shop_window(shop)

class PromotionsTab(CrudTab):
    table = "promotions"
    columns = [("loai", "Loại", 150), ("ten", "Tên chương trình", 220),
               ("ma", "Mã", 110), ("muc_giam", "Mức giảm", 130),
               ("ten_shop", "Shop", 150), ("bat_dau", "Bắt đầu", 140),
               ("trang_thai", "Trạng thái", 110)]
    fields = [
        ("loai", "Loại", "combo", logic.PROMOTION_TYPES),
        ("ten", "Tên chương trình *", "entry", None),
        ("ma", "Mã voucher", "entry", None),
        ("muc_giam", "Mức giảm", "entry", None),
        ("dieu_kien", "Điều kiện", "text", None),
        ("shop_label", "Shop", "combo", ["(chưa gắn shop)"]),
        ("bat_dau", "Bắt đầu", "entry", None),
        ("ket_thuc", "Kết thúc", "entry", None),
        ("trang_thai", "Trạng thái", "combo", logic.PROMOTION_STATUSES),
        ("ghi_chu", "Ghi chú", "text", None),
    ]

    def refresh(self):
        super().refresh()
        shops = self.db.list_all("shops", "id ASC")
        labels = ["(chưa gắn shop)"] + [
            f"{s['id']} - {s['ten_shop']} ({s['san']})" for s in shops]
        for child in self.form.winfo_children():
            if isinstance(child, ttk.Combobox) and \
                    str(child.cget("textvariable")) == \
                    str(self.vars["shop_label"]):
                child.configure(values=labels)

    def display_row(self, row):
        values = super().display_row(row)
        values[5] = logic.format_datetime(row.get("bat_dau"))
        return values

    def load_row(self, row):
        super().load_row(row)
        if row.get("shop_id"):
            shop = self.db.get("shops", row["shop_id"])
            if shop:
                self.vars["shop_label"].set(
                    f"{shop['id']} - {shop['ten_shop']} ({shop['san']})")
        self.vars["bat_dau"].set((row.get("bat_dau") or "")[:16])
        self.vars["ket_thuc"].set((row.get("ket_thuc") or "")[:16])

    def collect(self):
        data = super().collect()
        label = data.pop("shop_label", "")
        shop_id, shop_name, platform = None, "", "Shopee"
        if " - " in label:
            shop_id = int(label.split(" - ")[0])
            shop = self.db.get("shops", shop_id)
            if shop:
                shop_name, platform = shop["ten_shop"], shop["san"]
        data.update({"shop_id": shop_id, "ten_shop": shop_name,
                     "san": platform})
        for key in ("bat_dau", "ket_thuc"):
            data[key] = logic.to_iso(data[key]) if data[key] else ""
        return data

    def validate(self, data):
        return [] if data["ten"] else ["Hãy nhập tên chương trình."]

    def build_actions(self, buttons):
        ttk.Button(buttons, text="Mở shop để tạo khuyến mãi thật",
                   command=self.open_shop).pack(side="left", padx=6)
        ttk.Label(buttons, text="App lập kế hoạch/nhắc việc; tạo voucher/"
                                "combo thật trên Seller Centre.").pack(
                                    side="left")

    def open_shop(self):
        row = self.selected_row()
        shop = self.db.get("shops", row["shop_id"]) \
            if row and row.get("shop_id") else None
        if shop:
            self.app.open_shop_window(shop)
        else:
            messagebox.showinfo("Chưa gắn shop",
                                "Hãy gắn shop cho chương trình trước.")


class RemarketingTab(ttk.Frame):
    """Chăm sóc khách cũ an toàn: gửi tay từng người, không hàng loạt."""

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app
        self.db = app.db
        self.customers = []
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="Shop (lần mua gần nhất):").pack(side="left")
        self.shop_var = tk.StringVar(value="")
        ttk.Entry(bar, textvariable=self.shop_var, width=22).pack(
            side="left", padx=4)
        ttk.Label(bar, text="Chưa mua lại từ (ngày):").pack(side="left")
        self.days_var = tk.StringVar(value="30")
        ttk.Entry(bar, textvariable=self.days_var, width=8).pack(
            side="left", padx=4)
        ttk.Button(bar, text="Lọc khách cũ", command=self.refresh).pack(
            side="left")
        self.tree = ttk.Treeview(
            self, columns=("ten", "sdt", "lan_mua", "so_ngay", "lien_he"),
            show="headings", selectmode="browse", height=9)
        for key, title, width in [("ten", "Khách", 180), ("sdt", "SĐT", 120),
                                  ("lan_mua", "Mua gần nhất", 150),
                                  ("so_ngay", "Số ngày", 80),
                                  ("lien_he", "Đã liên hệ lúc", 150)]:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width)
        self.tree.pack(fill="x")
        ttk.Label(self, text="Nội dung tin (biến {ten_khach} {ten_shop}):"
                  ).pack(anchor="w", pady=(8, 2))
        self.text = tk.Text(self, height=4, wrap="word")
        self.text.pack(fill="x")
        self.text.insert(
            "1.0", "Dạ {ten_shop} gửi {ten_khach} ưu đãi riêng cho khách "
                   "cũ. {ten_khach} ghé shop xem thêm sản phẩm mới nhé.")
        btns = ttk.Frame(self)
        btns.pack(fill="x", pady=8)
        ttk.Button(btns, text="Sao chép tin cho khách đã chọn",
                   command=self.copy_message).pack(side="left")
        ttk.Button(btns, text="Mở shop để nhắn tay",
                   command=self.open_shop).pack(side="left", padx=6)
        ttk.Button(btns, text="Đánh dấu đã liên hệ",
                   command=self.mark_contacted).pack(side="left")
        ttk.Label(self, text="Gửi tay từng khách trên trang chat của sàn/"
                             "Zalo — app không gửi hàng loạt tự động.",
                  wraplength=900).pack(anchor="w")
        self.refresh()

    def refresh(self):
        try:
            days = int(self.days_var.get() or 0)
        except ValueError:
            days = 0
        self.customers = self.db.remarketing_customers(
            shop_name=self.shop_var.get().strip(), min_days_since=days)
        self.tree.delete(*self.tree.get_children())
        for idx, c in enumerate(self.customers):
            self.tree.insert(
                "", "end", iid=str(idx),
                values=(c["ten_khach"], c.get("sdt", ""),
                        logic.format_datetime(c.get("lan_mua_gan_nhat")),
                        c.get("so_ngay_tu_lan_mua")
                        if c.get("so_ngay_tu_lan_mua") is not None else "—",
                        logic.format_datetime(c.get("da_lien_he_luc"))))

    def _selected(self):
        sel = self.tree.selection()
        return self.customers[int(sel[0])] if sel else None

    def copy_message(self):
        customer = self._selected()
        if not customer:
            messagebox.showinfo("Chưa chọn khách",
                                "Hãy chọn một khách trong danh sách.")
            return
        filled = logic.fill_template(
            self.text.get("1.0", "end-1c").strip(),
            ten_khach=customer["ten_khach"],
            ten_shop=customer.get("shop_lan_mua") or "shop")
        self.clipboard_clear()
        self.clipboard_append(filled)
        messagebox.showinfo("Đã sao chép",
                            "Dán vào khung chat để gửi tay cho khách này.")

    def open_shop(self):
        customer = self._selected()
        shop = None
        if customer and customer.get("shop_lan_mua"):
            for candidate in self.db.list_all("shops"):
                if candidate["ten_shop"] == customer["shop_lan_mua"]:
                    shop = candidate
                    break
        if shop:
            self.app.open_shop_window(shop)
        else:
            open_url(logic.SELLER_CENTRE_URLS["Zalo"])

    def mark_contacted(self):
        customer = self._selected()
        if not customer:
            messagebox.showinfo("Chưa chọn khách",
                                "Hãy chọn một khách trong danh sách.")
            return
        self.db.mark_remarketing_contacted(
            customer["id"], customer["ten_khach"],
            ten_shop=customer.get("shop_lan_mua", ""))
        self.refresh()


class StaffTab(ttk.Frame):
    """Tài khoản nhân viên cục bộ + gán shop (PIN lưu dạng hash)."""

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app
        self.db = app.db
        ttk.Label(self, text="Phân quyền nhân viên trong app (cục bộ). "
                             "Nhân viên chỉ thấy shop được gán, không vào "
                             "được Sao lưu/Nhân viên. Không chia sẻ mật "
                             "khẩu sàn — mỗi người tự đăng nhập trong cửa "
                             "sổ shop được gán.",
                  wraplength=980).pack(anchor="w", pady=(0, 8))
        self.tree = ttk.Treeview(
            self, columns=("ten", "vai_tro", "shops", "trang_thai"),
            show="headings", height=8)
        for key, title, width in [("ten", "Tên", 200),
                                  ("vai_tro", "Vai trò", 130),
                                  ("shops", "Shop được gán", 420),
                                  ("trang_thai", "Trạng thái", 130)]:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width)
        self.tree.pack(fill="x")
        self.name_var = tk.StringVar()
        self.role_var = tk.StringVar(value="Nhân viên")
        self.pin_var = tk.StringVar()
        for label, var, show in [("Tên *", self.name_var, ""),
                                 ("Mã PIN *", self.pin_var, "•")]:
            row = ttk.Frame(self)
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=label, width=16).pack(side="left")
            ttk.Entry(row, textvariable=var, show=show, width=30).pack(
                side="left")
        row = ttk.Frame(self)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="Vai trò", width=16).pack(side="left")
        ttk.Combobox(row, textvariable=self.role_var,
                     values=logic.STAFF_ROLES, width=28,
                     state="readonly").pack(side="left")
        ttk.Label(self, text="Shop được gán (giữ Ctrl chọn nhiều; chủ shop "
                             "thấy tất cả):").pack(anchor="w", pady=(6, 2))
        self.shop_list = tk.Listbox(self, selectmode="multiple", height=6,
                                    exportselection=False)
        self.shop_list.pack(fill="x")
        btns = ttk.Frame(self)
        btns.pack(fill="x", pady=8)
        ttk.Button(btns, text="Tạo tài khoản", command=self.create).pack(
            side="left")
        ttk.Button(btns, text="Xóa tài khoản đã chọn",
                   command=self.delete).pack(side="left", padx=6)
        ttk.Button(btns, text="Đăng nhập / đổi người dùng…",
                   command=lambda: self.app.login_dialog()).pack(side="left")
        self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        shops = {s["id"]: s["ten_shop"]
                 for s in self.db.list_all("shops")}
        for staff in self.db.list_all("staff", "id ASC"):
            assigned = ", ".join(
                shops.get(sid, str(sid))
                for sid in self.db.staff_shop_ids(staff["id"]))
            self.tree.insert(
                "", "end", iid=str(staff["id"]),
                values=(staff["ten"], staff["vai_tro"],
                        assigned or "(tất cả)" if staff["vai_tro"]
                        == "Chủ shop" else assigned,
                        staff["trang_thai"]))
        self.shops = self.db.list_all("shops", "id ASC")
        self.shop_list.delete(0, "end")
        for shop in self.shops:
            self.shop_list.insert(
                "end", f"{shop['id']} - {shop['ten_shop']} ({shop['san']})")

    def create(self):
        name = self.name_var.get().strip()
        pin = self.pin_var.get().strip()
        if not name or not pin:
            messagebox.showwarning("Thiếu thông tin",
                                   "Hãy nhập tên và mã PIN.")
            return
        shop_ids = [self.shops[i]["id"]
                    for i in self.shop_list.curselection()]
        try:
            self.db.create_staff(name, self.role_var.get(), pin, shop_ids)
        except ValueError as exc:
            messagebox.showwarning("Chưa tạo được", str(exc))
            return
        self.pin_var.set("")
        self.refresh()
        messagebox.showinfo("Đã tạo", f"Đã tạo tài khoản '{name}'.")

    def delete(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Chưa chọn", "Hãy chọn tài khoản cần xóa.")
            return
        if messagebox.askyesno("Xóa tài khoản?",
                               "Xóa tài khoản nhân viên đã chọn?"):
            staff_id = int(sel[0])
            self.db.set_staff_shops(staff_id, [])
            self.db.delete("staff", staff_id)
            self.refresh()


class ReportTab(ttk.Frame):
    """Báo cáo doanh thu từ đơn đã ghi + biểu đồ cột Canvas."""

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app
        self.db = app.db
        self.report_rows = []
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="Gom theo:").pack(side="left")
        self.group_var = tk.StringVar(value="Ngày")
        ttk.Combobox(bar, textvariable=self.group_var,
                     values=["Ngày", "Shop", "Sàn"], width=12,
                     state="readonly").pack(side="left", padx=4)
        ttk.Button(bar, text="Xem báo cáo", command=self.refresh).pack(
            side="left")
        ttk.Button(bar, text="Xuất CSV báo cáo",
                   command=self.export_csv).pack(side="left", padx=6)
        self.tree = ttk.Treeview(
            self, columns=("nhom", "so_don", "doanh_thu"),
            show="headings", height=9)
        for key, title, width in [("nhom", "Nhóm", 260),
                                  ("so_don", "Số đơn", 100),
                                  ("doanh_thu", "Doanh thu", 180)]:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width)
        self.tree.pack(fill="x")
        self.canvas = tk.Canvas(self, height=220, bg="white")
        self.canvas.pack(fill="both", expand=True, pady=8)
        ttk.Label(self, text="Sản phẩm bán chạy (theo đơn đã ghi):",
                  font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.top_text = tk.Text(self, height=6, wrap="word")
        self.top_text.pack(fill="x")
        self.refresh()

    def refresh(self):
        group = {"Ngày": "ngay", "Shop": "shop", "Sàn": "san"}[
            self.group_var.get()]
        orders = self.db.list_all("orders")
        self.report_rows = logic.revenue_report(orders, group)
        self.tree.delete(*self.tree.get_children())
        for row in self.report_rows:
            self.tree.insert(
                "", "end",
                values=(row["nhom"], row["so_don"],
                        logic.format_money(row["doanh_thu"])))
        self._draw_chart()
        top = logic.top_products(orders)
        self.top_text.delete("1.0", "end")
        self.top_text.insert(
            "1.0", "\n".join(
                f"{i + 1}. {t['san_pham']} — {t['so_don']} đơn — "
                f"{logic.format_money(t['doanh_thu'])}"
                for i, t in enumerate(top))
            or "Chưa có đơn nào được ghi.")

    def _draw_chart(self):
        self.canvas.delete("all")
        rows = self.report_rows[-14:]
        if not rows:
            self.canvas.create_text(
                20, 20, anchor="nw",
                text="Chưa có doanh thu để vẽ biểu đồ.")
            return
        width = max(self.canvas.winfo_width(), 640)
        height = 220
        max_value = max(r["doanh_thu"] for r in rows) or 1
        slot = (width - 40) / len(rows)
        for idx, row in enumerate(rows):
            bar_h = (height - 60) * row["doanh_thu"] / max_value
            x0 = 20 + idx * slot + 4
            x1 = 20 + (idx + 1) * slot - 4
            self.canvas.create_rectangle(
                x0, height - 36 - bar_h, x1, height - 36,
                fill="#ee4d2d", outline="")
            self.canvas.create_text(
                (x0 + x1) / 2, height - 30, anchor="n",
                text=str(row["nhom"])[-10:], font=("Segoe UI", 8))
            self.canvas.create_text(
                (x0 + x1) / 2, height - 42 - bar_h, anchor="s",
                text=logic.format_money(row["doanh_thu"]),
                font=("Segoe UI", 8))

    def export_csv(self):
        path = filedialog.asksaveasfilename(
            title="Xuất báo cáo CSV", defaultextension=".csv",
            filetypes=[("CSV", "*.csv")], initialfile="bao-cao.csv")
        if path:
            Path(path).write_text(
                "\ufeff" + logic.report_csv(self.report_rows),
                encoding="utf-8")
            messagebox.showinfo("Đã xuất", f"Đã xuất báo cáo:\n{path}")


class TranslateTab(ttk.Frame):
    """Hỗ trợ quét & dịch khi order hàng: mở công cụ dịch chính thức."""

    def __init__(self, master, app):
        super().__init__(master, padding=12)
        self.app = app
        self.db = app.db
        ttk.Label(self, text="Dán văn bản tiếng Trung/Anh cần dịch:",
                  font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.text = tk.Text(self, height=8, wrap="word")
        self.text.pack(fill="both", expand=True, pady=8)
        btns = ttk.Frame(self)
        btns.pack(fill="x")
        ttk.Button(btns, text="Dịch Trung → Việt (Google Translate)",
                   command=lambda: self._translate("zh-CN")).pack(
                       side="left")
        ttk.Button(btns, text="Dịch Anh → Việt",
                   command=lambda: self._translate("en")).pack(
                       side="left", padx=6)
        ttk.Button(btns, text="Dịch ảnh chứa chữ (Google Translate ảnh)",
                   command=lambda: open_url(
                       logic.GOOGLE_TRANSLATE_IMAGE_URL)).pack(side="left")
        ttk.Button(btns, text="Quét ảnh bằng Google Lens",
                   command=lambda: open_url(logic.GOOGLE_LENS_URL)).pack(
                       side="left", padx=6)
        ttk.Button(btns, text="AI dịch bằng Groq",
                   command=self._translate_groq).pack(side="left")
        ttk.Label(self, text="Bản dịch AI (kiểm tra lại trước khi dùng):",
                  font=("Segoe UI", 11, "bold")).pack(anchor="w",
                                                      pady=(10, 4))
        self.ai_result = tk.Text(self, height=8, wrap="word")
        self.ai_result.pack(fill="both", expand=True)
        ttk.Label(self, text="App không tự OCR và không gửi ảnh/văn bản "
                             "đi đâu — chỉ khi bạn bấm nút, trình duyệt "
                             "mở công cụ dịch của Google với văn bản đã "
                             "điền sẵn để bạn kiểm tra và gửi.",
                  wraplength=900).pack(anchor="w", pady=12)

    def refresh(self):
        pass

    def _translate(self, source):
        text = self.text.get("1.0", "end-1c").strip()
        if not text:
            messagebox.showinfo("Chưa có văn bản",
                                "Hãy dán văn bản cần dịch trước.")
            return
        open_url(logic.translate_url(text, source=source))

    def _translate_groq(self):
        text = self.text.get("1.0", "end-1c").strip()
        if not text:
            messagebox.showinfo("Chưa có văn bản",
                                "Hãy dán văn bản cần dịch trước.")
            return
        store = groq_ai.GroqKeyStore()
        key = store.load_key()
        if not key:
            messagebox.showinfo(
                "Chưa có khóa Groq",
                "Vào Cài đặt (tab Sao lưu) → AI Groq để dán khóa miễn "
                "phí của bạn trước.")
            return
        self.ai_result.delete("1.0", "end")
        self.ai_result.insert("1.0", "Đang dịch bằng Groq AI…")

        def worker():
            try:
                result = groq_ai.translate_text(
                    key, text, model=store.load_model())
            except groq_ai.GroqError as exc:
                result = f"Không dịch được: {exc}"
            def show():
                self.ai_result.delete("1.0", "end")
                self.ai_result.insert("1.0", result)
            self.after(0, show)
        threading.Thread(target=worker, daemon=True).start()


class CopyProductsTab(ttk.Frame):
    """Màn hình Sao chép sản phẩm: 3 thẻ + bảng chọn hàng loạt.

    Chỉ sao chép sản phẩm của chính người dùng trong kho/shop của họ,
    hoặc tạo bản nháp từ link để tự bổ sung — không cào trang, ảnh hay
    mô tả của shop khác.
    """

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app
        self.db = app.db
        self.checked = set()
        self.products = []

        cards = ttk.Frame(self)
        cards.pack(fill="x", pady=(0, 8))
        card_defs = [
            ("Sao chép qua link",
             "Dán link sản phẩm của bạn, app nhận diện sàn + mã và tạo "
             "bản nháp để bổ sung.", self.copy_by_link),
            ("Sao chép qua shop",
             "Nhân bản sản phẩm từ shop của bạn sang shop/sàn khác "
             "thành bản nháp.", self.copy_by_shop),
            ("Quản lý phiên bản",
             "Nhiều phiên bản tên/mô tả/giá/ảnh cho cùng sản phẩm, dùng "
             "cho các shop khác nhau.", self.manage_versions),
        ]
        for title, desc, cmd in card_defs:
            card = ttk.LabelFrame(cards, text=title, padding=10)
            card.pack(side="left", fill="both", expand=True, padx=4)
            ttk.Label(card, text=desc, wraplength=300).pack(anchor="w")
            ttk.Button(card, text=title + "…", command=cmd).pack(
                anchor="w", pady=(8, 0))

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 6))
        self.count_var = tk.StringVar(value="Tất cả 0 sp · 0 đã chọn")
        ttk.Label(bar, textvariable=self.count_var,
                  font=("Segoe UI", 10, "bold")).pack(side="left")
        ttk.Label(bar, text="  Tìm theo tên sản phẩm:").pack(side="left")
        self.search_var = tk.StringVar()
        entry = ttk.Entry(bar, textvariable=self.search_var, width=30)
        entry.pack(side="left", padx=4)
        entry.bind("<Return>", lambda _e: self.refresh())
        ttk.Button(bar, text="Tìm", command=self.refresh).pack(side="left")
        ttk.Button(bar, text="Chọn tất cả", command=self.check_all).pack(
            side="left", padx=6)
        ttk.Button(bar, text="Bỏ chọn", command=self.uncheck_all).pack(
            side="left")
        ttk.Button(bar, text="Xóa đã chọn", command=self.delete_checked
                   ).pack(side="left", padx=6)
        ttk.Button(bar, text="Nhân bản đã chọn…",
                   command=self.duplicate_checked).pack(side="left")
        ttk.Button(bar, text="Xuất CSV/Excel đã chọn…",
                   command=self.export_checked).pack(side="left", padx=6)

        ai_bar = ttk.Frame(self)
        ai_bar.pack(fill="x", pady=(0, 6))
        ttk.Button(ai_bar, text="AI viết lại (Groq)…",
                   command=self.ai_rewrite).pack(side="left")
        ttk.Button(ai_bar, text="Kiểm tra trùng lặp",
                   command=self.check_duplicates).pack(side="left", padx=6)
        ttk.Button(ai_bar, text="AI soạn bài đăng…",
                   command=self.ai_listing).pack(side="left")
        ttk.Button(ai_bar, text="Bộ nội dung để dán…",
                   command=self.paste_kit).pack(side="left", padx=6)
        ttk.Button(ai_bar, text="Tìm nguồn sản phẩm trên web…",
                   command=self.web_source_search).pack(side="left")
        ttk.Label(ai_bar, text="AI tạo nội dung khác biệt, đúng quy định "
                               "sàn cho sản phẩm của bạn — kiểm tra lại "
                               "trước khi đăng.").pack(side="left")

        self.tree = ttk.Treeview(
            self, columns=("chon", "stt", "ten", "nganh", "gia_kho",
                           "mo_ta", "hanh_dong"),
            show="headings", selectmode="browse")
        for key, title, width in [
                ("chon", "☑", 36), ("stt", "#", 40), ("ten", "Tên", 250),
                ("nganh", "Ngành hàng, Ảnh, Video, Sizechart", 300),
                ("gia_kho", "Giá & Kho", 140), ("mo_ta", "Mô tả", 220),
                ("hanh_dong", "Hành động", 90)]:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width,
                             anchor="center" if key in ("chon", "stt")
                             else "w")
        scroll = ttk.Scrollbar(self, orient="vertical",
                               command=self.tree.yview)
        hscroll = ttk.Scrollbar(self, orient="horizontal",
                                command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll.set,
                            xscrollcommand=hscroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        hscroll.pack(side="bottom", fill="x")
        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<Double-1>", lambda _e: self.edit_selected())
        self.refresh()

    # ----- bảng -----
    def refresh(self):
        keyword = self.search_var.get().strip()
        self.products = self.db.search_products(keyword)
        allowed = self.app.allowed_shop_ids()
        if allowed is not None:
            self.products = [p for p in self.products
                             if p.get("shop_id") in allowed
                             or p.get("shop_id") is None]
        self.checked &= {p["id"] for p in self.products}
        self.tree.delete(*self.tree.get_children())
        for idx, p in enumerate(self.products, start=1):
            media = " · ".join(x for x in [
                p.get("nganh_hang") or "",
                "Ảnh: " + p["anh_url"] if p.get("anh_url") else "",
                "Video: " + p["video_url"] if p.get("video_url") else "",
                "Sizechart: " + p["sizechart"] if p.get("sizechart")
                else ""] if x)
            self.tree.insert(
                "", "end", iid=str(p["id"]),
                values=("☑" if p["id"] in self.checked else "☐", idx,
                        f"{p.get('ten', '')} ({p.get('san', '')}"
                        f"{' / ' + p['ten_shop'] if p.get('ten_shop') else ''})",
                        media,
                        f"{logic.format_money(p.get('gia'))} · "
                        f"kho {p.get('ton_kho', 0)}",
                        p.get("ghi_chu", ""), "Sửa"))
        self.count_var.set(
            f"Tất cả {len(self.products)} sp · {len(self.checked)} đã chọn")

    def _on_click(self, event):
        if self.tree.identify_column(event.x) != "#1":
            return
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        product_id = int(iid)
        if product_id in self.checked:
            self.checked.discard(product_id)
        else:
            self.checked.add(product_id)
        self.refresh()
        if self.tree.exists(iid):
            self.tree.selection_set(iid)

    def check_all(self):
        self.checked = {p["id"] for p in self.products}
        self.refresh()

    def uncheck_all(self):
        self.checked = set()
        self.refresh()

    def _selected_product(self):
        sel = self.tree.selection()
        return self.db.get("products", int(sel[0])) if sel else None

    def delete_checked(self):
        if self.app.is_staff():
            messagebox.showwarning(
                "Không có quyền",
                "Tài khoản nhân viên không được xóa dữ liệu.")
            return
        if not self.checked:
            messagebox.showinfo("Chưa chọn",
                                "Hãy tích chọn sản phẩm cần xóa.")
            return
        if messagebox.askyesno(
                "Xóa sản phẩm?",
                f"Xóa {len(self.checked)} sản phẩm đã chọn?"):
            for product_id in list(self.checked):
                self.db.delete("products", product_id)
            self.checked = set()
            self.refresh()
            self.app.refresh_dashboard()

    def duplicate_checked(self):
        if not self.checked:
            messagebox.showinfo(
                "Chưa chọn", "Hãy tích chọn sản phẩm cần nhân bản.")
            return
        products_tab = self.app.tabs["Kho sản phẩm"]
        dialog, platform_var, shop_var = \
            products_tab._target_shop_dialog("Nhân bản đã chọn")

        def confirm():
            shop_id = products_tab._parse_shop_label(shop_var.get())
            shop = self.db.get("shops", shop_id) if shop_id else None
            created = self.db.bulk_duplicate_products(
                sorted(self.checked), platform_var.get(),
                shop["ten_shop"] if shop else "", shop_id)
            dialog.destroy()
            self.refresh()
            self.app.refresh_dashboard()
            messagebox.showinfo("Đã nhân bản",
                                f"Đã tạo {len(created)} bản nháp.")
        ttk.Button(dialog, text="Tạo bản nháp", command=confirm).grid(
            row=3, column=1, sticky="e", padx=8, pady=8)

    def export_checked(self):
        products = [self.db.get("products", pid)
                    for pid in sorted(self.checked)] or self.products
        if not products:
            messagebox.showinfo("Chưa có sản phẩm",
                                "Kho chưa có sản phẩm để xuất.")
            return
        path = filedialog.asksaveasfilename(
            title="Xuất sản phẩm CSV (mở bằng Excel)",
            defaultextension=".csv", filetypes=[("CSV", "*.csv")],
            initialfile="san-pham-da-chon.csv")
        if path:
            Path(path).write_text(
                "\ufeff" + logic.products_to_csv(products),
                encoding="utf-8")
            messagebox.showinfo(
                "Đã xuất", f"Đã xuất {len(products)} sản phẩm:\n{path}")

    def edit_selected(self):
        product = self._selected_product()
        if not product:
            messagebox.showinfo("Chưa chọn sản phẩm",
                                "Hãy chọn một dòng để sửa.")
            return
        dialog = tk.Toplevel(self)
        dialog.title(f"Sửa sản phẩm — {product['ten']}")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        fields = [("Tên", "ten"), ("Ngành hàng", "nganh_hang"),
                  ("URL ảnh", "anh_url"), ("Link video", "video_url"),
                  ("Sizechart", "sizechart"), ("Giá (đ)", "gia"),
                  ("Tồn kho", "ton_kho"), ("Mô tả", "ghi_chu")]
        vars_ = {}
        for label, key in fields:
            row = ttk.Frame(dialog)
            row.pack(fill="x", padx=10, pady=3)
            ttk.Label(row, text=label, width=16).pack(side="left")
            var = tk.StringVar(value=str(product.get(key) or ""))
            vars_[key] = var
            ttk.Entry(row, textvariable=var, width=52).pack(
                side="left", fill="x", expand=True)

        def save():
            data = {k: v.get().strip() for k, v in vars_.items()}
            data["gia"] = logic.parse_money(data["gia"])
            try:
                data["ton_kho"] = int(float(data["ton_kho"] or 0))
            except ValueError:
                data["ton_kho"] = 0
            self.db.update("products", product["id"], data)
            dialog.destroy()
            self.refresh()
            self.app.refresh_dashboard()
        ttk.Button(dialog, text="Lưu", command=save).pack(pady=10)

    # ----- 3 thẻ -----
    def copy_by_link(self):
        """Nhập sản phẩm từ link + nội dung tự dán — không cào trang."""
        dialog = tk.Toplevel(self)
        dialog.title("Nhập sản phẩm từ link (không cào nội dung/ảnh)")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        ttk.Label(
            dialog,
            text="App không tự lấy nội dung/ảnh từ link. Dán link để "
                 "app nhận diện sàn + mã, rồi dán nội dung của mình/"
                 "nhà cung cấp (tiếng Trung/Anh cũng được) — AI/quy tắc "
                 "sẽ cấu trúc + viết lại khác biệt. Ảnh: chọn file ảnh "
                 "của mình trên máy.",
            wraplength=680).pack(anchor="w", padx=10, pady=8)
        ttk.Label(dialog, text="Link sản phẩm:").pack(anchor="w", padx=10)
        link_var = tk.StringVar()
        ttk.Entry(dialog, textvariable=link_var, width=88).pack(
            fill="x", padx=10, pady=4)
        ttk.Label(dialog, text="Nội dung tự dán (thông số/mô tả của "
                               "mình hoặc nhà cung cấp):").pack(
                                   anchor="w", padx=10)
        text = tk.Text(dialog, width=88, height=10, wrap="word")
        text.pack(fill="both", expand=True, padx=10, pady=4)
        image_paths = []
        img_row = ttk.Frame(dialog)
        img_row.pack(fill="x", padx=10, pady=4)
        img_label = ttk.Label(img_row, text="Ảnh của mình: chưa chọn")
        img_label.pack(side="left")

        def pick_images():
            paths = filedialog.askopenfilenames(
                title="Chọn ảnh sản phẩm của mình",
                filetypes=[("Ảnh", "*.jpg *.jpeg *.png *.webp *.bmp")])
            image_paths.clear()
            image_paths.extend(paths)
            img_label.configure(
                text=f"Ảnh của mình: {len(image_paths)} file")
        ttk.Button(img_row, text="Chọn ảnh của mình…",
                   command=pick_images).pack(side="left", padx=8)
        source_row = ttk.Frame(dialog)
        source_row.pack(fill="x", padx=10, pady=4)
        ttk.Label(source_row, text="Nguồn ảnh:").pack(side="left")
        source_var = tk.StringVar(value=ai_assist.IMAGE_SOURCES[0])
        ttk.Combobox(source_row, textvariable=source_var,
                     values=ai_assist.IMAGE_SOURCES, state="readonly",
                     width=28).pack(side="left", padx=6)
        ttk.Label(source_row, text="Ngày cấp quyền:").pack(side="left")
        granted_var = tk.StringVar()
        ttk.Entry(source_row, textvariable=granted_var, width=14).pack(
            side="left", padx=6)
        confirmed_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            dialog, variable=confirmed_var,
            text="Tôi xác nhận có quyền dùng nội dung/ảnh này "
                 "(của mình/nhà cung cấp/hãng cấp/kho giấy phép)").pack(
                     anchor="w", padx=10, pady=4)
        ttk.Label(dialog, text=ai_assist.IMAGE_SOURCE_WARNING,
                  wraplength=680, foreground="#b45309").pack(
                      anchor="w", padx=10, pady=4)

        def structure(use_groq=False):
            link = link_var.get().strip()
            pasted = text.get("1.0", "end-1c").strip()
            if not link and not pasted:
                messagebox.showinfo(
                    "Chưa có dữ liệu",
                    "Hãy dán link và/hoặc nội dung sản phẩm.")
                return
            info = logic.parse_product_link(link) if link else {}
            base = ai_assist.structure_product_text(
                info, pasted, image_paths)
            if not use_groq:
                self._preview_structured(dialog, base, source_var.get(),
                                         granted_var.get().strip(),
                                         confirmed_var.get())
                return
            store, key = groq_key_or_none()
            if not key:
                if messagebox.askyesno(
                        "Chưa có khóa Groq",
                        "Bản quy tắc đã sẵn sàng. Mở Cài đặt (tab Sao "
                        "lưu) để dán khóa Groq?"):
                    dialog.destroy()
                    self.app.show_tab("Sao lưu")
                else:
                    self._preview_structured(
                        dialog, base, source_var.get(),
                        granted_var.get().strip(), confirmed_var.get())
                return
            status = tk.StringVar(value="Đang nhờ AI Groq cấu trúc…")
            ttk.Label(dialog, textvariable=status).pack(anchor="w",
                                                        padx=10)
            run_groq_async(
                dialog,
                lambda: ai_assist.groq_structure_product(
                    key, info, pasted, image_paths,
                    model=store.load_model()),
                lambda result: self._preview_structured(
                    dialog, result, source_var.get(),
                    granted_var.get().strip(), confirmed_var.get()),
                status_var=status)

        def quick_links():
            links = [line.strip() for line in
                     text.get("1.0", "end-1c").splitlines()
                     if line.strip().startswith("http")]
            if link_var.get().strip():
                links.insert(0, link_var.get().strip())
            if not links:
                messagebox.showinfo("Chưa dán link",
                                    "Hãy dán ít nhất một link.")
                return
            created = self.db.create_drafts_from_links(links)
            dialog.destroy()
            self.checked = {c["id"] for c in created}
            self.refresh()
            self.app.refresh_dashboard()
            messagebox.showinfo(
                "Đã tạo bản nháp",
                f"Đã tạo {len(created)} bản nháp từ link. Bổ sung "
                "giá/kho/mô tả/ảnh của mình trước khi đăng.")

        btns = ttk.Frame(dialog)
        btns.pack(pady=10)
        for label, cmd in [
                ("Cấu trúc hóa (quy tắc)", lambda: structure(False)),
                ("AI Groq cấu trúc + dịch + viết lại",
                 lambda: structure(True)),
                ("Tạo nhanh bản nháp từ link", quick_links)]:
            ttk.Button(btns, text=label, command=cmd).pack(side="left",
                                                           padx=4)

    def _preview_structured(self, parent, result, image_source,
                            granted_date, confirmed):
        dialog = tk.Toplevel(parent)
        dialog.title("Xem trước sản phẩm đã cấu trúc hóa")
        dialog.transient(parent.winfo_toplevel())
        dialog.grab_set()
        ttk.Label(dialog, text="Nguồn gợi ý: " + result.get("source", ""),
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10,
                                                      pady=8)
        fields = {}
        for label, key in [("Tên sản phẩm", "ten"),
                           ("Ngành hàng", "nganh_hang"),
                           ("Giá bán (đ)", "gia"),
                           ("Tồn kho", "ton_kho")]:
            row = ttk.Frame(dialog)
            row.pack(fill="x", padx=10, pady=3)
            ttk.Label(row, text=label, width=18).pack(side="left")
            var = tk.StringVar(value=str(result.get(key) or ""))
            fields[key] = var
            ttk.Entry(row, textvariable=var).pack(side="left", fill="x",
                                                  expand=True)
        ttk.Label(dialog, text="Mô tả viết lại (sửa trực tiếp được):").pack(
            anchor="w", padx=10, pady=(8, 2))
        desc = tk.Text(dialog, width=92, height=12, wrap="word")
        desc.insert("1.0", result.get("mo_ta", ""))
        desc.pack(fill="both", expand=True, padx=10)
        notes = []
        if result.get("thuoc_tinh"):
            notes.append("Thuộc tính: " + "; ".join(
                f"{k}: {v}" for k, v in result["thuoc_tinh"].items()))
        if result.get("missing"):
            notes.append("Còn thiếu: " + ", ".join(result["missing"]))
        notes += ["⚠ " + w for w in result.get("warnings") or []]
        notes.append("Kế hoạch ảnh: " + " · ".join(
            f"{p['vai_tro']} ({p['trang_thai']})"
            for p in result.get("image_plan") or []))
        ttk.Label(dialog, text="\n".join(notes), wraplength=760).pack(
            anchor="w", padx=10, pady=6)

        def save_draft():
            warnings = ai_assist.validate_image_source(
                image_source, confirmed) \
                if result.get("image_paths") else []
            if warnings:
                messagebox.showwarning("Nguồn ảnh",
                                       "\n".join(warnings))
                return
            product_id = self.db.insert("products", {
                "ten": fields["ten"].get().strip()
                       or "Sản phẩm cần bổ sung tên",
                "sku": result.get("sku", ""),
                "gia": logic.parse_money(fields["gia"].get()),
                "ton_kho": int(float(fields["ton_kho"].get() or 0))
                if fields["ton_kho"].get().strip() else 0,
                "san": result.get("san") or "Shopee",
                "link": result.get("link", ""),
                "anh_url": (result["image_paths"][0]
                            if result.get("image_paths") else ""),
                "trang_thai": "Bản nháp",
                "nganh_hang": fields["nganh_hang"].get().strip(),
                "nguon_anh": ai_assist.image_source_record(
                    image_source, granted_date),
                "ghi_chu": desc.get("1.0", "end-1c").strip()})
            dialog.destroy()
            parent.destroy()
            self.checked = {product_id}
            self.refresh()
            self.app.refresh_dashboard()
            messagebox.showinfo(
                "Đã lưu bản nháp",
                "Đã lưu sản phẩm vào kho. Kiểm tra giá/kho/ảnh của "
                "mình rồi dùng 'AI soạn bài đăng' + 'Bộ nội dung để "
                "dán' để đăng tay.")
        ttk.Button(dialog, text="Lưu thành bản nháp trong kho",
                   command=save_draft).pack(pady=10)

    def ai_listing(self):
        products = self._checked_products()
        if not products:
            messagebox.showinfo("Chưa chọn sản phẩm",
                                "Hãy tích chọn một sản phẩm.")
            return
        product = products[0]
        draft = ai_assist.build_listing_draft(product)
        self._last_draft = draft
        show_listing_dialog(self, self.app, product, draft)

    def paste_kit(self):
        products = self._checked_products()
        if not products:
            messagebox.showinfo("Chưa chọn sản phẩm",
                                "Hãy tích chọn một sản phẩm.")
            return
        draft = getattr(self, "_last_draft", None) or \
            ai_assist.build_listing_draft(products[0])
        show_paste_kit(self, draft)

    def web_source_search(self):
        """Tìm nguồn hãng/NPP/catalogue trên web — không cào/tải ảnh."""
        products = self._checked_products()
        product = products[0] if products else {}
        dialog = tk.Toplevel(self)
        dialog.title("Tìm nguồn sản phẩm trên web")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        ttk.Label(dialog, text=ai_assist.WEB_SOURCE_NOTE,
                  wraplength=680, foreground="#b45309").pack(
                      anchor="w", padx=10, pady=8)
        vars_ = {}
        for label, key, value in [
                ("Tên sản phẩm", "name", product.get("ten", "")),
                ("Thương hiệu", "brand", ""),
                ("SKU / mã model", "sku", product.get("sku", ""))]:
            row = ttk.Frame(dialog)
            row.pack(fill="x", padx=10, pady=3)
            ttk.Label(row, text=label, width=18).pack(side="left")
            var = tk.StringVar(value=value)
            vars_[key] = var
            ttk.Entry(row, textvariable=var).pack(side="left", fill="x",
                                                  expand=True)
        results = ttk.Frame(dialog)
        results.pack(fill="x", padx=10, pady=8)

        def search():
            for child in results.winfo_children():
                child.destroy()
            queries = ai_assist.build_web_search_queries(
                vars_["name"].get(), vars_["brand"].get(),
                vars_["sku"].get())
            if not queries:
                messagebox.showinfo("Chưa nhập từ khóa",
                                    "Hãy nhập tên/thương hiệu/SKU.")
                return
            ttk.Label(results, text="Bấm để mở tìm kiếm bằng trình "
                                    "duyệt (tự xem, tự xin quyền):").pack(
                                        anchor="w")
            for query in queries:
                ttk.Button(
                    results, text=f"{query['label']}: {query['query']}",
                    command=lambda u=query["url"]: open_url(u)).pack(
                        anchor="w", pady=2)
        ttk.Button(dialog, text="Tạo liên kết tìm kiếm",
                   command=search).pack(pady=4)
        ttk.Separator(dialog).pack(fill="x", padx=10, pady=8)
        ttk.Label(dialog, text="Lưu nguồn đã tìm được kèm sản phẩm:",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10)
        url_var = tk.StringVar(value=product.get("nguon_web", ""))
        row = ttk.Frame(dialog)
        row.pack(fill="x", padx=10, pady=4)
        ttk.Label(row, text="Link nguồn hãng/NPP:", width=22).pack(
            side="left")
        ttk.Entry(row, textvariable=url_var).pack(side="left", fill="x",
                                                  expand=True)
        row = ttk.Frame(dialog)
        row.pack(fill="x", padx=10, pady=4)
        ttk.Label(row, text="Quyền dùng ảnh:", width=22).pack(side="left")
        rights_var = tk.StringVar(
            value=product.get("trang_thai_quyen_anh")
            or ai_assist.IMAGE_RIGHTS_STATUSES[0])
        ttk.Combobox(row, textvariable=rights_var,
                     values=ai_assist.IMAGE_RIGHTS_STATUSES,
                     state="readonly", width=26).pack(side="left")
        ttk.Label(row, text="Ngày cấp quyền:").pack(side="left", padx=8)
        granted_var = tk.StringVar()
        ttk.Entry(row, textvariable=granted_var, width=14).pack(
            side="left")
        ttk.Label(dialog, text="Thông số dán từ trang hãng/nhà cung cấp "
                               "(AI cấu trúc + viết lại bài đăng):").pack(
                                   anchor="w", padx=10, pady=(8, 2))
        specs = tk.Text(dialog, width=88, height=7, wrap="word")
        specs.pack(fill="x", padx=10)

        def save_source():
            if not product.get("id"):
                messagebox.showinfo(
                    "Chưa chọn sản phẩm",
                    "Tích chọn sản phẩm trong bảng trước khi lưu nguồn.")
                return
            self.db.update("products", product["id"], {
                "nguon_web": url_var.get().strip(),
                "trang_thai_quyen_anh": rights_var.get(),
                "nguon_anh": ai_assist.image_source_record(
                    rights_var.get(), granted_var.get().strip(),
                    url_var.get().strip())})
            self.refresh()
            messagebox.showinfo("Đã lưu nguồn",
                                ai_assist.web_source_record(
                                    url_var.get().strip(),
                                    rights_var.get(),
                                    granted_var.get().strip()))

        def structure_specs():
            pasted = specs.get("1.0", "end-1c").strip()
            if not pasted:
                messagebox.showinfo("Chưa dán thông số",
                                    "Hãy dán thông số từ trang hãng/"
                                    "nhà cung cấp.")
                return
            info = {"san": product.get("san", ""),
                    "ten_goi_y": vars_["name"].get().strip(),
                    "item_code": vars_["sku"].get().strip(),
                    "link": url_var.get().strip()}
            base = ai_assist.structure_product_text(info, pasted)
            store, key = groq_key_or_none()
            if key:
                run_groq_async(
                    dialog,
                    lambda: ai_assist.groq_structure_product(
                        key, info, pasted, model=store.load_model()),
                    lambda result: self._preview_structured(
                        dialog, result, rights_var.get(),
                        granted_var.get().strip(),
                        rights_var.get() != "Chưa xin quyền"))
            else:
                self._preview_structured(
                    dialog, base, rights_var.get(),
                    granted_var.get().strip(),
                    rights_var.get() != "Chưa xin quyền")
        btns = ttk.Frame(dialog)
        btns.pack(pady=10)
        ttk.Button(btns, text="Lưu link nguồn + trạng thái quyền",
                   command=save_source).pack(side="left", padx=4)
        ttk.Button(btns, text="AI cấu trúc thông số đã dán…",
                   command=structure_specs).pack(side="left", padx=4)
        search()

    def copy_by_shop(self):
        shops = self.db.list_all("shops", "id ASC")
        if not shops:
            messagebox.showinfo("Chưa có shop",
                                "Hãy thêm shop ở tab Gian hàng trước.")
            return
        dialog = tk.Toplevel(self)
        dialog.title("Sao chép qua shop")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        labels = [f"{s['id']} - {s['ten_shop']} ({s['san']})"
                  for s in shops]
        ttk.Label(dialog, text="Shop nguồn (của bạn):").grid(
            row=0, column=0, sticky="w", padx=8, pady=6)
        source_var = tk.StringVar(value=labels[0])
        ttk.Combobox(dialog, textvariable=source_var, values=labels,
                     width=38, state="readonly").grid(
                         row=0, column=1, padx=8, pady=6)
        ttk.Label(dialog, text="Sàn đích:").grid(
            row=1, column=0, sticky="w", padx=8, pady=6)
        platform_var = tk.StringVar(value="TikTok Shop")
        ttk.Combobox(dialog, textvariable=platform_var,
                     values=logic.PLATFORMS, width=38).grid(
                         row=1, column=1, padx=8, pady=6)
        ttk.Label(dialog, text="Shop đích:").grid(
            row=2, column=0, sticky="w", padx=8, pady=6)
        target_var = tk.StringVar(value="(không gắn shop)")
        ttk.Combobox(dialog, textvariable=target_var,
                     values=["(không gắn shop)"] + labels, width=38).grid(
                         row=2, column=1, padx=8, pady=6)
        only_checked = tk.BooleanVar(value=bool(self.checked))
        ttk.Checkbutton(
            dialog, variable=only_checked,
            text="Chỉ nhân bản sản phẩm đang tích chọn ở bảng").grid(
                row=3, column=0, columnspan=2, sticky="w", padx=8, pady=6)

        def parse_label(label):
            return int(label.split(" - ")[0]) \
                if " - " in label else None

        def confirm():
            source_id = parse_label(source_var.get())
            target_id = parse_label(target_var.get())
            target = self.db.get("shops", target_id) if target_id else None
            created = self.db.duplicate_shop_products(
                source_id, platform_var.get(),
                target["ten_shop"] if target else "", target_id,
                product_ids=sorted(self.checked)
                if only_checked.get() and self.checked else None)
            dialog.destroy()
            self.refresh()
            self.app.refresh_dashboard()
            messagebox.showinfo(
                "Đã sao chép qua shop",
                f"Đã tạo {len(created)} bản nháp ở sàn/shop đích.")

        def import_then_copy():
            path = filedialog.askopenfilename(
                title="File CSV xuất từ Seller Centre của shop nguồn",
                filetypes=[("CSV", "*.csv")])
            if not path:
                return
            source = self.db.get("shops", parse_label(source_var.get()))
            rows = logic.products_from_platform_csv(
                Path(path).read_text(encoding="utf-8-sig"),
                source["san"] if source else "Shopee")
            ids = []
            for row in rows:
                row["shop_id"] = source["id"] if source else None
                row["ten_shop"] = source["ten_shop"] if source else ""
                ids.append(self.db.insert("products", row))
            target_id = parse_label(target_var.get())
            target = self.db.get("shops", target_id) if target_id else None
            created = self.db.bulk_duplicate_products(
                ids, platform_var.get(),
                target["ten_shop"] if target else "", target_id)
            dialog.destroy()
            self.refresh()
            self.app.refresh_dashboard()
            messagebox.showinfo(
                "Đã nhập + sao chép",
                f"Nhập {len(ids)} sản phẩm từ file, tạo {len(created)} "
                "bản nháp ở sàn/shop đích.")
        btns = ttk.Frame(dialog)
        btns.grid(row=4, column=0, columnspan=2, pady=10)
        ttk.Button(btns, text="Nhân bản sang shop đích",
                   command=confirm).pack(side="left", padx=6)
        ttk.Button(btns, text="Nhập CSV của shop nguồn rồi nhân bản…",
                   command=import_then_copy).pack(side="left")

    # ----- AI Groq: viết lại khác biệt + kiểm tra trùng lặp -----
    def _checked_products(self):
        ids = sorted(self.checked)
        if not ids:
            product = self._selected_product()
            ids = [product["id"]] if product else []
        return [self.db.get("products", pid) for pid in ids]

    def check_duplicates(self):
        products = self._checked_products()
        if not products:
            messagebox.showinfo(
                "Chưa chọn sản phẩm",
                "Hãy tích chọn sản phẩm cần kiểm tra trùng lặp.")
            return
        all_products = self.db.list_all("products", "id ASC")
        dialog = tk.Toplevel(self)
        dialog.title("Kiểm tra nguy cơ trùng lặp nội dung")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        ttk.Label(dialog, text="Ước lượng cục bộ so với kho sản phẩm của "
                               "bạn (không phải kết luận của sàn):",
                  wraplength=680).pack(anchor="w", padx=10, pady=8)
        tree = ttk.Treeview(
            dialog, columns=("ten", "diem", "muc", "giong"),
            show="headings", height=min(10, len(products) + 1))
        for key, title, width in [
                ("ten", "Sản phẩm", 260), ("diem", "Độ giống", 80),
                ("muc", "Nguy cơ", 90),
                ("giong", "Giống nhất với", 260)]:
            tree.heading(key, text=title)
            tree.column(key, width=width)
        tree.pack(fill="both", expand=True, padx=10)
        for product in products:
            risk = logic.duplicate_risk(product, all_products)
            tree.insert("", "end", values=(
                product.get("ten", ""), f"{risk['score']:.0%}",
                risk["level"], risk["matched_name"] or "—"))
        ttk.Label(dialog, text="Cách giảm nguy cơ bị coi là trùng lặp:",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10,
                                                      pady=(10, 2))
        ttk.Label(dialog, text="\n".join(
            "• " + s for s in logic.DUPLICATE_SUGGESTIONS),
            wraplength=680, justify="left").pack(anchor="w", padx=10)
        ttk.Button(dialog, text="Đóng", command=dialog.destroy).pack(
            pady=10)

    def ai_rewrite(self):
        products = self._checked_products()
        if not products:
            messagebox.showinfo(
                "Chưa chọn sản phẩm",
                "Hãy tích chọn sản phẩm cần AI viết lại nội dung.")
            return
        store = groq_ai.GroqKeyStore()
        if not store.has_key():
            if messagebox.askyesno(
                    "Chưa có khóa Groq",
                    "Chưa nhập khóa Groq miễn phí của bạn.\n"
                    "Mở Cài đặt (tab Sao lưu) để dán khóa ngay?"):
                self.app.show_tab("Sao lưu")
            return
        shops = self.db.list_all("shops", "id ASC")
        dialog = tk.Toplevel(self)
        dialog.title("AI viết lại nội dung (Groq)")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        ttk.Label(
            dialog,
            text=f"AI tạo nội dung khác biệt, đúng quy định sàn cho "
                 f"{len(products)} sản phẩm của bạn. Nội dung gốc giữ "
                 "nguyên cho tới khi bạn duyệt từng bản xem trước. "
                 "Tiêu đề/mô tả sẽ được gửi tới Groq bằng khóa của bạn.",
            wraplength=560).pack(anchor="w", padx=10, pady=8)
        grid = ttk.Frame(dialog)
        grid.pack(fill="x", padx=10)
        ttk.Label(grid, text="Số phiên bản mỗi sản phẩm:").grid(
            row=0, column=0, sticky="w", pady=4)
        variants_var = tk.IntVar(value=1)
        ttk.Spinbox(grid, from_=1, to=5, textvariable=variants_var,
                    width=6).grid(row=0, column=1, sticky="w", pady=4)
        ttk.Label(grid, text="Giọng văn:").grid(
            row=1, column=0, sticky="w", pady=4)
        tone_var = tk.StringVar(value=groq_ai.TONES[0])
        ttk.Combobox(grid, textvariable=tone_var, values=groq_ai.TONES,
                     state="readonly", width=22).grid(
                         row=1, column=1, sticky="w", pady=4)
        ttk.Label(grid, text="Shop đích (để AI cá nhân hóa):").grid(
            row=2, column=0, sticky="w", pady=4)
        shop_labels = ["(giữ shop hiện tại)"] + [
            f"{s['id']} - {s['ten_shop']} ({s['san']})" for s in shops]
        shop_var = tk.StringVar(value=shop_labels[0])
        ttk.Combobox(grid, textvariable=shop_var, values=shop_labels,
                     width=40).grid(row=2, column=1, sticky="w", pady=4)
        keep_brand_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(grid, text="Giữ nguyên tên thương hiệu",
                        variable=keep_brand_var).grid(
                            row=3, column=0, columnspan=2, sticky="w",
                            pady=4)
        progress = ttk.Progressbar(dialog, mode="determinate")
        progress.pack(fill="x", padx=10, pady=(10, 4))
        status_var = tk.StringVar(value="Sẵn sàng.")
        ttk.Label(dialog, textvariable=status_var, wraplength=560).pack(
            anchor="w", padx=10)
        cancel_event = threading.Event()
        btns = ttk.Frame(dialog)
        btns.pack(pady=10)
        start_btn = ttk.Button(btns, text="Bắt đầu viết lại")
        start_btn.pack(side="left", padx=6)
        cancel_btn = ttk.Button(btns, text="Hủy", state="disabled",
                                command=cancel_event.set)
        cancel_btn.pack(side="left")
        result_queue = queue.Queue()

        def worker():
            key = store.load_key()
            model = store.load_model()
            shop_label = shop_var.get()
            target_shop = None
            if " - " in shop_label:
                target_shop = self.db.get(
                    "shops", int(shop_label.split(" - ")[0]))
            total = len(products) * max(1, variants_var.get())
            done = 0
            results = []
            for product in products:
                for variant in range(max(1, variants_var.get())):
                    if cancel_event.is_set():
                        result_queue.put(("cancelled", results))
                        return
                    result_queue.put((
                        "progress", done, total,
                        f"Đang viết: {product.get('ten', '')} "
                        f"(phiên bản {variant + 1})…"))
                    try:
                        rewritten = groq_ai.rewrite_product(
                            key, product, tone=tone_var.get(),
                            shop_name=(target_shop["ten_shop"]
                                       if target_shop else ""),
                            variant_index=variant,
                            keep_brand=keep_brand_var.get(),
                            platform=(target_shop["san"] if target_shop
                                      else product.get("san", "")),
                            model=model)
                    except groq_ai.GroqError as exc:
                        result_queue.put(("error", str(exc), results))
                        return
                    results.append((product, variant, target_shop,
                                    rewritten))
                    done += 1
                    result_queue.put(("progress", done, total, ""))
                    # Giãn nhịp để tôn trọng hạn mức miễn phí của Groq.
                    if done < total:
                        cancel_event.wait(1.2)
            result_queue.put(("done", results))

        def poll():
            try:
                while True:
                    item = result_queue.get_nowait()
                    if item[0] == "progress":
                        _tag, done, total, msg = item
                        progress.configure(maximum=total, value=done)
                        if msg:
                            status_var.set(msg)
                    elif item[0] == "done":
                        dialog.destroy()
                        self._preview_ai_results(item[1])
                        return
                    elif item[0] == "cancelled":
                        dialog.destroy()
                        if item[1]:
                            self._preview_ai_results(item[1])
                        return
                    elif item[0] == "error":
                        dialog.destroy()
                        messagebox.showerror("AI Groq dừng lại", item[1])
                        if item[2]:
                            self._preview_ai_results(item[2])
                        return
            except queue.Empty:
                pass
            if dialog.winfo_exists():
                dialog.after(200, poll)

        def start():
            start_btn.configure(state="disabled")
            cancel_btn.configure(state="normal")
            threading.Thread(target=worker, daemon=True).start()
            dialog.after(200, poll)
        start_btn.configure(command=start)

    def _preview_ai_results(self, results):
        if not results:
            return
        all_products = self.db.list_all("products", "id ASC")
        state = {"index": 0, "saved": 0}
        dialog = tk.Toplevel(self)
        dialog.title("Xem trước nội dung AI viết lại")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        header_var = tk.StringVar()
        ttk.Label(dialog, textvariable=header_var, wraplength=860,
                  font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=10,
                                                      pady=8)
        panes = ttk.Frame(dialog)
        panes.pack(fill="both", expand=True, padx=10)
        old_text = tk.Text(panes, width=52, height=18, wrap="word")
        old_text.pack(side="left", fill="both", expand=True)
        new_text = tk.Text(panes, width=52, height=18, wrap="word")
        new_text.pack(side="left", fill="both", expand=True, padx=(8, 0))
        risk_var = tk.StringVar()
        ttk.Label(dialog, textvariable=risk_var, wraplength=860).pack(
            anchor="w", padx=10, pady=6)
        btns = ttk.Frame(dialog)
        btns.pack(pady=10)

        def show_current():
            product, variant, target_shop, rewritten = \
                results[state["index"]]
            header_var.set(
                f"{state['index'] + 1}/{len(results)} — "
                f"{product.get('ten', '')} (phiên bản {variant + 1}, "
                f"model {rewritten.get('model', '')})")
            old_text.delete("1.0", "end")
            old_text.insert(
                "1.0", "BẢN GỐC\n\n" + product.get("ten", "") + "\n\n"
                + product.get("ghi_chu", ""))
            new_text.delete("1.0", "end")
            new_text.insert(
                "1.0", "BẢN AI VIẾT LẠI (sửa trực tiếp được)\n\n"
                + rewritten["title"] + "\n\n" + rewritten["description"]
                + "\n\nTừ khóa: " + ", ".join(rewritten["keywords"]))
            before = logic.duplicate_risk(product, all_products)
            after_product = dict(product, ten=rewritten["title"],
                                 ghi_chu=rewritten["description"])
            after = logic.duplicate_risk(after_product, all_products)
            risk_var.set(
                f"Nguy cơ trùng lặp trong kho: trước {before['score']:.0%}"
                f" ({before['level']}) → sau khi viết lại "
                f"{after['score']:.0%} ({after['level']}). "
                "Kiểm tra thông số/thương hiệu đúng thực tế trước khi lưu.")

        def edited_content():
            raw = new_text.get("1.0", "end-1c")
            raw = raw.replace("BẢN AI VIẾT LẠI (sửa trực tiếp được)\n\n",
                              "", 1)
            parts = raw.split("\n\n", 1)
            title = parts[0].strip()
            desc = parts[1] if len(parts) > 1 else ""
            desc = desc.split("\n\nTừ khóa:")[0].strip()
            return title, desc

        def advance():
            state["index"] += 1
            if state["index"] >= len(results):
                dialog.destroy()
                self.refresh()
                self.app.refresh_dashboard()
                messagebox.showinfo(
                    "Đã duyệt xong",
                    f"Đã lưu/áp dụng {state['saved']}/"
                    f"{len(results)} bản AI viết lại.")
            else:
                show_current()

        def save_version():
            product, variant, target_shop, rewritten = \
                results[state["index"]]
            title, desc = edited_content()
            shop_suffix = (f" — {target_shop['ten_shop']}"
                           if target_shop else "")
            self.db.insert("product_versions", {
                "product_id": product["id"],
                "ten_phien_ban": f"AI Groq {variant + 1}{shop_suffix}",
                "ten": title, "mo_ta": desc,
                "gia": product.get("gia", 0),
                "anh_url": product.get("anh_url", ""),
                "ghi_chu": "Từ khóa: " + ", ".join(rewritten["keywords"])})
            state["saved"] += 1
            advance()

        def apply_draft():
            product, _variant, _shop, _rewritten = \
                results[state["index"]]
            title, desc = edited_content()
            self.db.update("products", product["id"],
                           {"ten": title, "ghi_chu": desc})
            state["saved"] += 1
            advance()

        ttk.Button(btns, text="Lưu thành phiên bản",
                   command=save_version).pack(side="left", padx=4)
        ttk.Button(btns, text="Áp dụng vào sản phẩm này",
                   command=apply_draft).pack(side="left", padx=4)
        ttk.Button(btns, text="Bỏ qua bản này",
                   command=advance).pack(side="left", padx=4)
        show_current()

    def manage_versions(self):
        product = self._selected_product()
        if not product:
            messagebox.showinfo(
                "Chưa chọn sản phẩm",
                "Hãy chọn một sản phẩm trong bảng để quản lý phiên bản.")
            return
        products_tab = self.app.tabs["Kho sản phẩm"]
        products_tab.refresh()
        if products_tab.tree.exists(str(product["id"])):
            products_tab.tree.selection_set(str(product["id"]))
            products_tab._on_select()
        products_tab.product_versions()


class BackupTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=12)
        self.app = app
        self.db = app.db
        ttk.Label(self, text="Sao lưu / Khôi phục dữ liệu",
                  font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(self, text=f"Dữ liệu lưu tại: {self.db.path}\n"
                             "Sao lưu JSON gồm toàn bộ gian hàng, sản phẩm, "
                             "lịch đẩy, Flash Sale, đơn hàng, khách hàng, "
                             "mẫu tin nhắn/đánh giá và album ảnh.",
                  wraplength=720).pack(anchor="w", pady=8)
        btns = ttk.Frame(self)
        btns.pack(anchor="w", pady=6)
        ttk.Button(btns, text="Sao lưu JSON…",
                   command=self.backup).pack(side="left")
        ttk.Button(btns, text="Khôi phục JSON…",
                   command=self.restore).pack(side="left", padx=8)
        ttk.Button(btns, text="Nạp dữ liệu mẫu (minh họa)",
                   command=self.sample).pack(side="left")
        ttk.Button(btns, text="Mở thư mục dữ liệu",
                   command=self.open_folder).pack(side="left", padx=8)
        self._build_groq_settings()
        ttk.Label(self, text="An toàn: app không đọc/lưu mật khẩu, không "
                             "tự đăng nhập, không seeding/nhắn tin hàng "
                             "loạt, không tự đẩy sản phẩm/tạo Flash "
                             "Sale/đăng bán. Cửa sổ shop trong app dùng hồ "
                             "sơ trình duyệt riêng của từng shop lưu trên "
                             "máy bạn (thư mục profiles trong thư mục dữ "
                             "liệu) — cookie đăng nhập chỉ nằm ở đó, xóa "
                             "được ở tab Gian hàng. Mọi thao tác trên sàn "
                             "do bạn tự xác nhận trên trang Seller Centre "
                             "chính thức.",
                  wraplength=720).pack(anchor="w", pady=12)

    # ----- Cài đặt AI Groq (khóa của chính người dùng) -----
    def _build_groq_settings(self):
        self.groq_store = groq_ai.GroqKeyStore()
        frame = ttk.LabelFrame(
            self, text="AI Groq — viết lại nội dung sản phẩm (tùy chọn)",
            padding=10)
        frame.pack(fill="x", pady=12)
        ttk.Label(
            frame,
            text="Dùng khóa Groq MIỄN PHÍ của chính bạn để AI viết lại "
                 "tiêu đề/mô tả khác biệt, đúng quy định sàn cho sản phẩm "
                 "của bạn (tab Sao chép SP) và dịch mô tả. Khóa chỉ lưu "
                 "mã hóa trên máy này, không đưa vào sao lưu, chỉ gửi "
                 "kèm tiêu đề/mô tả sản phẩm bạn chọn tới api.groq.com.",
            wraplength=720).pack(anchor="w")
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(8, 4))
        ttk.Label(row, text="Khóa Groq:", width=14).pack(side="left")
        self.groq_key_var = tk.StringVar()
        self.groq_key_entry = ttk.Entry(
            row, textvariable=self.groq_key_var, show="•", width=46)
        self.groq_key_entry.pack(side="left", fill="x", expand=True)
        self.groq_show_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="Hiện", variable=self.groq_show_var,
                        command=self._toggle_groq_key_visibility).pack(
                            side="left", padx=6)
        row2 = ttk.Frame(frame)
        row2.pack(fill="x", pady=4)
        ttk.Label(row2, text="Model:", width=14).pack(side="left")
        self.groq_model_var = tk.StringVar(
            value=self.groq_store.load_model())
        ttk.Combobox(
            row2, textvariable=self.groq_model_var, width=34,
            values=[groq_ai.DEFAULT_MODEL] + groq_ai.FALLBACK_MODELS).pack(
                side="left")
        ttk.Label(row2, text="(model không khả dụng sẽ tự chuyển dự "
                             "phòng)").pack(side="left", padx=6)
        btns = ttk.Frame(frame)
        btns.pack(anchor="w", pady=6)
        ttk.Button(btns, text="Lưu khóa", command=self._save_groq_key
                   ).pack(side="left")
        ttk.Button(btns, text="Kiểm tra khóa",
                   command=self._test_groq_key).pack(side="left", padx=6)
        ttk.Button(btns, text="Xóa khóa", command=self._delete_groq_key
                   ).pack(side="left")
        ttk.Button(btns, text="Tạo khóa miễn phí (console.groq.com)",
                   command=lambda: open_url(groq_ai.GROQ_KEYS_URL)).pack(
                       side="left", padx=6)
        self.groq_status_var = tk.StringVar()
        ttk.Label(frame, textvariable=self.groq_status_var,
                  wraplength=720).pack(anchor="w")
        self._refresh_groq_status()

    def _refresh_groq_status(self):
        if self.groq_store.has_key():
            where = ("đã lưu mã hóa DPAPI trên máy này (chỉ tài khoản "
                     "Windows này đọc được)"
                     if self.groq_store.encrypted else
                     "đã lưu trên máy này — CẢNH BÁO: hệ điều hành này "
                     "không có DPAPI nên khóa chưa được mã hóa thật, "
                     "chỉ dùng để thử nghiệm")
            self.groq_status_var.set(f"Trạng thái: khóa Groq {where}. "
                                     "Ô nhập để trống khi sửa/thay khóa.")
        else:
            self.groq_status_var.set(
                "Trạng thái: chưa có khóa Groq. Bấm 'Tạo khóa miễn phí', "
                "đăng nhập Groq, tạo API key rồi dán vào ô trên.")

    def _toggle_groq_key_visibility(self):
        self.groq_key_entry.configure(
            show="" if self.groq_show_var.get() else "•")

    def _save_groq_key(self):
        key = self.groq_key_var.get().strip()
        if key:
            try:
                self.groq_store.save_key(key)
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("Không lưu được khóa", str(exc))
                return
            self.groq_key_var.set("")
        self.groq_store.save_model(self.groq_model_var.get())
        self._refresh_groq_status()
        messagebox.showinfo(
            "Đã lưu cài đặt AI",
            "Khóa Groq (nếu vừa nhập) đã lưu trên máy này. "
            "Bấm 'Kiểm tra khóa' để chắc chắn dùng được.")

    def _delete_groq_key(self):
        if messagebox.askyesno("Xóa khóa Groq?",
                               "Xóa khóa Groq đã lưu trên máy này?"):
            self.groq_store.delete_key()
            self.groq_key_var.set("")
            self._refresh_groq_status()

    def _test_groq_key(self):
        key = self.groq_key_var.get().strip() \
            or self.groq_store.load_key()
        if not key:
            messagebox.showinfo("Chưa có khóa",
                                "Hãy dán khóa Groq rồi bấm Lưu khóa.")
            return
        self.groq_status_var.set("Đang kiểm tra khóa với Groq…")

        def worker():
            try:
                used = groq_ai.test_key(key, self.groq_model_var.get())
                msg = (f"Khóa Groq dùng được (model {used}). "
                       "Vào tab Sao chép SP để AI viết lại nội dung.")
            except groq_ai.GroqError as exc:
                msg = f"Khóa chưa dùng được: {exc}"
            self.after(0, lambda: self.groq_status_var.set(msg))
        threading.Thread(target=worker, daemon=True).start()

    def refresh(self):
        pass  # Tab sao lưu không có danh sách cần làm mới.

    def backup(self):
        path = filedialog.asksaveasfilename(
            title="Sao lưu dữ liệu JSON", defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile=f"petzoneseller-sao-luu-{datetime.now():%Y%m%d}.json")
        if path:
            Path(path).write_text(self.db.backup_json(), encoding="utf-8")
            messagebox.showinfo("Đã sao lưu", f"Đã sao lưu:\n{path}")

    def restore(self):
        path = filedialog.askopenfilename(
            title="Khôi phục dữ liệu JSON", filetypes=[("JSON", "*.json")])
        if not path:
            return
        if not messagebox.askyesno(
                "Khôi phục?",
                "Khôi phục sẽ THAY TOÀN BỘ dữ liệu hiện tại bằng file sao "
                "lưu. Tiếp tục?"):
            return
        try:
            counts = self.db.restore_json(
                Path(path).read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001 - báo lỗi cho người dùng
            messagebox.showerror("Không khôi phục được", str(exc))
            return
        self.app.refresh_all()
        messagebox.showinfo(
            "Đã khôi phục",
            "Đã khôi phục: " + ", ".join(
                f"{k}={v}" for k, v in counts.items()))

    def sample(self):
        self.db.seed_sample_data()
        self.app.refresh_all()
        messagebox.showinfo("Đã nạp mẫu",
                            "Đã nạp dữ liệu mẫu minh họa (xóa được ở từng "
                            "tab khi dùng thật).")

    def open_folder(self):
        folder = str(default_data_dir())
        if sys.platform.startswith("win"):
            os.startfile(folder)  # noqa: S606 - mở thư mục dữ liệu của app
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])


class DashboardTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=12)
        self.app = app
        self.db = app.db
        ttk.Label(self, text="Tổng quan bán hàng đa kênh",
                  font=("Segoe UI", 15, "bold")).pack(anchor="w")
        cards = ttk.Frame(self)
        cards.pack(fill="x", pady=12)
        self.card_vars = {}
        for key, label in [("shops", "Gian hàng"), ("products", "Sản phẩm"),
                           ("pending_orders", "Đơn chờ xử lý"),
                           ("revenue", "Doanh thu ghi nhận"),
                           ("due_today", "Việc tới hạn hôm nay"),
                           ("due_now", "⏰ Đẩy sản phẩm tới hạn")]:
            frame = ttk.LabelFrame(cards, text=label, padding=10)
            frame.pack(side="left", padx=6, fill="x", expand=True)
            var = tk.StringVar(value="0")
            self.card_vars[key] = var
            ttk.Label(frame, textvariable=var,
                      font=("Segoe UI", 16, "bold")).pack()
        dash_btns = ttk.Frame(self)
        dash_btns.pack(anchor="w")
        ttk.Button(dash_btns, text="Làm mới số liệu",
                   command=self.refresh).pack(side="left")
        ttk.Button(dash_btns, text="Kiểm tra cập nhật",
                   command=lambda: self.app.check_update(manual=True)).pack(
                       side="left", padx=8)
        ttk.Label(dash_btns, text=f"PetZoneSeller · Phiên bản {VERSION}").pack(side="left")
        ttk.Label(self, text="Lịch đẩy sản phẩm sắp tới / tới hạn:",
                  font=("Segoe UI", 11, "bold")).pack(anchor="w",
                                                       pady=(14, 4))
        self.due_text = tk.Text(self, height=9, wrap="word")
        self.due_text.pack(fill="both", expand=True)
        ttk.Label(self, text="Mở nhanh Seller Centre chính thức:",
                  font=("Segoe UI", 11, "bold")).pack(anchor="w",
                                                       pady=(12, 4))
        btns = ttk.Frame(self)
        btns.pack(anchor="w")
        for platform, url in logic.SELLER_CENTRE_URLS.items():
            ttk.Button(btns, text=platform,
                       command=lambda u=url: open_url(u)).pack(
                           side="left", padx=4)
        ttk.Label(self, text="App chỉ quản lý/lên lịch/nhắc việc trên máy "
                             "của bạn. Đẩy sản phẩm, Flash Sale, đăng bán, "
                             "gửi tin: bạn tự xác nhận trên trang chính "
                             "thức của sàn.",
                  wraplength=820).pack(anchor="w", pady=10)
        self.refresh()

    def refresh(self):
        stats = self.db.dashboard()
        for key, var in self.card_vars.items():
            value = stats[key]
            var.set(logic.format_money(value) if key == "revenue"
                    else str(value))
        lines = []
        for sched in self.db.list_all("bump_schedules", "next_at ASC"):
            if sched["trang_thai"] != "Chờ đẩy":
                continue
            due = logic.is_due(sched["next_at"])
            lines.append(
                f"{'⏰ TỚI HẠN' if due else '•'} {sched['ten_nhom']} — "
                f"{sched['san']} / {sched['ten_shop']} — "
                f"{logic.format_datetime(sched['next_at'])}")
        self.due_text.delete("1.0", "end")
        self.due_text.insert(
            "1.0", "\n".join(lines) if lines else
            "Chưa có lịch đẩy nào. Vào tab 'Đẩy sản phẩm' để tạo nhóm đẩy "
            "(tối đa 5 sản phẩm, chu kỳ 4 giờ).")


class App(tk.Tk):
    # Màu nhận diện theo sàn (chỉ là màu khối chữ, không dùng logo sàn).
    PLATFORM_COLORS = {
        "Shopee": "#ee4d2d", "TikTok Shop": "#161823",
        "Lazada": "#4b2e83", "Tiki": "#1a94ff", "Zalo": "#008f8c",
        "Khác": "#6b7280",
    }
    PLATFORM_MARKS = {
        "Shopee": "S", "TikTok Shop": "♪", "Lazada": "Laz",
        "Tiki": "Tiki", "Zalo": "Za", "Khác": "•",
    }
    # Bảng màu bố cục v2.2 (gốc của app, không sao chép tài sản bên ngoài).
    C = {
        "top": "#ffffff", "border": "#e3e7ee", "center": "#edf0f4",
        "tab_strip": "#dde3ea", "sidebar": "#20242e",
        "sidebar_row": "#262b36", "sidebar_hover": "#303644",
        "sidebar_text": "#f3f5f8", "sidebar_muted": "#aeb6c4",
        "selected": "#f05a28", "green": "#1faa4d", "badge": "#25b34b",
        "muted": "#667085", "ink": "#1f2733", "panel": "#f7f8fa",
        "card": "#ffffff", "danger": "#e5483f",
    }
    TAB_DEFS = [
        ("Tổng quan", None),  # DashboardTab, gán riêng
        ("Việc cần làm", TasksTab),
        ("Gian hàng", ShopsTab),
        ("Kho sản phẩm", ProductsTab),
        ("Sao chép SP", CopyProductsTab),
        ("Đẩy sản phẩm", BumpTab),
        ("Flash Sale", FlashCampaignTab),
        ("Khuyến mãi", PromotionsTab),
        ("Đơn hàng", OrdersTab),
        ("Khách & Tin nhắn", CustomersTab),
        ("Trả lời đánh giá", ReviewTab),
        ("Album ảnh", ImagesTab),
        ("Ảnh sản phẩm", ImageToolsTab),
        ("In đơn (PDF)", PrintFilesTab),
        ("Báo cáo", ReportTab),
        ("Remarketing", RemarketingTab),
        ("Hỗ trợ dịch", TranslateTab),
        ("Nhân viên", StaffTab),
        ("Sao lưu", BackupTab),
    ]

    def __init__(self, db=None):
        super().__init__()
        self.title(APP_TITLE)
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        width = min(1520, max(1100, screen_w - 40))
        height = min(900, max(640, screen_h - 70))
        self.geometry(f"{width}x{height}")
        self.minsize(1100, 640)
        self.configure(bg=self.C["center"])
        try:
            self.option_add("*Font", ("Segoe UI", 10))
        except tk.TclError:
            pass
        self._configure_styles()
        self.db = db or Database()
        self._notified_due = set()
        self.shop_processes = {}   # shop_id -> (Popen, thời điểm mở, shop)
        self.current_staff = None  # None = chủ shop, toàn quyền
        self._update_queue = queue.Queue()
        self.selected_shop_id = None
        self.shop_filter = "Tất cả"
        self.current_tab = "Tổng quan"
        # Footer trạng thái mảnh, luôn thấy ở đáy cửa sổ.
        footer = tk.Frame(self, bg="#f3f5f8", height=24)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)
        tk.Frame(footer, bg=self.C["border"], height=1).pack(fill="x")
        self.status = tk.Label(
            footer, text="", bg="#f3f5f8", fg="#475467", anchor="w",
            font=("Segoe UI", 8), padx=10)
        self.status.pack(side="left", fill="both", expand=True)
        tk.Label(
            footer, text=f"PetZoneSeller v{VERSION}", bg="#f3f5f8",
            fg="#98a2b3", anchor="e", font=("Segoe UI", 8),
            padx=10).pack(side="right", fill="y")
        self._build_layout()
        self.refresh_sidebar()
        self.show_tab("Tổng quan")
        if screen_w < 1400:
            # Laptop 13,3 inch (1366×768): cột tiện ích thu gọn mặc
            # định để khu quản lý đủ rộng; bấm biểu tượng ▦ để mở lại.
            self._toggle_utilities()
        self.after(600, self.check_due_reminders)
        self.after(2000, self._poll_shop_windows)
        self.after(1500, lambda: self.check_update(manual=False))
        if self.db.count("staff"):
            self.after(300, lambda: self.login_dialog(startup=True))
        self.protocol("WM_DELETE_WINDOW", self._close)

    def _configure_styles(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=self.C["center"])
        style.configure("TLabel", background=self.C["center"],
                        foreground=self.C["ink"], font=("Segoe UI", 10))
        style.configure("TButton", font=("Segoe UI", 9), padding=(8, 4),
                        background="#ffffff", foreground=self.C["ink"],
                        bordercolor=self.C["border"], relief="flat")
        style.map("TButton",
                  background=[("active", "#fff1e8"),
                              ("pressed", "#ffe3d3"),
                              ("disabled", "#eef1f5")],
                  foreground=[("disabled", "#98a2b3")])
        style.configure("Treeview", font=("Segoe UI", 9), rowheight=25,
                        background="#ffffff", fieldbackground="#ffffff",
                        foreground=self.C["ink"], borderwidth=0)
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"),
                        background="#eef1f5", foreground="#344054",
                        relief="flat", padding=(6, 5))
        style.map("Treeview", background=[("selected", "#ffe3d3")],
                  foreground=[("selected", "#7a2d12")])
        style.configure("TEntry", padding=(6, 4))
        style.configure("TCombobox", padding=(6, 4))
        style.configure("TLabelframe", background=self.C["panel"],
                        bordercolor=self.C["border"])
        style.configure("TLabelframe.Label", background=self.C["panel"],
                        font=("Segoe UI", 9, "bold"),
                        foreground="#344054")
        style.configure("Vertical.TScrollbar", width=10,
                        background="#cbd2dc", troughcolor="#eef1f5",
                        borderwidth=0, arrowsize=10)

    # ----- bố cục cửa sổ chính (v2.2) -----
    def _icon_button(self, parent, text, command, tooltip, *,
                     bg="#ffffff", fg="#344054", font_size=13,
                     width=3):
        btn = tk.Button(
            parent, text=text, command=command, bg=bg, fg=fg,
            activebackground="#fff1e8", activeforeground=fg,
            relief="flat", bd=0, highlightthickness=0, cursor="hand2", width=width,
            font=("Segoe UI", font_size, "bold"), padx=4, pady=3)
        add_tooltip(btn, tooltip)
        return btn

    def _build_layout(self):
        # 1) Thanh công cụ mảnh trên cùng (~48px, nền trắng).
        top = tk.Frame(self, bg=self.C["top"], height=48)
        top.pack(fill="x", side="top")
        top.pack_propagate(False)
        brand = tk.Frame(top, bg=self.C["top"])
        brand.pack(side="left", padx=(12, 4))
        tk.Label(brand, text="PetZone", bg=self.C["top"],
                 fg="#f05a28", font=("Segoe UI", 16, "bold")).pack(
                     side="left")
        tk.Label(brand, text="Seller", bg=self.C["top"],
                 fg=self.C["ink"], font=("Segoe UI", 13, "bold")).pack(
                     side="left")
        tk.Label(top, text=f"v{VERSION}", bg=self.C["top"],
                 fg=self.C["muted"], font=("Segoe UI", 8)).pack(
                     side="left", padx=(2, 8), pady=(10, 0))
        self.menu_button = self._icon_button(
            top, "☰", self._show_main_menu, "Menu chức năng")
        self.menu_button.pack(side="left", padx=2)
        add_btn = tk.Button(
            top, text="＋", command=self._add_shop, bg=self.C["green"],
            fg="white", activebackground="#178a3d",
            activeforeground="white", relief="flat", bd=0, highlightthickness=0,
            cursor="hand2", width=2, font=("Segoe UI", 15, "bold"),
            padx=5, pady=1)
        add_tooltip(add_btn, "Thêm shop")
        add_btn.pack(side="left", padx=5)
        self._icon_button(
            top, "▦", self._open_all_shops,
            "Mở tất cả shop đang hoạt động").pack(side="left", padx=2)
        tk.Label(
            top, text="Quản lý Shopee · TikTok Shop · Lazada · Tiki · Zalo",
            bg=self.C["top"], fg=self.C["muted"],
            font=("Segoe UI", 9)).pack(side="left", padx=10)
        # Nhóm biểu tượng bên phải.
        self.utilities_toggle = self._icon_button(
            top, "▥", self._toggle_utilities,
            "Hiện/ẩn cột Tiện ích bổ sung")
        self.utilities_toggle.pack(side="right", padx=(2, 10))
        self._icon_button(
            top, "⚙", lambda: self.show_tab("Sao lưu"),
            "Cài đặt, sao lưu và khóa AI Groq").pack(side="right", padx=2)
        self._icon_button(
            top, "⟳", lambda: self.check_update(manual=True),
            "Kiểm tra cập nhật").pack(side="right", padx=2)
        self._icon_button(
            top, "⎙", lambda: self.show_tab("In đơn (PDF)"),
            "In đơn hàng (PDF)").pack(side="right", padx=2)
        tk.Frame(self, bg=self.C["border"], height=1).pack(fill="x")

        main = tk.Frame(self, bg=self.C["center"])
        main.pack(fill="both", expand=True)
        self._build_sidebar(main)
        self._build_utilities(main)

        center = tk.Frame(main, bg=self.C["center"])
        center.pack(side="left", fill="both", expand=True)
        # 2) Dải tab các shop đang mở, ngay dưới thanh công cụ.
        self.shop_tab_bar = tk.Frame(center, bg=self.C["tab_strip"],
                                     height=37)
        self.shop_tab_bar.pack(fill="x")
        self.shop_tab_bar.pack_propagate(False)
        # 3) Thanh địa chỉ/thao tác của shop đang chọn.
        self._build_address_bar(center)
        # 4) Thanh mục quản lý + khu nội dung.
        self.tab_bar = tk.Frame(center, bg="#f8fafc", padx=5, pady=4)
        self.tab_bar.pack(fill="x")
        tk.Frame(center, bg=self.C["border"], height=1).pack(fill="x")
        self.content = tk.Frame(center, bg=self.C["center"])
        self.content.pack(fill="both", expand=True)

        self.dashboard = DashboardTab(self.content, self)
        self.tabs = {"Tổng quan": self.dashboard}
        for title, cls in self.TAB_DEFS[1:]:
            self.tabs[title] = cls(self.content, self)
        self.tab_buttons = {}
        per_row = 10
        for idx, (title, _cls) in enumerate(self.TAB_DEFS):
            btn = tk.Button(
                self.tab_bar, text=title,
                command=lambda t=title: self.show_tab(t),
                bg="#ffffff", fg="#344054", activebackground="#fff1e8",
                relief="flat", bd=0, highlightthickness=0, cursor="hand2",
                font=("Segoe UI", 8), padx=4, pady=4)
            btn.grid(row=idx // per_row, column=idx % per_row,
                     sticky="ew", padx=1, pady=1)
            self.tab_bar.columnconfigure(idx % per_row, weight=1)
            self.tab_buttons[title] = btn

    def _show_main_menu(self):
        menu = tk.Menu(self, tearoff=0, font=("Segoe UI", 10))
        menu.add_command(label="＋  Thêm shop", command=self._add_shop)
        menu.add_command(label="▦  Mở tất cả shop",
                         command=self._open_all_shops)
        menu.add_separator()
        for title, _cls in self.TAB_DEFS:
            menu.add_command(
                label=title,
                command=lambda t=title: self.show_tab(t))
        menu.add_separator()
        menu.add_command(label="Kiểm tra cập nhật",
                         command=lambda: self.check_update(manual=True))
        x = self.menu_button.winfo_rootx()
        y = self.menu_button.winfo_rooty() + \
            self.menu_button.winfo_height() + 2
        menu.tk_popup(x, y)

    def _build_address_bar(self, center):
        bar = tk.Frame(center, bg="#ffffff", height=44, padx=8)
        bar.pack(fill="x")
        bar.pack_propagate(False)
        self.address_bar = bar
        nav_tip = ("Mỗi shop mở trong cửa sổ trình duyệt riêng; "
                   "dùng nút quay lại/tiến/tải lại trong cửa sổ đó.")
        for glyph in ("←", "→", "⟳"):
            btn = tk.Button(
                bar, text=glyph, state="disabled", bg="#ffffff",
                fg="#98a2b3", disabledforeground="#98a2b3",
                relief="flat", bd=0, highlightthickness=0, width=3,
                font=("Segoe UI", 12, "bold"))
            add_tooltip(btn, nav_tip)
            btn.pack(side="left", padx=1)
        url_box = tk.Frame(bar, bg="#f2f4f7", padx=8, pady=5)
        url_box.pack(side="left", fill="x", expand=True, padx=(6, 8))
        tk.Label(url_box, text="●", bg="#f2f4f7", fg="#667085",
                 font=("Segoe UI", 9)).pack(side="left", padx=(0, 5))
        self.address_var = tk.StringVar(
            value="Chọn một shop ở cột trái để mở Seller Centre")
        self.address_entry = tk.Entry(
            url_box, textvariable=self.address_var, state="readonly",
            readonlybackground="#f2f4f7", fg="#344054", relief="flat",
            bd=0, font=("Segoe UI", 9))
        self.address_entry.pack(side="left", fill="x", expand=True)
        self.shop_action_buttons = {}
        actions = [
            ("Mở shop", "home", "#f05a28", "white"),
            ("Đơn hàng", "don_hang", "#eef1f5", "#344054"),
            ("Sản phẩm", "san_pham", "#eef1f5", "#344054"),
            ("Chat", "chat", "#eef1f5", "#344054"),
        ]
        for label, page, bg, fg in actions:
            btn = tk.Button(
                bar, text=label,
                command=lambda p=page: self._open_selected_shop_page(p),
                bg=bg, fg=fg, activebackground="#ffe3d3",
                relief="flat", bd=0, highlightthickness=0, cursor="hand2",
                font=("Segoe UI", 9, "bold"), padx=9, pady=5)
            btn.pack(side="left", padx=2)
            self.shop_action_buttons[page] = btn
        self.delete_shop_button = tk.Button(
            bar, text="Xóa Shop", command=self._delete_selected_shop,
            bg=self.C["danger"], fg="white",
            activebackground="#c93a32", activeforeground="white",
            relief="flat", bd=0, highlightthickness=0, cursor="hand2",
            font=("Segoe UI", 9, "bold"), padx=10, pady=5)
        self.delete_shop_button.pack(side="left", padx=(6, 0))
        tk.Frame(center, bg=self.C["border"], height=1).pack(fill="x")

    def _build_sidebar(self, main):
        side = tk.Frame(main, bg=self.C["sidebar"], width=230)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        self.sidebar = side
        # Hàng chip lọc sàn: Tất cả + khối chữ/màu từng sàn.
        filters = tk.Frame(side, bg=self.C["sidebar"], padx=6, pady=7)
        filters.pack(fill="x")
        self.filter_buttons = {}
        chip_defs = [
            ("Tất cả", "Tất cả", self.C["green"], 3),
            ("Shopee", "S", self.PLATFORM_COLORS["Shopee"], 1),
            ("TikTok Shop", "Tik", self.PLATFORM_COLORS["TikTok Shop"], 2),
            ("Lazada", "Laz", self.PLATFORM_COLORS["Lazada"], 2),
            ("Tiki", "Tiki", self.PLATFORM_COLORS["Tiki"], 2),
            ("Zalo", "Za", self.PLATFORM_COLORS["Zalo"], 1),
        ]
        for idx, (platform, label, color, weight) in enumerate(chip_defs):
            btn = tk.Button(
                filters, text=label,
                command=lambda p=platform: self._set_shop_filter(p),
                bg=color, fg="white", activebackground=color,
                activeforeground="white", relief="flat", bd=0, highlightthickness=0,
                cursor="hand2", font=("Segoe UI", 8, "bold"),
                padx=3, pady=5)
            btn.grid(row=0, column=idx, sticky="ew", padx=1)
            filters.columnconfigure(idx, weight=weight)
            add_tooltip(btn, f"Lọc shop: {platform}")
            self.filter_buttons[platform] = btn
        # Danh sách shop cuộn được.
        list_wrap = tk.Frame(side, bg=self.C["sidebar"])
        list_wrap.pack(fill="both", expand=True)
        canvas = tk.Canvas(list_wrap, bg=self.C["sidebar"],
                           highlightthickness=0, bd=0)
        scroll = ttk.Scrollbar(list_wrap, orient="vertical",
                               command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.shop_canvas = canvas
        self.shop_list_frame = tk.Frame(canvas, bg=self.C["sidebar"])
        window_id = canvas.create_window(
            (0, 0), window=self.shop_list_frame, anchor="nw")
        self.shop_list_frame.bind(
            "<Configure>",
            lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind(
            "<Configure>",
            lambda e: canvas.itemconfigure(window_id, width=e.width))
        canvas.bind_all("<MouseWheel>", self._sidebar_mousewheel,
                        add="+")
        # Chân cột: tổng số tài khoản + người đang dùng.
        footer = tk.Frame(side, bg="#191d26", height=42)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)
        self.sidebar_footer = tk.Label(
            footer, text="", bg="#191d26", fg="#e6eaf0", anchor="w",
            font=("Segoe UI", 9, "bold"), padx=10)
        self.sidebar_footer.pack(side="left", fill="y")
        self.sidebar_user = tk.Label(
            footer, text="Chủ shop", bg="#191d26",
            fg=self.C["sidebar_muted"], anchor="e",
            font=("Segoe UI", 8), padx=8)
        self.sidebar_user.pack(side="right", fill="y")

    def _sidebar_mousewheel(self, event):
        # Chỉ cuộn danh sách shop khi con trỏ đang ở cột trái.
        try:
            x, y = self.winfo_pointerxy()
            left = self.sidebar.winfo_rootx()
            top = self.sidebar.winfo_rooty()
            if not (left <= x < left + self.sidebar.winfo_width()
                    and top <= y < top + self.sidebar.winfo_height()):
                return
            step = -1 if event.delta > 0 else 1
            self.shop_canvas.yview_scroll(step, "units")
        except tk.TclError:
            pass

    def _build_utilities(self, main):
        panel = tk.Frame(main, bg=self.C["panel"], width=270)
        panel.pack(side="right", fill="y")
        panel.pack_propagate(False)
        self.utilities_panel = panel
        self._utilities_visible = True
        header = tk.Frame(panel, bg=self.C["panel"], padx=14, pady=10)
        header.pack(fill="x")
        tk.Label(header, text="▦  TIỆN ÍCH BỔ SUNG", bg=self.C["panel"],
                 fg=self.C["ink"], font=("Segoe UI", 10, "bold")).pack(
                     anchor="w")
        tk.Label(
            header,
            text="Các tiện ích được tích hợp trong app của bạn",
            bg=self.C["panel"], fg=self.C["muted"], wraplength=238,
            justify="left", font=("Segoe UI", 8)).pack(anchor="w",
                                                       pady=(2, 0))
        tk.Frame(panel, bg=self.C["border"], height=1).pack(fill="x")
        # Thẻ tiện ích cuộn được.
        wrap = tk.Frame(panel, bg=self.C["panel"])
        wrap.pack(fill="both", expand=True)
        canvas = tk.Canvas(wrap, bg=self.C["panel"],
                           highlightthickness=0, bd=0)
        scroll = ttk.Scrollbar(wrap, orient="vertical",
                               command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        cards = tk.Frame(canvas, bg=self.C["panel"], padx=10, pady=8)
        window_id = canvas.create_window((0, 0), window=cards,
                                         anchor="nw")
        cards.bind("<Configure>", lambda _e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(
            window_id, width=e.width))
        utilities = [
            ("◉", "Quản lý Proxy", "Gian hàng",
             "Danh sách proxy truy cập cho từng shop, đổi địa chỉ IP "
             "(mặc định tắt)."),
            ("👥", "Chia sẻ tài khoản Shop", "Nhân viên",
             "Phân quyền cho nhân viên cùng quản lý shop được gán, "
             "không chia sẻ mật khẩu sàn."),
            ("▤", "Tạo ảnh Sizechart", "Ảnh sản phẩm",
             "Tạo ảnh bảng quy đổi kích cỡ cho sản phẩm."),
            ("文", "Quét Màn Hình & Dịch", "Hỗ trợ dịch",
             "Dịch văn bản Trung/Anh, mở Lens và dịch ảnh khi cần."),
            ("⧉", "Sao chép sản phẩm", "Sao chép SP",
             "Nhân bản sản phẩm của mình đa sàn, quản lý phiên bản."),
            ("✦", "AI viết lại (Groq)", "Sao chép SP",
             "Viết lại tiêu đề/mô tả thành phiên bản khác biệt."),
            ("◐", "Tách nền & ghép nền", "Ảnh sản phẩm",
             "Tách sản phẩm từ ảnh của bạn, ghép nền mới hàng loạt."),
            ("⎙", "In đơn hàng", "In đơn (PDF)",
             "Quản lý file in đơn và in hàng loạt."),
            ("⚡", "Flash Sale", "Flash Sale",
             "Chiến dịch theo shop, chỉnh sửa hàng loạt, nhắc giờ chạy."),
            ("▥", "Báo cáo", "Báo cáo",
             "Doanh thu theo ngày/shop/sàn và sản phẩm bán chạy."),
        ]
        for glyph, title, tab, desc in utilities:
            card = tk.Frame(cards, bg=self.C["card"], padx=10, pady=8,
                            cursor="hand2",
                            highlightbackground=self.C["border"],
                            highlightthickness=1)
            card.pack(fill="x", pady=(0, 8))
            tk.Label(card, text=glyph, bg=self.C["card"],
                     fg="#f05a28", font=("Segoe UI", 14, "bold"),
                     width=2).pack(side="right", anchor="n")
            tk.Label(card, text=title, bg=self.C["card"],
                     fg=self.C["ink"], anchor="w",
                     font=("Segoe UI", 10, "bold")).pack(
                         anchor="w", fill="x")
            tk.Label(card, text=desc, bg=self.C["card"],
                     fg=self.C["muted"], anchor="w", justify="left",
                     wraplength=196, font=("Segoe UI", 8)).pack(
                         anchor="w", fill="x", pady=(2, 0))

            def open_tab(_event=None, t=tab):
                self.show_tab(t)

            def hover_on(_event=None, c=card):
                c.configure(bg="#fff7f1",
                            highlightbackground="#f6c3a5")
                for child in c.winfo_children():
                    child.configure(bg="#fff7f1")

            def hover_off(_event=None, c=card):
                c.configure(bg=self.C["card"],
                            highlightbackground=self.C["border"])
                for child in c.winfo_children():
                    child.configure(bg=self.C["card"])

            for widget in [card, *card.winfo_children()]:
                widget.bind("<Button-1>", open_tab)
                widget.bind("<Enter>", hover_on)
                widget.bind("<Leave>", hover_off)

    def _toggle_utilities(self):
        if self._utilities_visible:
            self.utilities_panel.pack_forget()
        else:
            self.utilities_panel.pack(side="right", fill="y")
        self._utilities_visible = not self._utilities_visible

    def show_tab(self, title):
        if self.is_staff() and title in ("Sao lưu", "Nhân viên"):
            messagebox.showwarning(
                "Không có quyền",
                "Tài khoản nhân viên không vào được mục này.")
            return
        for name, frame in self.tabs.items():
            if name == title:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()
        self.current_tab = title
        for name, btn in self.tab_buttons.items():
            if name == title:
                btn.configure(bg="#f05a28", fg="white",
                              activebackground="#d94e20")
            else:
                btn.configure(bg="#ffffff", fg="#344054",
                              activebackground="#fff1e8")
        tab = self.tabs.get(title)
        if tab is not None and hasattr(tab, "refresh"):
            tab.refresh()

    def _add_shop(self):
        self.show_tab("Gian hàng")
        self.tabs["Gian hàng"].clear_form()

    def _open_all_shops(self):
        shops = [s for s in self.db.list_all("shops", "id ASC")
                 if s.get("trang_thai") == "Đang hoạt động"]
        allowed = self.allowed_shop_ids()
        if allowed is not None:
            shops = [s for s in shops if s["id"] in allowed]
        if not shops:
            messagebox.showinfo("Chưa có shop",
                                "Chưa có shop nào đang hoạt động.")
            return
        for shop in shops:
            self.open_shop_window(shop, quiet=True)
        self.refresh_sidebar()

    def _set_shop_filter(self, platform):
        self.shop_filter = platform
        for name, btn in self.filter_buttons.items():
            # Chip đang chọn viền trắng nổi bật, chip khác giữ màu sàn.
            btn.configure(
                highlightbackground="white" if name == platform
                else self.C["sidebar"],
                highlightthickness=2 if name == platform else 0)
        self.refresh_sidebar()

    def _visible_shops(self):
        shops = self.db.list_all("shops", "id ASC")
        allowed = self.allowed_shop_ids()
        if allowed is not None:
            shops = [s for s in shops if s["id"] in allowed]
        return shops

    def selected_shop(self):
        for shop in self._visible_shops():
            if shop["id"] == self.selected_shop_id:
                return shop
        return None

    def refresh_sidebar(self):
        for child in self.shop_list_frame.winfo_children():
            child.destroy()
        all_shops = self._visible_shops()
        total = len(all_shops)
        if self.selected_shop_id not in {s["id"] for s in all_shops}:
            self.selected_shop_id = None
        shops = all_shops
        if self.shop_filter != "Tất cả":
            shops = [s for s in shops if s.get("san") == self.shop_filter]
        badges = {}
        for task in self.db.task_list():
            if task.get("shop_id"):
                badges[task["shop_id"]] = badges.get(task["shop_id"], 0) + 1
        if not shops:
            tk.Label(self.shop_list_frame,
                     text="Chưa có shop nào.\nBấm nút ＋ màu xanh ở trên "
                          "để thêm shop.",
                     bg=self.C["sidebar"], fg=self.C["sidebar_muted"],
                     justify="left", font=("Segoe UI", 9),
                     padx=12, pady=12).pack(anchor="w")
        for shop in shops:
            self._build_shop_row(shop, badges.get(shop["id"], 0))
        self.sidebar_footer.configure(text=f"◆  {total} Tài Khoản")
        who = self.current_staff["ten"] if self.current_staff \
            else "Chủ shop"
        self.sidebar_user.configure(text=who)
        self._refresh_shop_tab_bar()
        self._refresh_address_bar()

    def _build_shop_row(self, shop, badge):
        is_open = self.shop_is_open(shop["id"])
        selected = shop["id"] == self.selected_shop_id
        row_bg = self.C["selected"] if selected else self.C["sidebar_row"]
        row = tk.Frame(self.shop_list_frame, bg=row_bg, cursor="hand2",
                       padx=8, pady=7)
        row.pack(fill="x", padx=0, pady=(0, 1))
        # Khối màu theo sàn + chữ viết tắt (không dùng logo sàn).
        color = self.PLATFORM_COLORS.get(shop.get("san"), "#6b7280")
        mark = tk.Label(
            row, text=self.PLATFORM_MARKS.get(shop.get("san"), "•"),
            bg=color, fg="white", width=4, height=2,
            font=("Segoe UI", 9, "bold"))
        mark.pack(side="left", padx=(0, 8))
        texts = tk.Frame(row, bg=row_bg)
        texts.pack(side="left", fill="x", expand=True)
        name = tk.Label(
            texts, text=shop.get("ten_shop", ""), bg=row_bg,
            fg="white", anchor="w", justify="left", wraplength=138,
            font=("Segoe UI", 9, "bold"))
        name.pack(anchor="w", fill="x")
        sub = tk.Label(
            texts,
            text=f"{'● Đang mở' if is_open else '○ Đã đóng'} · "
                 f"{shop.get('san', '')}",
            bg=row_bg,
            fg="#ffe3d3" if selected else self.C["sidebar_muted"],
            anchor="w", font=("Segoe UI", 7))
        sub.pack(anchor="w", fill="x")
        widgets = [row, mark, texts, name, sub]
        if badge:
            badge_lbl = tk.Label(
                row, text=str(badge), bg=self.C["badge"], fg="white",
                font=("Segoe UI", 8, "bold"), padx=5, pady=1)
            badge_lbl.pack(side="right", anchor="n")
            add_tooltip(badge_lbl, f"{badge} việc cần làm của shop này")
            widgets.append(badge_lbl)

        def set_bg(color_value):
            for widget in (row, texts, name, sub):
                widget.configure(bg=color_value)

        for widget in widgets:
            widget.bind(
                "<Button-1>",
                lambda _e, s=shop: self._sidebar_shop_click(s))
            widget.bind(
                "<Button-3>",
                lambda e, s=shop: self._shop_context_menu(e, s))
            if not selected:
                widget.bind(
                    "<Enter>",
                    lambda _e: set_bg(self.C["sidebar_hover"]))
                widget.bind(
                    "<Leave>",
                    lambda _e: set_bg(self.C["sidebar_row"]))

    def _sidebar_shop_click(self, shop):
        self.selected_shop_id = shop["id"]
        if self.shop_is_open(shop["id"]):
            self.focus_shop_window(shop)
        else:
            self.open_shop_window(shop)
        self.refresh_sidebar()

    def _shop_context_menu(self, event, shop):
        self.selected_shop_id = shop["id"]
        menu = tk.Menu(self, tearoff=0, font=("Segoe UI", 10))
        menu.add_command(label="Mở shop trong app",
                         command=lambda: self._sidebar_shop_click(shop))
        menu.add_command(label="Mở trang đơn hàng",
                         command=lambda: self._open_shop_page(
                             shop, "don_hang"))
        menu.add_command(label="Mở trang sản phẩm",
                         command=lambda: self._open_shop_page(
                             shop, "san_pham"))
        menu.add_command(label="Mở trang chat",
                         command=lambda: self._open_shop_page(shop, "chat"))
        menu.add_separator()
        menu.add_command(label="Sửa shop", command=lambda: self._edit_shop(
            shop))
        menu.add_command(label="Đóng cửa sổ shop",
                         command=lambda: self.close_shop_window(shop["id"]))
        menu.add_command(label="Xóa hồ sơ đăng nhập",
                         command=lambda: self._delete_shop_profile(shop))
        menu.add_command(label="Xóa shop",
                         command=lambda: self._delete_shop(shop))
        menu.tk_popup(event.x_root, event.y_root)
        self.refresh_sidebar()

    def _open_shop_page(self, shop, page):
        """Mở/focus cửa sổ riêng của shop tại đúng mục Seller Centre."""
        self.selected_shop_id = shop["id"]
        url = logic.shop_deep_link(shop, page) if page != "home" \
            else logic.shop_start_url(shop)
        if not url:
            messagebox.showinfo(
                "Chưa có link",
                "Hãy nhập link Seller Centre cho shop này trước.")
            self.refresh_sidebar()
            return
        if self.shop_is_open(shop["id"]):
            # Tiến trình cửa sổ shop không nhận lệnh điều hướng từ app
            # chính; mở lại cùng hồ sơ đăng nhập tại đúng mục cần xem.
            self.close_shop_window(shop["id"])
            self.status.configure(
                text=f"Đang mở lại shop '{shop.get('ten_shop', '')}' "
                     "tại mục đã chọn (vẫn giữ đăng nhập)…")
            self.after(700, lambda s=shop, u=url:
                       self.open_shop_window(s, url=u))
        else:
            self.open_shop_window(shop, url=url)
        self.refresh_sidebar()

    def _open_selected_shop_page(self, page):
        shop = self.selected_shop()
        if shop is None:
            messagebox.showinfo(
                "Chưa chọn shop",
                "Hãy bấm chọn một shop ở cột trái trước.")
            return
        self._open_shop_page(shop, page)

    def _delete_selected_shop(self):
        shop = self.selected_shop()
        if shop is None:
            messagebox.showinfo(
                "Chưa chọn shop",
                "Hãy bấm chọn một shop ở cột trái trước.")
            return
        self._delete_shop(shop)

    def _edit_shop(self, shop):
        self.selected_shop_id = shop["id"]
        self.show_tab("Gian hàng")
        tab = self.tabs["Gian hàng"]
        tab.refresh()
        if tab.tree.exists(str(shop["id"])):
            tab.tree.selection_set(str(shop["id"]))
            tab._on_select()
        self.refresh_sidebar()

    def _delete_shop_profile(self, shop):
        if self.shop_is_open(shop["id"]):
            messagebox.showwarning(
                "Cửa sổ đang mở",
                "Hãy đóng cửa sổ của shop này trước khi xóa hồ sơ.")
            return
        if messagebox.askyesno(
                "Xóa hồ sơ đăng nhập?",
                f"Xóa hồ sơ đăng nhập của '{shop['ten_shop']}'? "
                "Lần mở sau phải đăng nhập lại."):
            shop_browser.delete_shop_profile(shop["id"])
            messagebox.showinfo("Đã xóa", "Đã xóa hồ sơ đăng nhập.")

    def _delete_shop(self, shop):
        if self.is_staff():
            messagebox.showwarning(
                "Không có quyền",
                "Tài khoản nhân viên không được xóa shop.")
            return
        if messagebox.askyesno(
                "Xóa shop?",
                f"Xóa shop '{shop['ten_shop']}' khỏi danh sách? "
                "Dữ liệu sản phẩm/đơn đã ghi vẫn giữ nguyên."):
            self.close_shop_window(shop["id"])
            self.db.delete("shops", shop["id"])
            if self.selected_shop_id == shop["id"]:
                self.selected_shop_id = None
            self.refresh_all()

    def _refresh_shop_tab_bar(self):
        for child in self.shop_tab_bar.winfo_children():
            child.destroy()
        open_shops = [shop for shop_id, (_p, _t, shop)
                      in self.shop_processes.items()
                      if self.shop_is_open(shop_id)]
        if not open_shops:
            tk.Label(
                self.shop_tab_bar,
                text="Chưa mở shop nào — bấm shop ở cột trái; mỗi shop "
                     "mở trong một cửa sổ riêng, khu dưới là trung tâm "
                     "quản lý.",
                bg=self.C["tab_strip"], fg=self.C["muted"],
                font=("Segoe UI", 8), padx=10).pack(side="left", fill="y")
        for shop in open_shops:
            active = shop["id"] == self.selected_shop_id
            tab = tk.Frame(
                self.shop_tab_bar,
                bg="#ffffff" if active else "#cbd3df",
                padx=8, pady=5, cursor="hand2")
            tab.pack(side="left", fill="y", padx=(4, 0), pady=(5, 0))
            chip = tk.Label(
                tab, text=self.PLATFORM_MARKS.get(shop.get("san"), "•"),
                bg=self.PLATFORM_COLORS.get(shop.get("san"), "#6b7280"),
                fg="white", font=("Segoe UI", 8, "bold"), padx=4, pady=1)
            chip.pack(side="left", padx=(0, 6))
            name = tk.Label(
                tab, text=shop.get("ten_shop", ""),
                bg=tab.cget("bg"), fg=self.C["ink"],
                font=("Segoe UI", 9, "bold" if active else "normal"))
            name.pack(side="left")
            close = tk.Button(
                tab, text="✕", bg=tab.cget("bg"), fg="#667085",
                activebackground="#fee4e2", relief="flat", bd=0, highlightthickness=0,
                cursor="hand2", font=("Segoe UI", 9), padx=3, pady=0,
                command=lambda sid=shop["id"]: (
                    self.close_shop_window(sid),
                    self.after(400, self.refresh_sidebar)))
            close.pack(side="left", padx=(6, 0))
            add_tooltip(close, "Đóng cửa sổ shop này")
            for widget in (tab, chip, name):
                widget.bind(
                    "<Button-1>",
                    lambda _e, s=shop: self._activate_shop_tab(s))
        add_btn = tk.Button(
            self.shop_tab_bar, text="＋", command=self._add_shop,
            bg=self.C["tab_strip"], fg="#344054",
            activebackground="#ffffff", relief="flat", bd=0, highlightthickness=0,
            cursor="hand2", font=("Segoe UI", 13, "bold"), padx=8)
        add_tooltip(add_btn, "Thêm shop")
        add_btn.pack(side="left", fill="y", padx=4)

    def _activate_shop_tab(self, shop):
        self.selected_shop_id = shop["id"]
        self.focus_shop_window(shop)
        self.refresh_sidebar()

    def _refresh_address_bar(self):
        shop = self.selected_shop()
        if shop is None:
            self.address_var.set(
                "Chọn một shop ở cột trái để mở Seller Centre")
            state = "disabled"
        else:
            self.address_var.set(logic.shop_start_url(shop)
                                 or "Shop chưa có link Seller Centre")
            state = "normal"
        for btn in self.shop_action_buttons.values():
            btn.configure(state=state)
        self.delete_shop_button.configure(state=state)

    def focus_shop_window(self, shop):
        """Đưa cửa sổ shop lên trước (Windows); không được thì báo nhẹ."""
        if sys.platform.startswith("win"):
            try:
                import ctypes

                title = f"{shop.get('ten_shop', 'Shop')} — " \
                        f"{shop.get('san', '')}"
                hwnd = ctypes.windll.user32.FindWindowW(None, title)
                if hwnd:
                    ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                    ctypes.windll.user32.SetForegroundWindow(hwnd)
                    return
            except Exception:
                pass
        self.status.configure(
            text=f"Cửa sổ shop '{shop.get('ten_shop', '')}' đang mở "
                 "(xem trên thanh tác vụ Windows).")

    # ----- phân quyền nhân viên cục bộ -----
    def is_staff(self) -> bool:
        return bool(self.current_staff
                    and self.current_staff.get("vai_tro") == "Nhân viên")

    def allowed_shop_ids(self):
        """None = thấy tất cả (chủ shop); list = shop nhân viên được gán."""
        if not self.is_staff():
            return None
        return self.db.staff_shop_ids(self.current_staff["id"])

    def apply_permissions(self):
        staff = self.is_staff()
        for title in ("Sao lưu", "Nhân viên"):
            btn = self.tab_buttons.get(title)
            if btn is not None:
                btn.configure(state="disabled" if staff else "normal")
        if staff and self.current_tab in ("Sao lưu", "Nhân viên"):
            self.show_tab("Tổng quan")
        who = self.current_staff["ten"] if self.current_staff \
            else "Chủ shop"
        self.status.configure(text=f"Đang dùng: {who}.")
        self.refresh_all()

    def login_dialog(self, startup=False):
        staff_rows = self.db.list_all("staff", "id ASC")
        if not staff_rows:
            if not startup:
                messagebox.showinfo(
                    "Chưa có tài khoản",
                    "Chưa tạo tài khoản nhân viên/chủ shop nào. "
                    "Vào tab Nhân viên để tạo.")
            return
        dialog = tk.Toplevel(self)
        dialog.title("Đăng nhập PetZoneSeller")
        dialog.transient(self)
        dialog.grab_set()
        ttk.Label(dialog, text="Chọn tài khoản và nhập mã PIN:").pack(
            anchor="w", padx=12, pady=8)
        labels = [f"{r['id']} - {r['ten']} ({r['vai_tro']})"
                  for r in staff_rows]
        account_var = tk.StringVar(value=labels[0])
        ttk.Combobox(dialog, textvariable=account_var, values=labels,
                     width=36, state="readonly").pack(padx=12, pady=4)
        pin_var = tk.StringVar()
        pin_entry = ttk.Entry(dialog, textvariable=pin_var, show="•",
                              width=36)
        pin_entry.pack(padx=12, pady=4)
        pin_entry.focus_set()

        def confirm():
            staff_id = int(account_var.get().split(" - ")[0])
            if not self.db.verify_staff_pin(staff_id, pin_var.get()):
                messagebox.showwarning("Sai mã PIN",
                                       "Mã PIN không đúng, thử lại.")
                pin_var.set("")
                return
            self.current_staff = self.db.get("staff", staff_id)
            dialog.destroy()
            self.apply_permissions()
            messagebox.showinfo(
                "Đã đăng nhập",
                f"Xin chào {self.current_staff['ten']} "
                f"({self.current_staff['vai_tro']}).")

        def cancel():
            dialog.destroy()
            if startup and self.current_staff is None and any(
                    r["vai_tro"] == "Chủ shop" for r in staff_rows):
                # Đã đặt PIN chủ shop thì không vào app khi chưa đăng nhập.
                self.destroy()

        btns = ttk.Frame(dialog)
        btns.pack(pady=10)
        ttk.Button(btns, text="Đăng nhập", command=confirm).pack(
            side="left", padx=6)
        ttk.Button(btns, text="Hủy", command=cancel).pack(side="left")
        dialog.bind("<Return>", lambda _e: confirm())

    # ----- cửa sổ shop trong app (v2) -----
    def shop_is_open(self, shop_id) -> bool:
        entry = self.shop_processes.get(shop_id)
        return bool(entry and entry[0].poll() is None)

    def open_shop_window(self, shop, quiet=False, url=None):
        allowed = self.allowed_shop_ids()
        if allowed is not None and shop["id"] not in allowed:
            if not quiet:
                messagebox.showwarning(
                    "Không được gán shop này",
                    "Tài khoản nhân viên của bạn chưa được gán shop này.")
            return
        if self.shop_is_open(shop["id"]):
            if not quiet:
                messagebox.showinfo(
                    "Đang mở",
                    f"Cửa sổ shop '{shop['ten_shop']}' đang mở rồi.")
            return
        if not (url or logic.shop_start_url(shop)):
            if not quiet:
                messagebox.showinfo(
                    "Chưa có link",
                    "Hãy nhập link Seller Centre cho shop này trước.")
            return
        try:
            proc = shop_browser.launch_shop_browser(shop, url)
        except Exception as exc:  # noqa: BLE001
            self._shop_browser_fallback(shop, str(exc), url)
            return
        self.shop_processes[shop["id"]] = (proc, time.monotonic(), shop)
        self._refresh_shops_tab()
        self.status.configure(
            text=f"Đã mở cửa sổ shop '{shop['ten_shop']}' — đăng nhập một "
                 "lần, lần sau mở là vào thẳng.")

    def close_shop_window(self, shop_id) -> bool:
        entry = self.shop_processes.get(shop_id)
        if not entry or entry[0].poll() is not None:
            return False
        entry[0].terminate()
        return True

    def _refresh_shops_tab(self):
        tab = self.tabs.get("Gian hàng")
        if tab is not None:
            selected = tab.tree.selection()
            tab.refresh()
            for iid in selected:
                if tab.tree.exists(iid):
                    tab.tree.selection_add(iid)

    def _shop_browser_fallback(self, shop, reason="", url=None):
        url = url or logic.shop_start_url(shop)
        if url:
            open_url(url)
        messagebox.showwarning(
            "Mở bằng trình duyệt ngoài",
            "Máy chưa có thành phần WebView2 để mở shop trong app"
            + (f" ({reason})" if reason else "")
            + ". App đã mở Seller Centre bằng trình duyệt mặc định thay "
              "thế.\n\nWindows 10/11 thường đã có WebView2; nếu thiếu, "
              "tải WebView2 Runtime chính thức của Microsoft tại:\n"
            + shop_browser.WEBVIEW2_DOWNLOAD_URL)

    def _poll_shop_windows(self):
        changed = False
        for shop_id, (proc, started, shop) in list(
                self.shop_processes.items()):
            code = proc.poll()
            if code is None:
                continue
            del self.shop_processes[shop_id]
            changed = True
            if code == shop_browser.EXIT_WEBVIEW_UNAVAILABLE:
                self._shop_browser_fallback(shop)
        if changed:
            self._refresh_shops_tab()
            self.refresh_sidebar()
        self.after(2000, self._poll_shop_windows)

    # ----- kiểm tra cập nhật (repo GitHub của người dùng) -----
    def check_update(self, manual=False):
        def worker():
            if manual:
                try:
                    info = update_check.fetch_latest_release(VERSION)
                    self._update_queue.put((manual, info, ""))
                except Exception as exc:  # noqa: BLE001
                    self._update_queue.put((manual, None, exc))
            else:
                info = update_check.check_for_update(VERSION)
                self._update_queue.put((manual, info, ""))
        threading.Thread(target=worker, daemon=True).start()
        self.after(400, self._poll_update_result)

    def _poll_update_result(self):
        try:
            manual, info, error = self._update_queue.get_nowait()
        except queue.Empty:
            self.after(400, self._poll_update_result)
            return
        if error:
            if manual:
                # Hộp thoại chỉ hiện hướng dẫn dễ hiểu; chi tiết kỹ
                # thuật ngắn nằm ở thanh trạng thái.
                self.status.configure(
                    text="Kiểm tra cập nhật chưa được: "
                         + net_ssl.short_detail(error))
                messagebox.showwarning(
                    "Chưa kiểm tra được cập nhật",
                    net_ssl.friendly_network_error(error, "GitHub"))
            return
        if not info:
            return  # kiểm tra yên lặng lúc mở app, offline thì bỏ qua
        if info["is_newer"]:
            if messagebox.askyesno(
                    "Có bản mới",
                    f"Đã có PetZoneSeller {info['latest']} "
                    f"(bạn đang dùng {VERSION}).\n"
                    "Mở trang tải bản mới? Dữ liệu của bạn được giữ "
                    "nguyên khi cài đè."):
                open_url(info["download_url"] or info["page_url"])
        elif manual:
            messagebox.showinfo(
                "Đã mới nhất",
                f"Bạn đang dùng phiên bản mới nhất ({VERSION}).")

    def refresh_dashboard(self):
        self.dashboard.refresh()
        self.refresh_sidebar()

    def refresh_all(self):
        self.dashboard.refresh()
        for tab in self.tabs.values():
            tab.refresh()
        self.refresh_sidebar()

    def check_due_reminders(self):
        due = self.db.due_bumps()
        if due:
            names = ", ".join(s["ten_nhom"] for s in due)
            self.status.configure(
                text=f"⏰ Có {len(due)} nhóm tới hạn đẩy sản phẩm: {names}. "
                     "Vào tab 'Đẩy sản phẩm' → Mở Kênh Người Bán để đẩy, "
                     "xong bấm 'Đã đẩy'.")
            new_ids = {s["id"] for s in due} - self._notified_due
            if new_ids:
                self._notified_due |= new_ids
                messagebox.showinfo(
                    "Tới hạn đẩy sản phẩm",
                    f"Có {len(due)} nhóm tới hạn đẩy: {names}.\n"
                    "App không tự đẩy — bạn mở Kênh Người Bán chính thức "
                    "để đẩy, xong quay lại bấm 'Đã đẩy → hẹn +4 giờ'.")
        else:
            self.status.configure(
                text="PetZoneSeller sẵn sàng. Dữ liệu lưu trên máy của bạn, chạy offline.")
            self._notified_due.clear()
        self.dashboard.refresh()
        self.after(60_000, self.check_due_reminders)

    def _close(self):
        # Đóng app chính thì đóng luôn các cửa sổ shop đang mở.
        for proc, _started, _shop in list(self.shop_processes.values()):
            if proc.poll() is None:
                proc.terminate()
        self.db.close()
        self.destroy()


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
