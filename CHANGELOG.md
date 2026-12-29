# Lịch sử cập nhật SubSync

Mỗi bản mới thêm một mục `## x.y.z` ở trên cùng. App đọc phần này để hiện "Có gì mới".

## 1.8.3
- **Sửa lỗi không xuất được ProRes 4444 alpha** (báo lỗi ở mọi clip).
- **Burn-in ProRes giữ đủ màu 10-bit**: trước đây hình bị hạ về 8-bit, dễ thấy sọc ở bầu trời và nền chuyển màu.
- **Burn-in H.264 nét hơn**: bitrate theo sát clip gốc thay vì cố định 16 Mbps (4K) / 10 Mbps (1080p). File xuất ra vì vậy nặng hơn, gần bằng clip gốc.
- **Clip 23.976 fps không còn bị lệch** trong FCPXML và ProRes alpha (trước đây lệch khoảng 0,1 giây sau 10 phút). File FCPXML đã xuất từ clip loại này nên xuất lại.
- **Clip quay dọc bằng điện thoại**: sub burn-in nằm đúng giữa khung, không còn bị lệch và cắt mất.

## 1.8.2
- **Chọn nhiều sub cùng lúc**: kéo khung trên chỗ trống của hàng sub, hoặc giữ ⇧ / ⌘ rồi kéo ở bất kỳ đâu trên timeline. ⇧ / ⌘-click để thêm / bớt từng sub; trong danh sách, ⇧-click chọn cả dải. ⌘A chọn tất cả, Esc bỏ chọn.
- Với nhóm đang chọn: kéo 1 sub trong nhóm để dời cả nhóm (không đè sub bên cạnh), M gộp cả nhóm thành 1 sub, Delete xoá cả nhóm, đổi style "Chỉ sub đang chọn" áp cho cả nhóm. Hoàn tác (⌘Z) được hết.

## 1.8.1
- **Tạo transcript không cần API key**: app nghe clip → bấm **📋 Copy cho Claude** → dán vào khung chat Claude bạn đang dùng → copy kết quả dán lại vào app. App tự ghi 2 file transcript ENG + VIE cạnh clip và dựng sub song ngữ. Không cần tài khoản hay chi phí thêm.
- Claude trả lời làm nhiều phần (clip dài) thì dán cả các phần, app tự ghép. Thiếu đoạn nào app báo rõ.
- Cách dùng API key vẫn còn, nằm trong mục **Có API key Claude?** của hộp thoại.

## 1.8.0
- **Tạo transcript ENG + VIE ngay trong app**: nút **✨ Tạo transcript ENG + VIE từ giọng nói…** ở màn hình mở clip. App nghe lời thoại, Claude sửa lỗi nghe và dịch, rồi ghi `_transcript_ENG.srt` + `_transcript_VIE.srt` cạnh clip và dựng sub song ngữ luôn. Không cần tự làm transcript nữa.
- Cần API key Claude (dán 1 lần, lưu trong Keychain). Có ô ghi chú tên dự án, thuật ngữ để dịch đúng.
- Script .srt: giữ mọi đoạn (kể cả câu ngắn viết hoa như "OK.") để 2 bản ENG / VIE luôn khớp số đoạn.
- Lần đầu mở bản này app cài thêm thư viện Claude (khoảng 1 phút).

## 1.7.6
- Sửa lỗi sub **VIE** không bấm, không kéo giãn, không dời được trên timeline (chỉ sub ENG làm được).
- Phím **M** gộp được sub ENG với sub VIE kề nhau: sub sau tự lấy bản cùng ngôn ngữ với sub đầu.
- Kéo mép sub lấn sang sub bên cạnh thì cắt bớt sub đó (giữ tối thiểu 2 frame), thay vì bị chặn lại. Kéo lùi lại thì sub bên cạnh trả về như cũ.

## 1.7.5
- Sửa sub song ngữ bị xếp sai thứ tự: câu chưa nghe rõ của người nói tiếng Việt có thể chen vào giữa khúc người nước ngoài nói (vd. "Shallow water…" nhảy lên 2:31, đẩy sub "Khi thời tiết quá xấu…" còn 0.3s). Giờ các đoạn luôn giữ đúng thứ tự.
- Script là file **.srt có timecode**: đoạn nào app canh lệch so với timecode trong file thì tự kéo về đúng giờ. Khi nghe lại khúc khó, app chỉ nghe trong khung giờ của đoạn đó.
- Chọn đúng người nói hơn với đoạn không nghe rõ, và lọc câu bịa kiểu lặp ("I have a very good time I have a very good time…").
- Giọng đọc **Tự nhận** + có cả Script ENG và Script VIE → tự dùng chế độ Song ngữ.

## 1.7.4
- Sub **luôn nằm 1 dòng**, không cần bấm nút: sau mỗi lần sửa (gõ chữ xong, nhập bảng dịch, toggle ENG ⇄ VIE, đổi font / cỡ chữ / độ rộng…), sub nào tràn 2 dòng thì tự tách thành nhiều sub 1 dòng, thời gian chia theo độ dài chữ. Bỏ nút **═ 1 dòng**.
- Đang gõ chữ thì app chưa tách, rời ô chữ mới tách. Sub có định dạng từng chữ (màu / đậm riêng) không tự tách.

## 1.7.3
- Sửa lỗi toggle ENG ⇄ VIE chỉ đổi style mà không đổi chữ: sub dựng từ Script ENG + Script VIE giờ giữ cả 2 bản. Bật/tắt khúc VIE trên timeline (hoặc bấm **T**) thì chữ trên video đổi luôn sang bản tiếng Việt / tiếng Anh. Project dựng trước bản này cần bấm **Nghe & dựng sub** lại.

