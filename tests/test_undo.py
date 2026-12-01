from giapha.core.ops import Op, SET_FIELD
from giapha.core.store import TreeStore


def mk(node="a"):
    return TreeStore(node_id=node)


def test_undo_redo_field_edit():
    s = mk()
    p = s.add_person("An")
    with s.group("Sửa"):
        s.update_person(p, name="Bình", birth_year=1900)
    assert s.get_person(p)["name"] == "Bình"
    r = s.undo()
    assert r.applied == 2 and r.skipped == 0
    assert s.get_person(p)["name"] == "An" and s.get_person(p).get("birth_year") is None
    assert s.can_redo and not s.can_undo
    s.redo()
    assert s.get_person(p)["name"] == "Bình" and s.get_person(p)["birth_year"] == 1900


def test_group_is_one_step_and_undo_add_relative():
    s = mk()
    a = s.add_person("A")
    with s.group("Thêm con"):
        c = s.add_person("C", sex="M")
        s.link_parent_child(a, c)
    assert s.snapshot().children(a) == [c]
    s.undo()
    snap = s.snapshot()
    assert c not in snap.persons and snap.children(a) == []
    s.redo()
    snap = s.snapshot()
    assert snap.persons[c]["name"] == "C" and snap.children(a) == [c]


def test_undo_unlink_delete_merge_note():
    s = mk()
    a, b = s.add_person("A"), s.add_person("B")
    with s.group("nối"):
        s.link_spouses(a, b)
    with s.group("ghi chú"):
        s.set_relation_note("sp", a, b, "vợ cả")
    with s.group("ngắt"):
        s.unlink_spouses(b, a)
    assert s.snapshot().spouses == []
    s.undo()
    assert s.snapshot().spouses_of(a) == [b]
    assert s.snapshot().spouse_note(a, b) == "vợ cả"
    s.undo()
    assert s.snapshot().spouse_note(a, b) is None
    with s.group("xóa"):
        s.delete_person(b)
    assert b not in s.snapshot().persons
    s.undo()
    assert b in s.snapshot().persons
    with s.group("gộp"):
        s.merge_persons(a, b)
    assert b not in s.snapshot().persons
    s.undo()
    assert b in s.snapshot().persons and a in s.snapshot().persons


def test_new_action_clears_redo_and_labels():
    s = mk()
    with s.group("một"):
        p = s.add_person("A")
    s.undo()
    assert s.redo_label == "một"
    with s.group("hai"):
        s.add_person("B")
    assert not s.can_redo and s.undo_label == "hai"


def test_empty_group_makes_no_step_and_nesting():
    s = mk()
    with s.group("rỗng"):
        pass
    assert not s.can_undo
    with s.group("ngoài"):
        a = s.add_person("A")
        with s.group("trong"):
            s.set_field(a, "note", "x")
    assert len(s._undo_stack) == 1 and s.undo_label == "ngoài"


def test_skip_when_other_user_changed_it_since():
    s, other = mk("a"), mk("b")
    p = s.add_person("An")
    other.merge_ops(s.all_ops())
    with s.group("sửa"):
        s.update_person(p, name="Bình", note="x")
    other.update_person(p, name="Cường")          # người khác sửa tiếp, stamp mới hơn
    s.merge_ops(other.ops_missing(s.op_ids()))
    assert s.get_person(p)["name"] == "Cường"
    r = s.undo()
    assert r.skipped == 1 and r.applied == 1
    assert s.get_person(p)["name"] == "Cường" and s.get_person(p).get("note") is None


def test_undo_ops_sync_to_other_store_and_converge():
    s, other = mk("a"), mk("b")
    with s.group("thêm"):
        p = s.add_person("An")
        q = s.add_person("Bình")
        s.link_parent_child(p, q)
    other.merge_ops(s.all_ops())
    s.undo()
    other.merge_ops(s.ops_missing(other.op_ids()))
    assert s.snapshot().digest() == other.snapshot().digest()
    assert other.snapshot().persons == {}


def test_stack_limit_and_clear():
    s = mk()
    p = s.add_person("A")
    for i in range(130):
        with s.group(f"s{i}"):
            s.set_field(p, "note", str(i))
    assert len(s._undo_stack) == 100
    s.clear_undo()
    assert not s.can_undo and s.undo() is None and s.redo() is None


def test_no_recording_outside_group():
    s = mk()
    s.add_person("A")
    assert not s.can_undo
