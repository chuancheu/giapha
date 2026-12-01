"""Mô hình thao tác (oplog).

Mọi chỉnh sửa đều là một `Op` bất biến. Trạng thái phả hệ được dựng lại từ
tập thao tác, nên hai máy có cùng tập thao tác sẽ có cùng trạng thái dù nhận
theo thứ tự nào (hội tụ).

Ba loại thao tác:
- person.set    : đặt giá trị một trường của một người (last-writer-wins theo từng trường)
- rel.set       : thêm/bớt một quan hệ (cha-con, vợ-chồng) - last-writer-wins theo từng cặp
- person.merge  : gộp người `loser` vào người `winner` (hoặc hủy gộp khi winner = None)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .hlc import Stamp

SET_FIELD = "person.set"
SET_REL = "rel.set"
SET_ALIAS = "person.merge"
SET_REL_NOTE = "rel.note"  # ghi chú gắn vào một quan hệ (vd. "vợ cả", "con nuôi")
KNOWN_KINDS = frozenset({SET_FIELD, SET_REL, SET_ALIAS, SET_REL_NOTE})

REL_PARENT_CHILD = "pc"  # a = cha/mẹ, b = con
REL_SPOUSE = "sp"        # a, b = vợ/chồng (không phân thứ tự)

PERSON_FIELDS = frozenset(
    {
        "name",         # họ tên
        "other_names",  # tên húy / tự / hiệu
        "sex",
        "birth_date",
        "birth_year",
        "birth_lunar",
        "birth_place",
        "death_date",
        "death_year",
        "death_lunar",  # ngày giỗ âm lịch
        "death_place",
        "generation",   # đời
        "branch",       # chi / nhánh
        "note",
        "photo",
        "top_confirmed",  # đã xác nhận: không còn cha/mẹ nào cần thêm (đời trên cùng)
        "deleted",      # đánh dấu xóa (không xóa thật)
    }
)

MAX_ID_LEN = 64
MAX_FIELD_NAME_LEN = 64
MAX_VALUE_JSON_CHARS = 20_000
MAX_PHOTO_CHARS = 90_000   # ảnh chân dung (JPEG đã thu nhỏ, mã hóa base64)
_BASE64_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=")
MAX_NOTE_CHARS = 200


def encode_value(value: Any, field: str | None = None) -> str:
    if field == "photo":
        if value is not None and (not isinstance(value, str) or not value or not set(value) <= _BASE64_CHARS):
            raise ValueError("ảnh phải là chuỗi base64 hoặc rỗng")
        if value is not None and len(value) > MAX_PHOTO_CHARS:
            raise ValueError("ảnh quá lớn")
        return json.dumps(value)
    try:
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ValueError("giá trị trường phải là JSON hợp lệ") from exc
    if len(text) > MAX_VALUE_JSON_CHARS:
        raise ValueError("giá trị trường quá dài")
    return text


def _check_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not (0 < len(value) <= MAX_ID_LEN):
        raise ValueError(f"{label} không hợp lệ")
    return value


@dataclass(frozen=True)
class Op:
    op_id: str
    stamp: str
    kind: str
    data: dict[str, Any]

    def validate(self) -> None:
        _check_id(self.op_id, "op_id")
        Stamp.decode(self.stamp)
        if not isinstance(self.kind, str) or not isinstance(self.data, dict):
            raise ValueError("op sai cấu trúc")

        if self.kind == SET_FIELD:
            _check_id(self.data.get("person_id"), "person_id")
            field = self.data.get("field")
            if not isinstance(field, str) or not (0 < len(field) <= MAX_FIELD_NAME_LEN):
                raise ValueError("tên trường không hợp lệ")
            if "value" not in self.data:
                raise ValueError("thiếu value")
            encode_value(self.data["value"], field)
        elif self.kind == SET_REL:
            if self.data.get("rel") not in (REL_PARENT_CHILD, REL_SPOUSE):
                raise ValueError("loại quan hệ không hợp lệ")
            a = _check_id(self.data.get("a"), "a")
            b = _check_id(self.data.get("b"), "b")
            if a == b:
                raise ValueError("quan hệ không thể nối một người với chính họ")
            if not isinstance(self.data.get("present"), bool):
                raise ValueError("present phải là bool")
        elif self.kind == SET_REL_NOTE:
            if self.data.get("rel") not in (REL_PARENT_CHILD, REL_SPOUSE):
                raise ValueError("loại quan hệ không hợp lệ")
            if _check_id(self.data.get("a"), "a") == _check_id(self.data.get("b"), "b"):
                raise ValueError("quan hệ không thể nối một người với chính họ")
            note = self.data.get("note")
            if note is not None and (not isinstance(note, str) or len(note) > MAX_NOTE_CHARS):
                raise ValueError(f"ghi chú quan hệ phải là chuỗi tối đa {MAX_NOTE_CHARS} ký tự")
        elif self.kind == SET_ALIAS:
            _check_id(self.data.get("loser"), "loser")
            winner = self.data.get("winner")
            if winner is not None:
                _check_id(winner, "winner")
                if winner == self.data["loser"]:
                    raise ValueError("không thể gộp một người vào chính họ")
        # Loại thao tác lạ: vẫn lưu trong oplog (tương thích tiến) nhưng không áp dụng.

    def to_dict(self) -> dict[str, Any]:
        return {"op_id": self.op_id, "stamp": self.stamp, "kind": self.kind, "data": self.data}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Op":
        try:
            return cls(raw["op_id"], raw["stamp"], raw["kind"], raw["data"])
        except (KeyError, TypeError) as exc:
            raise ValueError("op thiếu trường bắt buộc") from exc
