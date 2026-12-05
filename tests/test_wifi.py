
import pytest
from haier_capture.wifi import arc, compare, probe
from haier_capture.frames import extract
from haier_capture.analysis import analyze
from haier_capture.io import load, write
from haier_capture.cli import main


VERSION = bytes.fromhex("ff ff 0a 00 00 00 00 00 00 61 00 07 72")
DEVICE_ID = bytes.fromhex("ff ff 08 40 00 00 00 00 00 70 b8 86 41")


def wire_fixture(type_, payload=b"", crc=True):
    # Test-only builder; never installed as an on-wire command generator.
    body = bytes([8+len(payload), 0x40 if crc else 0]) + bytes(5) + bytes([type_]) + payload
    checksum = (sum(body)+body.count(255)*0x55) & 255
    logical = body + bytes([checksum]) + (arc(body).to_bytes(2, "big") if crc else b"")
    return b"\xff\xff" + logical.replace(b"\xff", b"\xff\x55")


def record(hex_, seq=0, channel=0, time=1000000, **extra):
    return dict(v=1, session="cn9-test", kind="raw", channel=channel, uart=(1, 2, 0)[channel], seq=seq,
                t_us=time, generation=1, baud=9600, bits=8, parity=0, stop=1, inverted=0,
                timeout=1, hex=hex_.hex(), tap=("CN9.W-TX", "CN9.W-RX", "CN4.BUS")[channel], **extra)


def test_arc_and_external_known_vectors():
    assert arc(b"123456789") == 0xBB3D
    assert compare(VERSION)["valid"] and not compare(VERSION)["crc_present"]
    assert compare(DEVICE_ID)["crc_ok"]
    assert compare(DEVICE_ID)["type"] == 0x70
    assert not compare(DEVICE_ID[:-1] + b"\x40")["valid"]


def test_stuffing_checksum_includes_55_and_crc_is_logical():
    f = wire_fixture(0x62, b"\xff\x00\xff\x55\x12")
    info = compare(f)
    assert info["valid"] and info["crc_ok"] and not info["plain_sum8_ok"]
    assert info["payload_hex"] == "ff00ff5512"
    assert probe(f)[0] == "complete"
    assert compare(f + f)["shape"] is False
    assert probe(b"\xff\xff\x07\x00")[0] == "length"


