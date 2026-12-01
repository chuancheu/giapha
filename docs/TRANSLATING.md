# Thêm hoặc sửa bản dịch

Ứng dụng có ba ngôn ngữ: tiếng Việt (gốc), English (`en`), 中文简体 (`zh`).

## Cách hoạt động

Mọi chuỗi hiển thị cho người dùng đều bọc trong `tr("câu tiếng Việt")` (`giapha/i18n.py`). **Câu tiếng Việt chính là
khóa tra cứu**; bản dịch nằm trong `src/giapha/locales/en.py` và `zh.py` (`CATALOG = {khóa: bản dịch}`). Không có
bản dịch thì hiện tiếng Việt. Chuỗi có tham số dùng chỉ số: `tr("Đã nhập {0} người", n)` và bản dịch giữ nguyên `{0}`.

Người dùng đổi ngôn ngữ ở *Trợ giúp → Ngôn ngữ*; lựa chọn lưu lại và có hiệu lực sau khi mở lại ứng dụng.
Biến môi trường `GIAPHA_LANG=en` ép một ngôn ngữ (tiện khi thử).

## Khi thêm chuỗi mới

1. Viết chuỗi tiếng Việt trong mã bằng `tr("...")`.
2. Thêm cùng khóa vào `locales/en.py` và `locales/zh.py`.
3. Chạy `python -m pytest tests/test_i18n.py`: test báo thiếu bản dịch, bản dịch thừa, sai tham số `{0}`, hoặc
   còn sót tiếng Việt trong bản dịch.

Lưu ý: hằng số cấp module (như danh sách gợi ý ghi chú) được dịch lúc nạp module, nên ngôn ngữ phải được chọn
trước khi nhập giao diện (`ui/app.py` đã làm vậy).

## Thêm ngôn ngữ mới

1. Tạo `src/giapha/locales/<mã>.py` có `CATALOG` đầy đủ (sao chép `en.py` rồi dịch).
2. Thêm mã vào `LANGUAGES` trong `i18n.py`.
3. Nếu Qt có bản dịch hộp thoại chuẩn cho ngôn ngữ đó, thêm vào `_install_qt_translations` trong `ui/app.py`.
4. Thêm mã vào test `tests/test_i18n.py` (tham số hóa `module`).
