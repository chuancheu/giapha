import random

import pytest

from giapha.core import TreeStore
from giapha.layout import (
    MODE_ANCESTORS,
    MODE_DESCENDANTS,
    MODE_FULL,
    NODE_H,
    NODE_W,
    V_GAP,
    layout_tree,
)

from conftest import FakeClock


def new_store() -> TreeStore:
    return TreeStore(clock=FakeClock())


def family():
    """Ông Tổ (+ bà) -> hai con trai (con cả có 2 vợ) -> cháu; con gái lấy chồng ngoài họ."""
    s = new_store()
    to = s.add_person("Nguyễn Văn Tổ", sex="M", birth_year=1900)
    ba = s.add_person("Lê Thị Bà", sex="F", birth_year=1905)
    s.link_spouses(to, ba)
    c1 = s.add_person("Nguyễn Văn Cả", sex="M", birth_year=1925)
    c2 = s.add_person("Nguyễn Văn Hai", sex="M", birth_year=1928)
    g = s.add_person("Nguyễn Thị Gái", sex="F", birth_year=1930)
    for kid in (c1, c2, g):
        s.link_parent_child(to, kid)
        s.link_parent_child(ba, kid)
    w1 = s.add_person("Vợ Một", sex="F", birth_year=1927)
    w2 = s.add_person("Vợ Hai", sex="F", birth_year=1930)
    s.link_spouses(c1, w1)
    s.link_spouses(c1, w2)
    chau1 = s.add_person("Cháu Một", birth_year=1950)
    chau2 = s.add_person("Cháu Hai", birth_year=1955)
    s.link_parent_child(c1, chau1)
    s.link_parent_child(w1, chau1)
    s.link_parent_child(c1, chau2)
    s.link_parent_child(w2, chau2)
    chong = s.add_person("Chồng Gái", sex="M", birth_year=1928)
    s.link_spouses(g, chong)
    return s, dict(to=to, ba=ba, c1=c1, c2=c2, g=g, w1=w1, w2=w2, chau1=chau1, chau2=chau2, chong=chong)


def assert_valid(layout, snap, *, expect_all=None):
    nodes = list(layout.nodes.values())
    # 1. Không ô nào đè lên ô khác.
    for i, a in enumerate(nodes):
        for b in nodes[i + 1:]:
            overlap_x = a.x < b.x + b.w and b.x < a.x + a.w
            overlap_y = a.y < b.y + b.h and b.y < a.y + a.h
            assert not (overlap_x and overlap_y), f"{a.key} đè {b.key}"
    # 2. Mỗi người dạng thật xuất hiện đúng một lần; ID thật chính là khóa nút.
    real = [n.person_id for n in nodes if not n.ghost]
    assert len(real) == len(set(real))
    if expect_all is not None:
        assert set(real) == set(expect_all)
    assert all(n.key == n.person_id for n in nodes if not n.ghost)
    # 3. Cạnh trỏ vào nút có thật; cha/mẹ luôn nằm trên con.
    for e in layout.edges:
        assert e.a in layout.nodes and e.b in layout.nodes
        if e.kind == "child":
            assert layout.nodes[e.a].y < layout.nodes[e.b].y
        else:
            assert layout.nodes[e.a].y == layout.nodes[e.b].y
    # 4. Nằm trong vùng vẽ.
    for n in nodes:
        assert n.x >= 0 and n.y >= 0 and n.x + n.w <= layout.width and n.y + n.h <= layout.height


def test_empty_snapshot_gives_empty_layout():
    layout = layout_tree(new_store().snapshot())
    assert layout.nodes == {} and layout.width == 0


def test_full_layout_places_everyone_once_and_keeps_generations_in_rows():
    s, ids = family()
    snap = s.snapshot()
    layout = layout_tree(snap, MODE_FULL)
    assert_valid(layout, snap, expect_all=snap.persons)
    rows = lambda k: layout.nodes[ids[k]].y  # noqa: E731
    step = NODE_H + V_GAP
    assert rows("c1") - rows("to") == pytest.approx(step)
    assert rows("c2") == rows("c1") == rows("g")
    assert rows("chau1") - rows("c1") == pytest.approx(step)
    assert rows("ba") == rows("to")                       # vợ cùng hàng với chồng
    assert layout.roots == [ids["to"]]                    # chồng của con gái không thành gốc riêng


