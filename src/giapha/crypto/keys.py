"""Key phả hệ.

Mỗi phả hệ có MỘT key gốc ngẫu nhiên 256-bit (loại "K"), sinh ngay trên máy
người tạo. Từ key gốc dẫn xuất (HKDF-SHA256):

- enc_key     : khóa mã hóa/giải mã thao tác và ảnh
- tree_id     : định danh phả hệ trên server (dẫn xuất từ enc_key nên key chỉ-xem cũng tính được)
- write_token : bằng chứng quyền ghi; server chỉ lưu bản băm SHA-256 của nó
- node_salt   : muối để che ID người khi gửi chỉ mục rà soát trùng

Key chỉ-xem (loại "V") chứa riêng enc_key: giải mã và đọc được, nhưng không có
write_token nên không đẩy được thao tác lên server.

Dạng chuỗi để người dùng chép/đọc: ký tự loại + 52 ký tự Crockford base32 +
4 ký tự kiểm tra, chia nhóm 5 ký tự bằng dấu gạch ngang. Khi nhập, không phân
biệt hoa/thường, bỏ qua khoảng trắng và dấu gạch, I/L đọc là 1 và O đọc là 0.
"""

from __future__ import annotations

from ..i18n import tr

import hashlib
import secrets
from dataclasses import dataclass

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

KEY_BYTES = 32
KIND_FULL = "K"
KIND_VIEW = "V"

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_DECODE = {ch: i for i, ch in enumerate(_ALPHABET)}
_DECODE.update({"I": 1, "L": 1, "O": 0})
_PAYLOAD_CHARS = -(-KEY_BYTES * 8 // 5)  # 52
_CHECK_CHARS = 4


class KeyFormatError(ValueError):
    """Chuỗi key sai định dạng hoặc sai mã kiểm tra."""


def _hkdf(secret: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(secret)


def _b32_encode(data: bytes) -> str:
    total = len(data) * 8
    pad = (-total) % 5
    value = int.from_bytes(data, "big") << pad
    nchars = (total + pad) // 5
    return "".join(_ALPHABET[(value >> (5 * i)) & 31] for i in range(nchars - 1, -1, -1))


def _b32_decode(text: str, nbytes: int) -> bytes:
    total = nbytes * 8
    nchars = -(-total // 5)
    if len(text) != nchars:
        raise KeyFormatError(tr("độ dài key không đúng"))
    value = 0
    for ch in text:
        try:
            value = (value << 5) | _DECODE[ch]
        except KeyError as exc:
            raise KeyFormatError(tr('ký tự không hợp lệ trong key: {0!r}', ch)) from exc
    pad = nchars * 5 - total
    if value & ((1 << pad) - 1):
        raise KeyFormatError(tr("key không hợp lệ"))
    return (value >> pad).to_bytes(nbytes, "big")


def _checksum(kind: str, raw: bytes) -> str:
    digest = hashlib.sha256(b"giapha-key-v1" + kind.encode() + raw).digest()
    value = int.from_bytes(digest[:3], "big") >> 4  # 20 bit
    return "".join(_ALPHABET[(value >> (5 * i)) & 31] for i in range(_CHECK_CHARS - 1, -1, -1))


@dataclass(frozen=True)
class TreeKeys:
    tree_id: str
    enc_key: bytes
    node_salt: bytes
    write_token: bytes | None  # None với key chỉ-xem

    @property
    def can_write(self) -> bool:
        return self.write_token is not None

    @property
    def write_verifier(self) -> str | None:
        """Giá trị server lưu để kiểm tra quyền ghi (băm của write_token)."""
        if self.write_token is None:
            return None
        return hashlib.sha256(self.write_token).hexdigest()


@dataclass(frozen=True)
class AccessKey:
    kind: str  # "K" (đọc/ghi) hoặc "V" (chỉ xem)
    raw: bytes

    def __post_init__(self) -> None:
        if self.kind not in (KIND_FULL, KIND_VIEW) or len(self.raw) != KEY_BYTES:
            raise KeyFormatError(tr("key không hợp lệ"))

    @classmethod
    def generate(cls) -> "AccessKey":
        return cls(KIND_FULL, secrets.token_bytes(KEY_BYTES))

    def keys(self) -> TreeKeys:
        if self.kind == KIND_FULL:
            enc_key = _hkdf(self.raw, b"giapha/v1/enc")
            write_token: bytes | None = _hkdf(self.raw, b"giapha/v1/write")
        else:
            enc_key = self.raw
            write_token = None
        return TreeKeys(
            tree_id=_hkdf(enc_key, b"giapha/v1/tree-id")[:16].hex(),
            enc_key=enc_key,
            node_salt=_hkdf(enc_key, b"giapha/v1/node-salt"),
            write_token=write_token,
        )

    def view_only(self) -> "AccessKey":
        """Key chỉ-xem tương ứng (chỉ tạo được từ key đầy đủ)."""
        if self.kind != KIND_FULL:
            raise KeyFormatError(tr("chỉ key đầy đủ mới tạo được key chỉ-xem"))
        return AccessKey(KIND_VIEW, self.keys().enc_key)

    def encode(self) -> str:
        body = self.kind + _b32_encode(self.raw) + _checksum(self.kind, self.raw)
        return "-".join(body[i : i + 5] for i in range(0, len(body), 5))

    @classmethod
    def decode(cls, text: str) -> "AccessKey":
        cleaned = "".join(ch for ch in text.upper() if ch not in " -\t\r\n")
        if len(cleaned) != 1 + _PAYLOAD_CHARS + _CHECK_CHARS:
            raise KeyFormatError(tr("độ dài key không đúng"))
        kind, payload, check = cleaned[0], cleaned[1:-_CHECK_CHARS], cleaned[-_CHECK_CHARS:]
        if kind not in (KIND_FULL, KIND_VIEW):
            raise KeyFormatError(tr("loại key không hợp lệ"))
        # Chuẩn hóa ký tự dễ nhầm trong phần kiểm tra giống phần dữ liệu.
        check = "".join(_ALPHABET[_DECODE[ch]] if ch in _DECODE else ch for ch in check)
        raw = _b32_decode(payload, KEY_BYTES)
        if check != _checksum(kind, raw):
            raise KeyFormatError(tr("mã kiểm tra không khớp - key bị gõ sai?"))
        return cls(kind, raw)
