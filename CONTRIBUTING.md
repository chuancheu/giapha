# Đóng góp / Contributing

Cảm ơn bạn quan tâm! / Thanks for your interest!

## Thiết lập / Setup

```bash
git clone https://github.com/chuancheu/giapha && cd giapha
python -m venv .venv && .venv\Scripts\activate      # Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q                                   # phải chạy qua trước khi gửi PR
python run.py
```

## Quy tắc

- **Mọi thay đổi có test.** Lõi (`core`, `crypto`, `dedupe`, `layout`, `server`) không được phụ thuộc Qt.
- **Chuỗi giao diện mới** bọc `tr("câu tiếng Việt")` và thêm bản dịch vào `locales/en.py`, `locales/zh.py`
  ([hướng dẫn](docs/TRANSLATING.md)). `tests/test_i18n.py` sẽ báo nếu thiếu.
- **Không bao giờ commit dữ liệu thật**: tệp `.gpa`, `.gpsync`, key phả hệ (đã có trong `.gitignore`).
- Thay đổi mã hóa, định dạng thao tác (`ops`) hay giao thức máy chủ cần giữ tương thích với dữ liệu cũ; hãy mở
  issue thảo luận trước.
- Cập nhật `CHANGELOG.md` khi người dùng thấy được thay đổi.

## Báo lỗi / Bug reports

Dùng mẫu issue. **Đừng đăng key hay tệp phả hệ.** Lỗi bảo mật xem [SECURITY.md](SECURITY.md).