def test_spouse_next_to_owner_and_multiple_wives_surround_husband():
    s, ids = family()
    layout = layout_tree(s.snapshot(), MODE_FULL)
    n = layout.nodes
    # 1 vợ: bên phải chồng. 2 vợ: vợ đầu bên trái, vợ sau bên phải.
    assert n[ids["ba"]].x > n[ids["to"]].x
    assert n[ids["w1"]].x < n[ids["c1"]].x < n[ids["w2"]].x
    # Chồng của con gái đứng cạnh con gái (gắn thật, không thành cây riêng).
    assert n[ids["chong"]].x > n[ids["g"]].x and n[ids["chong"]].y == n[ids["g"]].y


def test_children_are_grouped_by_marriage_and_parent_is_centered():
    s, ids = family()
    layout = layout_tree(s.snapshot(), MODE_FULL)
    n = layout.nodes
    assert n[ids["chau1"]].x < n[ids["chau2"]].x   # con vợ đầu bên trái con vợ sau
    mid = lambda a: n[ids[a]].x + NODE_W / 2        # noqa: E731
    # Ông Tổ + bà thành một đơn vị nằm giữa các con.
    unit_center = (n[ids["to"]].x + n[ids["ba"]].x + NODE_W) / 2
    kids_center = (mid("c1") + mid("g")) / 2
    assert abs(unit_center - kids_center) < NODE_W      # lệch không quá một ô (con cả có cụm vợ rộng)


def test_child_edges_come_from_each_parent_in_the_unit():
    s, ids = family()
    layout = layout_tree(s.snapshot(), MODE_FULL)
    pairs = {(e.a, e.b) for e in layout.edges if e.kind == "child"}
    assert (ids["to"], ids["c1"]) in pairs and (ids["ba"], ids["c1"]) in pairs
    assert (ids["c1"], ids["chau1"]) in pairs and (ids["w1"], ids["chau1"]) in pairs
    assert (ids["w2"], ids["chau1"]) not in pairs
    assert {(e.a, e.b) for e in layout.edges if e.kind == "spouse"} >= {(ids["to"], ids["ba"])}


def test_descendants_mode_shows_only_subtree_and_spouses():
    s, ids = family()
    snap = s.snapshot()
    layout = layout_tree(snap, MODE_DESCENDANTS, focus=ids["c1"])
    assert_valid(layout, snap, expect_all={ids[k] for k in ("c1", "w1", "w2", "chau1", "chau2")})


def test_ancestors_mode_puts_focus_at_the_bottom():
    s, ids = family()
    snap = s.snapshot()
    layout = layout_tree(snap, MODE_ANCESTORS, focus=ids["chau1"])
    assert_valid(layout, snap, expect_all={ids[k] for k in ("chau1", "c1", "w1", "to", "ba")})
    n = layout.nodes
    assert n[ids["chau1"]].y > n[ids["c1"]].y > n[ids["to"]].y
    assert n[ids["c1"]].x < n[ids["w1"]].x                # cha (nam) bên trái mẹ
    assert {(e.a, e.b) for e in layout.edges if e.kind == "spouse"} == {
        (ids["c1"], ids["w1"]),
        (ids["to"], ids["ba"]),
    }


def test_max_depth_hides_levels_and_reports_hidden_count():
    s, ids = family()
    snap = s.snapshot()
    layout = layout_tree(snap, MODE_DESCENDANTS, focus=ids["to"], max_depth=1)
    assert ids["chau1"] not in layout
    assert layout.nodes[ids["c1"]].hidden == 2
    assert layout.nodes[ids["c2"]].hidden == 0
    up = layout_tree(snap, MODE_ANCESTORS, focus=ids["chau1"], max_depth=1)
    assert ids["to"] not in up and up.nodes[ids["c1"]].hidden == 2


def test_second_appearance_becomes_a_ghost_leaf():
    """Con có hai cha mẹ không phải vợ chồng, cùng nằm trong cây: con chỉ hiện thật một lần."""
    s = new_store()
    root = s.add_person("Gốc Tổ", sex="M", birth_year=1900)
    a = s.add_person("Con A", sex="M", birth_year=1925)
    b = s.add_person("Con B", sex="F", birth_year=1927)
    kid = s.add_person("Cháu Chung", birth_year=1950)
    for c in (a, b):
        s.link_parent_child(root, c)
        s.link_parent_child(c, kid)
    snap = s.snapshot()
    layout = layout_tree(snap, MODE_FULL)
    assert_valid(layout, snap, expect_all=snap.persons)
    ghosts = [n for n in layout.nodes.values() if n.ghost]
    assert [g.person_id for g in ghosts] == [kid]
    assert layout.real_node(kid) is not None
    kid_edges = {(e.a, e.b) for e in layout.edges if e.kind == "child" and e.a in (a, b)}
    assert len(kid_edges) == 2


