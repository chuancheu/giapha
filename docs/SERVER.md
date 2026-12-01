# Máy chủ relay (tùy chọn)

Máy chủ chỉ **lưu và chuyển các khối đã mã hóa** bằng key phả hệ (AES-256-GCM). Không có tài khoản, số điện thoại
hay email; không đọc được nội dung. Chỉ dùng thư viện chuẩn của Python.

```bash
python -m giapha.server --host 127.0.0.1 --port 8787 --db giapha-relay.db
# hoặc, sau khi cài:  giapha-server --port 8787
```

Chạy từ thư mục dự án cần `PYTHONPATH=src` (hoặc `pip install .`).

## Tùy chọn dòng lệnh

| Tùy chọn | Mặc định | Ý nghĩa |
|---|---|---|
| `--host` | `127.0.0.1` | địa chỉ lắng nghe; đặt sau Caddy/nginx để có HTTPS |
| `--port` | `8787` | cổng |
| `--db` | `giapha-relay.db` | tệp SQLite |
| `--trust-proxy` | tắt | lấy IP khách từ `X-Forwarded-For` (chỉ bật khi đứng sau proxy tin cậy) |
| `--rate` | `240` | số yêu cầu tối đa mỗi phút cho mỗi IP |
| `--max-tree-mb` | `300` | dung lượng tối đa mỗi phả hệ |

Giới hạn cố định: thân yêu cầu ≤ 8 MB, mỗi khối ≤ 256 KB, 500 thao tác/lần đẩy, 200.000 thao tác/phả hệ.

## Triển khai

Thư mục [`deploy/`](../deploy) có `Dockerfile`, `Caddyfile` (HTTPS tự động) và `giapha-relay.service` (systemd).
Bạn cần một VPS và tên miền. Trong ứng dụng: *Tệp → Cài đặt đồng bộ…* → nhập `https://ten-mien-cua-ban`.

## Giao thức v1 (JSON)

```
GET  /v1/health                                   -> {"ok": true, "v": 1}
POST /v1/trees/<tree_id>/ops   Authorization: Bearer <write_token hex>
     {"ops": [[op_id, base64(blob)], ...]}        -> {"accepted": n, "duplicates": m, "cursor": seq}
GET  /v1/trees/<tree_id>/ops?after=<seq>&limit=n  -> {"ops": [[seq, op_id, base64(blob)], ...], "cursor": seq, "more": bool}
```

- `tree_id` (32 hex) dẫn xuất từ key nên không đoán được. Lần đẩy đầu tiên tạo phả hệ và ghi lại SHA-256 của
  `write_token`; các lần sau phải trình đúng token. Key chỉ-xem không có token nên chỉ kéo về được.
- Đẩy lại cùng `op_id` là vô hại (idempotent). Máy chủ gán `seq` tăng dần theo thứ tự đến.
- Máy khách tự kiểm tra: khối không giải mã được (sai key, bị sửa) bị bỏ qua và đếm là "không hợp lệ".

## Riêng tư

Ai biết `tree_id` tải được khối mã hóa nhưng không giải mã được. Máy chủ vẫn thấy kích thước, thời điểm đến và số
thao tác của mỗi phả hệ. Không nên mở máy chủ công khai nếu bạn không muốn lộ các siêu dữ liệu này.
