"""Máy chủ relay dùng thư viện chuẩn (http.server + sqlite3), không cần cài thêm gì.

Giao thức (v1), mọi nội dung là JSON:

    GET  /v1/health
    POST /v1/trees/<tree_id>/ops      Authorization: Bearer <write_token hex>
         {"ops": [[op_id, base64(blob)], ...]}
         -> {"accepted": n, "duplicates": m, "cursor": seq}
    GET  /v1/trees/<tree_id>/ops?after=<seq>&limit=<n>
         -> {"ops": [[seq, op_id, base64(blob)], ...], "cursor": seq, "more": bool}

- tree_id là định danh dẫn xuất từ key (không đoán được), nên biết tree_id mới đọc được khối mã hóa.
- Lần đẩy đầu tiên tạo phả hệ trên máy chủ và ghi lại SHA-256 của write_token; các lần sau phải
  trình đúng token. Key chỉ-xem không có token nên không ghi được.
- Khối đã mã hóa bằng AES-256-GCM trên máy người dùng; máy chủ không có khóa giải mã.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import hmac
import json
import re
import sqlite3
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

PROTOCOL = 1
_TREE_ID = re.compile(r"^[0-9a-f]{32}$")
_TOKEN = re.compile(r"^[0-9a-f]{64}$")
_OPS_PATH = re.compile(r"^/v1/trees/([^/]+)/ops$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS trees (
    tree_id  TEXT PRIMARY KEY,
    verifier TEXT NOT NULL,
    created  INTEGER NOT NULL,
    ops      INTEGER NOT NULL DEFAULT 0,
    bytes    INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS ops (
    seq     INTEGER PRIMARY KEY AUTOINCREMENT,
    tree_id TEXT NOT NULL,
    op_id   TEXT NOT NULL,
    blob    BLOB NOT NULL,
    UNIQUE (tree_id, op_id)
);
CREATE INDEX IF NOT EXISTS idx_ops_tree_seq ON ops(tree_id, seq);
"""


@dataclass(frozen=True)
class Limits:
    max_body: int = 8 * 1024 * 1024        # byte cho một yêu cầu
    max_blob: int = 256 * 1024             # byte cho một khối mã hóa (ảnh tối đa ~90KB + dư)
    max_ops_per_push: int = 500
    max_pull: int = 500
    max_tree_ops: int = 200_000
    max_tree_bytes: int = 300 * 1024 * 1024
    rate_per_minute: int = 240             # số yêu cầu mỗi phút cho mỗi địa chỉ IP


class RejectedError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


class RelayStore:
    """Kho lưu khối mã hóa. Một kết nối SQLite dùng chung, khóa bằng lock."""

    def __init__(self, path: str, limits: Limits) -> None:
        self.limits = limits
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def push(self, tree_id: str, token_hex: str | None, items: list[tuple[str, bytes]]) -> tuple[int, int, int]:
        """Trả về (mới, trùng, con trỏ). Tạo phả hệ nếu chưa có."""
        if not token_hex or not _TOKEN.match(token_hex):
            raise RejectedError(401, "thiếu hoặc sai định dạng mã quyền ghi")
        verifier = hashlib.sha256(bytes.fromhex(token_hex)).hexdigest()
        with self._lock, self._db:
            row = self._db.execute("SELECT verifier, ops, bytes FROM trees WHERE tree_id=?", (tree_id,)).fetchone()
            if row is None:
                self._db.execute("INSERT INTO trees(tree_id, verifier, created) VALUES(?,?,?)",
                                 (tree_id, verifier, int(time.time())))
                n_ops = n_bytes = 0
            else:
                if not hmac.compare_digest(row[0], verifier):
                    raise RejectedError(403, "key không có quyền ghi phả hệ này")
                n_ops, n_bytes = row[1], row[2]
            accepted = duplicates = added_bytes = 0
            for op_id, blob in items:
                if n_ops + accepted >= self.limits.max_tree_ops or n_bytes + added_bytes + len(blob) > self.limits.max_tree_bytes:
                    raise RejectedError(413, "phả hệ đã vượt giới hạn dung lượng của máy chủ")
                cur = self._db.execute("INSERT OR IGNORE INTO ops(tree_id, op_id, blob) VALUES(?,?,?)",
                                       (tree_id, op_id, blob))
                if cur.rowcount:
                    accepted += 1
                    added_bytes += len(blob)
                else:
                    duplicates += 1
            self._db.execute("UPDATE trees SET ops = ops + ?, bytes = bytes + ? WHERE tree_id=?",
                             (accepted, added_bytes, tree_id))
            cursor = self._db.execute("SELECT COALESCE(MAX(seq), 0) FROM ops WHERE tree_id=?", (tree_id,)).fetchone()[0]
        return accepted, duplicates, cursor

    def pull(self, tree_id: str, after: int, limit: int) -> tuple[list[tuple[int, str, bytes]], bool]:
        with self._lock:
            rows = self._db.execute(
                "SELECT seq, op_id, blob FROM ops WHERE tree_id=? AND seq>? ORDER BY seq LIMIT ?",
                (tree_id, after, limit + 1),
            ).fetchall()
        return rows[:limit], len(rows) > limit


