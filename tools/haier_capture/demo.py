"""Synthetic captures; these are NOT evidence of the Haier appliance protocol."""
from .checksums import modbus


def reference_frame(door=False, sequence=0):
    f = bytearray([0xA5, 0xFC, 28, 0xFF, 3] + [0] * 23)
    f[6], f[7], f[11], f[18] = 4, 6, sequence % 256, 4 if door else 0
    f[-3:-1] = modbus(f[1:-3]).to_bytes(2, "little")
    f[-1] = 0x5A
    return bytes(f)


def demo_records():
    records = [dict(v=1, kind="hello", session="synthetic", synthetic=True)]
    seq = 0
    for i in range(12):
        t = 1_000_000 + i * 1_000_000
        if i == 6:
            records.append(dict(v=1, kind="marker", session="synthetic", channel=255, seq=seq,
                                t_us=t-100_000, label="door_open_SYNTHETIC"))
            seq += 1
        for channel in (0, 1):
            f = reference_frame(i >= 6, i) if channel == 0 else bytes([0x42, 0x10, i, 20+i, (0x42+0x10+i+20+i) & 255])
            records.append(dict(v=1, kind="raw", session="synthetic", synthetic=True, channel=channel,
                                seq=seq, t_us=t+channel*100_000, generation=1, baud=9600, bits=8,
                                parity=0, stop=1, inverted=0, timeout=1, capture_dropped=0, hex=f.hex()))
            seq += 1
    return records


def cn9_demo_records():
    """Fictional CN9 exchange and CN3 witness; not a validated handshake."""
    session = "SYNTHETIC-CN9-NOT-APPLIANCE-EVIDENCE"
    taps = ("CN9.W-TX", "CN9.W-RX", "CN3.D-TX")
    records = [dict(v=1, kind="hello", session=session, synthetic=True, channels=[
        dict(channel=i, uart=(1, 2, 0)[i], tap=tap) for i, tap in enumerate(taps)]),
        dict(v=1, kind="marker", session=session, synthetic=True, channel=255, seq=0,
             t_us=1000000, label="fridge_power_on")]
    samples = [
        (0, 1100000, bytes.fromhex("ff ff 0a 00 00 00 00 00 00 61 00 07 72")),
        (1, 1250000, bytes.fromhex("ff ff 0a 00 00 00 00 00 00 62 00 07 73")),
        (0, 1300000, bytes.fromhex("ff ff 08 40 00 00 00 00 00 70 b8 86 41")),
        (1, 1450000, bytes.fromhex("ff ff 08 00 00 00 00 00 00 71 79")),
        (2, 1500000, reference_frame()),
    ]
    for seq, (channel, t, data) in enumerate(samples, 1):
        records.append(dict(v=1, kind="raw", session=session, synthetic=True, seq=seq,
                            t_us=t, channel=channel, uart=(1, 2, 0)[channel], tap=taps[channel],
                            generation=1, baud=9600, bits=8, parity=0, stop=1, inverted=0,
                            timeout=1, capture_dropped=0, hex=data.hex()))
    return records
