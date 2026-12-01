# Bảo mật / Security

## Mô hình bảo mật

- Dữ liệu gia phả nằm trên máy người dùng. Khi đồng bộ, chỉ các khối **đã mã hóa AES-256-GCM bằng key phả hệ**
  rời khỏi máy; máy chủ relay không có khóa giải mã (xem [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/SERVER.md](docs/SERVER.md)).
- **Ai có key thì đọc và (với key đầy đủ) sửa được phả hệ.** Tệp `.gpa` chứa luôn key: hãy bảo vệ như chính dữ liệu.
  Mất key thì không khôi phục được dữ liệu đã đồng bộ lên máy chủ.
- Để mời người thân, dùng luồng **xin/cấp key** ([docs/KEY-SHARING.md](docs/KEY-SHARING.md)) thay vì gửi key thô qua tin nhắn,
  và luôn đối chiếu dấu vân tay/mã xác nhận bằng điện thoại hoặc video. Key đã cấp không thu hồi được.
- Máy chủ vẫn thấy siêu dữ liệu: kích thước, thời điểm, số thao tác, địa chỉ IP người kết nối.
- Ứng dụng không thu thập số điện thoại, Zalo, email hay tài khoản, và không gửi thống kê.

## Báo lỗi bảo mật

Vui lòng **không mở issue công khai** cho lỗ hổng. Hãy nhắn riêng tác giả qua Telegram **kudenkudo** hoặc Facebook
**chuancheu** (Phan Huỳnh Long), mô tả cách tái hiện (không kèm key hay dữ liệu thật). Đây là dự án cá nhân miễn phí,
tôi sẽ cố gắng phản hồi sớm nhưng không cam kết thời hạn.

---

**English:** Only data encrypted with the tree key leaves the computer; the relay server cannot decrypt it. Anyone with
the key can read (and, with the full key, edit) the tree, and the `.gpa` file contains the key. The server still sees
sizes, timing and IP addresses. Please report vulnerabilities privately via Telegram `kudenkudo` or Facebook `chuancheu`,
not in a public issue.
