"""Giao diện Tkinter tiếng Việt cho GoSeller miễn phí (bản PC).

Chạy offline, dữ liệu SQLite trên máy người dùng. App không lưu
mật khẩu/cookie/token/proxy, không tự đăng nhập hay tự thao tác trên
sàn — mọi thao tác trên sàn do người dùng tự xác nhận trên trang
Seller Centre/Kênh Người Bán chính thức mở bằng trình duyệt.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import webbrowser
from datetime import datetime
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import logic
from .db import Database, default_data_dir

VERSION = "1.0.0"
APP_TITLE = f"GoSeller miễn phí {VERSION} — Quản lý bán hàng đa kênh"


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
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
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
                                      values=options, width=30)
            elif kind == "text":
                var = tk.StringVar()
                widget = tk.Text(form, width=32, height=4, wrap="word")
                widget.bind("<KeyRelease>",
                            lambda _e, k=key, w=widget:
                            self.vars[k].set(w.get("1.0", "end-1c")))
                self.text_widgets = getattr(self, "text_widgets", {})
                self.text_widgets[key] = widget
            else:
                var = tk.StringVar()
                widget = ttk.Entry(form, textvariable=var, width=32)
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


class ShopsTab(CrudTab):
    table = "shops"
    columns = [("san", "Sàn", 110), ("ten_shop", "Tên shop", 200),
               ("trang_thai", "Trạng thái", 130), ("ghi_chu", "Ghi chú", 220)]
    fields = [
        ("san", "Sàn", "combo", logic.PLATFORMS),
        ("ten_shop", "Tên shop *", "entry", None),
        ("link_seller_centre", "Link Seller Centre", "entry", None),
        ("trang_thai", "Trạng thái", "combo", logic.SHOP_STATUSES),
        ("ghi_chu", "Ghi chú", "text", None),
    ]

    def validate(self, data):
        return [] if data["ten_shop"] else ["Hãy nhập tên shop."]

    def build_actions(self, buttons):
        ttk.Button(buttons, text="Mở Seller Centre chính thức",
                   command=self.open_centre).pack(side="left", padx=6)
        ttk.Label(buttons, text="(app không lưu mật khẩu — bạn tự đăng nhập "
                                "trên trang của sàn)").pack(side="left")

    def open_centre(self):
        url = self.vars["link_seller_centre"].get().strip()
        if not url:
            url = logic.SELLER_CENTRE_URLS.get(self.vars["san"].get(), "")
        if url:
            open_url(url)
        else:
            messagebox.showinfo("Chưa có link",
                                "Hãy nhập link Seller Centre của shop.")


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
        ("ghi_chu", "Ghi chú", "text", None),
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


class FlashTab(CrudTab):
    table = "flash_sales"
    columns = [("ten_san_pham", "Sản phẩm", 240), ("gia_goc", "Giá gốc", 100),
               ("gia_sale", "Giá sale", 100), ("giam", "% giảm", 70),
               ("ton_kho_sale", "Kho sale", 80),
               ("bat_dau", "Bắt đầu", 140), ("trang_thai", "Trạng thái", 110)]
    fields = [
        ("product_label", "Sản phẩm", "combo", ["(chọn sản phẩm)"]),
        ("gia_sale", "Giá Flash Sale (đ)", "entry", None),
        ("ton_kho_sale", "Tồn kho cho sale", "entry", None),
        ("bat_dau", "Bắt đầu", "entry", None),
        ("ket_thuc", "Kết thúc", "entry", None),
        ("trang_thai", "Trạng thái", "combo", logic.FLASH_STATUSES),
        ("ghi_chu", "Ghi chú", "text", None),
    ]

    def build_extra(self, form, row):
        self.info_var = tk.StringVar(value="")
        ttk.Label(form, textvariable=self.info_var, wraplength=280,
                  foreground="#b45309").grid(row=row, column=0,
                                              columnspan=2, sticky="w",
                                              pady=4)
        ttk.Label(form, text="Giờ nhập dạng 2026-12-28 21:30. App chỉ lên "
                             "kế hoạch/nhắc việc; bạn tự tạo Flash Sale "
                             "trên Seller Centre.",
                  wraplength=280).grid(row=row + 1, column=0, columnspan=2,
                                       sticky="w")

    def refresh(self):
        super().refresh()
        self.products = self.db.list_all("products", "id ASC")
        labels = ["(chọn sản phẩm)"] + [
            f"{p['id']} - {p['ten']} ({logic.format_money(p['gia'])}, "
            f"kho {p['ton_kho']})" for p in self.products]
        for child in self.form.winfo_children():
            if isinstance(child, ttk.Combobox) and \
                    str(child.cget("textvariable")) == \
                    str(self.vars["product_label"]):
                child.configure(values=labels)

    def display_row(self, row):
        return [row.get("ten_san_pham", ""),
                logic.format_money(row.get("gia_goc")),
                logic.format_money(row.get("gia_sale")),
                f"{logic.discount_percent(row.get('gia_goc'), row.get('gia_sale'))}%",
                row.get("ton_kho_sale", ""),
                logic.format_datetime(row.get("bat_dau")),
                row.get("trang_thai", "")]

    def _selected_product(self):
        label = self.vars["product_label"].get()
        if " - " in label:
            return self.db.get("products", int(label.split(" - ")[0]))
        return None

    def collect(self):
        data = super().collect()
        data.pop("product_label", None)
        product = self._selected_product()
        data["product_id"] = product["id"] if product else None
        data["ten_san_pham"] = product["ten"] if product else ""
        data["gia_goc"] = product["gia"] if product else 0
        data["gia_sale"] = logic.parse_money(data["gia_sale"])
        try:
            data["ton_kho_sale"] = int(float(data["ton_kho_sale"] or 0))
        except ValueError:
            data["ton_kho_sale"] = 0
        for key in ("bat_dau", "ket_thuc"):
            data[key] = logic.to_iso(data[key]) if data[key] else ""
        return data

    def validate(self, data):
        product = self._selected_product()
        if not product:
            return ["Hãy chọn sản phẩm cho Flash Sale."]
        warnings = logic.validate_flash_sale(
            data["gia_goc"], data["gia_sale"], product["ton_kho"],
            data["ton_kho_sale"], data["bat_dau"], data["ket_thuc"])
        self.info_var.set(
            f"Giảm {logic.discount_percent(data['gia_goc'], data['gia_sale'])}%"
            + ("\n⚠ " + "\n⚠ ".join(warnings) if warnings else " — hợp lệ."))
        if warnings and not messagebox.askyesno(
                "Cảnh báo Flash Sale",
                "\n".join(warnings) + "\n\nVẫn lưu kế hoạch này?"):
            return ["Đã hủy lưu theo lựa chọn của bạn."]
        return []

    def load_row(self, row):
        super().load_row(row)
        if row.get("product_id"):
            product = self.db.get("products", row["product_id"])
            if product:
                self.vars["product_label"].set(
                    f"{product['id']} - {product['ten']} "
                    f"({logic.format_money(product['gia'])}, "
                    f"kho {product['ton_kho']})")
        self.vars["bat_dau"].set((row.get("bat_dau") or "")[:16])
        self.vars["ket_thuc"].set((row.get("ket_thuc") or "")[:16])
        self.info_var.set(
            f"Giảm {logic.discount_percent(row.get('gia_goc'), row.get('gia_sale'))}%.")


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
        out_dir = Path(tempfile.gettempdir()) / "GoSellerMienPhi"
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
        ttk.Label(self, text="An toàn: app chạy offline, không lưu mật "
                             "khẩu/cookie/token/proxy của sàn, không tự "
                             "đăng nhập, không seeding/nhắn tin hàng loạt, "
                             "không tự đẩy sản phẩm/tạo Flash Sale/đăng "
                             "bán. Mọi thao tác trên sàn do bạn tự xác nhận "
                             "trên trang Seller Centre chính thức.",
                  wraplength=720).pack(anchor="w", pady=12)

    def refresh(self):
        pass  # Tab sao lưu không có danh sách cần làm mới.

    def backup(self):
        path = filedialog.asksaveasfilename(
            title="Sao lưu dữ liệu JSON", defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile=f"goseller-sao-luu-{datetime.now():%Y%m%d}.json")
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
        ttk.Button(self, text="Làm mới số liệu",
                   command=self.refresh).pack(anchor="w")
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
    def __init__(self, db=None):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1180x730")
        self.minsize(960, 600)
        try:
            self.option_add("*Font", ("Segoe UI", 10))
        except tk.TclError:
            pass
        self.db = db or Database()
        self._notified_due = set()
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True)
        self.dashboard = DashboardTab(notebook, self)
        notebook.add(self.dashboard, text="Tổng quan")
        self.tabs = {}
        for title, cls in [("Gian hàng", ShopsTab),
                           ("Kho sản phẩm", ProductsTab),
                           ("Đẩy sản phẩm", BumpTab),
                           ("Flash Sale", FlashTab),
                           ("Đơn hàng", OrdersTab),
                           ("Khách & Tin nhắn", CustomersTab),
                           ("Trả lời đánh giá", ReviewTab),
                           ("Album ảnh", ImagesTab),
                           ("Sao lưu", BackupTab)]:
            tab = cls(notebook, self)
            self.tabs[title] = tab
            notebook.add(tab, text=title)
        self.status = ttk.Label(self, text="", relief="sunken", anchor="w")
        self.status.pack(fill="x", side="bottom")
        self.after(600, self.check_due_reminders)
        self.protocol("WM_DELETE_WINDOW", self._close)

    def refresh_dashboard(self):
        self.dashboard.refresh()

    def refresh_all(self):
        self.dashboard.refresh()
        for tab in self.tabs.values():
            tab.refresh()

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
                text="Sẵn sàng. Dữ liệu lưu trên máy của bạn, chạy offline.")
            self._notified_due.clear()
        self.dashboard.refresh()
        self.after(60_000, self.check_due_reminders)

    def _close(self):
        self.db.close()
        self.destroy()


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
