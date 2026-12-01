"""Kho dữ liệu phả hệ (SQLite) dựng trên oplog.

Trạng thái (trường của người, quan hệ, gộp người) là kết quả áp dụng thao tác
theo quy tắc last-writer-wins từng khóa, nên:
- áp dụng cùng tập thao tác theo thứ tự bất kỳ đều cho cùng trạng thái;
- áp dụng lại một thao tác (trùng op_id) là vô hại;
- không có thao tác nào bị "mất" - xóa chỉ là đánh dấu, gộp người có thể hủy.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from .hlc import HLC, Stamp
from .undo import MAX_UNDO, Group, Target, UndoResult
from .ops import (
    PERSON_FIELDS,
    REL_PARENT_CHILD,
    REL_SPOUSE,
    SET_ALIAS,
    SET_REL_NOTE,
    SET_FIELD,
    SET_REL,
    Op,
    encode_value,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS oplog (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    op_id TEXT NOT NULL UNIQUE,
    stamp TEXT NOT NULL,
    kind TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_oplog_stamp ON oplog(stamp);

CREATE TABLE IF NOT EXISTS person_field (
    person_id TEXT NOT NULL,
    field TEXT NOT NULL,
    value TEXT NOT NULL,
    stamp TEXT NOT NULL,
    PRIMARY KEY (person_id, field)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS relation (
    rel TEXT NOT NULL,
    a TEXT NOT NULL,
    b TEXT NOT NULL,
    present INTEGER NOT NULL,
    stamp TEXT NOT NULL,
    PRIMARY KEY (rel, a, b)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS relation_note (
    rel TEXT NOT NULL,
    a TEXT NOT NULL,
    b TEXT NOT NULL,
    note TEXT,
    stamp TEXT NOT NULL,
    PRIMARY KEY (rel, a, b)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS synced (
    op_id TEXT PRIMARY KEY
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS alias (
    loser TEXT PRIMARY KEY,
    winner TEXT,
    stamp TEXT NOT NULL
) WITHOUT ROWID;
"""


def _canonical(pid: str, aliases: dict[str, str]) -> str:
    """Theo chuỗi gộp người tới đại diện cuối cùng; xử lý vòng gộp một cách xác định."""
    seen = [pid]
    current = pid
    while current in aliases:
        nxt = aliases[current]
        if nxt in seen:
            return min(seen[seen.index(nxt):])
        seen.append(nxt)
        current = nxt
    return current


