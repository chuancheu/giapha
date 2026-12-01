import pytest

from giapha.core import keyshare as ks
from giapha.crypto.keys import AccessKey


def flow(access, now=1_000_000):
    pending = ks.new_request("Cô Ba (Đà Nẵng)", now=now)
    req = ks.decode_request(pending.code)
    code, sas_owner = ks.make_grant(req, access, "Họ Phan", now=now + 60)
    grant, used = ks.open_grant(code, [pending], now=now + 120)
    return pending, req, code, sas_owner, grant, used


def test_full_flow_edit_key_roundtrip():
    key = AccessKey.generate()
    pending, req, code, sas_owner, grant, used = flow(key)
    assert req.name == "Cô Ba (Đà Nẵng)" and req.fingerprint == pending.fingerprint
    assert grant.access == key and grant.access.kind == "K"
    assert grant.title == "Họ Phan" and used == pending
    assert grant.confirmation == sas_owner and len(sas_owner) == 7


def test_view_only_grant_contains_no_write_key():
    key = AccessKey.generate()
    _p, _r, code, _s, grant, _u = flow(key.view_only())
    assert grant.access.kind == "V" and not grant.access.keys().can_write
    assert key.encode().replace("-", "") not in code.replace("-", "")


def test_codes_do_not_contain_the_key_in_clear():
    key = AccessKey.generate()
    _p, _r, code, *_ = flow(key)
    raw = key.encode().replace("-", "")
    assert raw[1:20] not in code.replace("-", "")


def test_codes_are_forgiving_about_spacing_case_and_lookalikes():
    pending = ks.new_request("An", now=5)
    mangled = pending.code.lower().replace("-", "  ").replace("0", "o")
    assert ks.decode_request(mangled).public == pending.public


def test_typo_and_truncation_detected():
    pending = ks.new_request("An", now=5)
    code = pending.code
    bad = code[:10] + ("A" if code[10] != "A" else "B") + code[11:]
    with pytest.raises(ks.KeyShareError):
        ks.decode_request(bad)
    with pytest.raises(ks.KeyShareError):
        ks.decode_request(code[:20])
    with pytest.raises(ks.KeyShareError):
        ks.decode_request("")


def test_wrong_kind_gives_clear_message():
    key = AccessKey.generate()
    pending, _r, code, *_ = flow(key)
    with pytest.raises(ks.KeyShareError, match="mã xin key"):
        ks.open_grant(pending.code, [pending])
    with pytest.raises(ks.KeyShareError, match="mã cấp key"):
        ks.decode_request(code)


def test_other_machine_cannot_open_the_grant():
    key = AccessKey.generate()
    _p, _r, code, *_ = flow(key)
    stranger = ks.new_request("Kẻ lạ", now=1_000_000)
    with pytest.raises(ks.KeyShareError, match="không dành cho"):
        ks.open_grant(code, [stranger])
    with pytest.raises(ks.KeyShareError):
        ks.open_grant(code, [])


def test_tampered_grant_rejected():
    key = AccessKey.generate()
    pending, _r, code, *_ = flow(key)
    body = code.replace("-", "")
    i = len(body) // 2
    flipped = body[:i] + ("A" if body[i] != "A" else "B") + body[i + 1:]
    with pytest.raises(ks.KeyShareError):
        ks.open_grant(flipped, [pending])


def test_forged_grant_with_swapped_owner_key_gives_different_confirmation_code():
    """Kẻ đứng giữa biết khóa công khai của người xin vẫn tạo được mã hợp lệ, nhưng mã xác nhận phải khác."""
    real = AccessKey.generate()
    pending = ks.new_request("An", now=10)
    req = ks.decode_request(pending.code)
    code_real, sas_real = ks.make_grant(req, real, "Thật", now=20)
    code_fake, sas_fake = ks.make_grant(req, AccessKey.generate(), "Giả", now=20)
    assert sas_real != sas_fake
    g_fake, _ = ks.open_grant(code_fake, [pending], now=30)
    assert g_fake.confirmation == sas_fake != sas_real


def test_expiry_and_stale_request_flag():
    key = AccessKey.generate()
    pending = ks.new_request("An", now=0)
    req = ks.decode_request(pending.code)
    assert not req.is_stale(now=ks.REQUEST_MAX_AGE) and req.is_stale(now=ks.REQUEST_MAX_AGE + 1)
    code, _ = ks.make_grant(req, key, "t", now=0)
    with pytest.raises(ks.KeyShareError, match="quá hạn"):
        ks.open_grant(code, [pending], now=ks.GRANT_MAX_AGE + 1)
    ks.open_grant(code, [pending], now=ks.GRANT_MAX_AGE)


def test_name_rules_and_pending_roundtrip():
    with pytest.raises(ks.KeyShareError):
        ks.new_request("   ")
    long = ks.new_request("Ư" * 100, now=1)
    assert len(long.name.encode("utf-8")) <= ks.MAX_NAME_BYTES
    assert ks.decode_request(long.code).name == long.name
    again = ks.PendingRequest.from_dict(long.to_dict())
    assert again == long and again.code == long.code
    for bad in ({}, {"private": "xx", "name": "a", "created": 1}, {"private": "AAAA", "name": "a", "created": 1}):
        with pytest.raises(ks.KeyShareError):
            ks.PendingRequest.from_dict(bad)


def test_long_title_is_cut_not_fatal():
    key = AccessKey.generate()
    pending = ks.new_request("An", now=1)
    code, _ = ks.make_grant(ks.decode_request(pending.code), key, "Ê" * 200, now=2)
    grant, _ = ks.open_grant(code, [pending], now=3)
    assert 0 < len(grant.title.encode("utf-8")) <= ks.MAX_TITLE_BYTES


def test_fingerprint_format_and_stability():
    p = ks.new_request("An", now=1)
    fp = p.fingerprint
    assert len(fp) == 11 and fp[5] == "-" and fp == ks.fingerprint(p.public)
    assert ks.fingerprint(ks.new_request("An", now=1).public) != fp
