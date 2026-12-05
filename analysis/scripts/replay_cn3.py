"""Replay Logic CSV into the actual embedded C++ decoder; compare with PC decoder."""
import argparse
from collections import Counter
import csv
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from haier_capture.pulses import analyze_pulses


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, nargs="+")
    parser.add_argument("--parser", type=Path, default=ROOT / ".local/work/parser_tests.exe")
    parser.add_argument("--output", type=Path, default=ROOT / ".local/work/cn3-embedded-replay.json")
    args = parser.parse_args()
    results = []
    for path in args.csv:
        transitions = [[], []]
        with path.open(newline="", encoding="utf-8-sig") as file:
            for row in csv.DictReader(file):
                us = int(Decimal(row["Time [s]"]) * 1_000_000)
                for ch in range(2):
                    level = int(row[f"Channel {ch}"])
                    tt = transitions[ch]
                    if tt and tt[-1][0] == us:
                        tt[-1] = (us, level)
                        if len(tt) > 1 and tt[-2][1] == level:
                            tt.pop()
                    elif not tt or tt[-1][1] != level:
                        tt.append((us, level))
        edges = sorted((us, ch, v) for ch, tt in enumerate(transitions) for us, v in tt)
        stream = "".join(f"{ch} {us} {v}\n" for us, ch, v in edges)
        run = subprocess.run([str(args.parser.resolve()), "--cn3-edges"], input=stream,
                             capture_output=True, text=True, check=True)
        actual = []
        for line in run.stdout.splitlines():
            ch, start, end, structure, checksum, corrected, data = line.split()
            actual.append(dict(channel=int(ch), start_us=int(start), end_us=int(end),
                               structure_ok=bool(int(structure)), checksum_ok=bool(int(checksum)),
                               corrected=bool(int(corrected)), hex=data))
        pc = analyze_pulses(path)
        expected = Counter((c["channel"], f["hex"].replace(" ", ""))
                           for c in pc["channels"] for f in c["frames"]
                           if f["structure_ok"] and f["checksum_ok"])
        received = Counter((f["channel"], f["hex"]) for f in actual if f["structure_ok"] and f["checksum_ok"])
        result = dict(source=str(path), pc_valid_frames=sum(expected.values()),
                      embedded_valid_frames=sum(received.values()), match=expected == received,
                      missing=list((expected-received).elements()), unexpected=list((received-expected).elements()))
        results.append(result)
        print(json.dumps(result))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return 0 if all(r["match"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
