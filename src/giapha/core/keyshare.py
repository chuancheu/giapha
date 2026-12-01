"""Xin key / cấp key an toàn, KHÔNG cần máy chủ, KHÔNG cần số điện thoại hay Zalo.

Vấn đề: người trong họ muốn tham gia phả hệ, nhưng gửi key thô qua tin nhắn thì
nền tảng tin nhắn (và bất kỳ ai nhìn lén) đọc được key. Quy trình dưới đây chỉ
trao đổi các mã không bí mật theo một vòng:

1. Người xin tạo MÃ XIN KEY (chứa khóa công khai X25519 + tên gọi). Gửi mã này
   cho người đang giữ key qua bất kỳ kênh nào: lộ mã xin cũng không sao.
2. Người cấp dán mã xin, đối chiếu DẤU VÂN TAY của mã với người xin (gọi điện/
   video), chọn quyền (chỉnh sửa hoặc chỉ xem), rồi tạo MÃ CẤP KEY. Mã này chứa
   key đã mã hóa riêng cho khóa công khai của người xin (ECDH + HKDF + AES-GCM);
   chỉ máy người xin (giữ khóa riêng) mở được.
3. Người xin dán mã cấp. Cả hai bên cùng thấy MÃ XÁC NHẬN ngắn; khớp nhau
   nghĩa là không ai đứng giữa tráo mã.

Khóa riêng của người xin chỉ nằm trên máy họ và bị xóa sau khi nhận key.
Người cấp không cần biết gì về người xin ngoài tên họ tự nhập.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import struct
import time
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

from ..i18n import tr
from ..crypto.keys import _ALPHABET, _DECODE, AccessKey, KeyFormatError

KIND_REQUEST = "R"
KIND_GRANT = "G"
VERSION = 1
REQUEST_MAX_AGE = 14 * 24 * 3600   # quá hạn này, người cấp bị cảnh báo
GRANT_MAX_AGE = 30 * 24 * 3600     # quá hạn này, người xin không nhận được nữa
MAX_NAME_BYTES = 40
MAX_TITLE_BYTES = 80
_CHECK_CHARS = 4
_AAD = b"giapha-grant-v1"


class KeyShareError(ValueError):
    """Mã xin/cấp key sai định dạng, hỏng hoặc không dành cho máy này."""


# ---------------------------------------------------------------------- mã hóa chuỗi
def _b32(data: bytes) -> str:
    total = len(data) * 8
    pad = (-total) % 5
    value = int.from_bytes(data, "big") << pad
    n = (total + pad) // 5
    return "".join(_ALPHABET[(value >> (5 * i)) & 31] for i in range(n - 1, -1, -1))


def _unb32(text: str) -> bytes:
    value = 0
    for ch in text:
        try:
            value = (value << 5) | _DECODE[ch]
        except KeyError as exc:
            raise KeyShareError(tr("ký tự không hợp lệ trong mã: {0!r}", ch)) from exc
    nbytes = len(text) * 5 // 8
    pad = len(text) * 5 - nbytes * 8
    if value & ((1 << pad) - 1):
        raise KeyShareError(tr("mã không hợp lệ"))
    return (value >> pad).to_bytes(nbytes, "big")


def _check(kind: str, raw: bytes) -> str:
    digest = hashlib.sha256(b"giapha-share-v1" + kind.encode() + raw).digest()
    value = int.from_bytes(digest[:3], "big") >> 4
    return "".join(_ALPHABET[(value >> (5 * i)) & 31] for i in range(_CHECK_CHARS - 1, -1, -1))


def _encode(kind: str, raw: bytes) -> str:
    body = kind + _b32(raw) + _check(kind, raw)
    return "-".join(body[i : i + 5] for i in range(0, len(body), 5))


def _decode(text: str, kind: str) -> bytes:
    cleaned = "".join(ch for ch in text.upper() if ch not in " -\t\r\n")
    if len(cleaned) < 1 + _CHECK_CHARS + 8:
        raise KeyShareError(tr("mã quá ngắn hoặc bị cắt mất"))
    if cleaned[0] != kind:
        if cleaned[0] in (KIND_REQUEST, KIND_GRANT):
            raise KeyShareError(
                tr("đây là mã xin key, không phải mã cấp key") if cleaned[0] == KIND_REQUEST
                else tr("đây là mã cấp key, không phải mã xin key")
            )
        raise KeyShareError(tr("không phải mã xin/cấp key"))
    payload, check = cleaned[1:-_CHECK_CHARS], cleaned[-_CHECK_CHARS:]
    check = "".join(_ALPHABET[_DECODE[c]] if c in _DECODE else c for c in check)
    raw = _unb32(payload)
    if check != _check(kind, raw):
        raise KeyShareError(tr("mã kiểm tra không khớp - mã bị chép thiếu hoặc gõ sai?"))
    return raw


def _pub_bytes(pub: X25519PublicKey) -> bytes:
    return pub.public_bytes(Encoding.Raw, PublicFormat.Raw)


def _short(data: bytes, nchars: int, label: bytes) -> str:
    digest = hashlib.sha256(label + data).digest()
    value = int.from_bytes(digest[:8], "big")
    return "".join(_ALPHABET[(value >> (5 * i)) & 31] for i in range(nchars - 1, -1, -1))


def fingerprint(pub: bytes) -> str:
    """Dấu vân tay khóa công khai: 10 ký tự, dạng XXXXX-XXXXX. Hai bên đọc cho nhau để đối chiếu."""
    s = _short(pub, 10, b"giapha-fp-v1")
    return f"{s[:5]}-{s[5:]}"


def confirmation_code(request_pub: bytes, owner_pub: bytes) -> str:
    """Mã xác nhận 6 ký tự (XXX-XXX) mà cả người cấp lẫn người nhận cùng thấy."""
    s = _short(request_pub + owner_pub, 6, b"giapha-sas-v1")
    return f"{s[:3]}-{s[3:]}"


# ---------------------------------------------------------------------- phía người xin
@dataclass(frozen=True)
class PendingRequest:
    """Yêu cầu đang chờ cấp key. Giữ khóa riêng: chỉ lưu trên máy người xin."""

    private: bytes
    name: str
    created: int

    @property
    def public(self) -> bytes:
        return _pub_bytes(X25519PrivateKey.from_private_bytes(self.private).public_key())

    @property
    def code(self) -> str:
        name = self.name.encode("utf-8")
        return _encode(KIND_REQUEST, struct.pack(">BI", VERSION, self.created) + self.public + name)

    @property
    def fingerprint(self) -> str:
        return fingerprint(self.public)

    def to_dict(self) -> dict:
        return {"private": base64.b64encode(self.private).decode(), "name": self.name, "created": self.created}

    @classmethod
    def from_dict(cls, data: dict) -> "PendingRequest":
        try:
            private = base64.b64decode(data["private"], validate=True)
            if len(private) != 32 or not isinstance(data["name"], str) or not isinstance(data["created"], int):
                raise ValueError
            return cls(private, data["name"], data["created"])
        except (KeyError, ValueError, TypeError) as exc:
            raise KeyShareError(tr("yêu cầu đã lưu bị hỏng")) from exc


def _clean_name(name: str) -> str:
    name = " ".join(name.split())
    raw = name.encode("utf-8")[:MAX_NAME_BYTES]
    return raw.decode("utf-8", errors="ignore").strip()


def new_request(name: str, *, now: int | None = None) -> PendingRequest:
    name = _clean_name(name)
    if not name:
        raise KeyShareError(tr("hãy nhập tên gọi của bạn để người cấp biết là ai"))
    private = X25519PrivateKey.generate().private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    return PendingRequest(private, name, int(time.time() if now is None else now))


# ---------------------------------------------------------------------- phía người cấp
@dataclass(frozen=True)
class KeyRequest:
    public: bytes
    name: str
    created: int

    @property
    def fingerprint(self) -> str:
        return fingerprint(self.public)

    def age(self, now: int | None = None) -> int:
        return int(time.time() if now is None else now) - self.created

    def is_stale(self, now: int | None = None) -> bool:
        return self.age(now) > REQUEST_MAX_AGE


def decode_request(text: str) -> KeyRequest:
    raw = _decode(text, KIND_REQUEST)
    if len(raw) < 5 + 32 + 1:
        raise KeyShareError(tr("mã xin key bị cắt mất"))
    version, created = struct.unpack(">BI", raw[:5])
    if version != VERSION:
        raise KeyShareError(tr("mã được tạo bởi phiên bản phần mềm khác, hãy cập nhật phần mềm"))
    try:
        name = raw[37:].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise KeyShareError(tr("mã xin key bị hỏng")) from exc
    name = _clean_name(name)
    if not name:
        raise KeyShareError(tr("mã xin key bị hỏng"))
    return KeyRequest(raw[5:37], name, created)


@dataclass(frozen=True)
class Grant:
    access: AccessKey
    title: str
    issued: int
    confirmation: str


def make_grant(
    request: KeyRequest, access: AccessKey, title: str, *, now: int | None = None
) -> tuple[str, str]:
    """Tạo mã cấp key cho người xin. Trả về (mã cấp key, mã xác nhận)."""
    issued = int(time.time() if now is None else now)
    owner = X25519PrivateKey.generate()
    owner_pub = _pub_bytes(owner.public_key())
    shared = owner.exchange(X25519PublicKey.from_public_bytes(request.public))
    key = HKDF(hashes.SHA256(), 32, None, b"giapha/v1/grant" + request.public + owner_pub).derive(shared)
    title_b = title.encode("utf-8")[:MAX_TITLE_BYTES].decode("utf-8", errors="ignore")
    plain = json.dumps({"k": access.encode(), "t": title_b, "ts": issued}, ensure_ascii=False, separators=(",", ":"))
    nonce = os.urandom(12)
    sealed = AESGCM(key).encrypt(nonce, plain.encode("utf-8"), _AAD + request.public)
    tag = hashlib.sha256(request.public).digest()[:4]
    raw = bytes([VERSION]) + tag + owner_pub + nonce + sealed
    return _encode(KIND_GRANT, raw), confirmation_code(request.public, owner_pub)


def open_grant(text: str, pending: list[PendingRequest], *, now: int | None = None) -> tuple[Grant, PendingRequest]:
    """Mở mã cấp key bằng khóa riêng của một trong các yêu cầu đang chờ trên máy này."""
    raw = _decode(text, KIND_GRANT)
    if len(raw) < 1 + 4 + 32 + 12 + 16 + 2:
        raise KeyShareError(tr("mã cấp key bị cắt mất"))
    if raw[0] != VERSION:
        raise KeyShareError(tr("mã được tạo bởi phiên bản phần mềm khác, hãy cập nhật phần mềm"))
    tag, owner_pub, nonce, sealed = raw[1:5], raw[5:37], raw[37:49], raw[49:]
    mine = next((p for p in pending if hashlib.sha256(p.public).digest()[:4] == tag), None)
    if mine is None:
        raise KeyShareError(tr("mã cấp key này không dành cho yêu cầu nào trên máy này"))
    try:
        shared = X25519PrivateKey.from_private_bytes(mine.private).exchange(X25519PublicKey.from_public_bytes(owner_pub))
        key = HKDF(hashes.SHA256(), 32, None, b"giapha/v1/grant" + mine.public + owner_pub).derive(shared)
        plain = AESGCM(key).decrypt(nonce, sealed, _AAD + mine.public)
        data = json.loads(plain.decode("utf-8"))
        access = AccessKey.decode(data["k"])
        title, issued = str(data["t"]), int(data["ts"])
    except (InvalidTag, ValueError, KeyError, TypeError, KeyFormatError) as exc:
        raise KeyShareError(tr("không mở được mã cấp key (mã bị sửa hoặc không phải dành cho bạn)")) from exc
    current = int(time.time() if now is None else now)
    if current - issued > GRANT_MAX_AGE:
        raise KeyShareError(tr("mã cấp key đã quá hạn, hãy xin lại"))
    return Grant(access, title, issued, confirmation_code(mine.public, owner_pub)), mine
