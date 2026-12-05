"""Two/three UART diagnostics, with an opt-in exact validated TX allowlist."""
import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import esp32
from esphome.const import CONF_ID
from esphome.core import CORE
import esphome.final_validate as fv

DEPENDENCIES = ["esp32", "network"]
ns = cg.esphome_ns.namespace("haier_diag")
HaierDiag = ns.class_("HaierDiag", cg.Component)


def pin_capabilities(variant):
    # Conservative module-independent sets: keep flash/PSRAM, USB, strapping
    # and programming pins free. S3 GPIO32..37 are not the WROOM-32 GPIOs.
    if variant == "ESP32":
        rx = {16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33, 34, 35, 36, 39}
        return rx, rx - {34, 35, 36, 39}
    if variant == "ESP32S3":
        pins = {1, 2, *range(4, 19), 21, 39, 40, 41, 42, 47}
        return pins, pins
    raise cv.Invalid("haier_diag supports ESP32 and ESP32-S3")


def validate_pins(config):
    allowed, outputs = pin_capabilities(esp32.get_esp32_variant())
    pins = [config[k] for k in ("rx_a", "rx_b", "rx_c") if k in config]
    if any(pin not in allowed for pin in pins):
        raise cv.Invalid("Use a free input pin for this variant, avoiding memory, USB, strap and programming pins")
    if len(set(pins)) != len(pins):
        raise cv.Invalid("RX pins must be distinct")
    em = config["emulation"]
    if em["enabled"]:
        if not em["steps"] or "tx_pin" not in em or not em["electrical_interface_validated"] or not em["original_module_disconnected"]:
            raise cv.Invalid("Emulation requires validated steps, TX interface and original module disconnected")
        if em["channel"] >= len(pins) or not config[f"tap_{'abc'[em['channel']]}"] .startswith("CN9."):
            raise cv.Invalid("Emulation is restricted to a configured CN9 channel")
        if em["tx_pin"] not in outputs or em["tx_pin"] in pins:
            raise cv.Invalid("TX must use a separate free output-capable non-strap pin")
    for step in em["steps"]:
        if not step["validated"] or not step["non_actuating"] or not step["direction_verified"]:
            raise cv.Invalid("Every emulation step must be identified, validated and non-actuating")
        if step["model"] != "HCR3818ENPT" or step["board"] != "0061800967":
            raise cv.Invalid("This allowlist targets HCR3818ENPT / 0061800967 only")
        if len(step["capture_sha256"]) != 64 or any(c not in "0123456789abcdefABCDEF" for c in step["capture_sha256"]):
            raise cv.Invalid("Provide SHA256 of the reviewed source capture")
        for field in ("trigger_hex", "tx_hex"):
            try:
                data = bytes.fromhex(step[field])
            except ValueError as exc:
                raise cv.Invalid("Emulation frames require exact hex bytes, no masks") from exc
            if len(data) > 96 or (field == "tx_hex" and not data):
                raise cv.Invalid("Emulation frames must contain 1..96 bytes")
        if not step["reviewed_by"].strip() or not step["evidence"].strip():
            raise cv.Invalid("Review attribution and evidence are required")
    if any(not s["trigger_hex"].strip() for s in em["steps"][1:]):
        raise cv.Invalid("Only the first emulation step may omit an RX trigger")
    return config


