# PetZoneSeller — bản cài đặt PC

Phần mềm quản lý bán hàng đa kênh **miễn phí**, mã nguồn và giao diện gốc
(mã nguồn/giao diện gốc, không sao chép phần mềm khác), chạy
**offline** trên Windows.
Dữ liệu lưu ngay trên máy của bạn tại:

```
%APPDATA%\PetZoneSeller\data.db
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

## Mới ở v2.0.0

- **Cửa sổ shop trong app:** ở tab **Gian hàng**, nút **Mở shop trong
  app** mở một cửa sổ trình duyệt riêng cho shop đó (như bản gốc gom
  nhiều gian hàng một màn hình), **Mở tất cả shop đang hoạt động** mở
  đồng thời nhiều shop. Mỗi shop có **hồ sơ đăng nhập riêng** tại
  `%APPDATA%\PetZoneSeller\profiles\shop-<id>\`: bạn tự đăng nhập
  trên trang Seller Centre chính thức **một lần**, lần sau mở là vào
  thẳng. Cột "Cửa sổ shop" cho biết shop nào đang mở; nút **Đóng cửa
  sổ shop** và **Xóa hồ sơ đăng nhập shop này** (xóa xong lần sau phải
  đăng nhập lại). Cần **WebView2 Runtime** — Windows 10/11 thường đã
  có sẵn; nếu máy thiếu, app tự mở Seller Centre bằng trình duyệt mặc
  định và báo link tải WebView2 chính thức của Microsoft:
  https://developer.microsoft.com/microsoft-edge/webview2/
- **Ảnh sản phẩm:** chèn khung + nhãn chữ (vd "SALE 50%") hàng loạt
  cho ảnh trên máy, xem trước, giữ nguyên ảnh gốc; **tạo ảnh bảng quy
  đổi kích cỡ** (PNG) từ các dòng size nhập vào.
- **In đơn (PDF):** chọn thư mục file in, liệt kê PDF, mở/in file đã
  chọn hoặc in tất cả bằng máy in mặc định của Windows.
- **Kiểm tra cập nhật:** nút ở tab Tổng quan + kiểm tra yên lặng khi mở
  app, lấy thông tin từ repo GitHub của chính bạn
  (`QuanLyChanNuoi/PetZoneSeller`). Có bản mới app chỉ
  báo và mở trang tải — không tự cài đặt. Cài đè bản mới giữ nguyên dữ
  liệu và hồ sơ đăng nhập các shop.

### Bổ sung để phủ đủ nhóm chức năng (v2)

- **Bố cục cửa sổ chính:** thanh trên (Thêm shop, Mở tất cả shop, In
  đơn, Kiểm tra cập nhật, Cài đặt, Tiện ích), **cột trái nền tối** lọc
  theo sàn + danh sách shop (nhãn màu theo sàn, huy hiệu số việc cần
  làm, chấm đang mở/đã đóng, tổng số tài khoản ở cuối cột; bấm shop là
  mở/đưa cửa sổ shop lên trước, chuột phải có menu đơn hàng/sản
  phẩm/chat/sửa/xóa/xóa hồ sơ), khu giữa là thanh shop đang mở + các
  tab quản lý, **cột phải "Tiện ích bổ sung"** thu gọn được (màn hình
  nhỏ tự thu gọn). Lưu ý: cửa sổ trình duyệt của mỗi shop là **cửa sổ
  riêng** của hệ điều hành, khu giữa là trung tâm quản lý — app không
  giả vờ nhúng tab trình duyệt vào trong cửa sổ chính.
- **Việc cần làm:** gom đẩy sản phẩm tới hạn, Flash Sale/khuyến mãi sắp
  bắt đầu, đơn chờ xử lý, tồn kho thấp theo shop; bấm mở đúng shop.
- **Sao chép sản phẩm đa sàn (của mình):** nhân bản hàng loạt thành bản
  nháp, gợi ý biến thể tên, **phiên bản kho** (tên/mô tả/giá/ảnh cho
  từng shop), xuất CSV mẫu đăng hàng loạt theo sàn, nhập CSV xuất ra
  từ sàn (map cột theo tiêu đề), đối chiếu tồn kho cùng SKU.
- **Khuyến mãi:** kế hoạch voucher/combo/mua kèm giảm giá + Flash Sale
  nhân bản lịch 7/30 ngày; tạo thật trên Seller Centre.
- **Remarketing khách cũ:** lọc theo shop/thời gian mua, soạn tin theo
  mẫu, sao chép + mở shop để **gửi tay từng khách**, ghi đã liên hệ.
- **Nhân viên:** tài khoản cục bộ, PIN lưu dạng hash, vai trò chủ/nhân
  viên, gán shop; nhân viên chỉ thấy shop được gán, không vào Sao
  lưu/Nhân viên, không xóa dữ liệu. Không chia sẻ mật khẩu sàn.
- **Proxy theo shop (tùy chọn, mặc định tắt):** lưu host:port (không
  mật khẩu proxy), truyền cho WebView2 của cửa sổ shop qua biến môi
  trường chính thức `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS`
  (`--proxy-server`). Chưa kiểm chứng trên Windows thật — nếu WebView2
  không áp dụng, shop vẫn mở bằng kết nối thường.
- **Hỗ trợ dịch:** dán văn bản Trung/Anh → mở Google Translate điền
  sẵn; nút mở Google Lens / Translate ảnh. App không tự OCR, không
  gửi ảnh đi khi bạn chưa bấm mở.
- **Báo cáo:** doanh thu theo ngày/shop/sàn từ đơn đã ghi, biểu đồ cột,
  sản phẩm bán chạy, xuất CSV.
- **Màn hình Sao chép sản phẩm** (tab "Sao chép SP"): 3 thẻ **Sao chép
  qua link** (dán link sản phẩm của bạn, app nhận diện sàn + mã
  shop/mã sản phẩm từ URL, tạo bản nháp để bổ sung — không cào
  ảnh/mô tả của shop khác), **Sao chép qua shop** (nhân bản toàn bộ/
  đã chọn từ shop của mình sang shop đích, hoặc nhập CSV xuất từ
  Seller Centre rồi nhân bản), **Quản lý phiên bản**; bảng dưới có
  tích chọn hàng loạt, đếm "Tất cả X sp · Y đã chọn", tìm theo tên,
  cột Tên | Ngành hàng, Ảnh, Video, Sizechart | Giá & Kho | Mô tả |
  Hành động, nút xóa/nhân bản/xuất CSV đã chọn, bấm đúp để sửa dòng.

- **Chiến dịch Flash Sale theo shop** (tab "Flash Sale"): chọn shop →
  danh sách chiến dịch của shop (nhiều chiến dịch, trạng thái Đang
  chạy/Đang dừng/Lên lịch), **Thêm Sản Phẩm** từ kho của shop, bảng sản
  phẩm trong chiến dịch (giá gốc, % giảm, giá Flash Sale tự tính, số
  lượng Flash Sale, giới hạn đặt hàng/khách — 0 là không hạn mức,
  bật/tắt từng sản phẩm, cảnh báo giá sale thấp hơn giá vốn/tồn kho
  không đủ), thanh **Chỉnh Sửa Hàng Loạt** đúng 3 ô % Giảm / Số Lượng /
  Giới Hạn + **Cập Nhật Hàng Loạt** + **Bật/Tắt** cho sản phẩm đã chọn,
  tab **Thiết Lập FlashSale** (khung giờ, lặp hằng ngày/tuần, nhân bản
  chiến dịch sang ngày khác/shop khác). Nút **Lưu & Mở Seller Centre
  để tạo** mở đúng shop kèm checklist thông số từng sản phẩm để bạn tạo
  thật; chiến dịch lưu cục bộ, mục Việc cần làm nhắc trước giờ chạy.
  App **không tự tạo Flash Sale trên sàn**.
- **AI Groq viết lại nội dung** (tùy chọn, tab "Sao chép SP" → nút
  **AI viết lại (Groq)** + **Kiểm tra trùng lặp**; tab Hỗ trợ dịch có
  **AI dịch bằng Groq**): xem mục riêng bên dưới.

## Mới ở v2.3.0 — đổi tên thành PetZoneSeller

Phần mềm đổi tên từ **GoSeller miễn phí** thành **PetZoneSeller**
(cửa sổ, thanh trên, biểu tượng Desktop/Start Menu, tên file cài
`PetZoneSeller-Setup-2.3.0.exe`), kèm bản sửa lỗi chứng chỉ SSL
v2.2.1. **Dữ liệu được giữ nguyên khi cài đè:** bộ cài giữ cùng mã
nhận diện (AppId) nên nâng cấp tại chỗ, lối tắt tên cũ tự được dọn;
ở lần chạy đầu, app tự sao chép dữ liệu, hồ sơ đăng nhập từng shop
và khóa Groq từ `%APPDATA%\GoSellerMienPhi\` sang
`%APPDATA%\PetZoneSeller\` (chỉ sao chép mục còn thiếu, không ghi
đè dữ liệu mới, không xóa thư mục cũ). Repo GitHub và địa chỉ kiểm
tra cập nhật giữ nguyên tên cũ
(`QuanLyChanNuoi/PetZoneSeller`).

## Mới ở v2.2.1 — sửa lỗi chứng chỉ SSL khi kiểm tra cập nhật

Máy Windows thiếu hoặc hết hạn chứng chỉ gốc trong kho hệ thống từng
báo lỗi `CERTIFICATE_VERIFY_FAILED` khi app kiểm tra cập nhật trên
GitHub (và có thể cả khi gọi AI Groq). Từ v2.2.1, app đóng gói kèm bộ
chứng chỉ gốc **certifi** và dùng nó để xác thực mọi kết nối HTTPS
(GitHub, Groq) — vẫn xác thực đầy đủ, không tắt kiểm tra chứng chỉ.
Nếu vẫn lỗi, hộp thoại sẽ hướng dẫn kiểm tra ngày/giờ hệ thống và
phần mềm diệt virus/tường lửa có đang can thiệp HTTPS hay không.

## Mới ở v2.2.0 — phân bố giao diện cửa sổ chính

Bố cục được sắp xếp lại theo cách làm việc quen thuộc của phần mềm quản
lý đa shop (mã nguồn, màu sắc và biểu tượng chữ đều là của app này,
không sao chép logo/thương hiệu/tài sản của phần mềm khác):

- **Thanh công cụ mảnh trên cùng:** tên app, nút menu ☰, nút **＋** xanh
  thêm shop, mở tất cả shop, in đơn, kiểm tra cập nhật, cài đặt và nút
  hiện/ẩn cột tiện ích — đều có chú thích khi rê chuột.
- **Cột trái nền tối (~230px):** hàng chip lọc sàn (Tất cả/Shopee/
  TikTok Shop/Lazada/Tiki/Zalo), danh sách shop cuộn được với khối màu
  theo sàn, tên shop, trạng thái đang mở/đã đóng, huy hiệu xanh số
  việc cần làm; shop đang chọn nền cam chữ trắng; cuối cột hiện tổng
  số tài khoản và người đang dùng. Chuột phải vẫn có menu mở
  shop/đơn hàng/sản phẩm/chat/sửa/đóng/xóa hồ sơ/xóa shop.
- **Khu giữa:** dải tab các shop đang mở (khối màu sàn + tên shop + nút
  ✕ đóng, nút ＋ thêm shop), ngay dưới là **thanh địa chỉ/thao tác**
  của shop đang chọn (địa chỉ Seller Centre, nút Mở shop/Đơn hàng/Sản
  phẩm/Chat và nút đỏ **Xóa Shop**), rồi tới các mục quản lý.
- **Cột phải "TIỆN ÍCH BỔ SUNG" (~270px):** thẻ tiện ích có biểu tượng,
  tiêu đề và mô tả ngắn (Proxy, Chia sẻ tài khoản Shop, Sizechart,
  Quét màn hình & Dịch, Sao chép sản phẩm, AI viết lại, Tách nền &
  ghép nền, In đơn, Flash Sale, Báo cáo); bấm thẻ để nhảy tới chức
  năng. Màn hình dưới 1400px (laptop 13,3 inch) cột này tự thu gọn.
- **Lưu ý kỹ thuật:** Seller Centre của mỗi shop vẫn mở trong **cửa sổ
  trình duyệt riêng** của shop đó (hồ sơ đăng nhập riêng) vì Tkinter
  không nhúng được WebView2 vào khu giữa; khu giữa là trung tâm quản
  lý. Bấm Đơn hàng/Sản phẩm/Chat sẽ mở (hoặc mở lại cùng hồ sơ đăng
  nhập) cửa sổ shop tại đúng mục đó.

## Mới ở v2.1.0 — AI chuẩn bị, bạn bấm xác nhận

AI Groq (khóa miễn phí của bạn) hoặc bộ quy tắc cục bộ làm phần chuẩn
bị/quyết định để bạn xác nhận nhanh trên Seller Centre. Mọi gợi ý đều
ghi rõ nguồn: **AI Groq** hoặc **gợi ý theo quy tắc (chưa dùng AI)**
khi chưa có khóa/mất mạng/hết hạn mức. App vẫn **không tự đẩy sản
phẩm, không tự tạo Flash Sale, không tự đăng bài, không cào nội
dung/ảnh của shop khác**.

- **AI gợi ý lịch đẩy** (tab Đẩy sản phẩm): chấm điểm theo tốc độ bán
  từ đơn đã ghi, tồn kho, biên lãi (giá vốn), thời gian chưa đẩy; chia
  nhóm tối đa 5 sản phẩm cách nhau ≥4 giờ kèm lý do; **Áp dụng gợi ý**
  tạo lịch + nhắc việc, **Mở shop để đẩy** mở đúng shop kèm checklist
  tên sản phẩm sao chép sẵn. Groq có thể xếp lại nhóm từ số liệu tổng
  hợp (chỉ tên + thống kê sản phẩm được gửi đi).
- **AI gợi ý thông số Flash Sale** (tab Flash Sale): gợi ý % giảm/số
  lượng/giới hạn đặt hàng theo giá/giá vốn/tồn kho/tốc độ bán, với
  **sàn biên lãi** chỉnh được (mặc định giá sale ≥ giá vốn × 1,05,
  không bao giờ dưới giá vốn) và trần % tồn kho; xem trước cũ → mới
  kèm lý do/cảnh báo, áp dụng đã chọn/tất cả. Gợi ý của AI cũng bị
  kẹp trong sàn giá vốn + tồn kho trước khi áp dụng.
- **AI soạn bài đăng + Bộ nội dung để dán** (tab Kho sản phẩm/Sao chép
  SP): từ dữ liệu sản phẩm của bạn + ghi chú → tiêu đề theo giới hạn
  từng sàn, mô tả, từ khóa, ngành hàng, checklist thuộc tính/ảnh, giá
  gợi ý theo giá vốn + biên mục tiêu. Lưu thành phiên bản, áp dụng vào
  bản nháp, xuất CSV đăng hàng loạt, hoặc mở **Bộ nội dung để dán**:
  từng trường (tiêu đề → ngành hàng → mô tả → giá → kho → thuộc tính)
  một nút Sao chép đúng thứ tự form Seller Centre.
- **Nhập sản phẩm từ link không cào** (Sao chép qua link): dán link
  (app chỉ đọc mã shop/mã sản phẩm từ URL) + dán nội dung của
  mình/nhà cung cấp (Trung/Anh được dịch) hoặc gõ thông số → AI/quy
  tắc cấu trúc thành tên/ngành hàng/mô tả viết lại khác biệt/thuộc
  tính, đánh dấu trường còn thiếu, không chép nguyên văn đoạn dài.
  Ảnh chọn từ file của mình trên máy; AI chỉ gợi ý thứ tự/ảnh bìa/chữ
  khung nhãn.
- **AI trợ lý việc hôm nay** (tab Việc cần làm): xếp ưu tiên đẩy tới
  hạn/Flash Sale sắp chạy/đơn chờ/tồn kho thấp kèm 1 dòng hành động;
  bấm đúp nhảy tới đúng tab + mở shop.
- **Ảnh sản phẩm của mình** (tab Ảnh sản phẩm): cho ảnh tự chụp/nhà
  cung cấp, hãng cấp quyền/kho ảnh có giấy phép — tick xác nhận nguồn
  + ghi nguồn/ngày cấp quyền kèm sản phẩm. **Tách nền cục bộ** bằng
  Pillow thuần (flood-fill từ biên, thanh dung sai, làm mềm viền,
  giữ ảnh đã có alpha; nền rối tách kém — chụp nền trơn tương phản),
  **ghép nền mới** trắng/gradient/pastel/màu thương hiệu/ảnh nền tự
  chọn, căn giữa chỉnh tỉ lệ, bóng đổ mềm, khung/nhãn/chữ/dấu tên
  shop, xem trước trước/sau, xuất JPG/PNG vuông 1:1 nhiều kích thước
  theo sàn, hàng loạt cùng một nền. Chuẩn hóa không tách nền: đệm/cắt
  vuông 1:1, tăng sáng/nét. **AI gợi ý bộ ảnh**: bố cục bìa/chi tiết/
  kích thước/cách dùng/đóng gói, chữ trên ảnh, màu nền hợp ngành
  hàng, prompt tạo ảnh minh họa từ mô tả của bạn (ảnh tạo phải đúng
  sản phẩm thật, không logo/thương hiệu người khác). Kèm **hướng dẫn
  chụp nhanh bằng điện thoại** và **mẫu tin nhắn xin nhà cung cấp cấp
  bộ ảnh + quyền dùng** (nút sao chép).
  Bán cùng sản phẩm với shop khác vẫn **không** được dùng/tách/ghép
  ảnh của shop đó hay xóa watermark của người khác: ảnh thuộc người
  chụp/shop đó, đổi nền vẫn là ảnh phái sinh, dễ bị sàn quét trùng
  hình và khiếu nại bản quyền.
- **Tìm nguồn sản phẩm trên web** (tab Sao chép SP): nhập tên/thương
  hiệu/SKU → mở tìm kiếm trang hãng chính thức, nhà phân phối Việt
  Nam, catalogue/tài liệu PDF, thông số của hãng bằng trình duyệt;
  lưu link nguồn + trạng thái quyền dùng ảnh (chưa xin/đã được cấp/
  kho giấy phép/ảnh tự chụp) kèm sản phẩm; dán thông số từ trang
  hãng/nhà cung cấp → AI cấu trúc + viết lại bài đăng. App không cào
  web, không tự tải ảnh từ kết quả tìm kiếm, không lấy ảnh/mô tả của
  shop bán lẻ khác.

## AI Groq (tùy chọn, dùng khóa miễn phí của bạn)

Mục đích: tạo tiêu đề/mô tả **khác biệt, đúng quy định sàn** cho sản
phẩm của chính bạn khi đăng sang shop/sàn khác, tránh bị coi là đăng
trùng lặp; kèm kiểm tra độ giống nội dung trong kho và dịch mô tả
Trung/Anh → Việt.

1. Tạo khóa miễn phí tại https://console.groq.com/keys (đăng nhập
   Groq, bấm Create API Key).
2. Trong app: **Cài đặt** (tab Sao lưu) → mục **AI Groq** → dán khóa →
   **Lưu khóa** → **Kiểm tra khóa**. Model mặc định
   `llama-3.3-70b-versatile`; model không khả dụng app tự chuyển model
   dự phòng.
3. Tab **Sao chép SP**: tích chọn sản phẩm → **AI viết lại (Groq)** →
   chọn số phiên bản/shop đích/giọng văn → xem trước từng bản (sửa trực
   tiếp được, kèm điểm nguy cơ trùng lặp trước/sau) → **Lưu thành phiên
   bản** hoặc **Áp dụng vào sản phẩm**. Nút **Kiểm tra trùng lặp** chấm
   độ giống với kho của bạn kèm gợi ý (ảnh bìa riêng, giá/kho/SKU riêng,
   thuộc tính đầy đủ, không đăng dồn dập, đăng tay qua Seller Centre).

An toàn khóa & dữ liệu:

- Khóa chỉ lưu **mã hóa DPAPI trên máy Windows của bạn** (chỉ tài
  khoản Windows đó giải mã được), không nhúng trong app, không ghi ra
  log, **không nằm trong sao lưu JSON/CSV**. Xóa khóa bất cứ lúc nào ở
  mục Cài đặt AI Groq.
- Chỉ tiêu đề/mô tả/thông số của sản phẩm bạn chọn được gửi tới
  `api.groq.com` bằng khóa của bạn. Hạn mức miễn phí của Groq có giới
  hạn lượt/phút và token/ngày — app chạy tuần tự, giãn nhịp và dừng
  báo rõ khi chạm hạn mức (429).
- AI giữ nguyên thông số sự thật theo prompt nhưng vẫn có thể sai:
  **kiểm tra lại tiêu đề/mô tả/thương hiệu/thông số trước khi đăng**,
  và đăng tay qua Seller Centre chính thức.

Phần tự động của các phần mềm tương tự (tự đẩy, tự tạo Flash Sale,
copy sản phẩm shop khác, nhắn hàng loạt, tra cứu Facebook từ số điện
thoại) **không có** trong app này: thay bằng luồng hỗ trợ một chạm —
mở đúng trang/shop, thông tin/checklist điền sẵn, bạn bấm xác nhận —
để tránh shop bị sàn hạn chế/khóa.

## An toàn (ranh giới cứng)

- Không đọc/lưu mật khẩu / token / proxy của sàn. Cookie phiên đăng
  nhập của cửa sổ shop chỉ nằm trong thư mục hồ sơ riêng của shop đó
  trên máy bạn (như hồ sơ Chrome riêng), xóa được bất cứ lúc nào ở tab
  Gian hàng. App không chèn mã hay tự thao tác gì trên trang của sàn.
- Không tự đăng nhập, không seeding, không like/follow chéo,
  không nhắn tin hàng loạt.
- Không tự đẩy sản phẩm, không tự tạo Flash Sale, không tự đăng bán,
  không sao chép sản phẩm của shop khác.
- Mọi thao tác trên sàn do bạn **tự xác nhận** trên trang Seller Centre /
  Kênh Người Bán chính thức (app chỉ mở link và nhắc việc).

## Cài đặt (khi đã có file bộ cài)

1. Tải `PetZoneSeller-Setup-2.3.0.exe` từ GitHub Release / artifact.
2. Chạy file — cài cho người dùng hiện tại, **không cần quyền admin**,
   tự tạo biểu tượng **PetZoneSeller** ngoài Desktop (không có ô chọn).
3. Mở app từ biểu tượng Desktop. Lần đầu có thể vào tab **Sao lưu →
   Nạp dữ liệu mẫu** để xem thử, xóa khi dùng thật.

> Lưu ý: file exe chưa ký số nên Windows SmartScreen có thể hiện cảnh báo
> "Windows protected your PC" lần đầu — chọn **More info → Run anyway**
> nếu bạn tin tưởng nguồn tải (repo GitHub của chính bạn).

## Bước Nguyễn cần làm để có file cài đặt

Máy build hiện tại không phải Windows nên **chưa có file .exe**; bộ cài
được tạo tự động bằng GitHub Actions trên máy Windows của GitHub:

1. Tạo **repo GitHub trống** (Private hoặc Public đều được), ví dụ
   `QuanLyChanNuoi/PetZoneSeller` (repo đã đổi tên thành PetZoneSeller ngày 29/12/2026; link cũ tự chuyển hướng
   tên cũ sau khi app đổi tên), và đưa repo vào danh sách repo
   Muse được phép truy cập (nếu dùng Muse GitHub App).
2. Báo Muse tên repo và **duyệt đẩy code** — Muse sẽ đẩy toàn bộ thư mục
   này lên. (Muse không tự đẩy khi chưa được duyệt.)
3. Vào tab **Actions** của repo → workflow **Build Windows installer** →
   **Run workflow** (tích "Tạo GitHub Release" nếu muốn có trang tải),
   hoặc đẩy tag `v2.0.0` để tự tạo Release.
4. Tải `PetZoneSeller-Setup-2.3.0.exe` từ Release/artifact về cài.

## Chạy thử từ mã nguồn (dev)

```bat
python main.py
```

Dữ liệu dev nằm ở `data.db` trong thư mục dự án (đặt biến môi trường
`PETZONESELLER_DATA_DIR` để đổi chỗ (biến cũ
`GOSELLER_DATA_DIR` vẫn được nhận)). Gõ tiếng Việt VNI/Telex bằng bộ gõ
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

Kết quả: `installer\PetZoneSeller-Setup-2.3.0.exe`.

## Cấu trúc

```
main.py                              điểm vào
src/goseller_mien_phi/logic.py       logic thuần (test được headless)
src/goseller_mien_phi/db.py          SQLite + sao lưu JSON/CSV
src/goseller_mien_phi/app.py         giao diện Tkinter tiếng Việt
src/goseller_mien_phi/shop_browser.py cửa sổ shop trong app (pywebview/WebView2)
src/goseller_mien_phi/image_tools.py khung/nhãn, tách nền/ghép nền, bảng size (Pillow)
src/goseller_mien_phi/groq_ai.py     Groq AI + khóa DPAPI trên máy người dùng
src/goseller_mien_phi/ai_assist.py   AI/quy tắc: đẩy SP, Flash Sale, bài đăng, ảnh, việc
src/goseller_mien_phi/update_check.py kiểm tra cập nhật từ GitHub của bạn
tests/test_logic_db.py               test tự động
tools/make_icon.py                   tạo assets/icon.ico
goseller.spec                        PyInstaller (onefile, không console)
installer.iss                        Inno Setup (Desktop icon luôn tạo)
.github/workflows/build-windows.yml  build + Release trên GitHub Actions
VERSION / version_info.txt           phiên bản 2.3.0
```
