import csv
import json
import pytest
from haier_capture.edges import export_edges, split_edges
from haier_capture.io import validate
from haier_capture.pulses import load_runs, decode_runs
from haier_capture.analysis import analyze


def block(index=0, start=1000, generation=1, lost=0, seq=1):
    return dict(v=1, kind="pulse_edges", session="test", channel=1, tap="CN3.D-RX", seq=seq,
                generation=generation, first_edge_index=index, start_us=start, t_us=start+2000,
                capture_dropped=lost, offsets_us=[0, 1000, 2000], levels="101")


def test_continuity_and_explicit_gaps():
    a = block()
    b = block(3, 4000, seq=2)
    assert len(split_edges([a, b, a])) == 1  # Same-sequence replay deduplicated.
    for modified, reason in [({"generation": 2}, "capture_restart"),
                             ({"capture_dropped": 1}, "ISR_queue_loss"),
                             ({"first_edge_index": 4}, "missing_edge_indices"),
                             ({"start_us": 500, "t_us": 2500}, "time_reversal")]:
        altered = dict(b, **modified)
        parts = split_edges([a, altered])
        assert len(parts) == 2 and parts[1]["reason"] == reason
    result = analyze([a, b], focus="CN3")
    assert result["pulse_edge_capture"]["sampled_events"] == 6
    assert result["startup"]["observations"][0]["conclusion"] == "electrical_edges_observed_undecoded"
    assert "aucune estimation UART" in result["warnings"][1]


@pytest.mark.parametrize("field,value", [("offsets_us", []), ("offsets_us", [1, 1000, 2000]),
    ("offsets_us", [0, 2000, 1000]), ("offsets_us", [0, True, 2000]),
    ("levels", "1?1"), ("levels", "10"), ("first_edge_index", -1),
    ("generation", None), ("t_us", 4000), ("channel", 2)])
def test_invalid_edge_records(field, value):
    with pytest.raises(ValueError):
        validate(dict(block(), **{field: value}))


def test_unrecognized_18_byte_frames_roundtrip_without_fixed_20_byte_assumption(tmp_path):
    events = []
    t = 0
    def run(level, width):
        nonlocal t
        if not events or level != events[-1][1]:
            events.append((t, level))
        t += width
    payload = bytes([0x99] * 17 + [(0x99 * 17) & 255])
    for _ in range(2):
        run(0, 1000); run(1, 5000)
        for byte in payload:
            for bit in range(7, -1, -1):
                run(0, 1000); run(1, 3000 if byte & (1 << bit) else 1000)
        run(0, 1000); run(1, 1000)
    run(0, 1000); run(1, 5000); run(0, 1000); run(1, 1000); run(0, 1000)
    records = []
    for i in range(0, len(events), 32):
        ee = events[i:i+32]
        records.append(dict(v=1, kind="pulse_edges", session="test", seq=len(records)+1,
            channel=1, generation=1, first_edge_index=i, capture_dropped=0,
            start_us=ee[0][0], t_us=ee[-1][0], offsets_us=[t-ee[0][0] for t,v in ee],
            levels="".join(str(v) for t,v in ee)))
    manifest = export_edges(records, tmp_path / "parts")
    assert len(manifest["parts"]) == 1
    part = manifest["parts"][0]
    assert part["dummy_channel"] == 0 and part["sampled_events"] == len(events)
    runs, _, _ = load_runs(tmp_path / "parts" / part["csv"])
    frames = decode_runs(runs[1], data_bits=144)["frames"]
    assert len(frames) == 2
    assert all(f["checksum_ok"] and f["structure_ok"] and f["dec"] == list(payload) for f in frames)
    assert not decode_runs(runs[0])["frames"]
    assert not decode_runs(runs[1])["frames"]  # Fixed 20-byte decoder cannot decode these frames.
    with pytest.raises(FileExistsError):
        export_edges(records, tmp_path / "parts")


def test_raw_glitches_and_duplicate_levels_are_not_filtered(tmp_path):
    r = dict(block(), offsets_us=[0, 2, 2000], levels="110")
    result = export_edges([r], tmp_path / "raw")
    with (tmp_path / "raw" / result["parts"][0]["csv"]).open(newline="") as file:
        rows = list(csv.DictReader(file))
    assert [row["Channel 1"] for row in rows] == ["1", "1", "0"]
    assert rows[1]["Time [s]"] == "0.000002"


def test_no_capture_creates_no_export_directory(tmp_path):
    with pytest.raises(ValueError):
        export_edges([], tmp_path / "absent")
    assert not (tmp_path / "absent").exists()
