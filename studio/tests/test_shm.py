import pytest
from pathlib import Path
from pracing_mr import shm

GOLDEN = Path(__file__).resolve().parents[2] / "tests_golden" / "shm_v2.bin"
GOLDEN_ARGS = dict(seq=4, flags=1, timestamp_us=1234567890123, angle_deg=-123.5,
                   delay_ms=42.5, visible_mask=0b101, actions=0b1000000001)


def test_size():
    assert shm.SIZE == 48  # v2: + actions (бутоните от Studio) и резерв


def test_pack_unpack_roundtrip():
    b = shm.pack(2, 1, 99, 12.25, 30.0, 7, gear=5)   # 26.12: gear е на мястото на резерва
    d = shm.unpack(b)
    assert d == dict(seq=2, flags=1, timestamp_us=99, angle_deg=12.25, delay_ms=30.0, visible_mask=7, actions=0, gear=5)
    assert shm.unpack(shm.pack(2, 1, 99, 0.0, 0.0, 7, actions=0xFFFFFFFF))["actions"] == 0xFFFFFFFF


def test_bad_magic_and_version_and_size():
    b = bytearray(shm.pack(0, 0, 0, 0, 0, 0))
    with pytest.raises(ValueError):
        shm.unpack(bytes(b[:10]))
    b[0] ^= 0xFF
    with pytest.raises(ValueError):
        shm.unpack(bytes(b))
    b2 = bytearray(shm.pack(0, 0, 0, 0, 0, 0))
    b2[4] = 9
    with pytest.raises(ValueError):
        shm.unpack(bytes(b2))


def test_shared_block_write_read():
    blk = shm.SharedBlock()
    blk.write(shm.FLAG_IN_CAR, 5, 45.0, 30.0, 3)
    d = blk.read()
    assert d["seq"] % 2 == 0 and d["angle_deg"] == 45.0 and d["visible_mask"] == 3
    blk.write(0, 6, -10.0, 30.0, 1)
    assert blk.read()["seq"] == d["seq"] + 2
    blk.close()


def test_golden_file_matches_python_encoder():
    """Същият файл се чете и от C++ теста (layer/tests). Ако оформлението
    се промени, регенерирай с `python studio/tests/test_shm.py --regen`."""
    expected = shm.pack(**GOLDEN_ARGS)
    assert GOLDEN.read_bytes() == expected


if __name__ == "__main__":
    import sys
    if "--regen" in sys.argv:
        GOLDEN.write_bytes(shm.pack(**GOLDEN_ARGS))
        print("written", GOLDEN)