STEP_SCHEMA = cv.Schema({
    cv.Required("tx_hex"): cv.string_strict,
    cv.Optional("trigger_hex", default=""): cv.string_strict,
    cv.Optional("delay_ms", default=100): cv.int_range(min=20, max=5000),
    cv.Required("validated"): cv.boolean,
    cv.Required("non_actuating"): cv.boolean,
    cv.Required("direction_verified"): cv.boolean,
    cv.Required("model"): cv.string_strict,
    cv.Required("board"): cv.string_strict,
    cv.Required("capture_sha256"): cv.string_strict,
    cv.Required("reviewed_by"): cv.string_strict,
    cv.Required("evidence"): cv.string_strict,
})
EMULATION_SCHEMA = cv.Schema({
    cv.Optional("enabled", default=False): cv.boolean,
    cv.Optional("channel", default=0): cv.int_range(min=0, max=2),
    cv.Optional("tx_pin"): cv.int_,
    cv.Optional("tx_inverted", default=False): cv.boolean,
    cv.Optional("electrical_interface_validated", default=False): cv.boolean,
    cv.Optional("original_module_disconnected", default=False): cv.boolean,
    cv.Optional("baud", default=9600): cv.int_range(min=300, max=115200),
    cv.Optional("bits", default=8): cv.one_of(7, 8, int=True),
    cv.Optional("parity", default=0): cv.int_range(min=0, max=2),
    cv.Optional("stop", default=1): cv.one_of(1, 2, int=True),
    cv.Optional("rx_inverted", default=False): cv.boolean,
    cv.Optional("lifetime_ms", default=10000): cv.int_range(min=100, max=30000),
    cv.Optional("steps", default=[]): cv.All(cv.ensure_list(STEP_SCHEMA), cv.Length(max=8)),
})


CONFIG_SCHEMA = cv.All(cv.Schema({
    cv.GenerateID(): cv.declare_id(HaierDiag),
    cv.Optional("rx_a", default=32): cv.int_,
    cv.Optional("rx_b", default=33): cv.int_,
    cv.Optional("rx_c"): cv.int_,
    cv.Optional("tap_a", default="unassigned.A"): cv.string_strict,
    cv.Optional("tap_b", default="unassigned.B"): cv.string_strict,
    cv.Optional("tap_c", default="unassigned.C"): cv.string_strict,
    cv.Optional("emulation", default={}): EMULATION_SCHEMA,
    cv.Optional("port", default=6638): cv.port,
    cv.Optional("gap_us", default=5000): cv.int_range(min=500, max=1000000),
    cv.Optional("scan_dwell_ms", default=10000): cv.int_range(min=2000, max=120000),
}).extend(cv.COMPONENT_SCHEMA), validate_pins, esp32.only_on_variant(supported=["ESP32", "ESP32S3"]))


def final_validate(config):
    full = fv.full_config.get()
    if full.get("uart"):
        raise cv.Invalid("haier_diag owns hardware UARTs; do not combine it with uart:")
    if "rx_c" in config:
        logger = full.get("logger", {})
        if logger.get("baud_rate", 0) != 0:
            raise cv.Invalid("Three-UART capture requires logger baud_rate: 0")
        options = full["esp32"]["framework"].get("sdkconfig_options", {})
        if options.get("CONFIG_ESP_CONSOLE_NONE") not in (True, "y"):
            raise cv.Invalid("Set CONFIG_ESP_CONSOLE_NONE: y to release UART0 for RX C")
    return config


FINAL_VALIDATE_SCHEMA = final_validate


async def to_code(config):
    if CORE.target_framework != "esp-idf":
        raise cv.Invalid("haier_diag requires framework type esp-idf")
    esp32.include_builtin_idf_component("esp_driver_uart")
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    cg.add(var.set_pins(config["rx_a"], config["rx_b"]))
    if "rx_c" in config:
        cg.add(var.set_third_pin(config["rx_c"]))
    for i, key in enumerate(("tap_a", "tap_b", "tap_c")):
        cg.add(var.set_tap(i, config[key]))
    cg.add(var.set_port(config["port"]))
    cg.add(var.set_gap_us(config["gap_us"]))
    cg.add(var.set_scan_dwell_ms(config["scan_dwell_ms"]))
    em = config["emulation"]
    if em["enabled"]:
        cg.add_define("HAIER_DIAG_EXPERIMENTAL_TX")
        settings = cg.StructInitializer(ns.struct("Settings"),
            ("baud", em["baud"]), ("bits", em["bits"]), ("parity", em["parity"]),
            ("stop", em["stop"]), ("inverted", em["rx_inverted"]))
        cg.add(var.set_emulation(em["channel"], em["tx_pin"], em["lifetime_ms"], settings, em["tx_inverted"]))
        for step in em["steps"]:
            cg.add(var.add_emulation_step(list(bytes.fromhex(step["trigger_hex"])), list(bytes.fromhex(step["tx_hex"])), step["delay_ms"]))
