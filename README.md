# SubSync: dựng sub tự động từ clip final

## ⬇️ Tải app (Mac chip Apple M1–M4)
👉 **[Trang tải bản mới nhất](../../releases/latest)** → tải file `SubSync_x.y.z.dmg`
1. Mở file `.dmg`, kéo **SubSync** vào **Applications**.
2. Lần đầu mở: **chuột phải → Open**. Nếu vẫn bị chặn: System Settings → Privacy & Security → **Open Anyway**.
3. App hỏi cài thư viện lần đầu (~1 GB, 3–10 phút, cần mạng) → bấm **Cài đặt**. Xong app tự mở.
4. Dữ liệu: `~/Library/Application Support/SubSync` · Log lỗi: `~/Library/Logs/SubSync.log`

**Phát hành bản mới:** tăng số trong `VERSION`, thêm mục `## x.y.z` lên đầu `CHANGELOG.md`, push lên `main`. GitHub Actions tự đóng gói `.dmg` và tạo trang Release.

---

App chạy local trên Mac (Apple Silicon). Nghe giọng đọc trong clip final, khớp với script, dựng layer sub trên timeline, cho chỉnh tay rồi xuất file.

## Chạy
1. Double-click **SubSync.command**. Nếu macOS chặn: chuột phải → Open, hoặc chạy trong Terminal `bash SubSync.command`.
2. Lần đầu app tự cài thư viện (2–5 phút). Lần nghe đầu tiên sẽ tải model Whisper (~1.5 GB). Các lần sau chạy offline.
3. Trình duyệt mở `http://127.0.0.1:8765`. Đóng cửa sổ Terminal là tắt app.

## Quy trình
1. **Clip final**: chọn file → Mở. Clip ProRes sẽ được tự tạo proxy 720p để xem trước.
2. **Script sub**: file sub cần hiển thị (.docx / .txt / .srt), mỗi đoạn một paragraph.
3. **Script giọng đọc** (khuyên dùng khi voice tiếng Việt mà sub tiếng Anh): bản thuyết minh tiếng Việt **cùng số đoạn** với bản EN. App nghe tiếng Việt, khớp với script VN, rồi gán timing sang đoạn EN tương ứng (trong đoạn sẽ khớp theo câu nếu số câu bằng nhau).
   Không có bản VN thì app dịch giọng đọc sang tiếng Anh để khớp. Cách này chạy được nhưng kém chính xác hơn.
   **Không có script:** để trống ô Script sub. App tự nghe và chia giọng đọc thành sub cùng ngôn ngữ (chia theo câu, chỗ ngắt hơi, giới hạn ký tự). Sub có viền cam là chỗ Whisper nghe không chắc: soát tên riêng, con số.
4. **Nghe & dựng sub** → sub hiện trên timeline. Sub có viền cam là khớp kém: bấm "Cần soát" để nhảy lần lượt.
5. Chỉnh sửa:
   - Kéo thân sub để dời, kéo mép để trim (tự bắt theo frame).
   - Double-click chỗ trống để thêm sub. Sửa chữ ở danh sách bên phải.
   - Muốn ép xuống dòng thì gõ Enter trong ô chữ.
6. **Xuất file** → thư mục `<tên clip>_SUB` cạnh clip.

## Giao diện
- **Màn hình khởi đầu**: chọn clip, script (tuỳ chọn) hoặc bấm 1 project trong **Mở gần đây**. Sau khi mở, bấm tên clip trên thanh trên cùng để đổi clip/script hoặc dựng lại.
- **Panel phải** có 2 tab: **Sub** (danh sách + ô tìm, ⌘F) và **Style** (chia nhóm Chữ / Card nền / Vị trí / Nâng cao).
- **Khung xem**: cuộn chuột hoặc pinch trackpad để phóng to, kéo chỗ trống để dời, **F** hoặc double-click để về vừa khung.
- Bấm **?** để xem toàn bộ phím tắt.

## Lưu và chia sẻ project
- **⌘S**: lưu project ra file `.subsync` (lần đầu hỏi tên, sau đó ghi đè). **⇧⌘S**: lưu thành bản mới, tự gợi ý `_v2`, `_v3`…
- Người nhận: Trang chủ (⌂) → **Mở project từ file**. Nếu đường dẫn clip khác, app hỏi chọn lại clip.

