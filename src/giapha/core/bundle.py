"""Gói đồng bộ qua tệp (.gpsync): trao đổi thao tác đã mã hóa không cần server.

Người dùng xuất gói từ máy mình, gửi cho người có cùng key (qua Zalo, email,
USB, thư mục chia sẻ...), họ nhập vào và ngược lại. Gói chỉ chứa khối mã hóa
nên người trung gian không đọc được nội dung.
"""

from __future__ import annotations

from ..i18n import tr

import base64
import binascii
import json

from ..crypto.envelope import DecryptionError, SealedOp, open_op, seal_op
from ..crypto.keys import TreeKeys
from .store import MergeResult, TreeStore

FORMAT = "giapha-bundle"
VERSION = 1


class BundleError(ValueError):
    """Tệp không phải gói đồng bộ hợp lệ, hoặc thuộc phả hệ khác."""


def export_bundle(store: TreeStore, keys: TreeKeys) -> bytes:
    ops = [
        [sealed.op_id, base64.b64encode(sealed.blob).decode("ascii")]
        for sealed in (seal_op(keys, op) for op in store.all_ops())
    ]
    payload = {"format": FORMAT, "v": VERSION, "tree_id": keys.tree_id, "ops": ops}
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def import_bundle(store: TreeStore, keys: TreeKeys, data: bytes) -> MergeResult:
    try:
        payload = json.loads(data)
        if payload["format"] != FORMAT or payload["v"] != VERSION:
            raise BundleError(tr("không phải gói đồng bộ giapha (hoặc phiên bản không được hỗ trợ)"))
        tree_id, raw_ops = payload["tree_id"], payload["ops"]
        if not isinstance(raw_ops, list):
            raise ValueError
    except BundleError:
        raise
    except (ValueError, KeyError, TypeError) as exc:
        raise BundleError(tr("tệp không phải gói đồng bộ giapha hợp lệ")) from exc
    if tree_id != keys.tree_id:
        raise BundleError(tr("gói này thuộc phả hệ khác (key không khớp)"))

    ops, undecryptable = [], 0
    for item in raw_ops:
        try:
            op_id, b64 = item
            sealed = SealedOp(op_id, base64.b64decode(b64, validate=True))
            ops.append(open_op(keys, sealed))
        except (ValueError, TypeError, binascii.Error, DecryptionError):
            undecryptable += 1
    result = store.merge_ops(ops)
    return MergeResult(result.applied, result.duplicates, result.rejected + undecryptable)
