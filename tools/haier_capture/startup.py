"""CN9 startup observations with explicit anchors and non-conclusive silence."""
from collections import Counter
from .frames import extract
from .wifi import compare, PAIR_TYPES
from .reference import compare as compare_a5


def channel_metadata(records):
    channels = {}
    for r in records:
        session = str(r.get("session", "unknown"))
        if r.get("kind") == "hello":
            for c in r.get("channels", []):
                channels[(session, c["channel"])] = c
        if r.get("kind") in ("raw", "pulse_frame", "pulse_edges"):
            key = session, r["channel"]
            previous = channels.get(key, {})
            channels[key] = dict(channel=r["channel"], uart=r.get("uart", previous.get("uart")),
                                 tap=r.get("tap", previous.get("tap", "unknown")))
    return channels


def focused_channels(records, focus):
    if focus is None:
        return None
    return {key for key, channel in channel_metadata(records).items()
            if channel.get("tap", "").startswith(focus + ".")}


def startup_report(records, marker="fridge_power_on", window_us=60_000_000, focus=None, before_us=2_000_000,
                   gap_us=5000):
    selected = focused_channels(records, focus)
    channels = {key: value for key, value in channel_metadata(records).items() if selected is None or key in selected}
    raw = {}
    edges = {}
    for r in records:
        if r.get("kind") in ("raw", "pulse_frame"):
            key = str(r.get("session", "unknown")), r["channel"]
            if key not in channels:
                continue
            raw.setdefault(key, []).append(r)
        elif r.get("kind") == "pulse_edges":
            key = str(r.get("session", "unknown")), r["channel"]
            if key in channels:
                edges.setdefault(key, []).append(r)
    observations = []
    for key, c in channels.items():
        rr = raw.get(key, [])
        byte_count = sum(len(bytes.fromhex(r["hex"])) for r in rr)
        er = edges.get(key, [])
        edge_count = sum(len(r["offsets_us"]) for r in er)
        observations.append(dict(session=key[0], **c, bytes=byte_count,
            sampled_edges=edge_count,
            first_rx_us=min([r["t_us"] for r in rr] + [r["start_us"] for r in er], default=None),
            last_rx_us=max([r["t_us"] for r in rr] + [r["t_us"] for r in er], default=None),
            conclusion="traffic_observed_protocol_unknown" if byte_count else
                       "electrical_edges_observed_undecoded" if edge_count else "silence_inconclusive_interface_state_unknown"))
    # Segment the WHOLE capture first. Filtering source records would create
    # artificial global seq holes and could split valid CN9 messages.
    frames = [f for f in extract(records, "haier_wifi") if (f.session, f.channel) in channels
              and f.boundary != "CN3_pulse_sync"]
    bursts = [f for f in extract(records, "gap", gap_us) if (f.session, f.channel) in channels]
    all_frames, valid = [], []
    for f in frames:
        info = compare(f.data)
        item = dict(session=f.session, channel=f.channel, generation=f.generation,
                    settings=f.settings, start_us=f.start_us, end_us=f.end_us,
                    tap=channels.get((f.session, f.channel), {}).get("tap", "unknown"),
                    wire_hex=f.data.hex(), **info)
        all_frames.append(item)
        if info.get("valid"):
            valid.append(item)
    # A type byte can recur periodically; a type name is not proof of a handshake.
    pairs = []
    used_responses = set()
    for request in valid:
        expected = PAIR_TYPES.get(request["type"])
        if expected is None or not request["tap"].startswith("CN9."):
            continue
        for index, response in enumerate(valid):
            delay = response["start_us"] - request["end_us"]
            if (index not in used_responses and response["session"] == request["session"] and
                    response["channel"] != request["channel"] and response["tap"].startswith("CN9.") and
                    response["settings"] == request["settings"] and response["type"] == expected and 0 <= delay <= 2_000_000):
                pairs.append(dict(session=request["session"], request_type=request["type"], response_type=expected,
                                  request_channel=request["channel"], response_channel=response["channel"], delay_us=delay,
                                  request_us=request["start_us"], interpretation="candidate_pair_not_validated_handshake"))
                used_responses.add(index)
                break
    anchors = [dict(session=str(r.get("session", "unknown")), t_us=r["t_us"], kind="physical_event_marker",
                    label=marker) for r in records if r.get("kind") == "marker" and r.get("label") == marker]
    if not anchors:
        by_session = {}
        for (session, channel), rr in raw.items():
            first = min(r["t_us"] for r in rr)
            by_session[session] = min(first, by_session.get(session, first))
        anchors = [dict(session=s, t_us=t, kind="first_observed_RX_NOT_power_on", label="unconfirmed_startup")
                   for s, t in by_session.items()]
    windows = []
    for anchor in anchors:
        start = max(0, anchor["t_us"] - before_us)
        end = anchor["t_us"] + window_us
        early = [f for f in all_frames if f["session"] == anchor["session"] and
                 start <= f["end_us"] and f["start_us"] <= end]
        activity = []
        for key, channel in channels.items():
            if key[0] != anchor["session"]:
                continue
            observed = [f for f in bursts if (f.session, f.channel) == key and f.end_us >= start and f.start_us <= end]
            samples = []
            for f in observed[:8]:
                hint = "FF_FF_candidate" if compare(f.data).get("shape") else "A5_candidate" if compare_a5(f.data).get("shape") else "unclassified"
                samples.append(dict(start_us=f.start_us, end_us=f.end_us, relative_marker_us=f.start_us-anchor["t_us"],
                                    boundary=f.boundary, length=len(f.data), hex=f.data.hex(" "), dec=list(f.data),
                                    ascii="".join(chr(v) if 32 <= v < 127 else "." for v in f.data), protocol_hint=hint))
            activity.append(dict(channel=key[1], tap=channel.get("tap"), burst_count=len(observed),
                                 distinct_bursts=len({f.data for f in observed}), samples=samples,
                                 note="Generic bursts include unknown/single bytes and incomplete fragments; not confirmed frames."))
        windows.append(dict(anchor=anchor, duration_us=window_us, before_us=before_us,
                            start_us=start, end_us=end, frames=early, activity=activity,
                            candidate_initialization_frames=sum(f.get("initialization_candidate", False) for f in early),
                            type_counts=dict(Counter(f["type"] for f in early))))
    return dict(observations=observations, windows=windows, wifi_frames=all_frames, candidate_pairs=pairs,
                emulation_tx=[r for r in records if r.get("kind") == "tx" and
                              (selected is None or (str(r.get("session", "unknown")), r.get("channel")) in selected)],
                note="No UART traffic does not establish disabled CN9; module-initiated handshake remains possible.",
                limitations="FF-FF transport cannot establish hOn vs SmartAir2 or refrigerator semantics. No TX generated.")