## Thay clip mới, giữ sub
Bấm tên clip trên cùng → **⇄ Thay bằng clip mới, giữ sub…** → chọn clip mới, rồi chọn:
- **Giữ nguyên timing**: bản mới cùng cut (chỉ đổi màu, hình, mix…).
- **Tự dời sub theo bản mới**: bản mới có cắt/chèn/đổi nhịp. App nghe cả 2 bản, dời từng sub theo lời đọc; sub không chắc có viền cam (bấm "Cần soát").
Project cũ vẫn còn trong "Mở gần đây".

## Phím tắt
| Phím | Việc |
|---|---|
| Space | Phát / dừng |
| ← / → | Lùi / tới 1 frame |
| ⇧← / ⇧→ | Lùi / tới 1 giây |
| ↑ / ↓ | Sub trước / sau |
| S | Tách sub tại playhead |
| M | Gộp với sub sau (đang chọn nhiều: gộp cả nhóm) |
| A | Thêm sub tại playhead |
| I / O | Đặt điểm vào / ra = playhead |
| Delete | Xoá sub (hoặc cả nhóm đang chọn) |
| Kéo vùng trống trên hàng sub | Khung chọn nhiều sub; kéo 1 sub trong nhóm để dời cả nhóm |
| ⇧ / ⌘ + click | Thêm / bớt sub vào nhóm chọn (trong danh sách: ⇧ chọn cả dải) |
| ⌘A · Esc | Chọn tất cả · bỏ chọn nhóm |
| Enter | Sửa chữ |
| ⌘Z / ⇧⌘Z | Hoàn tác / làm lại |
| ⌘S / ⇧⌘S | Lưu project / Lưu thành bản mới |
| ⌘ + cuộn | Zoom timeline |

## File xuất
- **ProRes 4444 alpha .mov**: layer trong suốt đúng style card tối, dài bằng clip, frame-accurate. Đặt lên trên timeline FCP ở 00:00.
- **FCPXML + card nền**: mỗi sub gồm 1 card PNG (nền tối bo góc) ở lane dưới và 1 Basic Title sửa được ở lane trên. Card nằm trong thư mục `*_card_cards`, đừng xoá hoặc di chuyển thư mục này. Card không tự co giãn khi sửa chữ trong FCP, sửa nhiều thì nên sửa trong app rồi xuất lại.
- **FCPXML chỉ chữ**: Basic Title có đổ bóng, không có card.
- **SRT**.
- **Burn-in**: video có sub in sẵn, theo độ phân giải clip. Chọn định dạng ngay dưới ô Burn-in:
  - **MP4 · H.264** / **MOV (QuickTime) · H.264**: file nhẹ, gửi khách duyệt.
  - **MOV · ProRes 422 Proxy / LT / 422 / HQ**: dựng tiếp trong FCP/Premiere, tiếng PCM 24-bit.

**Đổi font**: Style sub → sổ xuống chọn 1 trong 6 font đi kèm (Montserrat, Inter, Roboto, Open Sans, Source Sans 3, Fira Sans, đều có dấu tiếng Việt), hoặc **Font khác trong máy…** để chọn file .ttf/.otf. Khi dùng FCPXML, bấm **Cài vào máy** để chép font đi kèm vào ~/Library/Fonts (rồi khởi động lại FCP). App tự điền "Tên font / Kiểu chữ trong FCP"; nếu FCP hiện sai font thì sửa 2 ô này đúng như tên trong menu Font của FCP.

**Chỉnh riêng 1 sub**: chọn sub → Style sub → bấm **Chỉ sub #n**. Mọi thông số (font, cỡ, màu, nền, căn lề, vị trí…) lúc này chỉ áp cho sub đó; ô có ◆ vàng là đang chỉnh riêng, **Về style chung** để bỏ. Có thể kéo thẳng sub trên video để dời (⇧ khoá dọc, double-click về vị trí chuẩn). Sub chỉnh riêng có màu tím và dấu ◆ trong danh sách và timeline; về style chung là trở lại màu thường.

