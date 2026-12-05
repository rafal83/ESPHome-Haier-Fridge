"""Passive pulse-distance decoding from transition CSV; no appliance mapping."""
from collections import Counter, defaultdict
import csv
from decimal import Decimal, InvalidOperation
import hashlib
from pathlib import Path
import statistics
import json

from .profiles import decode_fields, profile_info


def load_runs(path):
    transitions = [[], []]
    previous = None
    rows = 0
    with Path(path).open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        required = {"Time [s]", "Channel 0", "Channel 1"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("requires Time [s], Channel 0, Channel 1 CSV columns")
        for row in reader:
            try:
                time = int(Decimal(row["Time [s]"]) * 1_000_000_000)
                values = [int(row[f"Channel {ch}"]) for ch in range(2)]
            except (InvalidOperation, ValueError, TypeError, OverflowError) as exc:
                raise ValueError(f"invalid transition row {reader.line_num}") from exc
            if time < 0 or previous is not None and time < previous or any(v not in (0, 1) for v in values):
                raise ValueError(f"non-monotonic time or invalid level at row {reader.line_num}")
            for ch, value in enumerate(values):
                tt = transitions[ch]
                if tt and tt[-1][0] == time:
                    tt[-1] = (time, value)
                    if len(tt) > 1 and tt[-2][1] == value:
                        tt.pop()
                elif not tt or tt[-1][1] != value:
                    tt.append((time, value))
            previous = time
            rows += 1
    if previous is None:
        raise ValueError("empty transition CSV")
    if any(tt[0][0] != 0 for tt in transitions):
        raise ValueError("first CSV sample must describe both channels at time zero")
    runs = []
    for tt in transitions:
        # Last interval reaches the capture endpoint and is not known complete.
        rr = [(a, b, level) for (a, level), (b, _) in zip(tt, tt[1:]) if b > a]
        runs.append(rr)
    return runs, previous, rows


def deglitch(runs, max_ns):
    """Merge only an interior short opposite pulse; retain the original CSV."""
    output = []
    removed = []
    for run in runs:
        output.append(run)
        while len(output) >= 3:
            a, b, c = output[-3:]
            if not (a[2] == c[2] != b[2] and b[1]-b[0] <= max_ns):
                break
            removed.append(dict(start_ns=b[0], end_ns=b[1], level=b[2]))
            output[-3:] = [(a[0], c[1], a[2])]
    return output, removed


def decode_runs(runs, *, data_bits=160, tolerance_us=350, glitch_us=5):
    if data_bits < 8 or data_bits % 8 or not 0 <= tolerance_us < 500 or not 0 <= glitch_us < 100:
        raise ValueError("invalid pulse decoder settings")
    rr, removed = deglitch(runs, int(glitch_us * 1000))
    frames, fragments = [], []
    symbols = None
    problems = []
    sync_start = None
    def finish(end, closed):
        if symbols is None:
            return
        data = None
        if len(symbols) == data_bits + 1 and None not in symbols[:data_bits]:
            data = bytes(sum(symbols[i+j] << (7-j) for j in range(8)) for i in range(0, data_bits, 8))
        item = dict(start_ns=sync_start, end_ns=end, symbol_count=len(symbols),
                    bits="".join("?" if b is None else str(b) for b in symbols), errors=list(problems),
                    closed_by_sync=closed)
        if data is not None:
            item.update(hex=data.hex(" "), dec=list(data), trailing_symbol=symbols[-1],
                        checksum_expected=sum(data[:-1]) & 255, checksum_received=data[-1],
                        checksum_ok=(sum(data[:-1]) & 255) == data[-1],
                        glitch_corrected=any(sync_start <= g["start_ns"] < end for g in removed))
            item["structure_ok"] = symbols[-1] == 0 and not problems and closed
            frames.append(item)
        else:
            fragments.append(item)
    for i, (start, end, level) in enumerate(rr):
        if level != 1:
            continue
        width = (end-start)/1000
        low_ok = i > 0 and rr[i-1][2] == 0 and abs((rr[i-1][1]-rr[i-1][0])/1000-1000) <= tolerance_us
        if abs(width-5000) <= tolerance_us:
            finish(start, True)
            symbols, problems, sync_start = [], [], start
            if not low_ok:
                problems.append("invalid_low_before_sync")
        elif symbols is not None:
            value = 0 if abs(width-1000) <= tolerance_us else 1 if abs(width-3000) <= tolerance_us else None
            symbols.append(value)
            if not low_ok:
                problems.append("invalid_low")
            if value is None:
                problems.append("invalid_high")
            if len(symbols) > data_bits + 16:
                finish(end, False)
                symbols, problems, sync_start = None, [], None
    finish(rr[-1][1] if rr else 0, False)
    return dict(frames=frames, fragments=fragments, glitches_removed=removed)


def analyze_pulses(path, *, glitch_us=5, profile=None):
    profile_metadata = profile_info(profile)
    runs, end, rows = load_runs(path)
    channels = []
    for ch, rr in enumerate(runs):
        decoded = decode_runs(rr, glitch_us=glitch_us)
        good = [f for f in decoded["frames"] if f["structure_ok"]]
        families = defaultdict(list)
        for frame in good:
            families[(frame["dec"][0], len(frame["dec"]))].append(frame)
        groups = []
        for (header, length), ff in families.items():
            columns = list(zip(*(f["dec"] for f in ff)))
            groups.append(dict(header=f"{header:02X}", length=length, count=len(ff),
                unique=len({f["hex"] for f in ff}), checksum_matches=sum(f["checksum_ok"] for f in ff),
                constants={i: col[0] for i,col in enumerate(columns) if len(set(col))==1},
                variables={i: sorted(set(col)) for i,col in enumerate(columns) if len(set(col))>1},
                samples=[dict(hex=h,count=n) for h,n in Counter(f["hex"] for f in ff).most_common(8)]))
        channels.append(dict(channel=ch,tap=("CN3.D-TX", "CN3.D-RX")[ch],groups=groups,**decoded))
    good = [f for c in channels for f in c["frames"] if f["structure_ok"]]
    observations = []
    for channel in channels:
        previous = None
        for frame in channel["frames"]:
            fields = decode_fields(frame["dec"], profile) if frame["structure_ok"] else {}
            frame["fields"] = fields
            if fields and fields != previous:
                observations.append(dict(channel=channel["channel"], tap=channel["tap"],
                    start_ns=frame["start_ns"], end_ns=frame["end_ns"], fields=fields,
                    source_hex=frame["hex"], note="First valid frame with this state; physical transition time is unknown."))
                previous = fields
    observations.sort(key=lambda o: (o["start_ns"], o["channel"]))
    return dict(schema=1,source=str(path),sha256=hashlib.sha256(Path(path).read_bytes()).hexdigest(),
                duration_s=end/1e9,csv_rows=rows,channels=channels,
                profile=profile_metadata,field_observations=observations,
                format_hypothesis=dict(low_us=1000,high_zero_us=1000,high_one_us=3000,sync_high_us=5000,
                                       tolerance_us=350,glitch_filter_us=glitch_us,data_bits=160,
                                       bit_order="MSB first",trailing_symbol=0),
                structure_frames=len(good),checksum_matches=sum(f["checksum_ok"] for f in good),
                unique_payloads=len({f["hex"] for f in good}),
                limitations=["Observed pulse format, not a validated appliance field map.",
                             "SUM8 agreement is evidence for this corpus, not proof on all messages.",
                             "Partial frames, timing violations and deglitch corrections are explicit.",
                             "Digital CSV contains no analog voltage or electrical isolation evidence."])


def markdown_pulses(report):
    lines=["# CN3 — analyse du codage par impulsions", "",
           f"Source : `{report['source']}` ; duree {report['duration_s']:.6f} s.",
           f"{report['structure_frames']} trames structurelles ; {report['checksum_matches']} sommes correctes ; {report['unique_payloads']} messages distincts.", "",
           "Hypothese mesuree : bas 1 ms ; haut 1 ms = 0, 3 ms = 1, 5 ms = synchronisation ; 160 bits MSB + un symbole final 0.",
           "Checksum observe : dernier octet = SUM8 des 19 precedents.", ""]
    if report["profile"]:
        lines += ["## Profil de champs", "", f"`{report['profile']['name']}` — {report['profile']['model']} / {report['profile']['board']}.",
                  "Porte frigo : octet 10, masque 01, dans les trames AA structurelles avec SUM8 valide.",
                  "Auto Set : octet 8, masque 02, dans les memes trames.",
                  "Consignes configurees : refrigerateur = octet 3 - 1 ; congelateur = octet 4 - 30. Seuls les codes observes sont exposes.",
                  "Etat observe des portes superieures ; lampe associee non separee experimentalement.", "",
                  "| Temps du debut de trame | Voie | Porte frigo | Auto Set | Consigne frigo C | Consigne congelateur C |", "|---|---|---|---|---|---|"]
        for o in report["field_observations"]:
            state="ouverte" if o["fields"]["fridge_door_open"] else "fermee"
            mode="actif" if o["fields"]["auto_set"] else "inactif"
            lines.append(f"| {o['start_ns']/1e9:.6f} s | {o['tap']} | {state} | {mode} | {o['fields'].get('fridge_setpoint_c', 'inconnue')} | {o['fields'].get('freezer_setpoint_c', 'inconnue')} |")
        lines += ["", "Les horodatages indiquent la premiere trame valide portant l'etat, pas l'instant exact du contact de porte.", ""]
    for c in report["channels"]:
        lines += [f"## {c['tap']}", "", f"Fragments : {len(c['fragments'])} ; impulsions parasites filtrees : {len(c['glitches_removed'])}.", ""]
        for g in c["groups"]:
            lines += [f"### Type {g['header']} — {g['length']} octets", "",
                      f"{g['count']} occurrences ; {g['unique']} distinctes ; {g['checksum_matches']} checksums concordants.",
                      f"Octets variables : `{g['variables']}`.", ""]
            lines.extend(f"- `{s['hex']}` x{s['count']}" for s in g["samples"])
            lines.append("")
    lines += ["## Limites", ""] + ["- "+s for s in report["limitations"]]
    return "\n".join(lines)+"\n"


def write_frames_csv(report, path):
    """Export all structurally decoded frames, including invalid checksums."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open("w", encoding="utf-8", newline="") as file:
        writer=csv.writer(file)
        writer.writerow(["source", "channel", "tap", "start_s", "end_s", "structure_ok", "sum8_ok",
                         "glitch_corrected", "hex", "fields_json"] + [f"byte_{i:02}" for i in range(20)])
        for channel in report["channels"]:
            for frame in channel["frames"]:
                writer.writerow([report["source"], channel["channel"], channel["tap"],
                    f"{frame['start_ns']/1e9:.9f}", f"{frame['end_ns']/1e9:.9f}", frame["structure_ok"],
                    frame["checksum_ok"], frame["glitch_corrected"], frame["hex"],
                    json.dumps(frame.get("fields", {}), sort_keys=True)] + frame["dec"])
