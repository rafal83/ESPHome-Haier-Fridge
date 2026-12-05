"""Read-only field profiles with explicit model scope; no command encoders."""

HCR3818ENPT_CN3 = "hcr3818enpt-cn3"
FRIDGE_SETPOINTS = {2: 1, 4: 3, 6: 5, 8: 7, 10: 9}
FREEZER_SETPOINTS = {8: -22, 10: -20, 12: -18, 14: -16, 16: -14}


def profile_info(name):
    if name is None:
        return None
    if name != HCR3818ENPT_CN3:
        raise ValueError("unknown pulse field profile")
    return dict(name=name, revision="2026-12-04-manual-setpoints", model="Haier HCR3818ENPT", board="Hodgen 0061800967",
                protocol="CN3 1/3/5 ms, 20 bytes, MSB, SUM8",
                fields=dict(fridge_door_open=dict(header="AA", offset=10, mask=1, active_high=True,
                    evidence="Upper right and upper left closed/open/closed trials; lower right freezer counterexample.",
                    scope="Observed aggregate of upper doors; door/light co-state not independently separated."),
                    auto_set=dict(header="AA", offset=8, mask=2, active_high=True,
                        evidence="Operator on/off/on test, unchanged -18/+5 setpoints, persistent change echoed on both channels.",
                        scope="Observed Auto Set selection, not a decoded temperature-control algorithm."),
                    fridge_setpoint_c=dict(header="AA", offset=3, conversion="raw - 1",
                        raw_codes=FRIDGE_SETPOINTS, evidence="Operator-confirmed +1/+3/+5/+7/+9 snapshots and return to +5, freezer fixed at -18, Auto Set off.",
                        scope="Configured manual setpoint in the message, not a measured temperature or a validated effective Auto Set target; other codes unassigned."),
                    freezer_setpoint_c=dict(header="AA", offset=4, conversion="raw - 30",
                        raw_codes=FREEZER_SETPOINTS, evidence="Operator-confirmed -14/-16/-18/-20/-22 snapshots and return to -18, fridge fixed at +5, Auto Set off.",
                        scope="Configured manual setpoint in the message; measured temperature and Auto Set regulation not established.")),
                unknown=["individual upper door identity", "freezer doors", "measured temperatures", "effective Auto Set temperature targets", "Lock"])


def decode_fields(data, profile):
    info = profile_info(profile)
    data = bytes(data)
    if info is None or len(data) != 20 or data[0] != 0xAA or (sum(data[:-1]) & 255) != data[-1]:
        return {}
    fields = dict(fridge_door_open=bool(data[10] & 1), auto_set=bool(data[8] & 2))
    if data[3] in FRIDGE_SETPOINTS:
        fields["fridge_setpoint_c"] = FRIDGE_SETPOINTS[data[3]]
    if data[4] in FREEZER_SETPOINTS:
        fields["freezer_setpoint_c"] = FREEZER_SETPOINTS[data[4]]
    return fields
