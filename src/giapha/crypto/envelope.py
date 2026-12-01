"""Mã hóa thao tác trước khi gửi lên server (AES-256-GCM).

Server chỉ thấy `op_id` (ngẫu nhiên) và khối dữ liệu mã hóa. Dấu thời gian HLC,
loại thao tác và nội dung đều nằm trong phần mã hóa; server tự gán thứ tự đến.

`op_id` và `tree_id` được ràng buộc vào dữ liệu xác thực (AAD), nên server không
thể đem khối mã hóa của phả hệ này nhét sang phả hệ khác hoặc đổi nhãn op_id.

Lưu ý: độ dài khối mã hóa vẫn lộ ra độ dài nội dung (chưa đệm).
"""

from __future__ import annotations

from ..i18n import tr

import json
import os
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..core.ops import Op
from .keys import TreeKeys

VERSION = 1
NONCE_BYTES = 12


class DecryptionError(Exception):
    """Không giải mã được: sai key, dữ liệu bị sửa, hoặc thuộc phả hệ khác."""


@dataclass(frozen=True)
class SealedOp:
    op_id: str
    blob: bytes


def _aad(tree_id: str, op_id: str) -> bytes:
    return f"giapha/v{VERSION}|{tree_id}|{op_id}".encode("utf-8")


def seal_op(keys: TreeKeys, op: Op) -> SealedOp:
    plaintext = json.dumps(
        {"stamp": op.stamp, "kind": op.kind, "data": op.data},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    nonce = os.urandom(NONCE_BYTES)
    ciphertext = AESGCM(keys.enc_key).encrypt(nonce, plaintext, _aad(keys.tree_id, op.op_id))
    return SealedOp(op.op_id, bytes([VERSION]) + nonce + ciphertext)


def open_op(keys: TreeKeys, sealed: SealedOp) -> Op:
    blob = sealed.blob
    if len(blob) < 1 + NONCE_BYTES + 16 or blob[0] != VERSION:
        raise DecryptionError(tr("định dạng khối mã hóa không hợp lệ"))
    nonce, ciphertext = blob[1 : 1 + NONCE_BYTES], blob[1 + NONCE_BYTES :]
    try:
        plaintext = AESGCM(keys.enc_key).decrypt(
            nonce, ciphertext, _aad(keys.tree_id, sealed.op_id)
        )
    except InvalidTag as exc:
        raise DecryptionError(tr("giải mã thất bại (sai key hoặc dữ liệu bị sửa)")) from exc
    try:
        raw = json.loads(plaintext)
        op = Op(sealed.op_id, raw["stamp"], raw["kind"], raw["data"])
        op.validate()
    except (ValueError, KeyError, TypeError) as exc:
        raise DecryptionError(tr("nội dung thao tác không hợp lệ")) from exc
    return op
