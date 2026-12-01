"""Thuật toán xếp phả đồ (không phụ thuộc giao diện).

Ba chế độ:
- full        : toàn bộ phả hệ, mỗi người gốc (không có cha mẹ) là một cây, các cây xếp cạnh nhau
- descendants : hậu duệ của một người, từ trên xuống
- ancestors   : tổ tiên của một người, người đó ở dưới cùng

Quy ước hiển thị:
- Mỗi người xuất hiện ĐÚNG MỘT LẦN dạng thật. Lần xuất hiện thứ hai (con có cả hai cha mẹ cùng
  nằm trong cây, vợ/chồng thuộc dòng khác, tổ tiên trùng do kết hôn trong họ) hiện dạng "bóng"
  (ghost): ô nét đứt, không có nhánh con, bấm vào sẽ chọn người thật.
- Một "đơn vị" là một người cùng vợ/chồng đứng cạnh nhau; con cái xếp bên dưới đơn vị, nhóm theo
  từng cuộc hôn nhân. Người có từ 2 vợ/chồng: vợ/chồng đầu đứng bên trái, các người sau bên phải.
- Vợ/chồng chỉ được gắn thật vào đơn vị khi chưa xuất hiện ở nơi khác, không phải hậu duệ của
  gốc cây, và (không có cha mẹ trong dữ liệu, hoặc người chủ đơn vị là nam: vợ theo nhà chồng).
- Xếp theo bề rộng cây con (không đè nhau, đơn giản, dễ đoán); không dùng đường viền Reingold-Tilford
  nên cây rất lệch sẽ rộng hơn mức cần thiết.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from ..core.graph import descendants, sort_key
from ..core.store import Snapshot

MODE_FULL = "full"
MODE_DESCENDANTS = "descendants"
MODE_ANCESTORS = "ancestors"

NODE_W = 176.0
NODE_H = 62.0
SPOUSE_GAP = 52.0  # đủ chỗ cho nút/nhãn ghi chú quan hệ giữa hai vợ chồng
H_GAP = 28.0
V_GAP = 76.0
TREE_GAP = 72.0
MARGIN = 48.0


@dataclass(frozen=True)
class LNode:
    key: str
    person_id: str
    x: float
    y: float
    w: float
    h: float
    ghost: bool
    level: int
    hidden: int = 0  # số người bị ẩn do giới hạn độ sâu


@dataclass(frozen=True)
class LEdge:
    kind: str  # "child" (a = cha/mẹ, b = con; a luôn nằm trên b) hoặc "spouse"
    a: str
    b: str


@dataclass
class Layout:
    nodes: dict[str, LNode] = field(default_factory=dict)
    edges: list[LEdge] = field(default_factory=list)
    width: float = 0.0
    height: float = 0.0
    roots: list[str] = field(default_factory=list)  # khóa nút của các gốc

    def real_node(self, person_id: str) -> LNode | None:
        node = self.nodes.get(person_id)
        return node if node is not None and not node.ghost else None

    def __contains__(self, person_id: str) -> bool:
        return self.real_node(person_id) is not None


# ---------------------------------------------------------------------------- cây trung gian
class _Unit:
    """Một đơn vị ngang (người + vợ/chồng) và các đơn vị con bên dưới."""

    __slots__ = ("members", "owner", "children", "hidden", "width", "children_total", "left")

    def __init__(self, members: list[tuple[str, str, bool]], owner: str | None = None) -> None:
        self.members = members          # (person_id, key, ghost)
        self.owner = owner if owner is not None else members[0][1]  # khóa nút chủ đơn vị
        self.children: list[_Unit] = []
        self.hidden = 0
        self.width = 0.0
        self.children_total = 0.0
        self.left = 0.0

    @property
    def unit_width(self) -> float:
        n = len(self.members)
        return n * NODE_W + (n - 1) * SPOUSE_GAP


class _Builder:
    def __init__(self, snap: Snapshot, max_depth: int | None) -> None:
        self.snap = snap
        self.max_depth = max_depth
        self.placed: set[str] = set()
        self.edges: list[LEdge] = []
        self._ghosts = 0

    def sk(self, pid: str) -> tuple[int, str, str]:
        return sort_key(self.snap.persons[pid], pid)

    def ghost(self, pid: str) -> tuple[str, str, bool]:
        self._ghosts += 1
        return (pid, f"{pid}#g{self._ghosts}", True)

    # ------------------------------------------------------------------ hậu duệ
    def descendants_unit(self, pid: str, depth: int, root_desc: set[str]) -> _Unit:
        snap = self.snap
        person = snap.persons[pid]
        self.placed.add(pid)

        spouse_members: list[tuple[str, str, bool]] = []
        for s in sorted(snap.spouses_of(pid), key=self.sk):
            attach = (
                s not in self.placed
                and s not in root_desc
                and (not snap.parents(s) or person.get("sex") == "M")
            )
            if attach:
                self.placed.add(s)
                spouse_members.append((s, s, False))
            else:
                spouse_members.append(self.ghost(s))

        # Vợ/chồng đầu bên trái người chủ đơn vị khi có từ 2 người trở lên.
        if len(spouse_members) >= 2:
            members = [spouse_members[0], (pid, pid, False), *spouse_members[1:]]
        else:
            members = [(pid, pid, False), *spouse_members]
        unit = _Unit(members, owner=pid)
        index_of = {m[0]: i for i, m in enumerate(members)}
        key_of = {m[0]: m[1] for m in members}
        for m in members:
            if m[1] != pid:
                self.edges.append(LEdge("spouse", pid, m[1]))

        # Con của người chủ và của các vợ/chồng được gắn thật (vợ/chồng "bóng" lo ở nơi khác).
        real_parents = [m[0] for m in members if not m[2]]
        kids: dict[str, None] = {}
        for rp in real_parents:
            for c in snap.children(rp):
                kids.setdefault(c)

        def group(c: str) -> float:
            idxs = [index_of[q] for q in snap.parents(c) if q in index_of]
            return sum(idxs) / len(idxs) if idxs else float(len(members))

        ordered = sorted(kids, key=lambda c: (group(c), self.sk(c)))
        if ordered and self.max_depth is not None and depth >= self.max_depth:
            unit.hidden = len(ordered)
            return unit

        for c in ordered:
            if c in self.placed:
                g = self.ghost(c)
                child_unit = _Unit([g])
                child_key = g[1]
            else:
                child_unit = self.descendants_unit(c, depth + 1, root_desc)
                child_key = c
            unit.children.append(child_unit)
            for q in snap.parents(c):
                if q in key_of:
                    self.edges.append(LEdge("child", key_of[q], child_key))
        return unit

    # ------------------------------------------------------------------ tổ tiên
    def ancestors_unit(self, pid: str, depth: int) -> _Unit:
        snap = self.snap
        self.placed.add(pid)
        unit = _Unit([(pid, pid, False)], owner=pid)
        parents = sorted(
            snap.parents(pid),
            key=lambda q: (snap.persons[q].get("sex") != "M", *self.sk(q)),
        )
        if parents and self.max_depth is not None and depth >= self.max_depth:
            unit.hidden = len(parents)
            return unit
        keys: dict[str, str] = {}
        for q in parents:
            if q in self.placed:
                g = self.ghost(q)
                unit.children.append(_Unit([g]))
                keys[q] = g[1]
            else:
                unit.children.append(self.ancestors_unit(q, depth + 1))
                keys[q] = q
            self.edges.append(LEdge("child", keys[q], pid))
        for i, q in enumerate(parents):
            for r in parents[i + 1:]:
                if r in snap.spouses_of(q):
                    self.edges.append(LEdge("spouse", keys[q], keys[r]))
        return unit


# ---------------------------------------------------------------------------- đo & đặt vị trí
def _measure(unit: _Unit) -> None:
    for child in unit.children:
        _measure(child)
    if unit.children:
        unit.children_total = sum(c.width for c in unit.children) + H_GAP * (len(unit.children) - 1)
    unit.width = max(unit.unit_width, unit.children_total)


def _place(unit: _Unit, left: float) -> None:
    """Đặt hộp con cây bắt đầu từ `left`; xác định `unit.left` (mép trái của đơn vị)."""
    uw = unit.unit_width
    if unit.children:
        x = left + (unit.width - unit.children_total) / 2
        centers = []
        for child in unit.children:
            _place(child, x)
            centers.append(child.left + child.unit_width / 2)
            x += child.width + H_GAP
        center = (centers[0] + centers[-1]) / 2
        center = min(max(center, left + uw / 2), left + unit.width - uw / 2)
    else:
        center = left + unit.width / 2
    unit.left = center - uw / 2


def _emit(
    unit: _Unit,
    level: int,
    y_of_level: Callable[[int], float],
    nodes: dict[str, LNode],
) -> None:
    for i, (pid, key, ghost) in enumerate(unit.members):
        nodes[key] = LNode(
            key=key,
            person_id=pid,
            x=unit.left + i * (NODE_W + SPOUSE_GAP),
            y=y_of_level(level),
            w=NODE_W,
            h=NODE_H,
            ghost=ghost,
            level=level,
            hidden=unit.hidden if key == unit.owner else 0,
        )
    for child in unit.children:
        _emit(child, level + 1, y_of_level, nodes)


def _max_level(unit: _Unit, level: int = 0) -> int:
    return max([level, *(_max_level(c, level + 1) for c in unit.children)])


def _finish(nodes: dict[str, LNode], edges: list[LEdge], roots: list[str]) -> Layout:
    if not nodes:
        return Layout()
    min_x = min(n.x for n in nodes.values())
    min_y = min(n.y for n in nodes.values())
    dx, dy = MARGIN - min_x, MARGIN - min_y
    shifted = {
        k: LNode(n.key, n.person_id, n.x + dx, n.y + dy, n.w, n.h, n.ghost, n.level, n.hidden)
        for k, n in nodes.items()
    }
    width = max(n.x + n.w for n in shifted.values()) + MARGIN
    height = max(n.y + n.h for n in shifted.values()) + MARGIN
    return Layout(shifted, edges, width, height, roots)


# ---------------------------------------------------------------------------- API
def _forest_roots(snap: Snapshot) -> list[str]:
    """Các người gốc của từng cây; người "dâu/rể" không cha mẹ được gắn vào đơn vị của vợ/chồng."""
    sk = lambda p: sort_key(snap.persons[p], p)  # noqa: E731
    roots: list[str] = []
    claimed: set[str] = set()
    for p in sorted((p for p in snap.persons if not snap.parents(p)), key=sk):
        if p in claimed:
            continue
        spouses = snap.spouses_of(p)
        if any(snap.parents(s) for s in spouses) and not any(
            not snap.parents(s) for s in spouses
        ):
            claimed.add(p)  # dâu/rể của người có cha mẹ: sẽ được gắn khi dựng đơn vị của họ
            continue
        roots.append(p)
        claimed.update(s for s in spouses if not snap.parents(s))
    return roots


def layout_tree(
    snap: Snapshot,
    mode: str = MODE_FULL,
    focus: str | None = None,
    max_depth: int | None = None,
) -> Layout:
    """Xếp phả đồ. `focus` bắt buộc với chế độ descendants/ancestors; `max_depth` giới hạn số đời hiển thị thêm."""
    if mode not in (MODE_FULL, MODE_DESCENDANTS, MODE_ANCESTORS):
        raise ValueError(f"chế độ không hợp lệ: {mode!r}")
    if not snap.persons:
        return Layout()

    nodes: dict[str, LNode] = {}
    builder = _Builder(snap, max_depth)

    if mode == MODE_ANCESTORS:
        if focus not in snap.persons:
            raise KeyError(f"không có người {focus!r}")
        root = builder.ancestors_unit(focus, 0)
        _measure(root)
        _place(root, 0.0)
        top = _max_level(root)
        _emit(root, 0, lambda lv: (top - lv) * (NODE_H + V_GAP), nodes)
        return _finish(nodes, builder.edges, [focus])

    y_of = lambda lv: lv * (NODE_H + V_GAP)  # noqa: E731
    if mode == MODE_DESCENDANTS:
        if focus not in snap.persons:
            raise KeyError(f"không có người {focus!r}")
        roots = [focus]
    else:
        roots = _forest_roots(snap)

    units: list[_Unit] = []
    root_keys: list[str] = []
    for r in roots:
        if r in builder.placed:
            continue
        unit = builder.descendants_unit(r, 0, descendants(snap, r))
        units.append(unit)
        root_keys.append(r)
    if mode == MODE_FULL:
        # An toàn: người còn sót (vòng cha-con, dữ liệu lạ) vẫn được hiển thị như cây riêng.
        for p in sorted(snap.persons, key=lambda p: sort_key(snap.persons[p], p)):
            if p not in builder.placed:
                units.append(builder.descendants_unit(p, 0, descendants(snap, p)))
                root_keys.append(p)

    cursor = 0.0
    for unit in units:
        _measure(unit)
        _place(unit, cursor)
        cursor += unit.width + TREE_GAP
        _emit(unit, 0, y_of, nodes)
    return _finish(nodes, builder.edges, root_keys)
