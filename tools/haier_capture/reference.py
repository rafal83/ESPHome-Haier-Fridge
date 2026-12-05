"""F&P RF505BRNUX1 hypotheses only. Never validates the HCR3818ENPT map.

Protocol facts derived from nickthelomas/esphome-fisher-paykel-fridge (MIT).
See THIRD_PARTY_NOTICES.md for retained copyright and source revision.
"""
from .checksums import modbus


def compare(data):
    f = bytes(data)
    if len(f) < 6 or f[0] != 0xA5 or f[2] != len(f) or f[-1] != 0x5A:
        return {"shape": False}
    crc_ok = len(f) >= 8 and modbus(f[1:-3]) == int.from_bytes(f[-3:-1], "little")
    r = dict(shape=True, crc_ok=crc_ok, source=f[3], destination=f[1], command=f[4],
             crc_validated_length_in_reference=len(f) in (23, 28, 34),
             model="F&P RF505BRNUX1 ONLY; unvalidated on HCR3818ENPT", hypotheses={})
    if not crc_ok:
        return r
    h = r["hypotheses"]
    if len(f) == 28 and f[1] == 0xFC and f[3] == 0xFF and f[4] == 3:
        h.update(fridge_setpoint=f[6], freezer_setpoint=f[7] - 24,
                 super_freeze=bool(f[9] & 1), alarm_muted=bool(f[9] & 8),
                 ice_maker=bool(f[10] & 1), ice_boost=bool(f[10] & 2),
                 bottle_chill=bool(f[10] & 8), filter_due=bool(f[10] & 0x20),
                 fridge_door=bool(f[18] & 4), freezer_door=bool(f[18] & 8))
    if len(f) == 23 and f[1] == 4 and f[3] == 0xFF and f[4] == 3:
        h.update(fridge_door_or_light=bool(f[7] & 1), fan=bool(f[7] & 8),
                 compressor=bool(f[7] & 16), water_dispenser_locked=bool(f[7] & 32),
                 freezer_temperature=int.from_bytes(f[13:15], "big") / 10 - 40, defrost_stage=f[19])
    if len(f) == 34 and f[1] == 0xFF and f[3] == 4 and f[4] == 3:
        h.update(evaporator_temperature=int.from_bytes(f[6:8], "big") / 10 - 40,
                 freezer_temperature=int.from_bytes(f[8:10], "big") / 10 - 40,
                 constants=[int.from_bytes(f[i:i+2], "big") for i in range(10, 18, 2)],
                 counters=[int.from_bytes(f[i:i+2], "big") for i in range(18, 24, 2)],
                 ice_maker=bool(f[27] & 1), water_valve=bool(f[27] & 8))
    if len(f) >= 9 and f[1] == 8 and f[3] == 0xFF and f[4] == 3:
        h.update(filter_due=bool(f[5] & 1), bottle_chill=bool(f[5] & 2), fridge_door=bool(f[5] & 4))
    return r
