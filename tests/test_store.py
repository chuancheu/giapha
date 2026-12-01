import itertools
import random

import pytest

from giapha.core import Op, Stamp, TreeStore

from conftest import FakeClock, sync


def make_store(node: str, **kw) -> TreeStore:
    return TreeStore(node_id=node, clock=kw.pop("clock", FakeClock()), **kw)


def test_add_person_and_snapshot():
    s = make_store("a1")
    pid = s.add_person("Nguyễn Văn Nam", birth_year=1950, birth_place="Nam Định")
    assert s.get_person(pid) == {"name": "Nguyễn Văn Nam", "birth_year": 1950, "birth_place": "Nam Định"}


def test_unknown_field_rejected():
    s = make_store("a1")
    with pytest.raises(ValueError):
        s.add_person("A B", salary=1)
    pid = s.add_person("A B")
    with pytest.raises(ValueError):
        s.update_person(pid, deleted=True)  # phải dùng delete_person


def test_relations_in_snapshot():
    s = make_store("a1")
    dad, mom, kid = s.add_person("Cha"), s.add_person("Mẹ"), s.add_person("Con")
    s.link_parent_child(dad, kid)
    s.link_parent_child(mom, kid)
    s.link_spouses(dad, mom)
    snap = s.snapshot()
    assert snap.parents(kid) == sorted([dad, mom])
    assert snap.children(dad) == [kid]
    assert snap.spouses_of(mom) == [dad]
    s.unlink_parent_child(mom, kid)
    assert s.snapshot().parents(kid) == [dad]


def test_delete_and_restore():
    s = make_store("a1")
    pid = s.add_person("Ông A")
    s.delete_person(pid)
    assert pid not in s.snapshot().persons
    assert pid in s.snapshot(include_deleted=True).persons
    s.restore_person(pid)
    assert pid in s.snapshot().persons


def test_linking_unknown_person_fails():
    s = make_store("a1")
    pid = s.add_person("A B")
    with pytest.raises(KeyError):
        s.link_parent_child(pid, "khong-co")


def test_merge_ops_is_idempotent():
    a, b = make_store("a1"), make_store("b1")
    a.add_person("A B", birth_year=1900)
    ops = a.all_ops()
    first = b.merge_ops(ops)
    second = b.merge_ops(ops)
    assert (first.applied, first.duplicates) == (len(ops), 0)
    assert (second.applied, second.duplicates) == (0, len(ops))


def test_concurrent_edits_of_same_field_converge():
    a, b = make_store("a1"), make_store("b1", clock=FakeClock(start=1_700_000_100_000))
    pid = a.add_person("Tên cũ")
    sync(a, b)
    a.update_person(pid, name="Tên do A sửa")
    b.update_person(pid, name="Tên do B sửa")
    sync(a, b)
    assert a.snapshot().digest() == b.snapshot().digest()
    assert a.get_person(pid)["name"] == b.get_person(pid)["name"]


def test_concurrent_edits_of_different_fields_both_survive():
    a, b = make_store("a1"), make_store("b1")
    pid = a.add_person("A B")
    sync(a, b)
    a.update_person(pid, birth_year=1950)
    b.update_person(pid, birth_place="Huế")
    sync(a, b)
    expected = {"name": "A B", "birth_year": 1950, "birth_place": "Huế"}
    assert a.get_person(pid) == b.get_person(pid) == expected


def test_merge_persons_remaps_relations_and_fields():
    s = make_store("a1")
    dad = s.add_person("Cha", birth_year=1920)
    kid1 = s.add_person("Con", birth_year=1950)
    dup = s.add_person("Con (nhập lần hai)", birth_place="Huế")
    grandkid = s.add_person("Cháu")
    s.link_parent_child(dad, kid1)
    s.link_parent_child(dup, grandkid)

    s.merge_persons(kid1, dup)
    snap = s.snapshot()
    assert dup not in snap.persons
    assert snap.children(kid1) == [grandkid]            # quan hệ của bản trùng chuyển sang bản giữ lại
    assert snap.parents(kid1) == [dad]
    assert snap.persons[kid1]["birth_place"] == "Huế"   # trường chỉ có ở bản trùng được giữ
    assert s.resolve(dup) == kid1
    assert s.get_person(dup) == snap.persons[kid1]


def test_unmerge_restores_separate_person():
    s = make_store("a1")
    a, b = s.add_person("A B"), s.add_person("C D")
    s.merge_persons(a, b)
    assert b not in s.snapshot().persons
    s.unmerge_person(b)
    assert {a, b} <= set(s.snapshot().persons)


def test_concurrent_opposite_merges_converge_to_one_person():
    a, b = make_store("a1"), make_store("b1")
    x, y = a.add_person("Người X"), a.add_person("Người Y")
    sync(a, b)
    a.merge_persons(x, y)
    b.merge_persons(y, x)
    sync(a, b)
    assert a.snapshot().digest() == b.snapshot().digest()
    assert len(a.snapshot().persons) == 1


