import argparse
import json
from pathlib import Path
import sys

from .analysis import analyze, markdown
from .demo import demo_records, cn9_demo_records
from .io import collect, load, replay, write


def main(argv=None):
    parser = argparse.ArgumentParser(description="Haier two/three UART capture and protocol analysis")
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("collect", help="save raw ESP32 TCP JSONL (no commands)")
    c.add_argument("host")
    c.add_argument("output", type=Path)
    c.add_argument("--port", type=int, default=6638)
    c.add_argument("--duration", type=float)
    c.add_argument("--no-reconnect", action="store_true")
    c.add_argument("--display", action="store_true", help="live raw HEX/DEC/ASCII")
    sub.add_parser("ports", help="list USB/serial ports without opening them")
    e = sub.add_parser("export-cn3-edges", help="export raw GPIO capture into separate loss-aware Logic CSV parts")
    e.add_argument("input", type=Path)
    e.add_argument("output_directory", type=Path, help="must not already exist")
    s = sub.add_parser("collect-serial", help="receive USB UART into compatible JSONL; no UART writes")
    s.add_argument("port")
    s.add_argument("output", type=Path)
    s.add_argument("--duration", type=float)
    s.add_argument("--baud", type=int, default=9600)
    s.add_argument("--bits", type=int, choices=[7, 8], default=8)
    s.add_argument("--parity", choices=["N", "E", "O"], default="N")
    s.add_argument("--stop", type=int, choices=[1, 2], default=1)
    s.add_argument("--tap", choices=["CN9.W-TX", "CN9.W-RX", "CN3.D-TX", "CN3.D-RX", "CN4.BUS"], default="CN9.W-TX")
    s.add_argument("--display", action="store_true")
    s.add_argument("--stop-file", type=Path, help="stop and drain when this local file exists; no UART command")
    a = sub.add_parser("analyze", help="write evidence report as Markdown and JSON")
    a.add_argument("input", type=Path)
    a.add_argument("--output", type=Path, default=Path("report.md"))
    a.add_argument("--mode", choices=["gap", "reference", "haier_wifi", "delimiter"], default="gap")
    a.add_argument("--startup-marker", default="fridge_power_on")
    a.add_argument("--startup-seconds", type=float, default=60)
    a.add_argument("--startup-before-seconds", type=float, default=2, help="include pre-marker context for human/HA latency")
    a.add_argument("--focus", choices=["CN9", "CN3", "CN4"], help="limit report to labelled connector; source capture unchanged")
    a.add_argument("--gap-us", type=int, default=5000)
    a.add_argument("--prefix", type=int, default=2, help="generic group prefix bytes; 0 groups by length only")
    a.add_argument("--delimiter", help="hex bytes, included at end of frame")
    a.add_argument("--window-seconds", type=float, default=30)
    a.add_argument("--max-start", type=int, default=8, help="checksum maximum covered start offset")
    a.add_argument("--max-trailer", type=int, default=4)
    a.add_argument("--allow-truncated", action="store_true")
    p = sub.add_parser("analyze-pulses", help="decode measured CN3 1/3/5 ms pulse hypothesis from Logic CSV")
    p.add_argument("input", type=Path)
    p.add_argument("--output", type=Path, default=Path("pulse-report.md"))
    p.add_argument("--glitch-us", type=float, default=5, help="explicit short-pulse filter; 0 disables")
    p.add_argument("--profile", choices=["hcr3818enpt-cn3"], help="opt-in model-specific observed field mapping")
    p.add_argument("--frames-csv", type=Path, help="export decoded frame bytes, validity and optional profile fields")
    r = sub.add_parser("replay", help="serve a saved capture to another PC client; no hardware")
    r.add_argument("input", type=Path)
    r.add_argument("--bind", default="127.0.0.1")
    r.add_argument("--port", type=int, default=6638)
    r.add_argument("--speed", type=float, default=1)
    d = sub.add_parser("demo", help="generate a clearly synthetic two-protocol capture")
    d.add_argument("output", type=Path)
    d.add_argument("--cn9", action="store_true", help="fictional CN9 initialization plus third UART witness")
    m = sub.add_parser("mark", help="insert a marker into a COPY of an existing capture")
    m.add_argument("input", type=Path)
    m.add_argument("output", type=Path)
    m.add_argument("--session", required=True)
    m.add_argument("--at-us", type=int, required=True)
    m.add_argument("--label", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "ports":
            from .serial_capture import ports
            print(json.dumps(ports(), indent=2, ensure_ascii=False))
        elif args.command == "export-cn3-edges":
            from .edges import export_edges
            result = export_edges(load(args.input), args.output_directory)
            print(f"{len(result['parts'])} continuous channel parts -> {args.output_directory}")
        elif args.command == "collect-serial":
            from .serial_capture import collect_serial
            summary = collect_serial(args.port, args.output, args.duration, args.baud, args.bits,
                                     args.parity, args.stop, args.tap, args.display, stop_file=args.stop_file)
            print(json.dumps(summary, ensure_ascii=True))
            return 1 if summary["failure"] else 0
        elif args.command == "collect":
            if args.duration is not None and args.duration <= 0:
                parser.error("--duration must be positive")
            print(f"Saved {collect(args.host, args.port, args.output, args.duration, not args.no_reconnect, args.display)} records")
        elif args.command == "analyze-pulses":
            from .pulses import analyze_pulses, markdown_pulses, write_frames_csv
            if not 0 <= args.glitch_us < 100:
                parser.error("--glitch-us must be in [0,100)")
            json_path = args.output.with_suffix(".json")
            if json_path == args.output:
                json_path = args.output.with_name(args.output.stem + ".data.json")
            outputs = [args.output.resolve(), json_path.resolve()]
            if args.frames_csv:
                outputs.append(args.frames_csv.resolve())
            if args.input.resolve() in outputs or len(set(outputs)) != len(outputs):
                parser.error("all outputs must differ from each other and from source CSV")
            result = analyze_pulses(args.input, glitch_us=args.glitch_us, profile=args.profile)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(markdown_pulses(result), encoding="utf-8")
            json_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
            if args.frames_csv:
                write_frames_csv(result, args.frames_csv)
            print(f"{result['structure_frames']} pulse frames; {result['checksum_matches']} SUM8 matches -> {args.output}")
        elif args.command == "analyze":
            if min(args.max_start, args.max_trailer, args.prefix, args.startup_before_seconds) < 0 or args.gap_us <= 0 or args.window_seconds <= 0 or args.startup_seconds <= 0:
                parser.error("invalid negative/zero search or segmentation limit")
            delimiter = bytes.fromhex(args.delimiter) if args.delimiter else None
            if args.mode == "delimiter" and not delimiter:
                parser.error("--mode delimiter requires --delimiter HEX")
            result = analyze(load(args.input, args.allow_truncated), args.mode, args.gap_us, args.prefix,
                             delimiter, int(args.window_seconds * 1e6), args.max_start, args.max_trailer,
                             args.startup_marker, int(args.startup_seconds * 1e6), args.focus,
                             int(args.startup_before_seconds * 1e6))
            if args.output.resolve() == args.input.resolve():
                parser.error("report output must differ from capture input")
            args.output.parent.mkdir(parents=True, exist_ok=True)
            json_path = args.output.with_suffix(".json")
            if json_path == args.output:
                json_path = args.output.with_name(args.output.stem + ".data.json")
            if json_path.resolve() == args.input.resolve():
                parser.error("JSON report output must differ from capture input")
            args.output.write_text(markdown(result), encoding="utf-8")
            json_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"{result['frame_count']} frames, {len(result['groups'])} groups -> {args.output}, {json_path}")
        elif args.command == "demo":
            write(args.output, cn9_demo_records() if args.cn9 else demo_records())
        elif args.command == "replay":
            replay(load(args.input), args.bind, args.port, args.speed)
        elif args.command == "mark":
            if args.input.resolve() == args.output.resolve():
                parser.error("mark output must differ from input")
            records = load(args.input)
            if args.session not in {str(r.get("session")) for r in records}:
                parser.error("unknown session")
            if args.at_us < 0:
                parser.error("--at-us must be non-negative")
            records.append(dict(v=1, kind="marker", session=args.session, channel=255,
                                t_us=args.at_us, label=args.label, origin="offline_annotation"))
            write(args.output, records)
    except (OSError, ValueError, KeyError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
