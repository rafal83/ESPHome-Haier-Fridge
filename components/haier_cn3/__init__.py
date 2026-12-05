"""Read-only CN3 pulse receiver for HCR3818ENPT / Hodgen 0061800967."""
import esphome.codegen as cg
import esphome.config_validation as cv
from esphome import pins
from esphome.components import sensor, binary_sensor, text_sensor
from esphome.const import CONF_ID
from esphome.core import CORE

DEPENDENCIES = ["esp32", "network"]
AUTO_LOAD = ["sensor", "binary_sensor", "text_sensor"]
ns = cg.esphome_ns.namespace("haier_cn3")
HaierCN3 = ns.class_("HaierCN3", cg.Component)


def validate(config):
    if "d_rx_pin" in config and config["d_tx_pin"]["number"] == config["d_rx_pin"]["number"]:
        raise cv.Invalid("D-TX and D-RX require distinct input pins")
    if "d_rx_pin" not in config and (config["state_channel"] == 1 or "last_d_rx" in config):
        raise cv.Invalid("state_channel: 1 and last_d_rx require d_rx_pin")
    # ESPHome validates GPIO capabilities and reserved pins for the selected SoC.
    # Do not impose an S3 pin map on ESP32, C-series or S2 targets.
    for key in ("d_tx_pin", "d_rx_pin"):
        if key not in config:
            continue
        pin = config[key]
        if pin.get("inverted"):
            raise cv.Invalid("CN3 pulse capture requires a non-inverted input")
        if pin["mode"].get("output") or pin["mode"].get("open_drain"):
            raise cv.Invalid("Passive CN3 capture requires input-only pins")
        if pin["mode"].get("pullup") or pin["mode"].get("pulldown"):
            raise cv.Invalid("Passive CN3 capture requires inputs without internal pulls")
    return config


CONFIG_SCHEMA = cv.All(cv.Schema({
    cv.GenerateID(): cv.declare_id(HaierCN3),
    cv.Required("d_tx_pin"): pins.internal_gpio_input_pin_schema,
    cv.Optional("d_rx_pin"): pins.internal_gpio_input_pin_schema,
    cv.Optional("buffer_profile", default="compact"): cv.one_of("compact", "standard", lower=True),
    cv.Optional("state_channel", default=0): cv.int_range(min=0, max=1),
    cv.Optional("port", default=6638): cv.port,
    cv.Optional("stale_timeout", default="10s"): cv.positive_time_period_milliseconds,
    cv.Optional("fridge_setpoint"): sensor.sensor_schema(unit_of_measurement="°C", accuracy_decimals=0, device_class="temperature"),
    cv.Optional("freezer_setpoint"): sensor.sensor_schema(unit_of_measurement="°C", accuracy_decimals=0, device_class="temperature"),
    cv.Optional("upper_doors"): binary_sensor.binary_sensor_schema(device_class="door"),
    cv.Optional("auto_set"): binary_sensor.binary_sensor_schema(),
    cv.Optional("receiving"): binary_sensor.binary_sensor_schema(device_class="connectivity", entity_category="diagnostic"),
    cv.Optional("last_d_tx"): text_sensor.text_sensor_schema(entity_category="diagnostic"),
    cv.Optional("last_d_rx"): text_sensor.text_sensor_schema(entity_category="diagnostic"),
}).extend(cv.COMPONENT_SCHEMA), validate)


async def to_code(config):
    if CORE.target_framework != "esp-idf":
        raise cv.Invalid("haier_cn3 requires ESP-IDF")
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    for i, key in enumerate(("d_tx_pin", "d_rx_pin")):
        if key not in config:
            continue
        pin = await cg.gpio_pin_expression(config[key])
        cg.add(var.set_pin(i, pin))
    cg.add(var.set_compact_buffers(config["buffer_profile"] == "compact"))
    cg.add(var.set_state_channel(config["state_channel"]))
    cg.add(var.set_port(config["port"]))
    cg.add(var.set_stale_timeout(config["stale_timeout"].total_milliseconds))
    for key in ("fridge_setpoint", "freezer_setpoint"):
        if key in config:
            cg.add(getattr(var, f"set_{key}")(await sensor.new_sensor(config[key])))
    for key in ("upper_doors", "auto_set", "receiving"):
        if key in config:
            cg.add(getattr(var, f"set_{key}")(await binary_sensor.new_binary_sensor(config[key])))
    for i, key in enumerate(("last_d_tx", "last_d_rx")):
        if key in config:
            cg.add(var.set_last(i, await text_sensor.new_text_sensor(config[key])))
