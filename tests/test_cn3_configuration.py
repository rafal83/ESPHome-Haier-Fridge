import pytest
pytest.importorskip("esphome")
from components.haier_cn3 import validate, cv


def pin(number, **mode):
    return dict(number=number, inverted=False, mode=dict(input=True, **mode))


def test_single_input_and_variant_independent_pin_policy():
    # GPIO32 is valid on classic ESP32; GPIO4 on C3/S3. ESPHome's pin schema
    # handles actual SoC capability checks before this component validator.
    for number in (4, 6, 32, 34):
        cfg = dict(d_tx_pin=pin(number), state_channel=0)
        assert validate(cfg) is cfg


def test_optional_second_input_and_state_source():
    assert validate(dict(d_tx_pin=pin(4), d_rx_pin=pin(5), state_channel=1, last_d_rx={}))
    for extra in (dict(state_channel=1), dict(last_d_rx={})):
        with pytest.raises(cv.Invalid):
            validate(dict(dict(d_tx_pin=pin(4), state_channel=0), **extra))
    with pytest.raises(cv.Invalid):
        validate(dict(d_tx_pin=pin(4), d_rx_pin=pin(4), state_channel=0))


@pytest.mark.parametrize("mode", [dict(output=True), dict(open_drain=True), dict(pullup=True), dict(pulldown=True)])
def test_receive_only_input(mode):
    with pytest.raises(cv.Invalid):
        validate(dict(d_tx_pin=pin(4, **mode), state_channel=0))
