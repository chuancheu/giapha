"""Chỉ mục dấu vân tay và quy tắc "trùng phả hệ".

Đây là cài đặt tham chiếu (trong bộ nhớ) của logic phía server; server thật chỉ
cần làm đúng thuật toán này trên bảng khóa băm.

Hai phả hệ được coi là có thể trùng khi tồn tại một nhóm TỪ `min_people` NGƯỜI
(mặc định 3) khớp nhau, và các người đó nối với nhau bằng quan hệ huyết thống
(cha-con) ở cả hai phía. Cách kiểm tra: mỗi cạnh cha-con khớp ghép (cha, cha')
và (con, con'); gom các cặp ghép thành thành phần liên thông. Số người của một
thành phần = min(số người phía truy vấn, số người phía chỉ mục).

Tên Việt rất dễ trùng, nên một người khớp đơn lẻ không bao giờ được báo.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Hashable, Iterable, Sequence

from .fingerprint import EdgeRecord

DEFAULT_MIN_PEOPLE = 3


@dataclass(frozen=True)
class TreeMatch:
    tree_id: str
    people: int                    # số người khớp, nối với nhau bằng quan hệ huyết thống
    query_nodes: tuple[str, ...]   # ID nút (đã che) phía truy vấn thuộc nhóm khớp


class _UnionFind:
    def __init__(self) -> None:
        self._parent: dict[Hashable, Hashable] = {}

    def find(self, item: Hashable) -> Hashable:
        self._parent.setdefault(item, item)
        root = item
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[item] != root:
            self._parent[item], item = root, self._parent[item]
        return root

    def union(self, a: Hashable, b: Hashable) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self._parent[rb] = ra

    def components(self) -> list[list[Hashable]]:
        groups: dict[Hashable, list[Hashable]] = defaultdict(list)
        for item in list(self._parent):
            groups[self.find(item)].append(item)
        return list(groups.values())


class FingerprintIndex:
    def __init__(self) -> None:
        self._edges: dict[str, list[EdgeRecord]] = {}
        self._by_key: dict[str, set[tuple[str, int]]] = defaultdict(set)

    def put_tree(self, tree_id: str, edges: Iterable[EdgeRecord]) -> None:
        """Đăng ký (hoặc thay thế) chỉ mục của một phả hệ."""
        self.remove_tree(tree_id)
        stored = list(edges)
        self._edges[tree_id] = stored
        for index, edge in enumerate(stored):
            for key in edge.keys:
                self._by_key[key].add((tree_id, index))

    def remove_tree(self, tree_id: str) -> None:
        for index, edge in enumerate(self._edges.pop(tree_id, [])):
            for key in edge.keys:
                bucket = self._by_key.get(key)
                if bucket is not None:
                    bucket.discard((tree_id, index))
                    if not bucket:
                        del self._by_key[key]

    def find(
        self,
        query: Sequence[EdgeRecord],
        *,
        min_people: int = DEFAULT_MIN_PEOPLE,
        exclude_tree_id: str | None = None,
    ) -> list[TreeMatch]:
        matched: dict[str, set[tuple[int, int]]] = defaultdict(set)
        for q_index, q_edge in enumerate(query):
            for key in q_edge.keys:
                for tree_id, s_index in self._by_key.get(key, ()):
                    if tree_id != exclude_tree_id:
                        matched[tree_id].add((q_index, s_index))

        results: list[TreeMatch] = []
        for tree_id, pairs in matched.items():
            stored = self._edges[tree_id]
            union = _UnionFind()
            for q_index, s_index in pairs:
                q_edge, s_edge = query[q_index], stored[s_index]
                union.union((q_edge.parent, s_edge.parent), (q_edge.child, s_edge.child))

            best_people = 0
            best_nodes: tuple[str, ...] = ()
            for component in union.components():
                q_nodes = sorted({q for q, _ in component})
                s_nodes = {s for _, s in component}
                people = min(len(q_nodes), len(s_nodes))
                if people > best_people or (people == best_people and tuple(q_nodes) < best_nodes):
                    best_people, best_nodes = people, tuple(q_nodes)
            if best_people >= min_people:
                results.append(TreeMatch(tree_id, best_people, best_nodes))

        results.sort(key=lambda m: (-m.people, m.tree_id))
        return results
