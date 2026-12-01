# Lịch sử thay đổi / Changelog

## 0.8.0
- **Giấy phép đổi sang phi thương mại** (PolyForm Noncommercial 1.0.0): được dùng/chia sẻ miễn phí, không được bán hay dùng kinh doanh.
  Bản 0.7.0 trở về trước đã phát hành theo MIT. / **License changed to PolyForm Noncommercial 1.0.0** (0.7.0 and earlier were MIT).
- **Hoàn tác / làm lại** (Ctrl+Z, Ctrl+Y): mỗi hành động của người dùng là một bước; hoàn tác ghi thao tác mới nên đồng bộ được, và
  không đè lên chỗ người khác vừa sửa tiếp.
- **Xin/cấp key an toàn** không cần máy chủ (X25519 + AES-GCM): mã xin, mã cấp, dấu vân tay, mã xác nhận. Xem docs/KEY-SHARING.md.

## 0.7.0
- Đa ngôn ngữ: tiếng Việt, English, 中文 (Trợ giúp → Ngôn ngữ; cần mở lại ứng dụng). Tự chọn theo ngôn ngữ hệ thống lần đầu.
- Cấu trúc repo GitHub: LICENSE (MIT), CI (Windows + Linux, Python 3.10–3.13), workflow tự build `.exe` khi đẩy tag,
  README 3 ngôn ngữ, docs/, mẫu issue/PR.
- Test chạy qua trên Python 3.10, 3.11, 3.13.

## 0.6.2
- Viết lại `build_exe.bat` (môi trường ảo riêng, bắt lỗi từng bước, CRLF, tự chuyển về thư mục dự án).

## 0.6.1
- Thêm biểu tượng ứng dụng (cửa sổ, thanh tác vụ Windows, `.exe`).

## 0.6.0
- Máy chủ relay (`giapha.server`) và đồng bộ tùy chọn qua máy chủ (nút Đồng bộ, tự động đồng bộ, cài đặt).
- Đổi tên: "Phần mềm tạo lập gia phả".

## 0.5.0
- Ảnh chân dung cho từng người (thu nhỏ, nén JPEG, mã hóa cùng dữ liệu).

## 0.4.1
- Khi nối cha/mẹ thứ hai chưa là vợ chồng với cha/mẹ hiện có, hỏi có nối thành vợ/chồng luôn không.

## 0.4.0
- Nhắc thêm cha/mẹ còn thiếu (nút ↑, xác nhận "đời trên cùng", rà soát).
- Thông tin tác giả, thông báo phần mềm miễn phí.

## 0.3.0
- Nút ghi chú trên đường nối vợ/chồng và cha/mẹ–con (vợ cả, con nuôi, đã ly hôn...).
- Người chỉ xem nhập được gói `.gpsync`.

## 0.2.x
- Giao diện PySide6: phả đồ, bảng thông tin, xuất PNG/PDF, gói đồng bộ `.gpsync`, `run.py`.

## 0.1.0
- Lõi: oplog + hội tụ last-writer-wins, đồng hồ lai, mã hóa AES-256-GCM theo key phả hệ, rà soát phả hệ trùng, bố cục phả đồ.
