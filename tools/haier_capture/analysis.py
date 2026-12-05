"""Evidence-oriented analysis; all field semantics remain hypotheses."""
from collections import Counter, defaultdict
import statistics

from .checksums import search
from .frames import extract
from .reference import compare
from .wifi import compare as compare_wifi
from .startup import startup_report, focused_channels
from .profiles import decode_fields, HCR3818ENPT_CN3


def group_key(frame, prefix=2):
    f = frame.data
    ref = compare(f)
    # Include UART generation/settings: scan windows and manual edits must not
    # masquerade as changes in refrigerator state.
    wifi = compare_wifi(f)
    family = (("A5", f[1], f[3], f[4]) if ref["shape"] else
              ("HaierFF", wifi["type"]) if wifi["shape"] else ("generic", f[:prefix].hex()))
    return (frame.session, frame.channel, frame.generation, frame.settings, len(f), family)


def field_candidates(frames):
    if len(frames) < 3:
        return []
    n = len(frames[0].data)
    out = []
    for width in (1, 2):
        for offset in range(n - width + 1):
            for endian in (["little", "big"] if width == 2 else ["little"]):
                values = [int.from_bytes(f.data[offset:offset+width], endian) for f in frames]
                if len(set(values)) < 2:
                    continue
                modulus = 256 ** width
                deltas = [(b-a) % modulus for a, b in zip(values, values[1:])]
                positive = [d for d in deltas if d != 0]
                small = sum(0 < d <= 10 for d in positive) / len(positive)
                changes = len(positive)
                if changes >= 3 and small >= .9:
                    out.append(dict(kind="counter?", offset=offset, width=width, endian=endian,
                                    changes=changes, small_step_rate=small,
                                    observed_wraps=sum(b < a for a, b in zip(values, values[1:])),
                                    steps=Counter(positive).most_common(4)))
                # Common encodings, with plausible but deliberately broad ranges.
                signed = [v if v < modulus // 2 else v - modulus for v in values]
                encodings = [("unsigned_C", values), ("signed_C", signed)] if width == 1 else [
                    ("signed_tenths_C", [v / 10 for v in signed]),
                    ("reference_(u16/10)-40_C", [v / 10 - 40 for v in values])]
                for encoding, temps in encodings:
                    if all(-50 <= v <= 60 for v in temps):
                        out.append(dict(kind="temperature?", offset=offset, width=width, endian=endian,
                                        encoding=encoding, minimum=min(temps), maximum=max(temps)))
    for offset in range(n):
        values = [f.data[offset] for f in frames]
        if len(set(values)) < 2:
            continue
        varying_mask = 0
        for v in values:
            varying_mask |= values[0] ^ v
        transitions = {str(bit): sum(bool(a & (1 << bit)) != bool(b & (1 << bit))
                                      for a, b in zip(values, values[1:]))
                       for bit in range(8) if varying_mask & (1 << bit)}
        out.append(dict(kind="bitfield?", offset=offset, varying_mask=varying_mask,
                        transitions=transitions))
    return out


def event_diff(groups, markers, window_us):
    reports = []
    for marker in markers:
        t = marker["t_us"]
        event = dict(session=marker.get("session"), label=marker.get("label", ""), t_us=t, groups=[])
        for key, frames in groups.items():
            if str(marker.get("session")) != frames[0].session:
                continue
            before = [f for f in frames if t-window_us <= f.end_us < t]
            after = [f for f in frames if t <= f.start_us <= t+window_us]
            if not before or not after:
                continue
            changed = []
            for offset in range(len(frames[0].data)):
                a = Counter(f.data[offset] for f in before)
                b = Counter(f.data[offset] for f in after)
                if a.keys() != b.keys() or a.most_common(1)[0][0] != b.most_common(1)[0][0]:
                    changed.append(dict(offset=offset, before=dict(a), after=dict(b),
                                        xor_of_modes=a.most_common(1)[0][0] ^ b.most_common(1)[0][0]))
            event["groups"].append(dict(key=repr(key), before_count=len(before), after_count=len(after), changes=changed))
        reports.append(event)
    return reports


def integrity(records):
    sessions = defaultdict(set)
    duplicates = 0
    for r in records:
        if "seq" not in r:
            continue
        seen = sessions[str(r.get("session", "unknown"))]
        duplicates += r["seq"] in seen
        seen.add(r["seq"])
    holes = {}
    for session, seen in sessions.items():
        # Count missing IDs without allocating huge ranges. Task scheduling can
        # reorder adjacent IDs, so compare a set, never assume arrival order.
        ordered = sorted(seen)
        holes[session] = dict(first=min(seen), last=max(seen),
                              missing_between=sum(max(0, b-a-1) for a, b in zip(ordered, ordered[1:])))
    return dict(sessions=holes, duplicate_records=duplicates,
                error_records=[r for r in records if r.get("kind") == "error"],
                latest_stats=list({(r.get("session"), r.get("channel")): r
                                   for r in records if r.get("kind") == "stats"}.values()),
                hellos=[r for r in records if r.get("kind") == "hello"])


def analyze(records, mode="gap", gap_us=5000, prefix=2, delimiter=None, window_us=30_000_000,
            max_start=8, max_trailer=4, startup_marker="fridge_power_on", startup_window_us=60_000_000,
            focus=None, startup_before_us=2_000_000):
    # De-duplicate records resent/replayed by a collector, retaining events without seq.
    unique, seen = [], set()
    for r in records:
        key = (str(r.get("session")), r.get("seq"))
        if "seq" in r:
            if key in seen:
                continue
            seen.add(key)
        unique.append(r)
    # Archive replay is grouped by UART, then live history may interleave older
    # records from another UART. Restore acquisition order after de-duplication.
    unique.sort(key=lambda r: (str(r.get("session", "")), r.get("seq", r.get("t_us", -1))))
    selected = focused_channels(unique, focus)
    def selected_record(r):
        return selected is None or (str(r.get("session", "unknown")), r.get("channel")) in selected
    frames = extract(unique, mode, gap_us, delimiter)
    frames = [f for f in frames if selected is None or (f.session, f.channel) in selected]
    groups = defaultdict(list)
    for frame in frames:
        groups[group_key(frame, prefix)].append(frame)
    result = dict(schema=1, warnings=[
        "Les mappings et conversions sont des hypotheses, non valides pour le HCR3818ENPT.",
        "Horodatages de blocs UART; debuts estimes, pas de mesure des fronts electriques.",
        "Un checksum concordant exige validation sur captures independantes et diversifiees.",
        "Les fragments interrompus et les trames de mauvais reglage peuvent biaiser les hypotheses."],
        segmentation=dict(mode=mode, gap_us=gap_us, prefix=prefix, delimiter=delimiter.hex() if delimiter else None),
        checksum_search=dict(max_start=max_start, max_trailer=max_trailer, min_unique_matches=3),
        integrity=integrity(records),
        focus=dict(connector=focus, matched_channels=sorted(selected) if selected is not None else None,
                   note="No labelled matching channels; this is not evidence of silence." if selected == set() else
                        "Integrity covers the entire original capture; source JSONL unchanged."),
        capture_raw_bytes=sum(len(bytes.fromhex(r["hex"])) for r in unique if r.get("kind") == "raw"),
        raw_bytes=sum(len(bytes.fromhex(r["hex"])) for r in unique if r.get("kind") == "raw" and selected_record(r)),
        frame_count=len(frames), groups=[], events=[], scan=[],
        startup=startup_report(unique, startup_marker, startup_window_us, focus, startup_before_us, gap_us))
    if any(r.get("source") == "usb_serial" for r in unique):
        result["warnings"].append("Capture USB-serie : temps de lecture PC, regroupements USB/OS ; silences intertrames et erreurs/pertes UART non mesurables avec cette source.")
    if any(r.get("kind") == "pulse_frame" for r in unique):
        result["warnings"][1] = "CN3 pulse_frame : limites issues des synchronisations, temps monotoniques mesures dans une ISR GPIO (latence possible), sans estimation UART."
        result["pulse_frames"] = dict(
            total=sum(r.get("kind") == "pulse_frame" for r in unique),
            decoded_bytes=sum(len(bytes.fromhex(r["hex"])) for r in unique if r.get("kind") == "pulse_frame"),
            invalid_structure=sum(r.get("kind") == "pulse_frame" and not r["structure_ok"] for r in unique),
            invalid_checksum=sum(r.get("kind") == "pulse_frame" and not r["checksum_ok"] for r in unique))
        result["pulse_fields"] = [dict(channel=r["channel"], session=r.get("session"),
            start_us=r["start_us"], end_us=r["t_us"],
            fields=decode_fields(bytes.fromhex(r["hex"]), HCR3818ENPT_CN3))
            for r in unique if r.get("kind") == "pulse_frame" and r["structure_ok"] and
            r.get("profile") == HCR3818ENPT_CN3 and selected_record(r)]
    if any(r.get("kind") == "pulse_edges" for r in unique):
        from .edges import split_edges
        if "pulse_frames" not in result:
            result["warnings"][1] = "Fronts GPIO horodates dans une ISR, avec latence possible ; aucune estimation UART ni octet deduit sans decodage."
        parts = split_edges([r for r in unique if selected_record(r)])
        result["pulse_edge_capture"] = dict(continuous_parts=len(parts),
            sampled_events=sum(len(p["events"]) for p in parts),
            discontinuities=[dict(session=p["session"], channel=p["channel"], start_us=p["start_us"], reason=p["reason"])
                             for p in parts if p["reason"] != "first_observed_block"],
            note="Unfiltered GPIO levels. Use export-cn3-edges to inspect timings or replay another decoder; no bytes inferred across gaps.")
    for key, ff in groups.items():
        ff.sort(key=lambda f: f.start_us)
        rows = [f.data for f in ff]
        counts = Counter(rows)
        columns = list(zip(*rows))
        constants = {i: col[0] for i, col in enumerate(columns) if len(set(col)) == 1}
        variables = {i: dict(values=sorted(set(col)), changing_bits=0)
                     for i, col in enumerate(columns) if len(set(col)) > 1}
        for i, data in variables.items():
            mask = 0
            for v in data["values"]:
                mask |= rows[0][i] ^ v
            data["changing_bits"] = mask
        intervals = [(b.start_us-a.start_us)/1000 for a, b in zip(ff, ff[1:])]
        # Invalid/unfinished fragments stay visible, but do not support semantics.
        complete = [f for f in ff if not f.boundary.startswith(("interrupted", "limit", "end_of"))]
        checksums = search([f.data for f in complete], max_start, max_trailer)
        result["groups"].append(dict(key=repr(key), channel=ff[0].channel, generation=ff[0].generation,
            session=ff[0].session, settings=ff[0].settings, length=len(rows[0]), count=len(rows), unique=len(counts),
            repeated=len(rows)-len(counts), constants=constants, variables=variables,
            boundaries=dict(Counter(f.boundary for f in ff)),
            period_ms_median=statistics.median(intervals) if intervals else None,
            period_ms_min=min(intervals) if intervals else None, period_ms_max=max(intervals) if intervals else None,
            samples=[dict(hex=f.hex(" "), dec=list(f), ascii="".join(chr(v) if 32 <= v < 127 else "." for v in f), count=n)
                     for f, n in counts.most_common(8)], checksums=checksums,
            fields=field_candidates(complete), reference_samples=[compare(f) for f in list(counts)[:8]],
            wifi_samples=[compare_wifi(f) for f in list(counts)[:8]]))
    result["events"] = event_diff(groups, [r for r in unique if r.get("kind") == "marker"], window_us)
    result["scan"] = sorted([r for r in unique if r.get("kind") == "scan" and selected_record(r)], key=lambda r: -r["score"])
    return result


def markdown(report):
    lines = ["# ESPHome-Haier-Fridge — rapport de diagnostic", "",
             f"Octets bruts : {report['raw_bytes']} ; trames : {report['frame_count']} ; groupes : {len(report['groups'])}.", ""]
    lines.extend("- " + x for x in report["warnings"])
    if "pulse_edge_capture" in report:
        lines += ["", "## Capture des fronts bruts", "", str(report["pulse_edge_capture"]), ""]
    if "pulse_frames" in report:
        lines += ["", "## Reception CN3 par impulsions", "",
                  f"Blocs decodes : `{report['pulse_frames']}` (comptes separement des octets UART bruts).",
                  "Champs du profil explicite HCR3818ENPT : consignes configurees, pas temperatures mesurees.", ""]
        previous = {}
        shown = 0
        for item in report.get("pulse_fields", []):
            key = (item["session"], item["channel"])
            if item["fields"] and item["fields"] != previous.get(key):
                previous[key] = item["fields"]
                if shown < 64:
                    lines.append(f"- {item['start_us']} us CH{item['channel']} : `{item['fields']}`")
                    shown += 1
        lines += ["", "Le JSON conserve toutes les observations ; au plus 64 changements sont affiches ici.", ""]
    focus = report["focus"]
    lines += ["", f"Focus : {focus['connector'] or 'tous les connecteurs'} ; octets de la capture complete : {report['capture_raw_bytes']}.",
              f"Voies selectionnees : `{focus['matched_channels']}`. {focus['note']}"]
    lines += ["", "## Integrite", "", f"Sessions / trous de sequence : `{report['integrity']['sessions']}`.",
              f"Erreurs UART : {len(report['integrity']['error_records'])} ; doublons : {report['integrity']['duplicate_records']}.",
              "Les compteurs detailles, pertes avant connexion et saturations sont dans le rapport JSON.",
              "", f"Segmentation : `{report['segmentation']}`.", ""]
    for g in report["groups"]:
        lines += [f"## Groupe `{g['key']}`", "", f"{g['count']} trames ; {g['unique']} distinctes ; {g['repeated']} repetitions.",
                  f"Periode mediane : {g['period_ms_median']} ms ; limites : `{g['boundaries']}`.",
                  f"Octets constants : `{g['constants']}`.", f"Octets variables : `{g['variables']}`.", ""]
        for sample in g["samples"]:
            lines += [f"HEX `{sample['hex']}` (x{sample['count']})", f"DEC `{sample['dec']}`", f"ASCII `{sample['ascii'].replace('`', '.')}`", ""]
        lines += ["### Checksums candidats", ""]
        lines.extend(f"- `{c}`" for c in g["checksums"])
        if not g["checksums"]:
            lines.append("Aucun candidat suffisamment etaye dans les plages explorees.")
        lines += ["", "### Champs candidats", ""]
        lines.extend(f"- `{c}`" for c in g["fields"])
        lines += ["", "### Comparaison F&P (non validee Haier)", ""]
        lines.extend(f"- `{r}`" for r in g["reference_samples"] if r.get("shape"))
        lines.append("")
    lines += ["## Comparaisons avant/apres marqueurs", ""]
    for e in report["events"]:
        lines += [f"### {e['label'].replace(chr(10), ' ')} @ {e['t_us']} us (session {e['session']})", ""]
        for g in e["groups"]:
            lines += [f"- `{g['key']}` : {g['before_count']} avant / {g['after_count']} apres ; changements `{g['changes']}`."]
        if not e["groups"]:
            lines += ["Pas assez de trames comparables dans la fenetre (meme session, canal, generation, type)."]
        lines.append("")
    lines += ["## Classement des fenetres UART", "", "Score heuristique, pas une preuve de bon decodage. Silence = non concluant.", ""]
    lines.extend(f"- `{r}`" for r in report["scan"][:30])
    lines += ["", "## Diagnostic CN9 et initialisation", "", report["startup"]["note"], report["startup"]["limitations"], ""]
    lines.extend(f"- Voie observee : `{o}`" for o in report["startup"]["observations"])
    for w in report["startup"]["windows"]:
        lines += ["", f"Ancrage : `{w['anchor']}` ; fenetre -{w['before_us']/1e6:g} / +{w['duration_us']/1e6:g} s ; candidats init : {w['candidate_initialization_frames']}."]
        lines += ["", "Activite brute par silences, y compris octets isoles et formats inconnus :", ""]
        for activity in w["activity"]:
            lines += [f"### {activity['tap']}", "", f"{activity['burst_count']} bursts, {activity['distinct_bursts']} distincts.", ""]
            for sample in activity["samples"]:
                lines += [f"Temps relatif : {sample['relative_marker_us']} us ; limite : `{sample['boundary']}` ; hypothese : `{sample['protocol_hint']}`.",
                          f"HEX `{sample['hex']}`", f"DEC `{sample['dec']}`",
                          f"ASCII `{sample['ascii'].replace('`', '.')}`", ""]
        lines += ["", "Trames FF-FF candidates :", ""]
        lines.extend(f"- `{f}`" for f in w["frames"])
    lines += ["", "Paires temporelles CN9 (hypotheses, sans attribution automatique de direction) :", ""]
    lines.extend(f"- `{p}`" for p in report["startup"]["candidate_pairs"])
    lines += ["", f"Emissions experimentales enregistrees : {len(report['startup']['emulation_tx'])}."]
    return "\n".join(lines) + "\n"
