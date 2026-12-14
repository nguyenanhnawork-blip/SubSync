# Lịch sử cập nhật SubSync

Mỗi bản mới thêm một mục `## x.y.z` ở trên cùng. App đọc phần này để hiện "Có gì mới".

## 1.5.0
- Xuất **Burn-in** chọn được định dạng: **MP4 · H.264**, **MOV (QuickTime) · H.264**, hoặc **MOV · ProRes 422** (Proxy / LT / 422 / HQ).
- ProRes dùng encoder phần cứng của Mac (nhanh), tiếng giữ chất lượng gốc (PCM 24-bit). Máy không hỗ trợ thì app tự chuyển sang encoder phần mềm.
- App nhớ định dạng đã chọn cho từng project.

## 1.4.0
- Có bản **SubSync.app** tải từ trang Releases (file `.dmg`): mở bằng cửa sổ riêng, có icon, không cần Terminal hay trình duyệt.
- Lần đầu mở app tự cài Python và thư viện (có cửa sổ tiến trình). Project lưu ở `~/Library/Application Support/SubSync`, cập nhật app không mất project.
- Bản .app: nút **Cập nhật** mở trang tải bản mới nhất.

## 1.3.1
- Chọn file project `.subsync` ở ô Clip final giờ mở đúng project (trước đây báo lỗi ffmpeg).
- Chọn nhầm file không phải video thì app báo rõ, không tạo project lỗi trong "Mở gần đây".

## 1.3.0
- Thanh menu **Tệp / Sửa / Xem / Trợ giúp** cạnh logo, có ghi phím tắt từng lệnh. Lệnh chưa dùng được sẽ mờ đi.
- Mở app luôn vào trang chủ. Chọn clip xong vào thẳng trang làm việc, bảng thêm script và nút **Nghe & dựng sub** mở sẵn.

## 1.2.0
- Màn hình đầu: chọn clip không còn tự nhảy vào màn hình làm việc. Thêm script (nếu có) rồi bấm **Nghe & dựng sub**; không có script vẫn bấm được.
- Nút **⌂ Trang chủ** (hoặc bấm logo SubSync) để quay về màn hình đầu.
- **⌘S** lưu project ra file `.subsync`, **⇧⌘S** lưu thành bản mới (_v2, _v3…). Trang chủ có **Mở project từ file** để mở lại hoặc nhận project từ người khác.
- Clip mới chưa có sub thì tự mở bảng thiết lập để bấm Nghe & dựng sub.

## 1.1.0
- Thông báo trong app khi có bản SubSync mới trên GitHub, xem được danh sách thay đổi.
- Nút **Cập nhật** tải bản mới về và khởi động lại app, giữ nguyên các project.

## 1.0.0
- Bản đầu tiên đưa lên GitHub.
