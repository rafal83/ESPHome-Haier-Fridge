import pytest
from haier_capture.io import validate
from haier_capture.frames import extract
from haier_capture.analysis import analyze


def record(**kwargs):
    data = bytes.fromhex("AA 00 09 06 0C 23 00 00 02 00 00 00 00 00 00 04 80 00 00 6E")
    return dict(v=1, kind="pulse_frame", session="test", channel=0, tap="CN3.D-TX", seq=1,
                start_us=1000, t_us=360000, hex=data.hex(), structure_ok=True,
                checksum_ok=True, **kwargs)


def test_pulse_boundaries_are_not_uart_estimates():
    r = validate(record())
    for mode in ("gap", "reference", "haier_wifi"):
        frames = extract([r], mode=mode)
        assert len(frames) == 1
        assert (frames[0].start_us, frames[0].end_us) == (1000, 360000)
        assert frames[0].boundary == "CN3_pulse_sync"
    assert analyze([r])["pulse_frames"]["total"] == 1
    assert analyze([r], focus="CN3")["frame_count"] == 1
    assert analyze([r])["startup"]["observations"][0]["bytes"] == 20
    assert not analyze([r])["startup"]["wifi_frames"]
    assert not analyze([r])["pulse_fields"]  # Never infer the appliance from transport alone.
    r["profile"] = "hcr3818enpt-cn3"
    assert analyze([r])["pulse_fields"][0]["fields"]["fridge_setpoint_c"] == 5
    r["hex"] = r["hex"][:-2] + "00"
    assert not analyze([r])["pulse_fields"][0]["fields"]  # Recompute checksum on PC.


def test_invalid_structure_remains_in_capture_but_is_not_a_frame():
    r = record()
    r["structure_ok"] = False
    assert validate(r) is r
    assert not extract([r])
    r["structure_ok"] = True
    r["checksum_ok"] = False
    assert len(extract([r])) == 1  # Bad checksums stay available for analysis.


@pytest.mark.parametrize("field,value", [("channel", 2), ("hex", "00"), ("start_us", 400000),
                                       ("structure_ok", 1), ("checksum_ok", None)])
def test_invalid_transport_records(field, value):
    r = record()
    r[field] = value
    with pytest.raises(ValueError):
        validate(r)