def test_ghost_spouse_when_spouse_belongs_to_another_lineage():
    s = new_store()
    p1 = s.add_person("Họ Một Tổ", sex="M", birth_year=1900)
    p2 = s.add_person("Họ Hai Tổ", sex="M", birth_year=1901)
    h = s.add_person("Con Trai Họ Một", sex="M", birth_year=1925)
    w = s.add_person("Con Gái Họ Hai", sex="F", birth_year=1926)
    s.link_parent_child(p1, h)
    s.link_parent_child(p2, w)
    s.link_spouses(h, w)
    snap = s.snapshot()
    layout = layout_tree(snap, MODE_FULL)
    assert_valid(layout, snap, expect_all=snap.persons)
    assert len(layout.roots) == 2
    # Người vợ có cha mẹ nên là người thật ở dòng của mình; ở đơn vị chồng chỉ là bóng.
    assert layout.real_node(w).y == layout.real_node(h).y
    assert [n.person_id for n in layout.nodes.values() if n.ghost] != []


def test_person_without_relations_and_unknown_mode():
    s = new_store()
    pid = s.add_person("Người Lẻ Loi")
    layout = layout_tree(s.snapshot(), MODE_FULL)
    assert list(layout.nodes) == [pid]
    with pytest.raises(ValueError):
        layout_tree(s.snapshot(), "lung tung")
    with pytest.raises(KeyError):
        layout_tree(s.snapshot(), MODE_DESCENDANTS, focus="khong-co")


def test_cycle_in_data_does_not_hang_or_lose_people():
    s = new_store()
    a, b = s.add_person("Người A"), s.add_person("Người B")
    s.link_parent_child(a, b)
    s.link_parent_child(b, a)   # vòng (dữ liệu xung đột); lõi không chặn
    snap = s.snapshot()
    layout = layout_tree(snap, MODE_FULL)
    assert {n.person_id for n in layout.nodes.values() if not n.ghost} == {a, b}
    layout_tree(snap, MODE_DESCENDANTS, focus=a)
    layout_tree(snap, MODE_ANCESTORS, focus=a)


@pytest.mark.parametrize("seed", range(30))
def test_random_forests_are_always_valid(seed):
    rng = random.Random(seed)
    s = new_store()
    ids = []
    for i in range(rng.randint(5, 60)):
        ids.append(s.add_person(f"Người Số {i}", sex=rng.choice("MF"), birth_year=rng.randint(1800, 1990)))
        if len(ids) > 1:
            for _ in range(rng.choice((0, 1, 1, 2))):
                parent = rng.choice(ids[:-1])
                if parent != ids[-1]:
                    s.link_parent_child(parent, ids[-1])
            if rng.random() < 0.3:
                other = rng.choice(ids[:-1])
                s.link_spouses(ids[-1], other)
    snap = s.snapshot()
    assert_valid(layout_tree(snap, MODE_FULL), snap, expect_all=snap.persons)
    focus = rng.choice(ids)
    assert_valid(layout_tree(snap, MODE_DESCENDANTS, focus=focus), snap)
    assert_valid(layout_tree(snap, MODE_ANCESTORS, focus=focus), snap)


def test_large_tree_layout_is_fast():
    import time

    s = new_store()
    ids = [s.add_person("Tổ Tiên", sex="M", birth_year=1700)]
    frontier = ids[:]
    n = 0
    while len(ids) < 1500:
        nxt = []
        for p in frontier:
            for k in range(3):
                n += 1
                c = s.add_person(f"Hậu Duệ {n}", sex="MF"[n % 2], birth_year=1700 + 25 * (1 + len(nxt) % 5))
                s.link_parent_child(p, c)
                nxt.append(c)
                ids.append(c)
        frontier = nxt
    snap = s.snapshot()
    start = time.perf_counter()
    layout = layout_tree(snap, MODE_FULL)
    assert time.perf_counter() - start < 3.0
    assert len(layout.nodes) == len(ids)
