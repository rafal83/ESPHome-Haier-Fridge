"""Explicit checksum variants and range search; a match is only a hypothesis."""
from functools import reduce
from operator import xor


def xor8(data):
    return reduce(xor, data, 0)


def sum8(data):
    return sum(data) & 255


def crc8(data, poly=0x07, init=0, reflected=False):
    c = init
    for b in data:
        c ^= b
        for _ in range(8):
            if reflected:
                c = (c >> 1) ^ (poly if c & 1 else 0)
            else:
                c = ((c << 1) ^ (poly if c & 0x80 else 0)) & 255
    return c


def modbus(data):
    c = 0xFFFF
    for b in data:
        c ^= b
        for _ in range(8):
            c = (c >> 1) ^ (0xA001 if c & 1 else 0)
    return c


def ccitt(data, init=0xFFFF):
    c = init
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ (0x1021 if c & 0x8000 else 0)) & 0xFFFF
    return c


ALGORITHMS = {
    "XOR": (1, xor8), "SUM8": (1, sum8),
    "SUM8-negative": (1, lambda d: -sum(d) & 255),
    "SUM8-complement": (1, lambda d: ~sum(d) & 255),
    "CRC8-ATM": (1, crc8),
    "CRC8-MAXIM": (1, lambda d: crc8(d, 0x8C, reflected=True)),
    "CRC8-SAE-J1850": (1, lambda d: crc8(d, 0x1D, 255) ^ 255),
    "CRC16-MODBUS": (2, modbus),
    "CRC16-CCITT-FALSE": (2, ccitt),
    "CRC16-XMODEM": (2, lambda d: ccitt(d, 0)),
}


def search(frames, max_start=8, max_trailer=4, min_matches=3, min_rate=0.95):
    """Search covered [start:position], with checksum before 0..N trailer bytes.

    Evaluate unique frames to prevent periodic duplicates inflating evidence.
    Exhaustive range within limits; report limits rather than implying all CRCs.
    """
    frames = list(dict.fromkeys(bytes(f) for f in frames))
    if not frames:
        return []
    shortest = min(map(len, frames))
    hits = []
    for name, (width, fn) in ALGORITHMS.items():
        for trailer in range(min(max_trailer + 1, shortest - width)):
            for start in range(min(max_start + 1, shortest - width - trailer)):
                for endian in (["little", "big"] if width == 2 else ["little"]):
                    matches = 0
                    payloads = set()
                    for f in frames:
                        position = len(f) - trailer - width
                        payload = f[start:position]
                        if fn(payload) == int.from_bytes(f[position:position + width], endian):
                            matches += 1
                            payloads.add(payload)
                    if matches >= min_matches and matches / len(frames) >= min_rate and len(payloads) >= 2:
                        hits.append(dict(algorithm=name, start=start, position_from_end=trailer + width,
                                         trailer=trailer, width=width, endian=endian, matches=matches,
                                         tested_unique=len(frames), payload_diversity=len(payloads),
                                         rate=matches / len(frames)))
    return sorted(hits, key=lambda x: (-x["rate"], -x["matches"], x["start"], x["trailer"]))
