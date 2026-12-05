"""Loss-aware conversion of sampled GPIO edge blocks to finite Logic CSV parts."""
import csv
import json
from collections import defaultdict
from pathlib import Path

from .io import validate


def split_edges(records):
    """Never bridge capture pauses, ISR loss, missing blocks or time reversal.

    Parts retain per-channel identity; the other CSV channel is an explicit dummy
    held low. Initial signal level before the first sampled edge is unknown.
    """
    seen = set()
    grouped = defaultdict(list)
    for r in records:
        if r.get("kind") != "pulse_edges":
            continue
        validate(r)
        key = (str(r.get("session", "unknown")), r.get("seq"))
        if r.get("seq") is not None:
            if key in seen:
                continue
            seen.add(key)
        grouped[(str(r.get("session", "unknown")), r["channel"])].append(r)
    parts = []
    for (session, channel), blocks in sorted(grouped.items()):
        previous = None
        part = None
        for block in blocks:
            reason = None
            if previous is None:
                reason = "first_observed_block"
            elif block["generation"] != previous["generation"]:
                reason = "capture_restart"
            elif block["capture_dropped"] != previous["capture_dropped"]:
                reason = "ISR_queue_loss"
            elif block["first_edge_index"] != ((previous["first_edge_index"] + len(previous["offsets_us"])) & 0xFFFFFFFF):
                reason = "missing_edge_indices"
            elif block["start_us"] < previous["t_us"]:
                reason = "time_reversal"
            if reason:
                part = dict(session=session, channel=channel, generation=block["generation"],
                            reason=reason, capture_dropped=block["capture_dropped"],
                            start_us=block["start_us"], end_us=block["t_us"], events=[], block_count=0,
                            initial_level_before_first_sample="unknown")
                parts.append(part)
            part["block_count"] += 1
            for offset, level in zip(block["offsets_us"], block["levels"]):
                t = block["start_us"] + offset
                part["events"].append((t, int(level)))
            part["end_us"] = block["t_us"]
            previous = block
    return parts


def export_edges(records, directory):
    directory = Path(directory)
    parts = split_edges(records)
    if not parts:
        raise ValueError("no pulse_edges records; enable raw capture on the ESP first")
    # A new directory prevents source capture or earlier exports from being overwritten.
    directory.mkdir(parents=True, exist_ok=False)
    manifest = dict(schema=1, sources="pulse_edges JSONL", parts=[],
        note="Separate files per channel/continuous interval. Other channel is a dummy held at 0. No inferred samples across gaps.")
    for i, part in enumerate(parts):
        events = part["events"]
        path = directory / f"part-{i:04d}-ch{part['channel']}.csv"
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["Time [s]", "Channel 0", "Channel 1"])
            for t, level in events:
                relative = t - part["start_us"]
                values = [0, 0]
                values[part["channel"]] = level
                writer.writerow([f"{relative // 1_000_000}.{relative % 1_000_000:06d}", *values])
        manifest["parts"].append({k: v for k, v in part.items() if k != "events"} |
                                dict(csv=path.name, sampled_events=len(events), dummy_channel=1-part["channel"]))
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
