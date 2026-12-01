import os

import pytest

from giapha.core import TreeStore
from giapha.dedupe import (
    FingerprintIndex,
    build_edges,
    extract_year,
    is_indexable,
    node_ids,
    normalize_name,
    normalize_place,
    strip_diacritics,
)

from conftest import FakeClock

NOW = 2026


def build_tree(people, links):
    """people: list[dict]; links: list[(index_cha, index_con)]."""
    store = TreeStore(clock=FakeClock())
    ids = []
    for p in people:
        p = dict(p)
        ids.append(store.add_person(p.pop("name"), **p))
    for parent, child in links:
        store.link_parent_child(ids[parent], ids[child])
    return store, ids


def edges_of(store, salt, *, query):
    return build_edges(store.snapshot(), node_salt=salt, query=query, now_year=NOW)


def register(index, tree_id, store, salt=b"salt-index"):
    index.put_tree(tree_id, edges_of(store, salt, query=False))


def ask(index, store, salt=b"salt-query", **kw):
    return index.find(edges_of(store, salt, query=True), **kw)


GRANDPA = {"name": "Nguyễn Văn Tám", "birth_year": 1900, "death_year": 1970, "birth_place": "Nam Định"}
FATHER = {"name": "Nguyễn Văn Chín", "birth_year": 1925, "death_year": 1990, "birth_place": "Nam Định"}
SON = {"name": "Nguyễn Văn Mười", "birth_year": 1950, "death_year": 2018, "birth_place": "Hà Nội"}
CHAIN = [(0, 1), (1, 2)]


# ---------------------------------------------------------------- chuẩn hóa
def test_strip_diacritics_handles_d_stroke():
    assert strip_diacritics("Đặng Thị Ánh") == "Dang Thi Anh"


def test_normalize_name_drops_title_only_when_name_is_long_enough():
    assert normalize_name("Ông Nguyễn Văn Nam") == "nguyen van nam"
    assert normalize_name("Ba Thị Lan") == "ba thi lan"  # "Ba" ở đây là tên riêng


def test_normalize_place_takes_province_and_applies_aliases():
    assert normalize_place("Xã A, Huyện B, Tỉnh Nam Định") == "nam dinh"
    assert normalize_place("Thành phố Huế") == "hue"
    assert normalize_place("Nam Định", {"nam dinh": "ninh binh"}) == "ninh binh"
    assert normalize_place("") == ""


def test_extract_year():
    assert extract_year("12/05/1950") == 1950
    assert extract_year(None, "1950-05-12") == 1950
    assert extract_year(1950) == 1950
    assert extract_year("không rõ", "") is None
    assert extract_year("19500") is None


def test_only_deceased_or_old_people_are_indexable():
    assert is_indexable({"name": "A B", "death_year": 2020}, NOW)
    assert is_indexable({"name": "A B", "birth_year": 1930}, NOW)
    assert not is_indexable({"name": "A B", "birth_year": 1990}, NOW)
    assert not is_indexable({"name": "A B"}, NOW)
    assert not is_indexable({"name": "A B", "death_year": 2020, "deleted": True}, NOW)


# ---------------------------------------------------------------- quy tắc trùng
def test_three_blood_relatives_match_despite_accents_year_error_and_missing_middle_name():
    stored, _ = build_tree([GRANDPA, FATHER, SON], CHAIN)
    new, _ = build_tree(
        [
            {"name": "Nguyen Van Tam", "birth_year": 1901, "death_year": 1970},
            {"name": "NGUYỄN VĂN CHÍN", "birth_year": 1925, "death_year": 1990},
            {"name": "Nguyễn Mười", "birth_year": 1949, "death_year": 2018},
        ],
        CHAIN,
    )
    index = FingerprintIndex()
    register(index, "tree-A", stored)
    matches = ask(index, new)
    assert [(m.tree_id, m.people) for m in matches] == [("tree-A", 3)]


def test_siblings_with_a_matching_parent_count_as_blood_relatives():
    stored, _ = build_tree([GRANDPA, FATHER, SON], [(0, 1), (0, 2)])
    new, _ = build_tree([GRANDPA, FATHER, SON], [(0, 1), (0, 2)])
    index = FingerprintIndex()
    register(index, "tree-A", stored)
    assert ask(index, new)[0].people == 3


def test_two_matching_people_are_not_enough():
    stored, _ = build_tree([GRANDPA, FATHER, SON], CHAIN)
    new, _ = build_tree([GRANDPA, FATHER], [(0, 1)])
    index = FingerprintIndex()
    register(index, "tree-A", stored)
    assert ask(index, new) == []
    assert ask(index, new, min_people=2)[0].people == 2


