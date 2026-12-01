"""Dấu vân tay để rà soát trùng phả hệ mà không lộ nội dung cho server.

Chỉ những người đã mất, hoặc sinh cách nay từ `MIN_AGE_YEARS` năm trở lên, mới
được đưa vào chỉ mục; người còn sống không bao giờ bị gửi đi.

Mỗi người có vài "khóa định danh" băm (HMAC-SHA256 với hằng số công khai):
- tên đầy đủ + năm sinh, và (họ + tên) + năm sinh (chịu được thiếu tên đệm)
- tên đầy đủ + địa danh (cấp tỉnh/thành)

Mỗi quan hệ cha-con thành một tập "khóa cặp" băm từ khóa định danh của cha và con.
Bên chỉ mục lưu khóa chính xác; bên truy vấn mở rộng năm sinh +-1 để chịu sai lệch.
Server chỉ thấy các khóa băm và ID nút đã che, không thấy tên hay năm.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from typing import Any, Mapping

from ..core.store import Snapshot
from .normalize import extract_year, name_tokens, normalize_place

PEPPER = b"giapha/dedupe/v1"
MIN_AGE_YEARS = 90
YEAR_TOLERANCE = 1


@dataclass(frozen=True)
class EdgeRecord:
    """Một quan hệ cha-con ở dạng đã băm."""

    keys: frozenset[str]
    parent: str  # ID nút đã che
    child: str


def _h(*parts: str) -> str:
    return hmac.new(PEPPER, "\x1f".join(parts).encode("utf-8"), hashlib.sha256).digest()[:12].hex()


def _node(salt: bytes, person_id: str) -> str:
    return hmac.new(salt, person_id.encode("utf-8"), hashlib.sha256).digest()[:9].hex()


def is_indexable(person: Mapping[str, Any], now_year: int, min_age_years: int = MIN_AGE_YEARS) -> bool:
    if person.get("deleted"):
        return False
    if person.get("death_year") or person.get("death_date"):
        return True
    birth = extract_year(person.get("birth_year"), person.get("birth_date"))
    return birth is not None and birth <= now_year - min_age_years


def identity_keys(
    person: Mapping[str, Any],
    *,
    query: bool,
    place_aliases: Mapping[str, str] | None = None,
) -> frozenset[str]:
    tokens = name_tokens(str(person.get("name") or ""))
    if len(tokens) < 2:  # tên một chữ quá mơ hồ
        return frozenset()
    full = " ".join(tokens)
    first_last = f"{tokens[0]} {tokens[-1]}"

    keys: set[str] = set()
    year = extract_year(person.get("birth_year"), person.get("birth_date"))
    if year is not None:
        years = (
            range(year - YEAR_TOLERANCE, year + YEAR_TOLERANCE + 1) if query else (year,)
        )
        for name in {full, first_last}:
            for y in years:
                keys.add(_h("ny", name, str(y)))
    place = normalize_place(str(person.get("birth_place") or ""), place_aliases)
    if place:
        keys.add(_h("np", full, place))
    return frozenset(keys)


def build_edges(
    snapshot: Snapshot,
    *,
    node_salt: bytes,
    query: bool,
    now_year: int,
    min_age_years: int = MIN_AGE_YEARS,
    place_aliases: Mapping[str, str] | None = None,
) -> list[EdgeRecord]:
    """Tạo bản ghi cạnh cha-con đã băm.

    query=False: dùng để đăng ký chỉ mục của phả hệ (khóa chính xác).
    query=True : dùng để hỏi "có phả hệ nào trùng không" (khóa mở rộng sai số năm).
    """
    cache: dict[str, frozenset[str]] = {}

    def keys_of(pid: str) -> frozenset[str]:
        if pid not in cache:
            person = snapshot.persons.get(pid)
            if person is None or not is_indexable(person, now_year, min_age_years):
                cache[pid] = frozenset()
            else:
                cache[pid] = identity_keys(person, query=query, place_aliases=place_aliases)
        return cache[pid]

    edges: list[EdgeRecord] = []
    for parent, child in snapshot.parent_child:
        parent_keys, child_keys = keys_of(parent), keys_of(child)
        if not parent_keys or not child_keys:
            continue
        pair_keys = frozenset(_h("pc", a, b) for a in parent_keys for b in child_keys)
        edges.append(EdgeRecord(pair_keys, _node(node_salt, parent), _node(node_salt, child)))
    return edges


def node_ids(snapshot: Snapshot, node_salt: bytes) -> dict[str, str]:
    """Ánh xạ ID nút đã che -> ID người thật (để client hiển thị người trùng)."""
    return {_node(node_salt, pid): pid for pid in snapshot.persons}