def test_far_future_op_is_rejected_and_does_not_poison_state():
    s = make_store("a1", max_drift_ms=1000)
    pid = s.add_person("A B")
    future = Stamp(9_000_000_000_000, 0, "evil").encode()
    bad = Op("op-evil", future, "person.set", {"person_id": pid, "field": "name", "value": "Bị đè"})
    result = s.merge_ops([bad])
    assert (result.applied, result.rejected) == (0, 1)
    s.update_person(pid, name="Tên đúng")
    assert s.get_person(pid)["name"] == "Tên đúng"


def test_malformed_remote_op_is_rejected():
    s = make_store("a1")
    stamp = Stamp(1_700_000_000_000, 0, "zz").encode()
    ops = [
        Op("o1", stamp, "rel.set", {"rel": "pc", "a": "x", "b": "x", "present": True}),
        Op("o2", stamp, "person.set", {"person_id": "x", "field": "name"}),   # thiếu value
        Op("o3", "khong-phai-stamp", "person.set", {"person_id": "x", "field": "n", "value": 1}),
        Op("o4", stamp, "person.set", {"person_id": "x", "field": "name", "value": "Hợp lệ"}),
    ]
    result = s.merge_ops(ops)
    assert (result.applied, result.rejected) == (1, 3)
    assert s.op_ids() == {"o4"}


def test_unknown_op_kind_is_stored_but_ignored():
    s = make_store("a1")
    stamp = Stamp(1_700_000_000_000, 0, "zz").encode()
    result = s.merge_ops([Op("future-1", stamp, "tree.rename", {"title": "Họ Nguyễn"})])
    assert result.applied == 1
    assert s.snapshot().persons == {}
    assert "future-1" in s.op_ids()


def test_reopen_keeps_state_and_monotonic_clock(tmp_path):
    path = str(tmp_path / "gia-pha.db")
    clock = FakeClock(start=2_000_000_000_000, step=0)
    s = TreeStore(path, clock=clock)
    pid = s.add_person("Ông Tổ", birth_year=1850)
    last_stamp = max(op.stamp for op in s.all_ops())
    node = s.node_id
    s.close()

    clock.now = 1_000_000_000_000  # đồng hồ máy bị chỉnh lùi
    s2 = TreeStore(path, clock=clock)
    assert s2.node_id == node
    assert s2.get_person(pid)["birth_year"] == 1850
    op = s2.update_person(pid, name="Ông Tổ (sửa)")[0]
    assert op.stamp > last_stamp
    assert s2.get_person(pid)["name"] == "Ông Tổ (sửa)"


NAMES = ["Nguyễn Văn An", "Trần Thị Bình", "Lê Văn Cường", "Phạm Thị Dung", "Hoàng Văn Em"]


def _random_local_op(rng: random.Random, s: TreeStore) -> None:
    ids = sorted(s.snapshot(include_deleted=True).persons)
    roll = rng.random()
    if not ids or roll < 0.25:
        s.add_person(rng.choice(NAMES), birth_year=rng.randint(1900, 1990))
        return
    pid = rng.choice(ids)
    other = rng.choice(ids)
    if roll < 0.45:
        s.update_person(pid, name=rng.choice(NAMES), birth_year=rng.randint(1900, 1990))
    elif roll < 0.55:
        (s.delete_person if rng.random() < 0.5 else s.restore_person)(pid)
    elif other != pid:
        if roll < 0.7:
            s.link_parent_child(pid, other, present=rng.random() < 0.8)
        elif roll < 0.78:
            s.link_spouses(pid, other, present=rng.random() < 0.8)
        elif roll < 0.88:
            s.set_relation_note(rng.choice(("pc", "sp")), pid, other, rng.choice(("Vợ cả", "Con nuôi", "Vợ hai", "Con riêng", "Con đẻ", "Con nuôi", None)))
        elif roll < 0.95:
            s.merge_persons(pid, other)
        else:
            s.unmerge_person(other)


@pytest.mark.parametrize("seed", range(25))
def test_random_replicas_converge(seed):
    rng = random.Random(seed)
    offsets = (0, 4_000, -3_000)  # ba máy lệch đồng hồ nhau
    stores = [
        make_store(f"n{i}", clock=FakeClock(1_700_000_000_000 + off, step=rng.randint(1, 40)))
        for i, off in enumerate(offsets)
    ]
    for _ in range(12):
        for store in stores:
            for _ in range(rng.randint(1, 4)):
                _random_local_op(rng, store)
        for _ in range(rng.randint(0, 3)):
            a, b = rng.sample(stores, 2)
            sync(a, b)

    for _ in range(2):
        for a, b in itertools.permutations(stores, 2):
            sync(a, b)

    digests = {s.snapshot(include_deleted=True).digest() for s in stores}
    assert len(digests) == 1
    assert len({frozenset(s.op_ids()) for s in stores}) == 1