@dataclass
class Snapshot:
    """Ảnh chụp trạng thái đã gộp người (ID đều là ID đại diện)."""

    persons: dict[str, dict[str, Any]] = field(default_factory=dict)
    parent_child: list[tuple[str, str]] = field(default_factory=list)  # (cha/mẹ, con)
    spouses: list[tuple[str, str]] = field(default_factory=list)       # (a, b) đã sắp thứ tự
    # Ghi chú quan hệ: (rel, a, b) -> chữ. Cha-con: a = cha/mẹ, b = con. Vợ chồng: a < b.
    rel_notes: dict[tuple[str, str, str], str] = field(default_factory=dict)

    def spouse_note(self, x: str, y: str) -> str | None:
        a, b = sorted((x, y))
        return self.rel_notes.get((REL_SPOUSE, a, b))

    def parent_child_note(self, parent: str, child: str) -> str | None:
        return self.rel_notes.get((REL_PARENT_CHILD, parent, child))

    def _index(self) -> tuple[dict[str, list[str]], dict[str, list[str]], dict[str, list[str]]]:
        """Bảng kề dựng một lần (Snapshot không bị sửa sau khi tạo)."""
        idx = self.__dict__.get("_idx")
        if idx is None:
            children: dict[str, list[str]] = {}
            parents: dict[str, list[str]] = {}
            spouses: dict[str, list[str]] = {}
            for p, c in self.parent_child:
                children.setdefault(p, []).append(c)
                parents.setdefault(c, []).append(p)
            for a, b in self.spouses:
                spouses.setdefault(a, []).append(b)
                spouses.setdefault(b, []).append(a)
            for table in (children, parents, spouses):
                for values in table.values():
                    values.sort()
            idx = (children, parents, spouses)
            self.__dict__["_idx"] = idx
        return idx

    def children(self, pid: str) -> list[str]:
        return list(self._index()[0].get(pid, ()))

    def parents(self, pid: str) -> list[str]:
        return list(self._index()[1].get(pid, ()))

    def spouses_of(self, pid: str) -> list[str]:
        return list(self._index()[2].get(pid, ()))

    def canonical_json(self) -> str:
        return json.dumps(
            {
                "persons": self.persons,
                "parent_child": sorted(self.parent_child),
                "spouses": sorted(self.spouses),
                "rel_notes": sorted([r, a, b, n] for (r, a, b), n in self.rel_notes.items()),
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )

    def digest(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class MergeResult:
    applied: int
    duplicates: int
    rejected: int


class TreeStore:
    def __init__(
        self,
        path: str = ":memory:",
        *,
        node_id: str | None = None,
        clock: Callable[[], int] | None = None,
        max_drift_ms: int | None = None,
    ) -> None:
        self._db = sqlite3.connect(path)
        if path != ":memory:":
            self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)

        if node_id is None:
            row = self._db.execute("SELECT value FROM meta WHERE key='node_id'").fetchone()
            node_id = row[0] if row else uuid.uuid4().hex[:12]
        with self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES('node_id', ?)", (node_id,)
            )

        hlc_args: dict[str, Any] = {"clock": clock}
        if max_drift_ms is not None:
            hlc_args["max_drift_ms"] = max_drift_ms
        self._hlc = HLC(node_id, **hlc_args)
        row = self._db.execute("SELECT MAX(stamp) FROM oplog").fetchone()
        if row and row[0]:
            self._hlc.restore(Stamp.decode(row[0]))
        self.node_id = node_id
        self._group: Group | None = None
        self._group_depth = 0
        self._undo_stack: list[Group] = []
        self._redo_stack: list[Group] = []

    # ------------------------------------------------------------------ siêu dữ liệu cục bộ
    def get_meta(self, key: str, default: str | None = None) -> str | None:
        """Thông tin chỉ lưu trên máy này (không đồng bộ): tiêu đề, key, tùy chọn..."""
        row = self._db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_meta(self, key: str, value: str) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    # ------------------------------------------------------------------ vòng đời
    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> "TreeStore":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------ áp dụng thao tác
    def _apply(self, op: Op) -> bool:
        """Ghi thao tác vào oplog và cập nhật trạng thái. Trả về False nếu đã có."""
        cur = self._db.execute(
            "INSERT OR IGNORE INTO oplog(op_id, stamp, kind, data) VALUES (?, ?, ?, ?)",
            (op.op_id, op.stamp, op.kind, json.dumps(op.data, ensure_ascii=False, sort_keys=True)),
        )
        if cur.rowcount == 0:
            return False

        data = op.data
        if op.kind == SET_FIELD:
            self._db.execute(
                """
                INSERT INTO person_field(person_id, field, value, stamp) VALUES (?, ?, ?, ?)
                ON CONFLICT(person_id, field) DO UPDATE
                    SET value = excluded.value, stamp = excluded.stamp
                    WHERE excluded.stamp > person_field.stamp
                """,
                (data["person_id"], data["field"], encode_value(data["value"], data["field"]), op.stamp),
            )
        elif op.kind == SET_REL:
            a, b = data["a"], data["b"]
            if data["rel"] == REL_SPOUSE:
                a, b = sorted((a, b))
            self._db.execute(
                """
                INSERT INTO relation(rel, a, b, present, stamp) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(rel, a, b) DO UPDATE
                    SET present = excluded.present, stamp = excluded.stamp
                    WHERE excluded.stamp > relation.stamp
                """,
                (data["rel"], a, b, 1 if data["present"] else 0, op.stamp),
            )
        elif op.kind == SET_REL_NOTE:
            a, b = data["a"], data["b"]
            if data["rel"] == REL_SPOUSE:
                a, b = sorted((a, b))
            self._db.execute(
                """
                INSERT INTO relation_note(rel, a, b, note, stamp) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(rel, a, b) DO UPDATE
                    SET note = excluded.note, stamp = excluded.stamp
                    WHERE excluded.stamp > relation_note.stamp
                """,
                (data["rel"], a, b, data.get("note"), op.stamp),
            )
        elif op.kind == SET_ALIAS:
            self._db.execute(
                """
                INSERT INTO alias(loser, winner, stamp) VALUES (?, ?, ?)
                ON CONFLICT(loser) DO UPDATE
                    SET winner = excluded.winner, stamp = excluded.stamp
                    WHERE excluded.stamp > alias.stamp
                """,
                (data["loser"], data["winner"], op.stamp),
            )
        return True

    def _local(self, kind: str, data: dict[str, Any]) -> Op:
        op = Op(uuid.uuid4().hex, self._hlc.tick().encode(), kind, data)
        op.validate()
        group = self._group
        target = self._target_of(kind, data) if group is not None else None
        before = None
        if group is not None and target is not None:
            if target[0] == "f" and not self._person_has_rows(target[1]):
                group.created.add(target[1])
            before = self._read_target(target)
        with self._db:
            self._apply(op)
        if group is not None and target is not None:
            group.record(target, before, self._read_target(target))
        return op

    # ------------------------------------------------------------------ hoàn tác / làm lại
    @staticmethod
    def _target_of(kind: str, data: dict[str, Any]) -> Target | None:
        if kind == SET_FIELD:
            return ("f", data["person_id"], data["field"])
        if kind in (SET_REL, SET_REL_NOTE):
            a, b = data["a"], data["b"]
            if data["rel"] == REL_SPOUSE:
                a, b = sorted((a, b))
            return ("r" if kind == SET_REL else "n", data["rel"], a, b)
        if kind == SET_ALIAS:
            return ("a", data["loser"])
        return None

    def _person_has_rows(self, pid: str) -> bool:
        return self._db.execute("SELECT 1 FROM person_field WHERE person_id=? LIMIT 1", (pid,)).fetchone() is not None

    def _read_target(self, t: Target) -> Any:
        """Giá trị hiện tại của mục tiêu (None = chưa có dòng nào)."""
        if t[0] == "f":
            row = self._db.execute("SELECT value FROM person_field WHERE person_id=? AND field=?", (t[1], t[2])).fetchone()
        elif t[0] == "r":
            row = self._db.execute("SELECT present FROM relation WHERE rel=? AND a=? AND b=?", t[1:]).fetchone()
        elif t[0] == "n":
            row = self._db.execute("SELECT note FROM relation_note WHERE rel=? AND a=? AND b=?", t[1:]).fetchone()
        else:
            row = self._db.execute("SELECT winner FROM alias WHERE loser=?", (t[1],)).fetchone()
        return row[0] if row else None

    def _write_target(self, t: Target, value: Any) -> None:
        """Ghi lại giá trị đã đọc bằng `_read_target` (None = giá trị trung tính)."""
        if t[0] == "f":
            neutral = False if t[2] == "deleted" else None
            self._local(SET_FIELD, {"person_id": t[1], "field": t[2], "value": neutral if value is None else json.loads(value)})
        elif t[0] == "r":
            self._local(SET_REL, {"rel": t[1], "a": t[2], "b": t[3], "present": bool(value)})
        elif t[0] == "n":
            self._local(SET_REL_NOTE, {"rel": t[1], "a": t[2], "b": t[3], "note": value})
        else:
            self._local(SET_ALIAS, {"loser": t[1], "winner": value})

    @contextmanager
    def group(self, label: str):
        """Gom các chỉnh sửa trong khối `with` thành MỘT bước hoàn tác.

        Có thể lồng nhau: chỉ khối ngoài cùng tạo bước. Khối rỗng không tạo bước.
        """
        outer = self._group is None
        if outer:
            self._group = Group(label)
        self._group_depth += 1
        try:
            yield
        finally:
            self._group_depth -= 1
            if outer:
                done, self._group = self._group, None
                if done is not None and not done.empty():
                    self._undo_stack.append(done)
                    del self._undo_stack[:-MAX_UNDO]
                    self._redo_stack.clear()

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    @property
    def undo_label(self) -> str | None:
        return self._undo_stack[-1].label if self._undo_stack else None

    @property
    def redo_label(self) -> str | None:
        return self._redo_stack[-1].label if self._redo_stack else None

    def clear_undo(self) -> None:
        self._undo_stack.clear()
        self._redo_stack.clear()

    def undo(self) -> UndoResult | None:
        if not self._undo_stack:
            return None
        group = self._undo_stack.pop()
        result, inverse = self._revert(group)
        if not inverse.empty():
            self._redo_stack.append(inverse)
        return result

    def redo(self) -> UndoResult | None:
        if not self._redo_stack:
            return None
        group = self._redo_stack.pop()
        result, inverse = self._revert(group)
        if not inverse.empty():
            self._undo_stack.append(inverse)
            del self._undo_stack[:-MAX_UNDO]
        return result

    def _revert(self, group: Group) -> tuple[UndoResult, Group]:
        """Đặt các mục tiêu của `group` về giá trị trước; trả về nhóm đảo ngược (để làm lại)."""
        if self._group is not None:
            raise RuntimeError("không thể hoàn tác khi đang trong một nhóm chỉnh sửa")
        inverse = Group(group.label)
        applied = skipped = 0
        self._group = inverse
        try:
            created_done: set[str] = set()
            for target, (before, after) in reversed(list(group.entries.items())):
                if target[0] == "f" and target[1] in group.created:
                    # Người mới tạo: hoàn tác = đánh dấu xóa (một lần), không đụng từng trường.
                    if target[1] not in created_done:
                        created_done.add(target[1])
                        if self._read_target(("f", target[1], "deleted")) != "true":
                            self._write_target(("f", target[1], "deleted"), "true")
                        applied += 1
                    continue
                if self._read_target(target) != after:
                    skipped += 1
                    continue
                self._write_target(target, before)
                applied += 1
        finally:
            self._group = None
        return UndoResult(group.label, applied, skipped), inverse

    # ------------------------------------------------------------------ API chỉnh sửa cục bộ
    def add_person(self, name: str, *, person_id: str | None = None, **fields: Any) -> str:
        """Thêm một người. Trả về ID (uuid ngẫu nhiên)."""
        self._check_fields(fields)
        pid = person_id or uuid.uuid4().hex
        self.set_field(pid, "name", name)
        for key, value in fields.items():
            self.set_field(pid, key, value)
        return pid

    def update_person(self, pid: str, **fields: Any) -> list[Op]:
        self._check_fields(fields)
        self._require(pid)
        return [self.set_field(self.resolve(pid), k, v) for k, v in fields.items()]

    def set_field(self, pid: str, field_name: str, value: Any) -> Op:
        if field_name not in PERSON_FIELDS:
            raise ValueError(f"trường không được hỗ trợ: {field_name!r}")
        return self._local(SET_FIELD, {"person_id": pid, "field": field_name, "value": value})

    def delete_person(self, pid: str) -> Op:
        self._require(pid)
        return self.set_field(self.resolve(pid), "deleted", True)

    def restore_person(self, pid: str) -> Op:
        self._require(pid)
        return self.set_field(self.resolve(pid), "deleted", False)

    def link_parent_child(self, parent: str, child: str, *, present: bool = True) -> Op:
        self._require(parent)
        self._require(child)
        return self._local(
            SET_REL,
            {
                "rel": REL_PARENT_CHILD,
                "a": self.resolve(parent),
                "b": self.resolve(child),
                "present": present,
            },
        )

    def unlink_parent_child(self, parent: str, child: str) -> Op:
        return self.link_parent_child(parent, child, present=False)

    def link_spouses(self, a: str, b: str, *, present: bool = True) -> Op:
        self._require(a)
        self._require(b)
        return self._local(
            SET_REL,
            {"rel": REL_SPOUSE, "a": self.resolve(a), "b": self.resolve(b), "present": present},
        )

    def unlink_spouses(self, a: str, b: str) -> Op:
        return self.link_spouses(a, b, present=False)

    def merge_persons(self, winner: str, loser: str) -> Op | None:
        """Gộp `loser` vào `winner` (cùng một người được nhập hai lần)."""
        self._require(winner)
        self._require(loser)
        w, l = self.resolve(winner), self.resolve(loser)
        if w == l:
            return None
        return self._local(SET_ALIAS, {"loser": l, "winner": w})

    def set_relation_note(self, rel: str, a: str, b: str, note: str | None) -> Op:
        """Ghi chú cho một quan hệ ("vợ cả", "con nuôi"...). `note` rỗng/None = xóa ghi chú.

        Cha-con: a = cha/mẹ, b = con. Vợ chồng: thứ tự a, b tùy ý.
        """
        self._require(a)
        self._require(b)
        text = (note or "").strip() or None
        return self._local(
            SET_REL_NOTE,
            {"rel": rel, "a": self.resolve(a), "b": self.resolve(b), "note": text},
        )

    def unmerge_person(self, loser: str) -> Op:
        """Hủy gộp: `loser` trở lại là một người riêng."""
        return self._local(SET_ALIAS, {"loser": loser, "winner": None})

    # ------------------------------------------------------------------ đọc
    def _aliases(self) -> dict[str, str]:
        return {
            loser: winner
            for loser, winner in self._db.execute(
                "SELECT loser, winner FROM alias WHERE winner IS NOT NULL"
            )
        }

    def resolve(self, pid: str) -> str:
        return _canonical(pid, self._aliases())

    def _exists(self, pid: str) -> bool:
        return (
            self._db.execute("SELECT 1 FROM person_field WHERE person_id=? LIMIT 1", (pid,)).fetchone()
            is not None
        )

    def _require(self, pid: str) -> None:
        if not self._exists(pid):
            raise KeyError(f"không có người nào với ID {pid!r}")

    @staticmethod
    def _check_fields(fields: dict[str, Any]) -> None:
        for key in fields:
            if key not in PERSON_FIELDS or key == "deleted":
                raise ValueError(f"trường không được hỗ trợ: {key!r}")

    def snapshot(self, *, include_deleted: bool = False) -> Snapshot:
        aliases = self._aliases()

        best: dict[tuple[str, str], tuple[str, str]] = {}
        for pid, fname, value, stamp in self._db.execute(
            "SELECT person_id, field, value, stamp FROM person_field"
        ):
            key = (_canonical(pid, aliases), fname)
            current = best.get(key)
            if current is None or stamp > current[1]:
                best[key] = (value, stamp)

        persons: dict[str, dict[str, Any]] = {}
        for (pid, fname), (value, _stamp) in best.items():
            persons.setdefault(pid, {})[fname] = json.loads(value)
        if not include_deleted:
            persons = {pid: f for pid, f in persons.items() if not f.get("deleted")}

        rel_best: dict[tuple[str, str, str], tuple[int, str]] = {}
        for rel, a, b, present, stamp in self._db.execute(
            "SELECT rel, a, b, present, stamp FROM relation"
        ):
            ca, cb = _canonical(a, aliases), _canonical(b, aliases)
            if ca == cb:
                continue
            if rel == REL_SPOUSE:
                ca, cb = sorted((ca, cb))
            key = (rel, ca, cb)
            current = rel_best.get(key)
            if current is None or stamp > current[1]:
                rel_best[key] = (present, stamp)

        parent_child: list[tuple[str, str]] = []
        spouses: list[tuple[str, str]] = []
        for (rel, a, b), (present, _stamp) in rel_best.items():
            if not present or a not in persons or b not in persons:
                continue
            (parent_child if rel == REL_PARENT_CHILD else spouses).append((a, b))

        present = {(REL_PARENT_CHILD, a, b) for a, b in parent_child} | {(REL_SPOUSE, a, b) for a, b in spouses}
        note_best: dict[tuple[str, str, str], tuple[str | None, str]] = {}
        for rel, a, b, note, stamp in self._db.execute("SELECT rel, a, b, note, stamp FROM relation_note"):
            ca, cb = _canonical(a, aliases), _canonical(b, aliases)
            if rel == REL_SPOUSE:
                ca, cb = sorted((ca, cb))
            key = (rel, ca, cb)
            current = note_best.get(key)
            if current is None or stamp > current[1]:
                note_best[key] = (note, stamp)
        rel_notes = {k: n for k, (n, _s) in note_best.items() if n and k in present}
        return Snapshot(persons, sorted(parent_child), sorted(spouses), rel_notes)

    def get_person(self, pid: str) -> dict[str, Any] | None:
        snap = self.snapshot()
        return snap.persons.get(_canonical(pid, self._aliases()))

    # ------------------------------------------------------------------ đồng bộ
    # ------------------------------------------------------------------ theo dõi đồng bộ với máy chủ
    def unsynced_ops(self) -> list[Op]:
        """Thao tác chưa biết là đã có trên máy chủ (cần đẩy lên)."""
        known = {row[0] for row in self._db.execute("SELECT op_id FROM synced")}
        return self.ops_missing(known)

    def mark_synced(self, op_ids: Iterable[str]) -> None:
        with self._db:
            self._db.executemany("INSERT OR IGNORE INTO synced(op_id) VALUES(?)", ((i,) for i in op_ids))

    def reset_sync(self) -> None:
        """Quên trạng thái đồng bộ (khi đổi máy chủ): lần sau đẩy lại toàn bộ."""
        with self._db:
            self._db.execute("DELETE FROM synced")
            self._db.execute("DELETE FROM meta WHERE key = 'sync_cursor'")

    def all_ops(self) -> list[Op]:
        return self.ops_missing(())

    def op_ids(self) -> set[str]:
        return {row[0] for row in self._db.execute("SELECT op_id FROM oplog")}

    def ops_missing(self, known_ids: Iterable[str]) -> list[Op]:
        """Các thao tác máy này có mà bên kia (đã biết `known_ids`) chưa có."""
        known = set(known_ids)
        ops = []
        for op_id, stamp, kind, data in self._db.execute(
            "SELECT op_id, stamp, kind, data FROM oplog ORDER BY stamp, op_id"
        ):
            if op_id not in known:
                ops.append(Op(op_id, stamp, kind, json.loads(data)))
        return ops

    def merge_ops(self, ops: Iterable[Op]) -> MergeResult:
        """Áp dụng thao tác nhận từ máy khác. Thao tác sai cấu trúc hoặc quá xa tương lai bị bỏ."""
        applied = duplicates = rejected = 0
        with self._db:
            for op in ops:
                try:
                    op.validate()
                    self._hlc.observe(Stamp.decode(op.stamp))
                except ValueError:  # gồm cả ClockDriftError
                    rejected += 1
                    continue
                if self._apply(op):
                    applied += 1
                else:
                    duplicates += 1
        return MergeResult(applied, duplicates, rejected)