## 1.7.2
- Tab **Style** có thêm **Sub ENG** và **Sub VIE** (khi bật toggle ENG ⇄ VIE): chỉnh font, màu, card riêng cho từng loại sub. Đổi khúc ENG ⇄ VIE trên timeline thì sub tự đổi sang style của loại mới. Xuất ProRes / Burn-in / FCPXML đều theo style riêng này.
- Sửa sub bị vào sớm ở đầu clip có nhạc nền: Whisper nghe nhạc thành câu "Hãy subscribe…" làm lệch sub đầu tiên (giọng Tiếng Việt / Tự nhận). Giờ câu bịa bị lọc và khúc đó được nghe lại.
- Có cả Script ENG và Script VIE mà bản VIE có nhiều câu tiếng Anh (người nước ngoài nói) thì app tự dùng chế độ **Song ngữ**.
- Transcript cũ lưu trong project được nghe lại một lần để áp dụng cách lọc mới.

## 1.7.1
- Màn hình đầu: 2 ô script giờ luôn là **Script ENG** và **Script VIE** (đều tuỳ chọn). Có 1 script thì sub theo script đó. Có cả 2 thì sub là ngôn ngữ khác giọng đọc (giọng Việt → sub ENG), bản còn lại giúp căn thời gian chính xác hơn. Giọng đọc **Song ngữ** dùng cả 2 để hiện sub ENG / VIE theo người nói. Chọn nhầm ô thì app tự đổi lại.
- Sub dựng từ script cũng tự tách cho nằm 1 dòng và không dài quá 5 giây.

## 1.7.0
- Giọng đọc **Song ngữ** nhận được **2 transcript EN + VIE** có sẵn: ở màn hình đầu, 2 ô script đổi thành **Transcript EN** và **Transcript VIE** (.docx / .txt / .srt, 2 file chia đoạn giống nhau). App tự nghe đoạn nào người Việt nói (sub ENG lấy chữ từ bản EN) và đoạn nào người nước ngoài nói (sub VIE lấy chữ từ bản VIE), rồi tự bật khúc VIE. Chọn nhầm ô thì app tự đổi lại.
- Đoạn transcript chưa khớp giọng nói được nghe lại riêng bằng cả tiếng Việt và tiếng Anh để căn thời gian chính xác hơn.
- Câu trong bản VIE còn để nguyên tiếng Anh được đánh dấu **Cần soát** để dịch.
- Sub dài hơn 5 giây tự tách nhỏ, ưu tiên cắt sau dấu phẩy, dấu chấm. Nút **═ 1 dòng** cũng tách luôn sub dài.
- Nghe tốt hơn đoạn có nhạc nền: không còn bỏ mất lời dẫn mà Whisper nghe nhầm thành "Hãy subscribe…", và nghe lại các khúc dài bị bỏ sót.

## 1.6.1
- Menu **Trợ giúp** trên thanh menu của Mac có thêm **Kiểm tra cập nhật…**, **Có gì mới** và **Xem log**.
- Thanh menu của Mac cũng có thêm: Tệp → Xuất / Nhập bảng dịch; Sửa → Toggle ENG / VIE, Ép mọi sub về 1 dòng.

## 1.6.0
- **Sub 2 ngôn ngữ, toggle ENG / VIE**: dải mỏng trên timeline cho biết đoạn nào hiện sub tiếng Anh (**ENG**, mặc định) và đoạn nào bật sang sub tiếng Việt (**VIE**). Kéo trên dải để bật khúc VIE, kéo 2 mép để chỉnh (mép tự hít vào mép sub), double-click khúc để tắt. Sub tự đổi theo dải. Chọn sub rồi bấm **T** để đổi riêng sub đó.
- Giọng đọc **Song ngữ**: app tự nhận ai đang nói tiếng gì và tự bật khúc VIE ở đoạn người nước ngoài nói (tiếng Anh/Trung).
- **Sub 1 dòng**: tự transcript giờ đo chữ bằng font thật để mỗi sub chỉ 1 dòng và dài tối đa 5 giây, câu dài được tách thành nhiều sub ngắn. Nút **═ 1 dòng** (hoặc Sửa → Ép mọi sub về 1 dòng) tách các sub đang 2 dòng, ví dụ sau khi dán bản dịch dài.
- **Tệp → Xuất / Nhập bảng dịch (.csv)**: mở bằng Excel/Numbers, điền cột "Bản dịch" rồi nhập lại. Lời gốc vẫn hiện mờ dưới mỗi sub để đối chiếu.
- Xuất: ProRes / Burn-in hiện cả 2 loại sub trên 1 lớp. FCPXML tách 2 role **SUB ENG** / **SUB VIE** để bật tắt trong FCP. SRT xuất 2 file `_ENG.srt` và `_VIE.srt`.
- Thêm font **Be Vietnam Pro** (Thin → Black) vào bộ font có sẵn.
- App **nhớ font bạn chọn**: font chọn gần nhất (kèm độ đậm) thành font khởi động cho mọi project mới. Font chọn từ máy (**Font khác trong máy…**) được lưu vào nhóm **Font trên máy đã chọn** trong danh sách font, lần sau chọn lại ngay, không phải đi tìm file.
- Bấm phím tắt (1, 2, S, M…) trong cửa sổ app không còn kêu tiếng "bíp".
- Tự transcript chữ Trung không còn bị chèn dấu cách giữa các chữ. Bỏ các câu Whisper tự bịa ở đoạn chỉ có nhạc ("Hãy subscribe…").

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
