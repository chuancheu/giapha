"""Dự án phả hệ trên đĩa: một tệp SQLite (.gpa) gồm dữ liệu + key phả hệ.

Lưu ý bảo mật: key được lưu nguyên văn trong chính tệp (cần để đồng bộ), nên
tệp .gpa nên được bảo vệ như bản thân dữ liệu gia phả. Chia sẻ cho người khác
bằng key hoặc gói đồng bộ, đừng gửi tệp .gpa.
"""

from __future__ import annotations

from ..i18n import tr

import os
import sqlite3
from pathlib import Path

from ..crypto.keys import AccessKey, KeyFormatError, TreeKeys
from .store import TreeStore

META_KEY = "access_key"
META_TITLE = "title"
DEFAULT_TITLE = tr("Gia phả")


class ProjectError(Exception):
    """Không tạo/mở được dự án (tệp lạ, đã tồn tại, key sai...)."""


def _peek_key(path: Path) -> str:
    """Đọc key từ tệp mà không sửa gì (tránh vô tình ghi bảng vào tệp SQLite lạ)."""
    try:
        con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise ProjectError(tr('không mở được tệp: {0}', exc)) from exc
    try:
        row = con.execute("SELECT value FROM meta WHERE key=?", (META_KEY,)).fetchone()
    except sqlite3.Error as exc:
        raise ProjectError(tr("tệp này không phải phả hệ giapha")) from exc
    finally:
        con.close()
    if not row:
        raise ProjectError(tr("tệp này không phải phả hệ giapha (thiếu key)"))
    return row[0]


class Project:
    def __init__(self, store: TreeStore, key: AccessKey, path: str) -> None:
        self.store = store
        self.key = key
        self.keys: TreeKeys = key.keys()
        self.path = path

    # ------------------------------------------------------------------ tạo / mở
    @classmethod
    def create(cls, path: str | os.PathLike[str], title: str = DEFAULT_TITLE) -> "Project":
        """Tạo phả hệ mới: sinh key ngẫu nhiên ngay trên máy này."""
        return cls._new(path, AccessKey.generate(), title)

    @classmethod
    def join(cls, path: str | os.PathLike[str], key_text: str, title: str = DEFAULT_TITLE) -> "Project":
        """Tham gia phả hệ có sẵn bằng key (tệp mới, rỗng; sau đó nhập gói đồng bộ để lấy dữ liệu)."""
        try:
            key = AccessKey.decode(key_text)
        except KeyFormatError as exc:
            raise ProjectError(str(exc)) from exc
        return cls._new(path, key, title)

    @classmethod
    def _new(cls, path: str | os.PathLike[str], key: AccessKey, title: str) -> "Project":
        target = Path(path)
        if target.exists() and target.stat().st_size > 0:
            raise ProjectError(tr('tệp đã tồn tại: {0}', target))
        store = TreeStore(str(target))
        store.set_meta(META_KEY, key.encode())
        store.set_meta(META_TITLE, title.strip() or DEFAULT_TITLE)
        return cls(store, key, str(target))

    @classmethod
    def open(cls, path: str | os.PathLike[str]) -> "Project":
        target = Path(path)
        if not target.is_file():
            raise ProjectError(tr('không tìm thấy tệp: {0}', target))
        try:
            key = AccessKey.decode(_peek_key(target))
        except KeyFormatError as exc:
            raise ProjectError(tr('key trong tệp bị hỏng: {0}', exc)) from exc
        try:
            store = TreeStore(str(target))
        except sqlite3.Error as exc:
            raise ProjectError(tr('không mở được tệp: {0}', exc)) from exc
        return cls(store, key, str(target))

    # ------------------------------------------------------------------ thuộc tính
    @property
    def title(self) -> str:
        return self.store.get_meta(META_TITLE, DEFAULT_TITLE) or DEFAULT_TITLE

    @title.setter
    def title(self, value: str) -> None:
        self.store.set_meta(META_TITLE, value.strip() or DEFAULT_TITLE)

    @property
    def can_write(self) -> bool:
        return self.keys.can_write

    @property
    def key_text(self) -> str:
        return self.key.encode()

    @property
    def view_key_text(self) -> str:
        return self.key.encode() if self.key.kind == "V" else self.key.view_only().encode()

    def close(self) -> None:
        self.store.close()
