"""Truy vấn đồ thị gia phả trên Snapshot và hàm hiển thị dùng chung cho GUI."""

from __future__ import annotations

from ..i18n import tr

from typing import Any, Mapping

from ..dedupe.normalize import extract_year
from .store import Snapshot


def birth_year(person: Mapping[str, Any]) -> int | None:
    return extract_year(person.get("birth_year"), person.get("birth_date"))


def death_year(person: Mapping[str, Any]) -> int | None:
    return extract_year(person.get("death_year"), person.get("death_date"))


def is_deceased(person: Mapping[str, Any]) -> bool:
    return bool(
        death_year(person) is not None
        or person.get("death_date")
        or person.get("death_lunar")
        or person.get("death_place")
    )


def display_name(person: Mapping[str, Any]) -> str:
    return str(person.get("name") or "").strip() or tr("(chưa có tên)")


def life_span_text(person: Mapping[str, Any]) -> str:
    b, d = birth_year(person), death_year(person)
    if d is not None:
        return f"{b if b is not None else '?'} – {d}"
    if b is not None:
        return f"{b} – †" if is_deceased(person) else tr("s. {0}", b)
    return "†" if is_deceased(person) else ""


def sort_key(person: Mapping[str, Any], pid: str) -> tuple[int, str, str]:
    """Thứ tự ổn định: năm sinh (không rõ xếp cuối), tên, ID."""
    b = birth_year(person)
    return (b if b is not None else 10**6, str(person.get("name") or "").lower(), pid)


def descendants(snap: Snapshot, pid: str) -> set[str]:
    """Mọi hậu duệ (không gồm `pid`); an toàn khi dữ liệu có vòng."""
    seen: set[str] = set()
    stack = list(snap.children(pid))
    while stack:
        cur = stack.pop()
        if cur in seen or cur == pid:
            continue
        seen.add(cur)
        stack.extend(snap.children(cur))
    return seen


def ancestors(snap: Snapshot, pid: str) -> set[str]:
    seen: set[str] = set()
    stack = list(snap.parents(pid))
    while stack:
        cur = stack.pop()
        if cur in seen or cur == pid:
            continue
        seen.add(cur)
        stack.extend(snap.parents(cur))
    return seen


def would_create_cycle(snap: Snapshot, parent: str, child: str) -> bool:
    """Thêm quan hệ parent -> child có tạo vòng (tổ tiên thành hậu duệ của chính mình) không?"""
    return parent == child or parent in descendants(snap, child)
