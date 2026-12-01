import pytest

from giapha.core import HLC, ClockDriftError, Stamp

from conftest import FakeClock


def test_encode_decode_roundtrip():
    stamp = Stamp(1_700_000_000_123, 7, "abc123")
    assert Stamp.decode(stamp.encode()) == stamp


def test_encoded_order_matches_tuple_order():
    stamps = [Stamp(5, 0, "a"), Stamp(5, 1, "a"), Stamp(6, 0, "a"), Stamp(6, 0, "b")]
    assert sorted(s.encode() for s in stamps) == [s.encode() for s in stamps]


@pytest.mark.parametrize("bad", ["", "x", "1-2-3", "0000000000001-00001-", "0000000000001-0000a-n", "0000000000001-00001-a b"])
def test_decode_rejects_garbage(bad):
    with pytest.raises(ValueError):
        Stamp.decode(bad)


def test_node_must_be_alphanumeric():
    with pytest.raises(ValueError):
        HLC("a-b")


def test_tick_is_monotonic_even_if_clock_goes_backwards():
    clock = FakeClock(step=0)
    hlc = HLC("n1", clock=clock)
    first = hlc.tick()
    clock.now -= 10_000
    second = hlc.tick()
    assert second > first


def test_observe_pushes_local_ticks_past_remote():
    clock = FakeClock(step=0)
    hlc = HLC("n1", clock=clock)
    remote = Stamp(clock.now + 5_000, 3, "n2")
    hlc.observe(remote)
    assert hlc.tick() > remote


def test_far_future_stamp_is_rejected():
    clock = FakeClock(step=0)
    hlc = HLC("n1", clock=clock, max_drift_ms=1000)
    with pytest.raises(ClockDriftError):
        hlc.observe(Stamp(clock.now + 2_000, 0, "n2"))
    # Không làm hỏng trạng thái: vẫn tick bình thường theo đồng hồ máy.
    assert hlc.tick().wall <= clock.now + 1