**Định dạng 1–2 chữ trong câu**: chọn sub, bôi chọn chữ trong ô soạn bên phải rồi bấm thanh công cụ ngay dưới: màu chữ (vàng/đỏ/xanh/🎨), **B** đậm, **A−/A+** cỡ, **HL** highlight (▾ chọn màu nền), **✕** xoá định dạng. Không bôi thì áp cho nguyên từ tại con trỏ. Xuất ProRes/burn-in giữ đủ; FCPXML giữ màu/cỡ/đậm trong title, highlight nằm trong card.

Style (cỡ chữ, nền, vị trí…) chỉnh ở nút **Style sub**, tính theo pixel trên khung 3840×2160. Project tự lưu trong thư mục `projects/`: mở lại cùng clip là có lại sub đã chỉnh.
Cần font **Montserrat** cài trong máy để FCPXML hiển thị đúng. ProRes/burn-in dùng font đi kèm app.

## Sub 2 ngôn ngữ (toggle ENG / VIE)
Dùng khi clip có nhiều người nói khác tiếng, ví dụ người Việt nói thì hiện sub tiếng Anh, người nước ngoài nói thì hiện sub tiếng Việt.
1. Màn hình đầu → **Giọng đọc: Song ngữ** → **Nghe & dựng sub**. App nhận tiếng từng đoạn, tự bật khúc **VIE** ở đoạn người nước ngoài nói; chữ lúc này là lời gốc.
   Có sẵn 2 transcript (bản EN và bản VIE của cả clip, chia đoạn giống nhau)? Điền vào 2 ô **Script ENG** / **Script VIE**: sub lấy chữ từ đó, không cần dịch.
2. Dịch: **Tệp → Xuất bảng dịch (.csv)**, điền cột "Bản dịch", rồi **Tệp → Nhập bảng dịch**. Hoặc sửa tay trong danh sách sub. Câu dài tự được tách để sub luôn nằm 1 dòng.
3. Chỉnh tay trên dải ENG/VIE phía trên hàng sub: kéo trên chỗ ENG để bật khúc VIE, kéo 2 mép để chỉnh, double-click khúc để tắt. Chọn sub rồi bấm **T** để đổi riêng sub đó. Nút **ENG ⇄ VIE** bật/tắt dải cho project bất kỳ.
4. Xuất: ProRes/Burn-in gộp cả 2 loại sub trên 1 lớp; FCPXML có 2 role **SUB ENG** / **SUB VIE**; SRT ra 2 file `_ENG.srt`, `_VIE.srt`.

## Tạo transcript ENG + VIE từ giọng nói

Chưa có script thì bấm **✨ Chưa có script? Tạo transcript ENG + VIE từ giọng nói…** ở màn hình mở clip.

1. **Nghe clip**: app nghe toàn bộ lời thoại (Whisper, chạy trên máy). Có thể ghi chú trước tên dự án, thuật ngữ.
2. **📋 Copy cho Claude**: dán vào một cuộc chat mới với Claude (claude.ai hoặc app Claude), gửi, chờ trả lời xong rồi bấm Copy ở khối code.
3. Dán kết quả vào app, bấm **Tạo transcript & dựng sub**. App ghi `<tên clip>_transcript_ENG.srt` và `_transcript_VIE.srt` cạnh clip (không ghi đè file có sẵn) và dựng sub song ngữ luôn.

Không cần tài khoản hay chi phí thêm. Ai có API key Claude (Claude Console) thì mở mục **Có API key Claude?** để app dịch tự động, không cần copy – dán.

## Cập nhật
Mỗi lần mở, app kiểm tra bản mới trên GitHub (kiểm tra lại mỗi 6 giờ). Khi có bản mới, một thông báo hiện ở đầu màn hình:
- **Có gì mới**: xem danh sách thay đổi.
- **Cập nhật**: tải bản mới, giữ nguyên `projects/`, rồi tự khởi động lại. Nếu bản mới cần thêm thư viện, app báo đóng Terminal rồi mở lại `SubSync.command`.
- **Để sau**: ẩn thông báo cho tới khi có bản kế tiếp.

Bấm **?** → **Kiểm tra cập nhật** để kiểm tra thủ công. Phiên bản đang dùng hiện cạnh logo.

**Phát hành bản mới:** tăng số trong `VERSION`, thêm mục `## x.y.z` lên đầu `CHANGELOG.md`, rồi commit và push lên `main`.
