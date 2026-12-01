import base64
import json
import threading
import urllib.error
import urllib.request

import pytest

from giapha.core import TreeStore
from giapha.core.sync import HttpClient, SyncError, finish, is_insecure, normalize_url, prepare, sync_once
from giapha.crypto import AccessKey
from giapha.server.app import Limits, make_server

from conftest import FakeClock


@pytest.fixture
def relay(tmp_path):
    servers = []

    def start(limits=None, **kw):
        srv = make_server(str(tmp_path / f"r{len(servers)}.db"), port=0, limits=limits, **kw)
        threading.Thread(target=lambda: srv.serve_forever(poll_interval=0.02), daemon=True).start()
        servers.append(srv)
        return f"http://127.0.0.1:{srv.server_address[1]}"

    yield start
    for srv in servers:
        srv.shutdown()
        srv.server_close()


def raw(url, method="GET", body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def blob(n=40, fill=b"x"):
    return base64.b64encode(fill * n).decode()


def new_store(node):
    return TreeStore(node_id=node, clock=FakeClock())


# ------------------------------------------------------------------ giao thức
def test_health_and_unknown_paths(relay):
    url = relay()
    assert raw(url + "/v1/health") == (200, {"ok": True, "v": 1})
    assert raw(url + "/v1/nothing")[0] == 404
    assert raw(url + "/v1/trees/not-a-tree-id/ops")[0] == 404


def test_push_requires_token_then_only_the_same_token(relay):
    url = relay()
    tid, token = "a" * 32, "1" * 64
    path = f"{url}/v1/trees/{tid}/ops"
    body = {"ops": [["op1", blob()]]}
    assert raw(path, "POST", body)[0] == 401
    assert raw(path, "POST", body, "zz")[0] == 401
    status, reply = raw(path, "POST", body, token)
    assert (status, reply["accepted"], reply["duplicates"]) == (200, 1, 0)
    assert raw(path, "POST", {"ops": [["op2", blob()]]}, "2" * 64)[0] == 403      # tree đã có chủ
    status, reply = raw(path, "POST", body, token)
    assert (reply["accepted"], reply["duplicates"]) == (0, 1)                     # đẩy lại: idempotent


def test_pull_pages_in_order_and_unknown_tree_is_empty(relay):
    url = relay()
    tid, token = "b" * 32, "3" * 64
    path = f"{url}/v1/trees/{tid}/ops"
    raw(path, "POST", {"ops": [[f"op{i}", blob(40, bytes([65 + i]))] for i in range(5)]}, token)
    status, page = raw(path + "?after=0&limit=2")
    assert status == 200 and [r[1] for r in page["ops"]] == ["op0", "op1"] and page["more"] is True
    status, page2 = raw(path + f"?after={page['cursor']}&limit=10")
    assert [r[1] for r in page2["ops"]] == ["op2", "op3", "op4"] and page2["more"] is False
    assert base64.b64decode(page2["ops"][0][2]) == b"C" * 40
    assert raw(f"{url}/v1/trees/{'c' * 32}/ops?after=0") == (200, {"ops": [], "cursor": 0, "more": False})
    assert raw(path + "?after=-1")[0] == 400 and raw(path + "?after=x")[0] == 400


def test_trees_are_isolated(relay):
    url = relay()
    raw(f"{url}/v1/trees/{'d' * 32}/ops", "POST", {"ops": [["same-id", blob()]]}, "4" * 64)
    status, reply = raw(f"{url}/v1/trees/{'e' * 32}/ops", "POST", {"ops": [["same-id", blob()]]}, "5" * 64)
    assert reply["accepted"] == 1                                                  # op_id trùng nhưng khác phả hệ
    assert len(raw(f"{url}/v1/trees/{'d' * 32}/ops?after=0")[1]["ops"]) == 1


@pytest.mark.parametrize("body", [
    {"ops": "x"}, {"ops": [["id"]]}, {"ops": [[5, blob()]]}, {"ops": [["id", "!!!"]]},
    {"ops": [["id", blob(4)]]}, {"ops": [["x" * 65, blob()]]}, {"nope": 1},
])
def test_malformed_pushes_are_rejected_without_side_effects(relay, body):
    url = relay()
    path = f"{url}/v1/trees/{'f' * 32}/ops"
    assert raw(path, "POST", body, "6" * 64)[0] == 400
    assert raw(path + "?after=0")[1]["ops"] == []


def test_limits_blob_batch_body_and_tree_quota(relay):
    url = relay(Limits(max_blob=100, max_ops_per_push=3, max_body=2000, max_tree_ops=4))
    path = f"{url}/v1/trees/{'1' * 32}/ops"
    tok = "7" * 64
    assert raw(path, "POST", {"ops": [["big", blob(101)]]}, tok)[0] == 400
    assert raw(path, "POST", {"ops": [[f"o{i}", blob()] for i in range(4)]}, tok)[0] == 400
    assert raw(path, "POST", {"ops": [["huge", blob(5000)]]}, tok)[0] == 413
    assert raw(path, "POST", {"ops": [[f"a{i}", blob()] for i in range(3)]}, tok)[0] == 200
    assert raw(path, "POST", {"ops": [["b1", blob()], ["b2", blob()]]}, tok)[0] == 413   # vượt 4 thao tác/phả hệ
    assert len(raw(path + "?after=0")[1]["ops"]) == 3                                    # lần vượt hạn không ghi gì


def test_rate_limit(relay):
    url = relay(Limits(rate_per_minute=5))
    codes = [raw(url + "/v1/health")[0] for _ in range(8)]
    assert codes[:5] == [200] * 5 and set(codes[5:]) == {429}


def test_server_only_stores_ciphertext(relay, tmp_path):
    url = relay()
    keys = AccessKey.generate().keys()
    s = new_store("a")
    s.add_person("Nguyễn Văn Bí Mật", birth_place="Làng Ẩn")
    sync_once(s, keys, url)
    import sqlite3
    db = sqlite3.connect(str(tmp_path / "r0.db"))
    stored = b"".join(r[0] for r in db.execute("SELECT blob FROM ops"))
    assert stored and b"Bi Mat" not in stored and "Bí Mật".encode() not in stored and "Làng Ẩn".encode() not in stored
    verifier = db.execute("SELECT verifier FROM trees").fetchone()[0]
    assert verifier == keys.write_verifier and keys.write_token.hex() not in verifier


# ------------------------------------------------------------------ đồng bộ phía máy khách
def test_two_replicas_converge_through_the_server(relay):
    url = relay()
    key = AccessKey.generate()
    keys = key.keys()
    a, b = new_store("a"), new_store("b")
    pid = a.add_person("Ông Tổ", birth_year=1900)
    child = a.add_person("Cha")
    a.link_parent_child(pid, child)
    r = sync_once(a, keys, url)
    assert r.pushed == 4 or r.pushed > 0
    assert sync_once(b, keys, url).applied == r.pushed
    b.update_person(pid, birth_place="Huế")
    a.update_person(pid, death_year=1980)
    sync_once(b, keys, url); sync_once(a, keys, url); sync_once(b, keys, url)
    assert a.snapshot().digest() == b.snapshot().digest()
    assert a.get_person(pid)["birth_place"] == "Huế" and b.get_person(pid)["death_year"] == 1980


def test_second_sync_sends_and_applies_nothing(relay):
    url = relay()
    keys = AccessKey.generate().keys()
    a = new_store("a")
    a.add_person("A B")
    sync_once(a, keys, url)
    again = sync_once(a, keys, url)
    assert (again.pushed, again.pulled, again.applied) == (0, 0, 0)


def test_view_only_key_pulls_but_never_pushes(relay):
    url = relay()
    key = AccessKey.generate()
    owner, viewer = new_store("o"), new_store("v")
    pid = owner.add_person("Người Có Ảnh")
    sync_once(owner, key.keys(), url)
    vkeys = key.view_only().keys()
    result = sync_once(viewer, vkeys, url)
    assert result.applied > 0 and viewer.get_person(pid)["name"] == "Người Có Ảnh"
    assert prepare(viewer, vkeys, url).pending == [] and prepare(viewer, vkeys, url).token is None


def test_different_trees_do_not_mix_and_wrong_key_cannot_decrypt(relay):
    url = relay()
    k1, k2 = AccessKey.generate().keys(), AccessKey.generate().keys()
    a, b = new_store("a"), new_store("b")
    a.add_person("Họ Một")
    sync_once(a, k1, url)
    assert sync_once(b, k2, url).pulled == 0 and b.snapshot().persons == {}
    # kẻ biết tree_id nhưng không có enc_key: kéo được khối nhưng không giải mã được
    from dataclasses import replace
    spy = replace(k2, tree_id=k1.tree_id)
    c = new_store("c")
    r = sync_once(c, spy, url)
    assert r.pulled > 0 and r.applied == 0 and r.rejected == r.pulled and c.snapshot().persons == {}


def test_forged_blob_from_server_is_ignored(relay):
    url = relay()
    keys = AccessKey.generate().keys()
    a, b = new_store("a"), new_store("b")
    a.add_person("Thật")
    sync_once(a, keys, url)
    raw(f"{url}/v1/trees/{keys.tree_id}/ops", "POST", {"ops": [["fake", blob(60)]]}, keys.write_token.hex())
    r = sync_once(b, keys, url)
    assert r.rejected == 1 and len(b.snapshot().persons) == 1


def test_photo_travels_through_the_server(relay):
    url = relay()
    keys = AccessKey.generate().keys()
    a, b = new_store("a"), new_store("b")
    pid = a.add_person("Có Ảnh")
    photo = base64.b64encode(b"\xff\xd8" + bytes(range(256)) * 60).decode()      # ~20KB
    a.update_person(pid, photo=photo)
    sync_once(a, keys, url)
    sync_once(b, keys, url)
    assert b.get_person(pid)["photo"] == photo


def test_changing_server_resends_everything(relay):
    url1, url2 = relay(), relay()
    keys = AccessKey.generate().keys()
    a, c = new_store("a"), new_store("c")
    a.add_person("Một Hai")
    sync_once(a, keys, url1)
    a.reset_sync()
    assert sync_once(a, keys, url2).pushed > 0
    assert sync_once(c, keys, url2).applied > 0


def test_errors_are_reported_as_syncerror(relay):
    keys = AccessKey.generate().keys()
    a = new_store("a")
    a.add_person("X Y")
    with pytest.raises(SyncError, match="kết nối"):
        sync_once(a, keys, "http://127.0.0.1:9", HttpClient("http://127.0.0.1:9", timeout=2))
    url = relay()
    other = AccessKey.generate()
    sync_once(a, keys, url)
    impostor = TreeStore(node_id="z", clock=FakeClock())
    impostor.add_person("Giả")
    from dataclasses import replace
    forged = replace(other.keys(), tree_id=keys.tree_id)          # biết tree_id nhưng sai write_token
    with pytest.raises(SyncError, match="quyền ghi"):
        sync_once(impostor, forged, url)


def test_url_helpers():
    assert normalize_url("may-chu.vn/") == "https://may-chu.vn"
    assert normalize_url(" http://localhost:8787/ ") == "http://localhost:8787"
    for bad in ("", "ftp://x.y", "https://"):
        with pytest.raises(SyncError):
            normalize_url(bad)
    assert is_insecure("http://may-chu.vn") and not is_insecure("https://may-chu.vn") and not is_insecure("http://localhost:8787")
