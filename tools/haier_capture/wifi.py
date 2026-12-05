"""Passive FF FF transport comparison, NOT a fridge protocol driver.

Wire conventions studied in paveldn/HaierProtocol (MIT, see notices).
No encoder or on-wire command is provided by this module.
"""

TYPE_HINTS = {
    0x01: "control_or_query_unclassified", 0x02: "status?", 0x03: "invalid?",
    0x04: "alarm?", 0x05: "ack?", 0x06: "report?",
    0x61: "version_request?", 0x62: "version_response?",
    0x70: "device_id_request?", 0x71: "device_id_response?",
    0x73: "alarm_query?", 0x74: "alarm_response?",
    0x7C: "configuration_query?", 0x7D: "configuration_response?",
    0xF0: "network_status_query?", 0xF1: "network_status_response?",
    0xF2: "start_wifi_configuration?", 0xF3: "wifi_configuration_response?",
    0xF7: "network_status_report?", 0xFC: "management_query?", 0xFD: "management_response?",
    0xFE: "wake_up?",
}
INIT_TYPES = {0x61, 0x62, 0x70, 0x71, 0x7C, 0x7D}
PAIR_TYPES = {0x61: 0x62, 0x70: 0x71, 0x7C: 0x7D, 0xF0: 0xF1, 0xFC: 0xFD}


def arc(data):
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc


def probe(wire):
    """Return status, encoded size, decoded bytes; bounded to length <=241.

    Every post-separator FF must be followed by 55, including CRC/checksum.
    No invalid-checksum frame is removed from the original capture.
    """
    if len(wire) < 2:
        return "incomplete", 0, None
    if wire[:2] != b"\xff\xff":
        return "separator", 0, None
    logical, pos, target = bytearray(b"\xff\xff"), 2, None
    while target is None or len(logical) < target:
        if pos >= len(wire):
            return "incomplete", 0, None
        value = wire[pos]
        pos += 1
        if value == 0xFF:
            if pos >= len(wire):
                return "incomplete", 0, None
            if wire[pos] != 0x55:
                return "escaping", 0, None
            pos += 1
        logical.append(value)
        if len(logical) == 3 and not 8 <= value <= 241:
            return "length", 0, None
        if len(logical) >= 4:
            target = logical[2] + 3 + (2 if logical[3] & 0x40 else 0)
    return "complete", pos, bytes(logical)


def compare(wire):
    status, used, f = probe(wire)
    if status != "complete" or used != len(wire):
        return dict(shape=False, reason=status if status != "complete" else "multiple_frames_or_trailer")
    checksum_pos = f[2] + 2
    covered = f[2:checksum_pos]
    plain = sum(covered) & 255
    stuffed = (sum(covered) + covered.count(0xFF)*0x55) & 255
    present = bool(f[3] & 0x40)
    crc_ok = arc(covered) == int.from_bytes(f[checksum_pos+1:checksum_pos+3], "big") if present else None
    valid = f[checksum_pos] == stuffed and (not present or crc_ok)
    payload = f[10:checksum_pos]
    return dict(shape=True, valid=valid, type=f[9], type_hint=TYPE_HINTS.get(f[9], "unknown"),
                logical_hex=f.hex(), payload_hex=payload.hex(), length=f[2], flags=f[3],
                reserved_hex=f[4:9].hex(), checksum_ok=f[checksum_pos] == stuffed,
                plain_sum8_ok=f[checksum_pos] == plain, crc_present=present, crc_ok=crc_ok,
                crc_algorithm="CRC16-ARC/init0/big-endian", family="Haier FF-FF transport hypothesis",
                application="hOn/SmartAir2 cannot be distinguished by transport alone; fridge mapping unknown",
                initialization_candidate=valid and f[9] in INIT_TYPES)
