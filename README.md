**Tiếng Việt** · [English](README.en.md) · [简体中文](README.zh-CN.md)

<p align="center"><img src="docs/images/icon.png" width="96" alt="icon"></p>

# Phần mềm tạo lập gia phả

[![CI](https://github.com/chuancheu/giapha/actions/workflows/ci.yml/badge.svg)](https://github.com/chuancheu/giapha/actions/workflows/ci.yml)
[![License: PolyForm NC](https://img.shields.io/badge/license-PolyForm%20Noncommercial-orange.svg)](LICENSE)

> **PHẦN MỀM PHÂN PHỐI HOÀN TOÀN MIỄN PHÍ**: không bán, không thu phí, không quảng cáo.
> Nếu ai đó bán bản này cho bạn, hãy báo cho tác giả.

Ứng dụng máy tính để lập gia phả. Dữ liệu nằm trên máy bạn (**local-first**), **mã hóa đầu cuối**,
**không giới hạn số người cùng sửa bằng một key** cho mỗi phả hệ, không cần tài khoản, số điện thoại hay Zalo.
Giao diện **tiếng Việt, English, 中文**.

![Giao diện](docs/images/screenshot-vi.png)

## Tính năng

- **Phả đồ** zoom/kéo, 3 chế độ xem (toàn bộ, hậu duệ, tổ tiên), xuất **PNG / PDF vector**.
- **Một key cho một phả hệ**: ai có key thì chỉnh sửa được; có thêm key chỉ xem. Mã hóa AES-256-GCM.
- **Nút ghi chú trên đường nối**: "vợ cả", "vợ hai", "đã ly hôn", "con nuôi", "con thừa tự"...
- **Nhắc thêm cha/mẹ còn thiếu**: nút ↑ trên người chưa có cha/mẹ, xác nhận "đã là đời trên cùng".
- **Hoàn tác / làm lại** (Ctrl+Z / Ctrl+Y) cho mọi thao tác; đồng bộ được như chỉnh sửa thường.
- **Xin/cấp key an toàn**: gửi mã xin (không bí mật), nhận mã cấp key đã mã hóa riêng cho máy bạn; không cần gửi key thô qua tin nhắn. [Chi tiết](docs/KEY-SHARING.md)
- **Ảnh chân dung** cho từng người (tự thu nhỏ, mã hóa cùng dữ liệu).
- **Đồng bộ tùy chọn** qua máy chủ relay (mặc định tắt) hoặc chia sẻ bằng gói `.gpsync`.
- **Gộp người trùng**, **kiểm tra dữ liệu** (con sinh trước cha mẹ, vòng cha-con...), tìm tên không dấu.
- Dữ liệu lưu SQLite, chỉnh sửa đồng thời từ nhiều máy hội tụ về cùng kết quả (không mất dữ liệu).

## Cài đặt và chạy

**Cách dễ nhất (Windows):** tải `giapha-<phiên bản>-windows.zip` ở mục [Releases](../../releases), giải nén, chạy `giapha.exe`.

**Từ mã nguồn** (Python >= 3.10):

```bash
pip install -e ".[gui]"
python run.py                 # mở ứng dụng (hoặc: python run.py mau.gpa)
python examples/make_sample.py mau.gpa   # tạo phả hệ mẫu 21 người
```

Trên Windows nếu `pip`/`python` không nhận, dùng `py -m pip ...` và `py run.py`.
Đổi ngôn ngữ ở *Trợ giúp → Ngôn ngữ* (cần mở lại ứng dụng); hoặc đặt biến môi trường `GIAPHA_LANG=en`.

**Tự build .exe:** chạy `scripts\build_exe.bat` trên Windows (tự tạo môi trường ảo). Kết quả ở `dist\giapha\`.
Hoặc đẩy tag `v0.8.0` lên GitHub: workflow `release.yml` tự build và đính kèm file zip vào Release.

## Chia sẻ phả hệ

1. **Tạo phả hệ**: ứng dụng sinh một **key**; hãy lưu lại. Mất key thì không đồng bộ được với người khác.
   Tệp `.gpa` chứa luôn key nên hãy bảo vệ tệp như chính dữ liệu.
2. Cách an toàn nhất để mời người thân: họ chọn **Xin key tham gia…** và gửi bạn mã xin; bạn chọn *Phả hệ → Cấp key cho người khác…*
   và gửi lại mã cấp key ([chi tiết](docs/KEY-SHARING.md)). Hoặc xem key ở *Phả hệ → Key…* và tự gửi.
3. Người khác chọn **Tham gia bằng key** (hoặc nhận key theo cách trên), rồi trao đổi dữ liệu bằng **gói `.gpsync`** (Tệp → Xuất / Nhập gói đồng bộ)
   qua Zalo, email, USB... hoặc bật **Đồng bộ** qua máy chủ ([hướng dẫn máy chủ](docs/SERVER.md)).

## Chạy test

```bash
pip install -e ".[dev]"
python -m pytest -q          # ~243 test; giao diện chạy ở chế độ offscreen (QT_QPA_PLATFORM=offscreen)
```

## Tài liệu

- [Kiến trúc và quyết định thiết kế](docs/ARCHITECTURE.md) · [Máy chủ relay](docs/SERVER.md) · [Thêm bản dịch](docs/TRANSLATING.md)
- [Lịch sử thay đổi](CHANGELOG.md) · [Đóng góp](CONTRIBUTING.md) · [Bảo mật](SECURITY.md)

## Chưa làm

Màn hình gợi ý phả hệ trùng (cần chỉ mục ở máy chủ), nhiều ảnh cho mỗi người,
nhập/xuất GEDCOM và Excel. Đã kiểm tra tự động trên Linux; Windows/macOS chạy qua CI nhưng chưa thử thủ công đầy đủ.

## Tác giả

**Phan Huỳnh Long** · TikTok / YouTube / Telegram: **kudenkudo** · Facebook: **chuancheu**

Giấy phép [PolyForm Noncommercial 1.0.0](LICENSE): **được dùng, chép, sửa và chia sẻ miễn phí cho mục đích phi thương mại** (gia đình, dòng họ, cá nhân, nghiên cứu, trường học, tổ chức từ thiện). **Không được bán, thu phí hay dùng cho mục đích kinh doanh** nếu chưa có sự đồng ý của tác giả. Khi chia sẻ lại phải kèm tệp `LICENSE`. Phần mềm này không phải mã nguồn mở theo định nghĩa của OSI.