def test_fragmentation_noise_resync_three_channels_and_capture_replay(tmp_path):
    stream = b"\xaa\xff\xff\x0a\x00\x00" + VERSION + DEVICE_ID
    records = [record(stream[i:i+3], i//3, 2, time=1_000_000+i*20000) for i in range(0, len(stream), 3)]
    frames = extract(records, "haier_wifi")
    assert [f.data for f in frames] == [VERSION, DEVICE_ID]
    assert all(f.channel == 2 for f in frames)
    path = tmp_path / "three.jsonl"
    write(path, records)
    assert len(load(path)) == len(records)
    # A reconnect replays the startup archive. Deduplication must preserve
    # acquisition order and avoid reporting the same initialization twice.
    replayed = [dict(r, boot_replay=True) for r in records] + list(reversed(records))
    report = analyze(replayed, mode="haier_wifi")
    assert report["frame_count"] == 2
    assert report["integrity"]["duplicate_records"] == len(records)


def test_no_stitch_across_generation_loss_or_uart_error():
    for boundary in ("generation", "capture_dropped", "error"):
        a = record(VERSION[:7], 0)
        b = record(VERSION[7:], 1, time=1001000)
        records = [a, b]
        if boundary == "error":
            records.insert(1, dict(v=1, kind="error", session="cn9-test", channel=0, t_us=1000500))
        else:
            b[boundary] = 2
        assert extract(records, "haier_wifi") == []


def test_startup_anchor_pairs_silence_and_no_tx_confusion(tmp_path):
    hello = dict(v=1, kind="hello", session="cn9-test", channels=[
        dict(channel=i, uart=(1, 2, 0)[i], tap=tap) for i, tap in enumerate(("CN9.W-TX", "CN9.W-RX", "CN4.BUS"))])
    records = [hello, dict(v=1, kind="marker", session="cn9-test", channel=255, seq=0,
                           t_us=900000, label="fridge_power_on"),
               record(VERSION, 1, 0), record(wire_fixture(0x62, b"test"), 2, 1, time=1200000),
               dict(record(DEVICE_ID, 3, 0, time=1500000), kind="tx")]
    report = analyze(records)
    startup = report["startup"]
    assert startup["observations"][2]["conclusion"] == "silence_inconclusive_interface_state_unknown"
    assert startup["windows"][0]["anchor"]["kind"] == "physical_event_marker"
    assert startup["windows"][0]["candidate_initialization_frames"] == 2
    assert len(startup["candidate_pairs"]) == 1
    assert len(startup["emulation_tx"]) == 1
    assert len(startup["wifi_frames"]) == 2 # Own TX is never labelled appliance RX.
    path = tmp_path / "capture.jsonl"
    write(path, records)
    assert main(["analyze", str(path), "--mode", "haier_wifi", "--output", str(tmp_path / "cn9.md")]) == 0
    assert "silence_inconclusive" in (tmp_path / "cn9.md").read_text()


def test_first_rx_is_never_claimed_to_be_fridge_boot():
    report = analyze([record(VERSION)])
    assert report["startup"]["windows"][0]["anchor"]["kind"] == "first_observed_RX_NOT_power_on"


def test_synthetic_cn9_demo_command(tmp_path):
    path = tmp_path / "cn9.jsonl"
    assert main(["demo", str(path), "--cn9"]) == 0
    records = load(path)
    assert all(r["synthetic"] for r in records)
    result = analyze(records, mode="haier_wifi")
    assert result["frame_count"] == 4
    assert len(result["startup"]["candidate_pairs"]) == 2
    assert {o["channel"] for o in result["startup"]["observations"]} == {0, 1, 2}


def test_cn9_focus_keeps_interleaved_capture_integrity_and_fragmentation():
    a = dict(record(VERSION[:7], 0), timeout=0)
    witness = record(b"\x55", 1, 2, time=1000500)
    b = record(VERSION[7:], 2, time=1001000)
    result = analyze([a, witness, b], mode="haier_wifi", focus="CN9")
    assert result["frame_count"] == 1
    assert result["raw_bytes"] == len(VERSION)
    assert result["capture_raw_bytes"] == len(VERSION) + 1
    assert result["integrity"]["sessions"]["cn9-test"]["missing_between"] == 0
    assert {o["channel"] for o in result["startup"]["observations"]} == {0}


def test_startup_unknown_byte_before_delayed_marker_and_silent_cn9_input():
    hello = dict(v=1, kind="hello", session="cn9-test", channels=[
        dict(channel=0, uart=1, tap="CN9.W-TX"), dict(channel=1, uart=2, tap="CN9.W-RX")])
    raw = record(b"\x55", 0, time=1000000)
    del raw["tap"]  # Older records may rely on the hello for connector metadata.
    marker = dict(v=1, kind="marker", session="cn9-test", seq=1, t_us=2000000, label="fridge_power_on")
    result = analyze([hello, raw, marker], focus="CN9")
    window = result["startup"]["windows"][0]
    assert window["candidate_initialization_frames"] == 0
    sample = window["activity"][0]["samples"][0]
    assert sample["hex"] == "55" and sample["dec"] == [85] and sample["ascii"] == "U"
    assert sample["protocol_hint"] == "unclassified" and sample["relative_marker_us"] < 0
    assert window["activity"][1]["burst_count"] == 0
    assert result["startup"]["observations"][1]["conclusion"] == "silence_inconclusive_interface_state_unknown"
    tight = analyze([hello, raw, marker], focus="CN9", startup_before_us=0)
    assert tight["startup"]["windows"][0]["activity"][0]["burst_count"] == 0


def test_focus_missing_labels_does_not_claim_cn9_silence():
    result = analyze([record(VERSION, channel=2)], focus="CN9")
    assert result["frame_count"] == 0 and result["raw_bytes"] == 0
    assert result["startup"]["observations"] == []
    assert "not evidence of silence" in result["focus"]["note"]


def test_focus_cli_preserves_source_and_excludes_witness(tmp_path):
    path = tmp_path / "cn9.jsonl"
    assert main(["demo", str(path), "--cn9"]) == 0
    original = path.read_bytes()
    output = tmp_path / "focused.md"
    assert main(["analyze", str(path), "--focus", "CN9", "--startup-before-seconds", "3",
                 "--output", str(output)]) == 0
    result = analyze(load(path), focus="CN9")
    assert {group["channel"] for group in result["groups"]} == {0, 1}
    assert result["capture_raw_bytes"] > result["raw_bytes"]
    assert "CN9" in output.read_text() and path.read_bytes() == original
    with pytest.raises(SystemExit) as exc:
        main(["analyze", str(path), "--startup-before-seconds", "-1"])
    assert exc.value.code == 2
