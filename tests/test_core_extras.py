import base64
import json
import sqlite3

import pytest

from giapha.core import TreeStore
from giapha.core.bundle import BundleError, export_bundle, import_bundle
from giapha.core.graph import (
    ancestors,
    descendants,
    display_name,
    life_span_text,
    would_create_cycle,
)
from giapha.core.project import Project, ProjectError
from giapha.core.validate import ERROR, check
from giapha.crypto import AccessKey

from conftest import FakeClock


def store():
    return TreeStore(clock=FakeClock())


def chain(s, n=4):
    ids = [s.add_person(f"Người {i} Họ", birth_year=1900 + 25 * i) for i in range(n)]
    for a, b in zip(ids, ids[1:]):
        s.link_parent_child(a, b)
    return ids


# ------------------------------------------------------------------ graph
def test_ancestors_descendants_and_cycle_guard():
    s = store()
    a, b, c, d = chain(s)
    snap = s.snapshot()
    assert descendants(snap, a) == {b, c, d}
    assert ancestors(snap, d) == {a, b, c}
    assert would_create_cycle(snap, d, a) and would_create_cycle(snap, a, a)
    assert not would_create_cycle(snap, a, d)


def test_descendants_terminates_on_cyclic_data():
    s = store()
    a, b = s.add_person("A Một"), s.add_person("B Hai")
    s.link_parent_child(a, b)
    s.link_parent_child(b, a)
    snap = s.snapshot()
    assert descendants(snap, a) == {b} and ancestors(snap, a) == {b}


def test_display_helpers():
    assert display_name({"name": "  "}) == "(chưa có tên)"
    assert life_span_text({"birth_year": 1900, "death_year": 1970}) == "1900 – 1970"
    assert life_span_text({"birth_year": 1990}) == "s. 1990"
    assert life_span_text({"birth_date": "12/05/1900", "death_place": "Huế"}) == "1900 – †"
    assert life_span_text({"death_year": 1950}) == "? – 1950"
    assert life_span_text({}) == ""


def test_snapshot_adjacency_is_consistent_after_unlink():
    s = store()
    a, b = s.add_person("Cha Một"), s.add_person("Con Hai")
    s.link_parent_child(a, b)
    assert s.snapshot().children(a) == [b]
    s.unlink_parent_child(a, b)
    snap = s.snapshot()
    assert snap.children(a) == [] and snap.parents(b) == []


# ------------------------------------------------------------------ validate
def codes(s):
    return {i.code for i in check(s.snapshot())}


def test_validate_clean_tree_has_no_issues():
    s = store()
    chain(s)
    assert check(s.snapshot()) == []


def test_validate_detects_date_problems():
    s = store()
    p = s.add_person("Ông Già Lắm", birth_year=1800, death_year=1950)
    q = s.add_person("Người Ngược", birth_year=1900, death_year=1890)
    kid = s.add_person("Con Sinh Sớm", birth_year=1790)
    young = s.add_person("Con Của Trẻ", birth_year=1805)
    late = s.add_person("Con Sinh Muộn", birth_year=1960)
    for c in (kid, young, late):
        s.link_parent_child(p, c)
    found = {i.code: i for i in check(s.snapshot())}
    assert found["lifespan_implausible"].person_ids == (p,)
    assert found["death_before_birth"].severity == ERROR
    assert found["child_before_parent"].person_ids == (p, kid)
    assert found["parent_too_young"].person_ids == (p, young)
    assert found["born_after_parent_death"].person_ids == (p, late)
    assert q in found["death_before_birth"].person_ids


def test_validate_cycle_duplicates_and_many_parents():
    s = store()
    a, b = s.add_person("Vòng A"), s.add_person("Vòng B")
    s.link_parent_child(a, b)
    s.link_parent_child(b, a)
    d1 = s.add_person("Nguyễn Văn Nam", birth_year=1950)
    d2 = s.add_person("NGUYEN VAN NAM", birth_year=1950)
    kid = s.add_person("Con Nuôi")
    for p in (s.add_person("Mẹ"), s.add_person("Cha"), s.add_person("Cha Nuôi")):
        s.link_parent_child(p, kid)
    found = codes(s)
    assert {"parent_cycle", "duplicate_person", "many_parents"} <= found
    dup = next(i for i in check(s.snapshot()) if i.code == "duplicate_person")
    assert set(dup.person_ids) == {d1, d2}


