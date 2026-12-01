import sqlite3

import pytest

from giapha.core import Op, Stamp, TreeStore
from giapha.core.bundle import export_bundle, import_bundle
from giapha.core.ops import MAX_NOTE_CHARS
from giapha.crypto import AccessKey

from conftest import FakeClock, sync


def store(node="n1", **kw):
    return TreeStore(node_id=node, clock=kw.pop("clock", FakeClock()), **kw)


def family(s):
    cha, me, con = s.add_person("Cha Một"), s.add_person("Mẹ Hai"), s.add_person("Con Ba")
    s.link_spouses(cha, me)
    s.link_parent_child(cha, con)
    s.link_parent_child(me, con)
    return cha, me, con


def test_notes_on_spouse_and_parent_child_are_readable_from_snapshot():
    s = store()
    cha, me, con = family(s)
    s.set_relation_note("sp", me, cha, "  Vợ cả ")           # thứ tự tùy ý, tự cắt khoảng trắng
    s.set_relation_note("pc", cha, con, "Con nuôi")
    snap = s.snapshot()
    assert snap.spouse_note(cha, me) == snap.spouse_note(me, cha) == "Vợ cả"
    assert snap.parent_child_note(cha, con) == "Con nuôi"
    assert snap.parent_child_note(me, con) is None
    assert snap.parent_child_note(con, cha) is None          # đúng chiều cha -> con


def test_note_can_be_changed_and_cleared():
    s = store()
    cha, me, _ = family(s)
    s.set_relation_note("sp", cha, me, "Vợ")
    s.set_relation_note("sp", cha, me, "Vợ hai")
    assert s.snapshot().spouse_note(cha, me) == "Vợ hai"
    for empty in ("", "   ", None):
        s.set_relation_note("sp", cha, me, "Lại có")
        s.set_relation_note("sp", cha, me, empty)
        assert s.snapshot().spouse_note(cha, me) is None


def test_note_is_validated():
    s = store()
    cha, me, _ = family(s)
    with pytest.raises(ValueError):
        s.set_relation_note("sp", cha, me, "x" * (MAX_NOTE_CHARS + 1))
    s.set_relation_note("sp", cha, me, "x" * MAX_NOTE_CHARS)
    with pytest.raises(ValueError):
        s.set_relation_note("khac", cha, me, "a")
    with pytest.raises(ValueError):
        s.set_relation_note("sp", cha, cha, "a")
    with pytest.raises(KeyError):
        s.set_relation_note("sp", cha, "khong-co", "a")


def test_malformed_remote_note_ops_are_rejected():
    s = store()
    stamp = Stamp(1_700_000_000_000, 0, "zz").encode()
    bad = [
        Op("a", stamp, "rel.note", {"rel": "sp", "a": "x", "b": "x", "note": "t"}),
        Op("b", stamp, "rel.note", {"rel": "??", "a": "x", "b": "y", "note": "t"}),
        Op("c", stamp, "rel.note", {"rel": "sp", "a": "x", "b": "y", "note": 5}),
        Op("d", stamp, "rel.note", {"rel": "sp", "a": "x", "b": "y", "note": "q" * 500}),
    ]
    result = s.merge_ops(bad)
    assert (result.applied, result.rejected) == (0, 4)


def test_note_follows_the_relation_it_describes():
    s = store()
    cha, me, con = family(s)
    s.set_relation_note("pc", cha, con, "Con nuôi")
    s.unlink_parent_child(cha, con)
    assert s.snapshot().parent_child_note(cha, con) is None       # quan hệ đã gỡ -> không hiện ghi chú
    s.link_parent_child(cha, con)
    assert s.snapshot().parent_child_note(cha, con) == "Con nuôi"  # nối lại -> ghi chú còn nguyên
    s.delete_person(con)
    assert s.snapshot().rel_notes.get(("pc", cha, con)) is None    # người bị ẩn thì ghi chú cũng ẩn


def test_concurrent_notes_converge_and_survive_sync():
    a, b = store("a1"), store("b1", clock=FakeClock(start=1_700_000_100_000))
    cha, me, con = family(a)
    sync(a, b)
    a.set_relation_note("sp", cha, me, "Vợ do A ghi")
    b.set_relation_note("sp", cha, me, "Vợ do B ghi")
    a.set_relation_note("pc", me, con, "Con đẻ")
    sync(a, b)
    assert a.snapshot().digest() == b.snapshot().digest()
    assert a.snapshot().spouse_note(cha, me) == b.snapshot().spouse_note(cha, me) in ("Vợ do A ghi", "Vợ do B ghi")
    assert b.snapshot().parent_child_note(me, con) == "Con đẻ"


def test_notes_are_remapped_when_people_are_merged():
    s = store()
    cha, me, con = family(s)
    dup = s.add_person("Con Ba (trùng)")
    s.link_parent_child(cha, dup)
    s.set_relation_note("pc", cha, dup, "Con nuôi")
    s.merge_persons(con, dup)
    snap = s.snapshot()
    assert dup not in snap.persons
    assert snap.parent_child_note(cha, con) == "Con nuôi"          # ghi chú của bản trùng chuyển sang bản giữ lại

    s.set_relation_note("pc", cha, con, "Con đẻ")                  # sửa sau cùng thắng
    assert s.snapshot().parent_child_note(cha, con) == "Con đẻ"


def test_notes_survive_bundle_roundtrip_and_reopen(tmp_path):
    keys = AccessKey.generate().keys()
    path = str(tmp_path / "ghi-chu.gpa")
    s = TreeStore(path, clock=FakeClock())
    cha, me, con = family(s)
    s.set_relation_note("sp", cha, me, "Vợ cả")
    s.set_relation_note("pc", cha, con, "Con riêng")
    other = store("o1", clock=FakeClock(start=1_700_000_500_000))
    assert import_bundle(other, keys, export_bundle(s, keys)).rejected == 0
    assert other.snapshot().digest() == s.snapshot().digest()
    assert other.snapshot().spouse_note(me, cha) == "Vợ cả"
    s.close()
    again = TreeStore(path, clock=FakeClock())
    assert again.snapshot().parent_child_note(cha, con) == "Con riêng"


def test_database_created_before_notes_existed_upgrades_in_place(tmp_path):
    path = str(tmp_path / "cu.gpa")
    s = TreeStore(path, clock=FakeClock())
    cha, me, _ = family(s)
    s.close()
    con = sqlite3.connect(path)
    con.execute("DROP TABLE relation_note")                          # giống tệp tạo bởi bản 0.2
    con.commit()
    con.close()
    reopened = TreeStore(path, clock=FakeClock())
    assert reopened.snapshot().spouse_note(cha, me) is None
    reopened.set_relation_note("sp", cha, me, "Vợ")
    assert reopened.snapshot().spouse_note(cha, me) == "Vợ"
