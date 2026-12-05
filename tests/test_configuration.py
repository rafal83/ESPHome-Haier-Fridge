from types import SimpleNamespace
import pytest

pytest.importorskip("esphome")

from components.haier_diag import validate_pins, EMULATION_SCHEMA, final_validate, fv, cv, esp32


@pytest.fixture(autouse=True)
def classic_esp32(monkeypatch):
    monkeypatch.setattr(esp32, "get_esp32_variant", lambda: "ESP32")


def config(emulation=None):
    return dict(rx_a=32, rx_b=33, rx_c=34, tap_a="CN9.W-TX", tap_b="CN3.D-TX", tap_c="CN4.BUS",
                emulation=EMULATION_SCHEMA(emulation or {}))


def step():
    return dict(tx_hex="aa bb", trigger_hex="01 02", validated=True, non_actuating=True,
                direction_verified=True, model="HCR3818ENPT", board="0061800967",
                capture_sha256="a"*64, reviewed_by="SYNTHETIC UNIT TEST", evidence="SYNTHETIC; not a fridge validation")


def test_empty_disabled_allowlist_is_default_and_no_tx_pin():
    c = validate_pins(config())
    assert not c["emulation"]["enabled"] and not c["emulation"]["steps"] and "tx_pin" not in c["emulation"]


def test_enabled_empty_or_unvalidated_emulation_is_rejected():
    for em in (dict(enabled=True), dict(steps=[dict(step(), validated=False)]),
               dict(steps=[dict(step(), direction_verified=False)]), dict(steps=[dict(step(), non_actuating=False)]),
               dict(steps=[dict(step(), model="air-conditioner")]), dict(steps=[dict(step(), capture_sha256="unknown")])):
        with pytest.raises(cv.Invalid):
            validate_pins(config(em))


def test_exact_reviewed_steps_require_cn9_and_separate_output_pin():
    em = dict(enabled=True, electrical_interface_validated=True, original_module_disconnected=True,
              tx_pin=25, steps=[step()])
    assert validate_pins(config(em))["emulation"]["enabled"]
    for changes in (dict(tx_pin=34), dict(tx_pin=33), dict(channel=1), dict(original_module_disconnected=False)):
        with pytest.raises(cv.Invalid):
            validate_pins(config(dict(em, **changes)))
    with pytest.raises(cv.Invalid):
        validate_pins(config(dict(steps=[step(), dict(step(), trigger_hex="")])))


def test_uart0_rejects_serial_logger_console_or_other_uart(monkeypatch):
    full = dict(logger=dict(baud_rate=0), esp32=dict(framework=dict(sdkconfig_options={"CONFIG_ESP_CONSOLE_NONE": "y"})))
    monkeypatch.setattr(fv, "full_config", SimpleNamespace(get=lambda: full))
    assert final_validate(config())
    full["logger"]["baud_rate"] = 115200
    with pytest.raises(cv.Invalid):
        final_validate(config())
    full["logger"]["baud_rate"] = 0
    full["esp32"]["framework"]["sdkconfig_options"].clear()
    with pytest.raises(cv.Invalid):
        final_validate(config())
    full["uart"] = [dict(id="conflict")]
    with pytest.raises(cv.Invalid):
        final_validate(config())


def test_s3_pin_mapping_and_reserved_pins(monkeypatch):
    monkeypatch.setattr(esp32, "get_esp32_variant", lambda: "ESP32S3")
    cfg = config()
    cfg.update(rx_a=4, rx_b=5, rx_c=6)
    assert validate_pins(cfg)
    for pin in (0, 3, 19, 20, 22, 23, 26, 32, 33, 34, 35, 36, 37, 38, 43, 44, 45, 46, 48):
        with pytest.raises(cv.Invalid):
            validate_pins(dict(cfg, rx_c=pin))
