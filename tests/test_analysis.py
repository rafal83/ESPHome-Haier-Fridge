from copy import deepcopy
from haier_capture.analysis import analyze, markdown
from haier_capture.demo import demo_records, reference_frame
from haier_capture.frames import extract
from haier_capture.reference import compare
from haier_capture.checksums import modbus


def raw(data, seq=0, t=100000, **extra):
    return dict(v=1, kind="raw", session="test", channel=0, seq=seq, t_us=t, generation=1,
                baud=9600, timeout=0, hex=data.hex(), **extra)


def test_demo_multiple_protocols_and_event():
    report = analyze(demo_records())
    assert report["frame_count"] == 24
    assert len(report["groups"]) == 2
    a = next(g for g in report["groups"] if g["channel"] == 0)
    b = next(g for g in report["groups"] if g["channel"] == 1)
    assert 18 in a["variables"]
    assert any(h["algorithm"] == "CRC16-MODBUS" and h["start"] == 1 for h in a["checksums"])
    assert any(h["algorithm"] == "SUM8" and h["start"] == 0 for h in b["checksums"])
    assert any(f["kind"] == "counter?" and f["offset"] == 11 for f in a["fields"])
    changes = report["events"][0]["groups"][0]["changes"]
    assert any(c["offset"] == 18 and c["xor_of_modes"] == 4 for c in changes)
    text = markdown(report)
    assert "non validee Haier" in text and "Checksums candidats" in text


def test_split_concat_noise_bad_crc_unknown_addresses():
    f = reference_frame()
    bad = bytearray(f)
    bad[1] = 0x91  # Unknown destination remains visible, CRC deliberately bad.
    stream = b"\xa5\x00\xff\x22" + f + bytes(bad) + f
    records = [raw(stream[i:i+7], i//7, 100000+i*2000) for i in range(0, len(stream), 7)]
    frames = extract(records, "reference")
    assert [r.data for r in frames] == [f, bytes(bad), f]
    assert compare(bad)["shape"] and not compare(bad)["crc_ok"]
    assert compare(f)["hypotheses"]["freezer_setpoint"] == -18


def test_generation_loss_and_error_do_not_stitch_frames():
    f = reference_frame()
    for boundary in ("generation", "loss", "error", "network_loss"):
        a = raw(f[:10], 0)
        b = raw(f[10:], 1, 101000)
        records = [a, b]
        if boundary == "generation":
            b["generation"] = 2
        elif boundary == "loss":
            b["capture_dropped"] = 1
        elif boundary == "error":
            records.insert(1, dict(v=1, kind="error", session="test", channel=0, t_us=100500))
        else:
            b["seq"] = 3
        assert extract(records, "reference") == []
        assert len(extract(records)) == 2


def test_timeout_gap_delimiter_and_bounded_stream():
    a = raw(b"123", 0, 10000)
    b = raw(b"456", 1, 11000)
    b["timeout"] = 1
    assert [f.data for f in extract([a, b])] == [b"123456"]
    b["t_us"] = 50000
    assert [f.data for f in extract([a, b])] == [b"123", b"456"]
    frames = extract([raw(b"A\r\nB\r\n")], "delimiter", delimiter=b"\r\n")
    assert [f.data for f in frames] == [b"A\r\n", b"B\r\n"]
    frames = extract([raw(b"x"*10000)], max_frame=256)
    assert b"".join(f.data for f in frames) == b"x"*10000
    assert max(len(f.data) for f in frames) <= 256


def test_duplicates_reboots_scan_and_sequence_reordering():
    records = demo_records()
    records.append(deepcopy(records[1]))
    second = deepcopy(records[1])
    second["session"] = "reboot"
    records.append(second)
    records.append(dict(v=1, kind="scan", session="synthetic", channel=0, t_us=99, score=-100, bytes=0))
    report = analyze(records)
    assert report["frame_count"] == 25
    assert report["integrity"]["duplicate_records"] == 1
    assert report["integrity"]["sessions"]["synthetic"]["missing_between"] == 0
    assert report["scan"][0]["score"] == -100
    # Global sequence IDs may arrive slightly out of order from two RX tasks.
    reordered = [raw(b"a", 1), raw(b"b", 0, t=101000)]
    assert len(extract(reordered)) == 1


def test_unfinished_fragment_cannot_support_field_mapping():
    records = [raw(bytes([i, 1, 2]), i, 10000+i*100000) for i in range(8)]
    report = analyze(records, prefix=0)
    assert report["groups"][0]["boundaries"]["end_of_capture"] == 1
    assert report["raw_bytes"] == 24


def test_short_reference_frames_and_timestamps_within_chunk():
    short = b"\xa5\xfc\x06\xff\x03\x5a"
    assert compare(short)["shape"] and not compare(short)["crc_ok"]
    frames = extract([raw(short + short, 0, 100000)], "reference")
    assert len(frames) == 2
    assert frames[0].end_us <= frames[1].start_us < frames[1].end_us
    no_payload = bytearray([0xA5, 8, 8, 0xFF, 3, 0, 0, 0x5A])
    no_payload[-3:-1] = modbus(no_payload[1:-3]).to_bytes(2, "little")
    assert compare(no_payload)["crc_ok"] and not compare(no_payload)["hypotheses"]


def test_final_fifo_timeout_does_not_create_false_gap():
    # 64 bytes triggered a FIFO event; 16 contiguous bytes triggered a later
    # timeout. The later observation includes idle wait, not a wire gap.
    a = raw(b"a"*64, 0, 100000)
    duration = 16*10*1000000//9600
    b = raw(b"b"*16, 1, 100000+duration+5834, rx_idle_us=5834)
    b["timeout"] = 1
    frames = extract([a, b])
    assert len(frames) == 1 and frames[0].data == b"a"*64+b"b"*16
    assert frames[0].end_us == 100000+duration
