# Xin key và cấp key / Requesting and granting a key / 申请与授予密钥

## Tiếng Việt

**Vấn đề:** gửi key thô qua Zalo/Messenger thì nền tảng tin nhắn (và người nhìn lén) đọc được. Quy trình dưới đây chỉ gửi qua
mạng những mã **không bí mật**; key thật được mã hóa riêng cho máy người nhận. Không cần máy chủ, số điện thoại hay tài khoản.

### Cách dùng

1. **Người muốn tham gia** (máy của họ): *Xin key tham gia…* → nhập tên gọi → *Tạo mã xin key* (bắt đầu bằng `R`).
   Gửi mã cho người giữ key bằng kênh nào cũng được. Phần mềm hiện **dấu vân tay** (dạng `XXXXX-XXXXX`).
2. **Người giữ key**: *Phả hệ → Cấp key cho người khác…* → dán mã xin. Gọi điện/video hỏi người xin đọc **dấu vân tay** trên máy họ;
   khớp thì chọn quyền (**Chỉnh sửa** hoặc **Chỉ xem**) → *Tạo mã cấp key* (bắt đầu bằng `G`) và gửi lại. Phần mềm hiện **mã xác nhận** (`XXX-XXX`).
3. **Người muốn tham gia**: dán mã cấp vào hộp thoại *Xin key* → *Nhận key và tham gia*. Máy họ hiện **mã xác nhận**; hỏi người cấp xem
   có trùng không. Trùng thì chọn nơi lưu tệp `.gpa`; phần mềm tạo phả hệ trống với key đó. Sau đó lấy dữ liệu bằng gói `.gpsync` hoặc đồng bộ.

Người giữ key chỉ xem (V) chỉ cấp được quyền chỉ xem. Quyền chỉnh sửa chỉ cấp từ key đầy đủ.

### Vì sao an toàn

- Mã xin chứa khóa công khai X25519; khóa riêng nằm trên máy người xin và bị xóa sau khi nhận key.
- Mã cấp = key mã hóa bằng khóa chung ECDH (X25519) → HKDF-SHA256 → AES-256-GCM. Chỉ máy người xin mở được; sửa mã thì giải mã thất bại.
- **Dấu vân tay** đối chiếu bằng giọng nói chống kẻ đứng giữa tráo mã xin. **Mã xác nhận** chống tráo mã cấp: kẻ giả mạo tạo mã cấp giả
  sẽ ra mã xác nhận khác.
- Mã xin quá 14 ngày sẽ bị cảnh báo; mã cấp quá 30 ngày không còn nhận được. Mã có ký tự kiểm tra nên chép thiếu/gõ sai sẽ báo lỗi.

### Giới hạn (nên biết)

- Nếu bỏ qua bước đối chiếu bằng điện thoại/video, kẻ chặn được cả hai mã có thể giả mạo. Hãy luôn đối chiếu.
- Người đã nhận key có thể đưa key cho người khác; không thu hồi được key đã cấp (thiết kế một key cho mỗi phả hệ). Muốn thu hồi, tạo phả hệ
  mới với key mới và chuyển dữ liệu sang.
- Yêu cầu chờ lưu trên máy người xin (cài đặt ứng dụng, không mã hóa); xóa ứng dụng/máy khác thì phải xin lại.

## English

Raw keys sent over chat are readable by the messaging platform. This flow exchanges only **non-secret** codes; the real key is encrypted
for the recipient's computer. No server, phone number or account is needed.

1. **Joiner**: *Request a key to join…* → enter a name → *Create request code* (starts with `R`); send it to the key holder. The app shows a **fingerprint**.
2. **Key holder**: *Tree → Grant a key to someone…* → paste the request; confirm the **fingerprint** with the joiner by phone/video; pick **Edit** or **View only**;
   *Create grant code* (starts with `G`) and send it back. A **confirmation code** (`XXX-XXX`) is shown.
3. **Joiner**: paste the grant code → *Receive key and join*; compare the **confirmation code** with the key holder; if equal, choose where to save the `.gpa` file.

Crypto: X25519 ECDH → HKDF-SHA256 → AES-256-GCM. Skipping the voice check lets a man-in-the-middle impersonate. A granted key cannot be revoked
(one key per tree); to revoke, create a new tree with a new key. Pending requests are stored unencrypted in the app settings on the joiner's computer.

## 中文

通过聊天直接发送明文密钥，聊天平台和旁观者都能看到。此流程只交换**不保密**的码，真正的密钥会专门为接收方的电脑加密。无需服务器、手机号或账号。

1. **申请人**：*申请加入密钥…* → 输入称呼 → *生成申请码*（以 `R` 开头），发给持有密钥的人。软件会显示**指纹**。
2. **持有人**：*家谱 → 为他人授予密钥…* → 粘贴申请码；通过电话/视频与申请人核对**指纹**；选择**编辑**或**只读**；*生成授权码*（以 `G` 开头）并发回。软件显示**确认码**（`XXX-XXX`）。
3. **申请人**：粘贴授权码 → *接收密钥并加入*；与持有人核对**确认码**，一致后选择 `.gpa` 文件的保存位置。

加密：X25519 ECDH → HKDF-SHA256 → AES-256-GCM。若跳过语音核对，中间人可能冒充。已授予的密钥无法撤销（每个家谱只有一个密钥）；如需撤销，请用新密钥创建新家谱。
待处理的申请以未加密形式保存在申请人电脑的应用设置中。
