"""Luồng đầu-cuối: tạo phả hệ -> mã hóa -> relay giả -> máy khác sửa -> hội tụ -> rà soát trùng."""

from giapha.core import TreeStore
from giapha.crypto import AccessKey, open_op, seal_op
from giapha.dedupe import FingerprintIndex, build_edges, node_ids

from conftest import FakeClock


class FakeRelay:
    """Server giả: chỉ lưu khối mã hóa theo thứ tự đến, không đọc được nội dung."""

    def __init__(self):
        self.log = []

    def push(self, sealed_ops):
        known = {s.op_id for s in self.log}
        self.log.extend(s for s in sealed_ops if s.op_id not in known)

    def pull(self, known_ids):
        return [s for s in self.log if s.op_id not in known_ids]


def push(store, relay, keys):
    relay.push([seal_op(keys, op) for op in store.all_ops()])


def pull(store, relay, keys):
    ops = [open_op(keys, s) for s in relay.pull(store.op_ids())]
    return store.merge_ops(ops)


def test_two_devices_share_a_tree_through_an_encrypted_relay():
    key = AccessKey.generate()
    keys = key.keys()
    relay = FakeRelay()

    long = TreeStore(node_id="long", clock=FakeClock())
    ong = long.add_person("Nguyễn Văn Tám", birth_year=1900, death_year=1970)
    cha = long.add_person("Nguyễn Văn Chín", birth_year=1925, death_year=1990)
    long.link_parent_child(ong, cha)
    push(long, relay, keys)

    # Người thứ hai nhập key (gõ lại từ chuỗi), kéo dữ liệu về và bổ sung.
    keys2 = AccessKey.decode(key.encode()).keys()
    assert keys2.tree_id == keys.tree_id
    em = TreeStore(node_id="em", clock=FakeClock(start=1_700_000_500_000))
    assert pull(em, relay, keys2).applied == len(long.all_ops())
    con = em.add_person("Nguyễn Văn Mười", birth_year=1950, death_year=2018)
    em.link_parent_child(cha, con)
    em.update_person(cha, birth_place="Nam Định")
    push(em, relay, keys2)

    pull(long, relay, keys)
    assert long.snapshot().digest() == em.snapshot().digest()
    assert long.snapshot().children(cha) == [con]
    assert long.get_person(cha)["birth_place"] == "Nam Định"

    # Server không đọc được gì; key chỉ-xem đọc được; key lạ thì không.
    blob = b"".join(s.blob for s in relay.log)
    assert b"Nguy" not in blob and "Nam Định".encode() not in blob
    viewer = TreeStore(node_id="viewer", clock=FakeClock())
    pull(viewer, relay, key.view_only().keys())
    assert viewer.snapshot().digest() == long.snapshot().digest()


def test_new_tree_is_matched_to_existing_one_and_matches_map_back_to_own_people():
    existing = TreeStore(node_id="old", clock=FakeClock())
    people = [
        ("Nguyễn Văn Tám", 1900, 1970),
        ("Nguyễn Văn Chín", 1925, 1990),
        ("Nguyễn Văn Mười", 1950, 2018),
    ]
    old_ids = [existing.add_person(n, birth_year=b, death_year=d) for n, b, d in people]
    existing.link_parent_child(old_ids[0], old_ids[1])
    existing.link_parent_child(old_ids[1], old_ids[2])
    old_keys = AccessKey.generate().keys()

    index = FingerprintIndex()
    index.put_tree(
        old_keys.tree_id,
        build_edges(existing.snapshot(), node_salt=old_keys.node_salt, query=False, now_year=2026),
    )

    fresh = TreeStore(node_id="new", clock=FakeClock())
    new_ids = [fresh.add_person(n.replace("Văn", "Van"), birth_year=b + 1, death_year=d) for n, b, d in people]
    fresh.link_parent_child(new_ids[0], new_ids[1])
    fresh.link_parent_child(new_ids[1], new_ids[2])
    fresh_keys = AccessKey.generate().keys()

    matches = index.find(
        build_edges(fresh.snapshot(), node_salt=fresh_keys.node_salt, query=True, now_year=2026),
        exclude_tree_id=fresh_keys.tree_id,
    )
    assert len(matches) == 1 and matches[0].tree_id == old_keys.tree_id
    mapping = node_ids(fresh.snapshot(), fresh_keys.node_salt)
    assert {mapping[n] for n in matches[0].query_nodes} == set(new_ids)
