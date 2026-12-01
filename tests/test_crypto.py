import pytest

from giapha.core import Op, Stamp
from giapha.crypto import (
    AccessKey,
    DecryptionError,
    KeyFormatError,
    SealedOp,
    open_op,
    seal_op,
)


def sample_op(value="Nguyễn Văn Tám") -> Op:
    return Op("op-1", Stamp(1_700_000_000_000, 0, "n1").encode(), "person.set",
              {"person_id": "p1", "field": "name", "value": value})


def test_key_string_roundtrip_and_format():
    key = AccessKey.generate()
    text = key.encode()
    assert text[0] == "K"
    assert AccessKey.decode(text) == key
    assert AccessKey.decode(text.lower().replace("-", " ")) == key


def test_confusable_characters_are_normalized():
    key = AccessKey("K", bytes(32))
    text = key.encode().lower().replace("0", "o").replace("1", "l")
    assert AccessKey.decode(text) == key


def test_typo_is_detected():
    text = AccessKey.generate().encode()
    index = 8
    swapped = "A" if text[index] != "A" else "B"
    with pytest.raises(KeyFormatError):
        AccessKey.decode(text[:index] + swapped + text[index + 1:])


@pytest.mark.parametrize("bad", ["", "K-ABC", "X" + "0" * 56])
def test_garbage_key_rejected(bad):
    with pytest.raises(KeyFormatError):
        AccessKey.decode(bad)


def test_independent_trees_have_independent_keys():
    a, b = AccessKey.generate().keys(), AccessKey.generate().keys()
    assert a.tree_id != b.tree_id
    assert a.enc_key != b.enc_key


def test_view_key_reads_but_cannot_write():
    full = AccessKey.generate()
    view = full.view_only()
    assert view.kind == "V"
    full_keys, view_keys = full.keys(), view.keys()
    assert view_keys.tree_id == full_keys.tree_id
    assert view_keys.enc_key == full_keys.enc_key
    assert full_keys.can_write and not view_keys.can_write
    assert full_keys.write_verifier and view_keys.write_verifier is None
    assert AccessKey.decode(view.encode()) == view
    with pytest.raises(KeyFormatError):
        view.view_only()


def test_seal_open_roundtrip_and_blob_hides_content():
    keys = AccessKey.generate().keys()
    op = sample_op()
    sealed = seal_op(keys, op)
    assert sealed.op_id == op.op_id
    assert "Tám".encode() not in sealed.blob and b"person.set" not in sealed.blob
    assert open_op(keys, sealed) == op


def test_view_key_can_open_ops():
    full = AccessKey.generate()
    sealed = seal_op(full.keys(), sample_op())
    assert open_op(full.view_only().keys(), sealed) == sample_op()


def test_same_op_encrypts_differently_each_time():
    keys = AccessKey.generate().keys()
    assert seal_op(keys, sample_op()).blob != seal_op(keys, sample_op()).blob


def test_wrong_key_fails():
    sealed = seal_op(AccessKey.generate().keys(), sample_op())
    with pytest.raises(DecryptionError):
        open_op(AccessKey.generate().keys(), sealed)


def test_tampered_blob_fails():
    keys = AccessKey.generate().keys()
    sealed = seal_op(keys, sample_op())
    blob = bytearray(sealed.blob)
    blob[-1] ^= 1
    with pytest.raises(DecryptionError):
        open_op(keys, SealedOp(sealed.op_id, bytes(blob)))


def test_op_id_is_bound_to_ciphertext():
    keys = AccessKey.generate().keys()
    sealed = seal_op(keys, sample_op())
    with pytest.raises(DecryptionError):
        open_op(keys, SealedOp("op-khac", sealed.blob))


def test_truncated_or_wrong_version_blob_fails():
    keys = AccessKey.generate().keys()
    sealed = seal_op(keys, sample_op())
    with pytest.raises(DecryptionError):
        open_op(keys, SealedOp(sealed.op_id, sealed.blob[:10]))
    with pytest.raises(DecryptionError):
        open_op(keys, SealedOp(sealed.op_id, b"\x09" + sealed.blob[1:]))