class RateLimiter:
    def __init__(self, per_minute: int) -> None:
        self.per_minute = per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, who: str) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[who]
            while hits and now - hits[0] > 60:
                hits.popleft()
            if len(hits) >= self.per_minute:
                return False
            hits.append(now)
            if len(self._hits) > 10_000:   # dọn địa chỉ đã im lâu
                for key in [k for k, v in self._hits.items() if not v or now - v[-1] > 60]:
                    del self._hits[key]
            return True


class Handler(BaseHTTPRequestHandler):
    server_version = "giapha-relay"
    protocol_version = "HTTP/1.1"
    _body_read = False

    # --- tiện ích
    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _client(self) -> str:
        if self.server.trust_proxy:  # type: ignore[attr-defined]
            forwarded = self.headers.get("X-Forwarded-For", "")
            if forwarded:
                return forwarded.split(",")[-1].strip()
        return self.client_address[0]

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003 - không ghi log nội dung
        if self.server.verbose:  # type: ignore[attr-defined]
            super().log_message(fmt, *args)

    def _route(self, method: str) -> None:
        self._body_read = False
        try:
            if not self.server.limiter.allow(self._client()):  # type: ignore[attr-defined]
                raise RejectedError(429, "quá nhiều yêu cầu, hãy thử lại sau ít phút")
            url = urlsplit(self.path)
            if url.path == "/v1/health" and method == "GET":
                return self._send(200, {"ok": True, "v": PROTOCOL})
            match = _OPS_PATH.match(url.path)
            if not match or not _TREE_ID.match(match.group(1)):
                raise RejectedError(404, "không tìm thấy")
            tree_id = match.group(1)
            if method == "POST":
                self._handle_push(tree_id)
            else:
                self._handle_pull(tree_id, parse_qs(url.query))
        except RejectedError as exc:
            self._drain()
            self._send(exc.status, {"error": exc.message})
        except Exception:  # noqa: BLE001 - không lộ chi tiết nội bộ ra ngoài
            self._send(500, {"error": "lỗi máy chủ"})

    def _drain(self) -> None:
        """Bỏ phần thân chưa đọc để giữ kết nối hợp lệ (tối đa giới hạn)."""
        if self._body_read:
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return
        if 0 < n <= self.server.limits.max_body:  # type: ignore[attr-defined]
            self.rfile.read(n)
        else:
            self.close_connection = True

    # --- xử lý
    def _handle_push(self, tree_id: str) -> None:
        limits: Limits = self.server.limits  # type: ignore[attr-defined]
        try:
            length = int(self.headers.get("Content-Length") or "")
        except ValueError:
            raise RejectedError(411, "thiếu Content-Length") from None
        if length > limits.max_body:
            self.close_connection = True
            raise RejectedError(413, "yêu cầu quá lớn")
        raw = self.rfile.read(length)
        self._body_read = True
        auth = self.headers.get("Authorization", "")
        token = auth[7:].strip().lower() if auth.lower().startswith("bearer ") else None
        try:
            payload = json.loads(raw)
            ops = payload["ops"]
            if not isinstance(ops, list) or len(ops) > limits.max_ops_per_push:
                raise ValueError
            items = []
            for op_id, b64 in ops:
                if not isinstance(op_id, str) or not (0 < len(op_id) <= 64) or not isinstance(b64, str):
                    raise ValueError
                blob = base64.b64decode(b64, validate=True)
                if not (16 <= len(blob) <= limits.max_blob):
                    raise ValueError
                items.append((op_id, blob))
        except (ValueError, KeyError, TypeError, binascii.Error):
            raise RejectedError(400, "nội dung không hợp lệ hoặc vượt giới hạn") from None
        accepted, duplicates, cursor = self.server.store.push(tree_id, token, items)  # type: ignore[attr-defined]
        self._send(200, {"accepted": accepted, "duplicates": duplicates, "cursor": cursor})

    def _handle_pull(self, tree_id: str, query: dict[str, list[str]]) -> None:
        limits: Limits = self.server.limits  # type: ignore[attr-defined]
        try:
            after = int(query.get("after", ["0"])[0])
            limit = min(int(query.get("limit", [str(limits.max_pull)])[0]), limits.max_pull)
            if after < 0 or limit < 1:
                raise ValueError
        except ValueError:
            raise RejectedError(400, "tham số không hợp lệ") from None
        rows, more = self.server.store.pull(tree_id, after, limit)  # type: ignore[attr-defined]
        cursor = rows[-1][0] if rows else after
        self._send(200, {
            "ops": [[seq, op_id, base64.b64encode(blob).decode("ascii")] for seq, op_id, blob in rows],
            "cursor": cursor, "more": more,
        })

    def do_GET(self) -> None:  # noqa: N802
        self._route("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._route("POST")


class RelayServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], store: RelayStore, *, trust_proxy: bool = False, verbose: bool = False) -> None:
        super().__init__(address, Handler)
        self.store = store
        self.limits = store.limits
        self.limiter = RateLimiter(store.limits.rate_per_minute)
        self.trust_proxy = trust_proxy
        self.verbose = verbose

    def server_close(self) -> None:
        super().server_close()
        self.store.close()