def test_three_matching_people_without_blood_relation_do_not_match():
    stored, _ = build_tree([GRANDPA, FATHER, SON], CHAIN)
    new, _ = build_tree([GRANDPA, FATHER, SON], [])  # cùng tên/năm nhưng không nối quan hệ
    index = FingerprintIndex()
    register(index, "tree-A", stored)
    assert ask(index, new) == []


def test_different_family_structure_does_not_match():
    stored, _ = build_tree([GRANDPA, FATHER, SON], CHAIN)                  # ông -> cha -> con
    new, _ = build_tree([GRANDPA, FATHER, SON], [(0, 1), (0, 2)])          # ông -> cha, ông -> con
    index = FingerprintIndex()
    register(index, "tree-A", stored)
    assert ask(index, new) == []


def test_living_people_are_never_indexed_so_chain_breaks():
    living_son = {"name": "Nguyễn Văn Mười", "birth_year": 1990}
    stored, _ = build_tree([GRANDPA, FATHER, living_son], CHAIN)
    new, _ = build_tree([GRANDPA, FATHER, living_son], CHAIN)
    assert len(edges_of(stored, b"s", query=False)) == 1   # chỉ còn cạnh ông-cha
    index = FingerprintIndex()
    register(index, "tree-A", stored)
    assert ask(index, new) == []


def test_match_by_name_and_birth_place_when_year_is_unknown():
    people = [
        {"name": "Trần Văn Một", "death_year": 1960, "birth_place": "Huyện X, Tỉnh Thái Bình"},
        {"name": "Trần Văn Hai", "death_year": 1985, "birth_place": "Huyện X, Tỉnh Thái Bình"},
        {"name": "Trần Văn Ba Ba", "death_year": 2010, "birth_place": "Hải Phòng"},
    ]
    stored, _ = build_tree(people, CHAIN)
    new, _ = build_tree(people, CHAIN)
    index = FingerprintIndex()
    register(index, "tree-A", stored)
    assert ask(index, new)[0].people == 3


def test_own_tree_can_be_excluded_and_results_are_ranked():
    big, _ = build_tree(
        [GRANDPA, FATHER, SON, {"name": "Nguyễn Thị Hoa", "birth_year": 1975, "death_year": 2020}],
        [(0, 1), (1, 2), (1, 3)],
    )
    small, _ = build_tree([GRANDPA, FATHER, SON], CHAIN)
    index = FingerprintIndex()
    register(index, "big", big)
    register(index, "small", small)
    new, _ = build_tree([GRANDPA, FATHER, SON, {"name": "Nguyễn Thị Hoa", "birth_year": 1975, "death_year": 2020}],
                        [(0, 1), (1, 2), (1, 3)])
    assert [(m.tree_id, m.people) for m in ask(index, new)] == [("big", 4), ("small", 3)]
    assert [m.tree_id for m in ask(index, new, exclude_tree_id="big")] == ["small"]


def test_replacing_and_removing_a_tree_updates_the_index():
    stored, _ = build_tree([GRANDPA, FATHER, SON], CHAIN)
    new, _ = build_tree([GRANDPA, FATHER, SON], CHAIN)
    index = FingerprintIndex()
    register(index, "tree-A", stored)
    assert ask(index, new)
    index.put_tree("tree-A", [])
    assert ask(index, new) == []
    register(index, "tree-A", stored)
    index.remove_tree("tree-A")
    assert ask(index, new) == []


def test_matched_nodes_map_back_to_the_querying_clients_own_people():
    stored, _ = build_tree([GRANDPA, FATHER, SON], CHAIN)
    new, new_ids = build_tree([GRANDPA, FATHER, SON], CHAIN)
    salt = os.urandom(32)
    index = FingerprintIndex()
    register(index, "tree-A", stored)
    match = index.find(edges_of(new, salt, query=True))[0]
    mapping = node_ids(new.snapshot(), salt)
    assert {mapping[n] for n in match.query_nodes} == set(new_ids)


def test_index_holds_only_hashes():
    stored, _ = build_tree([GRANDPA, FATHER, SON], CHAIN)
    edges = edges_of(stored, b"s", query=False)
    blob = " ".join(k for e in edges for k in e.keys) + " ".join(e.parent + e.child for e in edges)
    for secret in ("nguyen", "1925", "nam dinh", "chin"):
        assert secret not in blob
