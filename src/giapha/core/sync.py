"""Đồng bộ tùy chọn qua máy chủ relay.

Quy trình tách làm ba bước để phần mạng chạy ở luồng nền mà không đụng vào SQLite:
  1. prepare(store, keys)   - luồng chính: gom thao tác chưa đẩy lên, đọc con trỏ kéo về
  2. job.run(client)        - luồng nền: đẩy lên rồi kéo về (chỉ HTTP)
  3. finish(store, keys, job) - luồng chính: giải mã, trộn, ghi nhận đã đồng bộ

Dữ liệu rời máy luôn đã mã hóa bằng key của phả hệ; máy chủ chỉ thấy khối nhị phân.
"""

from __future__ import annotations

from ..i18n import tr

import base64
import binascii
import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from ..crypto.envelope import DecryptionError, SealedOp, open_op, seal_op
from ..crypto.keys import TreeKeys
from .store import TreeStore

PUSH_BATCH = 200
PULL_LIMIT = 500
TIMEOUT = 30
MAX_PAGES = 400     # chặn vòng lặp vô hạn nếu máy chủ trả dữ liệu lạ


class SyncError(Exception):
    """Đồng bộ thất bại; thông điệp dành cho người dùng."""


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.query or parts.fragment:
        raise SyncError(tr("Địa chỉ máy chủ không hợp lệ (cần dạng https://ten-may-chu)."))
    return url.rstrip("/")


def is_insecure(url: str) -> bool:
    """http:// tới máy khác (không phải máy mình) - dữ liệu vẫn mã hóa nhưng nên dùng https."""
    parts = urlsplit(url)
    return parts.scheme == "http" and parts.hostname not in ("localhost", "127.0.0.1", "::1")


class HttpClient:
    def __init__(self, base_url: str, timeout: float = TIMEOUT) -> None:
        self.base = normalize_url(base_url)
        self.timeout = timeout

    def _call(self, method: str, path: str, body: dict | None = None, token: str | None = None) -> dict:
        data = json.dumps(body, separators=(",", ":")).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Accept", "application/json")
        req.add_header("User-Agent", "giapha-sync/1")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            message = ""
            try:
                message = json.loads(exc.read()).get("error", "")
            except (ValueError, OSError, AttributeError):
                pass
            hints = {403: tr("Key này không có quyền ghi trên máy chủ."), 429: tr("Máy chủ báo quá nhiều yêu cầu, hãy thử lại sau."),
                     413: tr("Phả hệ vượt giới hạn dung lượng của máy chủ.")}
            raise SyncError(hints.get(exc.code) or tr('Máy chủ từ chối ({0}): {1}', exc.code, message)) from exc
        except urllib.error.URLError as exc:
            raise SyncError(tr('Không kết nối được máy chủ: {0}', exc.reason)) from exc
        except (TimeoutError, OSError) as exc:
            raise SyncError(tr('Không kết nối được máy chủ: {0}', exc)) from exc
        except ValueError as exc:
            raise SyncError(tr("Máy chủ trả về dữ liệu không đúng định dạng.")) from exc

    def health(self) -> bool:
        return bool(self._call("GET", "/v1/health").get("ok"))

    def push(self, tree_id: str, token: str, items: list[tuple[str, str]]) -> dict:
        return self._call("POST", f"/v1/trees/{tree_id}/ops", {"ops": [list(i) for i in items]}, token)

    def pull(self, tree_id: str, after: int, limit: int = PULL_LIMIT) -> dict:
        return self._call("GET", f"/v1/trees/{tree_id}/ops?after={after}&limit={limit}")


@dataclass
class SyncResult:
    pushed: int = 0          # thao tác mới đã gửi lên máy chủ
    pulled: int = 0          # khối nhận về từ máy chủ
    applied: int = 0         # thao tác mới được áp dụng vào phả hệ
    rejected: int = 0        # khối không giải mã/không hợp lệ (bị bỏ qua)

    @property
    def changed(self) -> bool:
        return self.applied > 0


@dataclass
class SyncJob:
    url: str
    cursor: int
    pending: list[tuple[str, str]]         # (op_id, base64 khối mã hóa) cần đẩy
    token: str | None                       # None: key chỉ-xem, không đẩy
    tree_id: str
    pulled: list[tuple[str, str]] = field(default_factory=list)
    new_cursor: int = 0
    pushed_ids: list[str] = field(default_factory=list)
    pushed: int = 0

    def run(self, client: HttpClient) -> None:
        """Chỉ dùng HTTP; an toàn khi chạy ở luồng nền."""
        if self.token:
            for i in range(0, len(self.pending), PUSH_BATCH):
                batch = self.pending[i : i + PUSH_BATCH]
                reply = client.push(self.tree_id, self.token, batch)
                self.pushed += int(reply.get("accepted", 0))
                self.pushed_ids.extend(op_id for op_id, _ in batch)
        cursor = self.cursor
        for _ in range(MAX_PAGES):
            page = client.pull(self.tree_id, cursor)
            rows = page.get("ops")
            if not isinstance(rows, list):
                raise SyncError(tr("Máy chủ trả về dữ liệu không đúng định dạng."))
            for row in rows:
                self.pulled.append((row[1], row[2]))
            cursor = int(page.get("cursor", cursor))
            if not page.get("more"):
                break
        self.new_cursor = cursor


def prepare(store: TreeStore, keys: TreeKeys, url: str) -> SyncJob:
    url = normalize_url(url)
    pending = []
    if keys.can_write:
        for op in store.unsynced_ops():
            sealed = seal_op(keys, op)
            pending.append((sealed.op_id, base64.b64encode(sealed.blob).decode("ascii")))
    return SyncJob(
        url=url,
        cursor=int(store.get_meta("sync_cursor", "0") or 0),
        pending=pending,
        token=keys.write_token.hex() if keys.write_token else None,
        tree_id=keys.tree_id,
    )


def finish(store: TreeStore, keys: TreeKeys, job: SyncJob) -> SyncResult:
    ops, bad, seen = [], 0, []
    for op_id, b64 in job.pulled:
        try:
            ops.append(open_op(keys, SealedOp(op_id, base64.b64decode(b64, validate=True))))
            seen.append(op_id)
        except (ValueError, TypeError, binascii.Error, DecryptionError):
            bad += 1
    merged = store.merge_ops(ops)
    store.mark_synced([*job.pushed_ids, *seen])
    store.set_meta("sync_cursor", str(job.new_cursor))
    return SyncResult(pushed=job.pushed, pulled=len(job.pulled), applied=merged.applied, rejected=bad + merged.rejected)


def sync_once(store: TreeStore, keys: TreeKeys, url: str, client: HttpClient | None = None) -> SyncResult:
    job = prepare(store, keys, url)
    job.run(client or HttpClient(job.url))
    return finish(store, keys, job)
