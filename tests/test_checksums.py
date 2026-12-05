from haier_capture.checksums import ALGORITHMS, ccitt, crc8, modbus, search, sum8, xor8
from haier_capture.demo import reference_frame


def test_published_crc_check_vectors():
    p = b"123456789"
    assert modbus(p) == 0x4B37
    assert ccitt(p) == 0x29B1
    assert ccitt(p, 0) == 0x31C3
    assert crc8(p) == 0xF4
    assert crc8(p, 0x8C, reflected=True) == 0xA1
    assert ALGORITHMS["CRC8-SAE-J1850"][1](p) == 0x4B
    assert sum8(p) == 0xDD
    assert xor8(p) == 0x31


def test_search_reference_range_diversity_and_duplicates():
    frames = [reference_frame(sequence=i) for i in range(8)]
    found = search(frames)
    assert any(h["algorithm"] == "CRC16-MODBUS" and h["start"] == 1 and h["trailer"] == 1
               and h["endian"] == "little" and h["matches"] == 8 for h in found)
    assert search([frames[0]] * 100) == []
    bad = [f[:-3] + b"\x00\x00\x5a" for f in frames]
    assert not any(h["algorithm"] == "CRC16-MODBUS" and h["start"] == 1 and h["trailer"] == 1 for h in search(bad))


def test_other_checksums_big_endian_and_custom_start():
    for name in ("XOR", "SUM8", "CRC8-ATM", "CRC16-CCITT-FALSE"):
        width, fn = ALGORITHMS[name]
        frames = []
        for i in range(8):
            p = bytes([0x42, i, 0x17, i * 2])
            frames.append(b"\xa1\xa2\xa3" + p + fn(p).to_bytes(width, "big") + b"\x55\x77")
        assert any(h["algorithm"] == name and h["start"] == 3 and h["trailer"] == 2
                   and (width == 1 or h["endian"] == "big") for h in search(frames))