# ------------------------------------------------------------------ bundle
def test_bundle_roundtrip_between_two_stores():
    key = AccessKey.generate()
    keys = key.keys()
    a, b = store(), TreeStore(clock=FakeClock(start=1_700_000_900_000))
    ids = chain(a, 3)
    data = export_bundle(a, keys)
    # Nội dung thật không lộ ra, kể cả sau khi giải base64 (dùng chuỗi đủ dài để không trùng ngẫu nhiên).
    raw = b"".join(base64.b64decode(blob) for _op_id, blob in json.loads(data)["ops"])
    for secret in ("Người", "Họ"):
        assert secret.encode() not in data and secret.encode() not in raw
    result = import_bundle(b, keys, data)
    assert result.applied == len(a.all_ops()) and result.rejected == 0
    assert b.snapshot().digest() == a.snapshot().digest()
    assert import_bundle(b, keys, data).applied == 0       # nhập lại: không đổi gì
    b.update_person(ids[0], name="Tên mới")
    import_bundle(a, keys, export_bundle(b, keys))
    assert a.get_person(ids[0])["name"] == "Tên mới"


def test_bundle_rejects_wrong_tree_garbage_and_counts_bad_ops():
    keys = AccessKey.generate().keys()
    s = store()
    chain(s, 2)
    data = export_bundle(s, keys)
    with pytest.raises(BundleError):
        import_bundle(store(), AccessKey.generate().keys(), data)   # phả hệ khác
    for junk in (b"khong phai json", b"{}", b'{"format":"giapha-bundle","v":1,"tree_id":"x","ops":5}'):
        with pytest.raises(BundleError):
            import_bundle(store(), keys, junk)
    payload = json.loads(data)
    payload["ops"][0][1] = "AAAA"                                      # khối hỏng
    payload["ops"].append(["x", "***"])                                # base64 sai
    target = store()
    result = import_bundle(target, keys, json.dumps(payload).encode())
    assert result.rejected == 2 and result.applied == len(payload["ops"]) - 2


# ------------------------------------------------------------------ project
def test_project_create_open_roundtrip(tmp_path):
    path = tmp_path / "ho-nguyen.gpa"
    proj = Project.create(path, "Họ Nguyễn")
    pid = proj.store.add_person("Nguyễn Văn Tổ", birth_year=1850)
    key_text = proj.key_text
    assert proj.can_write and proj.view_key_text.startswith("V")
    proj.close()

    again = Project.open(path)
    assert again.title == "Họ Nguyễn" and again.key_text == key_text
    assert again.store.get_person(pid)["name"] == "Nguyễn Văn Tổ"
    again.title = "Họ Nguyễn - Nam Định"
    again.close()
    assert Project.open(path).title == "Họ Nguyễn - Nam Định"


def test_project_join_uses_given_key_and_view_key_is_read_only(tmp_path):
    owner = Project.create(tmp_path / "a.gpa", "A")
    joiner = Project.join(tmp_path / "b.gpa", owner.key_text.lower())
    assert joiner.keys.tree_id == owner.keys.tree_id
    viewer = Project.join(tmp_path / "c.gpa", owner.view_key_text)
    assert viewer.keys.tree_id == owner.keys.tree_id and not viewer.can_write
    assert viewer.view_key_text == owner.view_key_text
    with pytest.raises(ProjectError):
        Project.join(tmp_path / "d.gpa", "khong-phai-key")


def test_project_refuses_existing_and_foreign_files(tmp_path):
    path = tmp_path / "a.gpa"
    Project.create(path).close()
    with pytest.raises(ProjectError):
        Project.create(path)                                           # không ghi đè
    foreign = tmp_path / "lạ.db"
    con = sqlite3.connect(foreign)
    con.execute("CREATE TABLE khach_hang(id INTEGER)")
    con.commit()
    con.close()
    before = foreign.read_bytes()
    with pytest.raises(ProjectError):
        Project.open(foreign)
    assert foreign.read_bytes() == before                              # tệp lạ không bị sửa
    with pytest.raises(ProjectError):
        Project.open(tmp_path / "khong-co.gpa")
    text = tmp_path / "van-ban.gpa"
    text.write_text("không phải sqlite")
    with pytest.raises(ProjectError):
        Project.open(text)
