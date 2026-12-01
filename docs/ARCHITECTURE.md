# Kiến trúc và các quyết định thiết kế

## Cấu trúc mã nguồn

```
src/giapha/
├── i18n.py        tr(): đa ngôn ngữ vi/en/zh (xem docs/TRANSLATING.md)
├── locales/       bản dịch en.py, zh.py
├── core/          hlc · ops · store (SQLite, oplog) · graph · validate · bundle · project · sync
├── crypto/        keys (key phả hệ, HKDF) · envelope (AES-256-GCM)
├── dedupe/        normalize · fingerprint · match (rà soát phả hệ trùng)
├── layout/        tree_layout (xếp phả đồ, không phụ thuộc giao diện)
├── server/        máy chủ relay (chỉ thư viện chuẩn), xem docs/SERVER.md
├── ui/            main_window · tree_view · person_editor · dialogs · photo · icon · app
└── assets/        biểu tượng ứng dụng
examples/          make_sample.py (phả hệ mẫu)
deploy/            Dockerfile, Caddyfile, systemd cho máy chủ relay
scripts/           build_exe.bat (đóng gói .exe trên Windows)
tests/             lõi, hội tụ ngẫu nhiên, mã hóa, trùng, layout, máy chủ, giao diện, đa ngôn ngữ
```

Lõi (`core`, `crypto`, `dedupe`, `layout`, `server`) không phụ thuộc Qt nên test được không cần giao diện.

## Quyết định chính

- **Một key / một phả hệ.** Key gốc 256-bit ngẫu nhiên (chuỗi Crockford base32 có mã kiểm tra, "K" = đầy đủ,
  "V" = chỉ xem). HKDF-SHA256 dẫn xuất khóa mã hóa, `tree_id`, token ghi (máy chủ chỉ giữ bản băm) và muối.
  Ai có key thì sửa được, không giới hạn số người; không cần tài khoản, không thu thập số điện thoại hay Zalo.
- **Mọi chỉnh sửa là một thao tác (oplog).** Trạng thái dựng bằng last-writer-wins theo từng trường / từng cặp
  quan hệ, nên các máy hội tụ dù nhận thao tác theo thứ tự nào; áp dụng lại thao tác trùng là vô hại
  (idempotent theo `op_id`). Xóa chỉ là đánh dấu; gộp người hủy được (bảng alias).
- **Đồng hồ lai (HLC).** Dấu thời gian `13 chữ số ms - 5 chữ số bộ đếm - node` chịu được máy lệch giờ; thao tác
  có dấu thời gian xa hơn 1 ngày so với hiện tại bị từ chối để không "đầu độc" trạng thái.
- **Mã hóa đầu cuối.** Máy chủ và gói `.gpsync` chỉ chứa `op_id` ngẫu nhiên và khối AES-256-GCM; `tree_id`/`op_id`
  được ràng buộc vào AAD. Ảnh chân dung (JPEG ≤ 360 px, base64) nằm trong chính thao tác nên cũng được mã hóa.
- **Ghi chú quan hệ** (`rel.note`): ghi chú cho từng cặp vợ/chồng hoặc cha/mẹ–con ("vợ cả", "con nuôi"...),
  LWW theo cặp, chỉ hiện khi quan hệ còn tồn tại.
- **Rà soát trùng phả hệ (chỉ gợi ý).** Chỉ người đã mất hoặc sinh từ 90 năm trước vào chỉ mục (dấu vân tay HMAC).
  Báo trùng khi có nhóm **>= 3 người khớp, nối nhau bằng quan hệ huyết thống ở cả hai phía** (chịu lệch năm sinh ±1,
  thiếu tên đệm, có/không dấu). Người dùng sau đó xin key từ người tạo phả hệ kia; không key nào được cấp tự động.
- **Xếp phả đồ.** Mỗi người hiện thật đúng một lần, lần sau là ô "bóng" (xem ở nhánh khác). Vợ/chồng đứng cạnh,
  con xếp bên dưới theo từng cuộc hôn nhân; người có từ 2 vợ/chồng thì vợ/chồng đầu ở bên trái. Xếp theo bề rộng
  cây con nên không đè nhau.
- **Đồng bộ tùy chọn.** Mặc định tắt. Phần mạng chạy ở luồng nền; ghi vào SQLite luôn ở luồng chính.
  Xem `core/sync.py` (prepare → run → finish).

## Giới hạn đã biết

- `TreeStore.snapshot()` và bố cục dựng lại toàn bộ mỗi lần sửa: ổn với vài nghìn người (layout 1.500 người
  dưới 1 giây trong test), cây lớn hơn cần bộ nhớ đệm. Cây sâu quá ~900 đời sẽ vượt giới hạn đệ quy của Python.
- Oplog chỉ tăng; cần cơ chế bản chụp (checkpoint) khi dữ liệu nhiều. Khi hai người sửa cùng một trường, giá trị
  nhập sau (theo HLC) thắng; giá trị kia vẫn nằm trong oplog nhưng chưa có giao diện xem lịch sử.
- Chỉnh sửa đồng thời có thể tạo vòng cha-con; giao diện chặn khi tự liên kết, còn khi dữ liệu từ máy khác tạo
  vòng thì "Kiểm tra dữ liệu" sẽ báo.
- Dấu vân tay băm với hằng số công khai: ai biết trước tên + năm sinh của một người đã mất có thể thử đoán.
  Ngưỡng 3 người huyết thống và việc chỉ đưa người đã mất vào chỉ mục giảm rủi ro chứ không triệt tiêu;
  có thể nâng cấp bằng OPRF phía máy chủ sau này.
- Giao diện mới được kiểm tra ở chế độ offscreen (Linux); chưa chạy thử trên Windows/macOS thật
  (CI GitHub Actions chạy test trên Windows và Linux).

## Chưa làm

- Màn hình gợi ý "phả hệ trùng": cần chỉ mục băm ở máy chủ.
- Nhiều ảnh/tệp đính kèm cho mỗi người, GEDCOM/Excel,
  tự tính ngày giỗ từ âm lịch, bảng địa danh để khớp tên cũ/mới sau sáp nhập (đã có hook `place_aliases`).