def make_server(db_path: str, host: str = "127.0.0.1", port: int = 8787, limits: Limits | None = None, **kw) -> RelayServer:
    return RelayServer((host, port), RelayStore(db_path, limits or Limits()), **kw)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="giapha-server", description="Máy chủ relay cho giapha (chỉ lưu dữ liệu đã mã hóa).")
    parser.add_argument("--host", default="127.0.0.1", help="địa chỉ lắng nghe (mặc định 127.0.0.1; đặt sau Caddy/nginx để có HTTPS)")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--db", default="giapha-relay.db", help="tệp SQLite lưu dữ liệu")
    parser.add_argument("--trust-proxy", action="store_true", help="lấy IP khách từ X-Forwarded-For (chỉ bật khi đứng sau proxy tin cậy)")
    parser.add_argument("--rate", type=int, default=Limits.rate_per_minute, help="số yêu cầu tối đa mỗi phút cho mỗi IP")
    parser.add_argument("--max-tree-mb", type=int, default=Limits.max_tree_bytes // (1024 * 1024), help="dung lượng tối đa mỗi phả hệ (MB)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    limits = Limits(rate_per_minute=args.rate, max_tree_bytes=args.max_tree_mb * 1024 * 1024)
    server = make_server(args.db, args.host, args.port, limits, trust_proxy=args.trust_proxy, verbose=args.verbose)
    print(f"giapha-server {PROTOCOL} đang chạy tại http://{args.host}:{args.port}  (db: {args.db})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
