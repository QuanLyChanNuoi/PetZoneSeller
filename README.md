# GoSeller miễn phí — bản cài đặt PC

Phần mềm quản lý bán hàng đa kênh **miễn phí**, mã nguồn và giao diện gốc
(không sao chép GoSeller/Plus24h), chạy **offline** trên Windows.
Dữ liệu lưu ngay trên máy của bạn tại:

```
%APPDATA%\GoSellerMienPhi\data.db
```

## Tính năng

- **Tổng quan:** số gian hàng, sản phẩm, đơn chờ xử lý, doanh thu ghi nhận,
  việc tới hạn hôm nay, nhóm đẩy sản phẩm tới hạn.
- **Gian hàng đa kênh:** Shopee / TikTok Shop / Lazada / Tiki / Zalo,
  link Seller Centre, trạng thái, ghi chú. **Không có ô mật khẩu.**
- **Kho sản phẩm:** thêm/sửa/xóa, tìm kiếm, lọc theo sàn, nhập/xuất CSV,
  nhân bản sản phẩm **của mình** sang sàn/shop khác thành bản nháp.
- **Lịch đẩy sản phẩm:** nhóm tối đa 5 sản phẩm, chu kỳ 4 giờ, nhắc tới hạn
  khi mở app và kiểm tra mỗi phút, nút mở Kênh Người Bán chính thức,
  nút **Đã đẩy** tự hẹn lần kế tiếp +4 giờ.
- **Kế hoạch Flash Sale:** giá sale, % giảm tự tính, tồn kho cho sale,
  cảnh báo khi giá sale ≥ giá gốc hoặc tồn kho sale vượt tồn kho.
- **Đơn hàng:** lọc theo trạng thái/sàn, in phiếu đóng gói gộp các đơn
  đã chọn (mở trình duyệt, Ctrl+P).
- **Khách hàng + mẫu tin nhắn** chăm sóc với biến `{ten_khach}` `{ma_don}`
  `{ten_shop}`, nút sao chép để tự gửi.
- **Mẫu trả lời đánh giá 1–5 sao**, **album ảnh** (URL + nhãn),
  **sao lưu/khôi phục JSON**.

## An toàn (ranh giới cứng)

- Không lưu mật khẩu / cookie / token / proxy của sàn.
- Không tự đăng nhập, không seeding, không like/follow chéo,
  không nhắn tin hàng loạt.
- Không tự đẩy sản phẩm, không tự tạo Flash Sale, không tự đăng bán,
  không sao chép sản phẩm của shop khác.
- Mọi thao tác trên sàn do bạn **tự xác nhận** trên trang Seller Centre /
  Kênh Người Bán chính thức (app chỉ mở link và nhắc việc).

## Cài đặt (khi đã có file bộ cài)

1. Tải `GoSellerMienPhi-Setup-1.0.0.exe` từ GitHub Release / artifact.
2. Chạy file — cài cho người dùng hiện tại, **không cần quyền admin**,
   tự tạo biểu tượng **GoSeller miễn phí** ngoài Desktop (không có ô chọn).
3. Mở app từ biểu tượng Desktop. Lần đầu có thể vào tab **Sao lưu →
   Nạp dữ liệu mẫu** để xem thử, xóa khi dùng thật.

> Lưu ý: file exe chưa ký số nên Windows SmartScreen có thể hiện cảnh báo
> "Windows protected your PC" lần đầu — chọn **More info → Run anyway**
> nếu bạn tin tưởng nguồn tải (repo GitHub của chính bạn).

## Bước Nguyễn cần làm để có file cài đặt

Máy build hiện tại không phải Windows nên **chưa có file .exe**; bộ cài
được tạo tự động bằng GitHub Actions trên máy Windows của GitHub:

1. Tạo **repo GitHub trống** (Private hoặc Public đều được), ví dụ
   `QuanLyChanNuoi/GoSellerMienPhi`, và đưa repo vào danh sách repo
   Muse được phép truy cập (nếu dùng Muse GitHub App).
2. Báo Muse tên repo và **duyệt đẩy code** — Muse sẽ đẩy toàn bộ thư mục
   này lên. (Muse không tự đẩy khi chưa được duyệt.)
3. Vào tab **Actions** của repo → workflow **Build Windows installer** →
   **Run workflow** (tích "Tạo GitHub Release" nếu muốn có trang tải),
   hoặc đẩy tag `v1.0.0` để tự tạo Release.
4. Tải `GoSellerMienPhi-Setup-1.0.0.exe` từ Release/artifact về cài.

## Chạy thử từ mã nguồn (dev)

```bat
python main.py
```

Dữ liệu dev nằm ở `data.db` trong thư mục dự án (đặt biến môi trường
`GOSELLER_DATA_DIR` để đổi chỗ). Gõ tiếng Việt VNI/Telex bằng bộ gõ
Windows bình thường — app dùng ô nhập Tkinter chuẩn, không can thiệp bộ gõ.

## Test

```bat
python -m unittest discover -s tests -v
```

Test logic/DB chạy headless: CRUD, hẹn đẩy +4 giờ, kiểm tra Flash Sale
và % giảm, CSV đi-về, sao lưu/khôi phục JSON, điền biến mẫu tin nhắn,
và kiểm tra không có cột mật khẩu/cookie/token/proxy.

## Tự build trên máy Windows (nếu không dùng GitHub Actions)

```bat
python -m pip install -r requirements-build.txt
python tools\make_icon.py
pyinstaller --noconfirm goseller.spec
```

Sau đó cài [Inno Setup 6](https://jrsoftware.org/isinfo.php) và chạy:

```bat
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss
```

Kết quả: `installer\GoSellerMienPhi-Setup-1.0.0.exe`.

## Cấu trúc

```
main.py                              điểm vào
src/goseller_mien_phi/logic.py       logic thuần (test được headless)
src/goseller_mien_phi/db.py          SQLite + sao lưu JSON/CSV
src/goseller_mien_phi/app.py         giao diện Tkinter tiếng Việt
tests/test_logic_db.py               test tự động
tools/make_icon.py                   tạo assets/icon.ico
goseller.spec                        PyInstaller (onefile, không console)
installer.iss                        Inno Setup (Desktop icon luôn tạo)
.github/workflows/build-windows.yml  build + Release trên GitHub Actions
VERSION / version_info.txt           phiên bản 1.0.0
```
