"""Bounded network records, durable JSONL collection, and bench-only TCP replay."""
from datetime import datetime, timezone
import json
from pathlib import Path
import socket
import time

MAX_LINE = 65536


def validate(record):
    if not isinstance(record, dict) or record.get("v") != 1:
        raise ValueError("unsupported capture record/version")
    if record.get("kind") not in {"hello", "raw", "pulse_frame", "pulse_edges", "config", "error", "marker", "stats", "scan", "tx", "emulation"}:
        raise ValueError("unknown record kind")
    if record["kind"] != "hello":
        if not isinstance(record.get("t_us"), int) or record["t_us"] < 0:
            raise ValueError("invalid monotonic timestamp")
    if record["kind"] in ("raw", "tx"):
        if record.get("channel") not in (0, 1, 2):
            raise ValueError("invalid UART channel")
        if not isinstance(record.get("hex"), str) or len(record["hex"]) > 8192:
            raise ValueError("invalid raw payload length")
        bytes.fromhex(record["hex"])
        if not 300 <= record.get("baud", 9600) <= 115200:
            raise ValueError("invalid baud rate")
    if record["kind"] == "pulse_frame":
        if record.get("channel") not in (0, 1):
            raise ValueError("invalid CN3 channel")
        if not isinstance(record.get("hex"), str) or len(bytes.fromhex(record["hex"])) != 20:
            raise ValueError("CN3 pulse frame must contain 20 bytes")
        if not isinstance(record.get("start_us"), int) or not 0 <= record["start_us"] <= record["t_us"]:
            raise ValueError("invalid CN3 frame start")
        for key in ("structure_ok", "checksum_ok"):
            if not isinstance(record.get(key), bool):
                raise ValueError("missing CN3 validity flag")
    if record["kind"] == "pulse_edges":
        offsets, levels = record.get("offsets_us"), record.get("levels")
        if record.get("channel") not in (0, 1):
            raise ValueError("invalid CN3 edge channel")
        if not isinstance(offsets, list) or not 1 <= len(offsets) <= 32:
            raise ValueError("edge block requires 1..32 offsets")
        if any(type(x) is not int or not 0 <= x <= 0xFFFFFFFF for x in offsets):
            raise ValueError("invalid edge offset")
        if offsets[0] != 0 or any(a > b for a, b in zip(offsets, offsets[1:])):
            raise ValueError("non-monotonic edge block")
        if not isinstance(levels, str) or len(levels) != len(offsets) or set(levels) - {"0", "1"}:
            raise ValueError("invalid sampled edge levels")
        start = record.get("start_us")
        if type(start) is not int or start < 0 or start + offsets[-1] != record["t_us"]:
            raise ValueError("inconsistent edge timestamps")
        for key in ("first_edge_index", "generation", "capture_dropped"):
            if type(record.get(key)) is not int or not 0 <= record[key] <= 0xFFFFFFFF:
                raise ValueError("invalid edge continuity counter")
    return record


def load(path, allow_truncated=False):
    records = []
    with Path(path).open(encoding="utf-8") as f:
        line_no = 0
        while line := f.readline(MAX_LINE + 1):
            line_no += 1
            if len(line) > MAX_LINE:
                raise ValueError(f"{path}:{line_no}: oversized record")
            try:
                records.append(validate(json.loads(line)))
            except (ValueError, TypeError) as e:
                # Only a final interrupted write can be skipped explicitly.
                if allow_truncated and not line.endswith("\n") and f.read(1) == "":
                    break
                raise ValueError(f"{path}:{line_no}: {e}") from e
    return records


def write(path, records):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open("w", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=True) + "\n")


def collect(host, port, output, duration=None, reconnect=True, display=False):
    """Append-only, no UART commands; incomplete TCP lines never enter JSONL.

    Host receive UTC is ancillary; use ESP t_us for event comparisons.
    Socket timeout and reconnect loops respect total duration.
    """
    deadline = time.monotonic() + duration if duration is not None else float("inf")
    count = 0
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    with Path(output).open("a", encoding="utf-8", newline="\n") as file:
        try:
            while time.monotonic() < deadline:
                try:
                    with socket.create_connection((host, port), timeout=min(3, max(.05, deadline-time.monotonic()))) as sock:
                        sock.settimeout(.5)
                        pending = bytearray()
                        while time.monotonic() < deadline:
                            try:
                                data = sock.recv(16384)
                            except socket.timeout:
                                file.flush()
                                continue
                            if not data:
                                break
                            pending.extend(data)
                            while (end := pending.find(b"\n")) >= 0:
                                if end > MAX_LINE:
                                    raise ValueError("oversized TCP record")
                                line = bytes(pending[:end])
                                del pending[:end+1]
                                r = validate(json.loads(line))
                                r["host_received_utc"] = datetime.now(timezone.utc).isoformat()
                                file.write(json.dumps(r, ensure_ascii=True) + "\n")
                                count += 1
                                if display and r["kind"] in ("raw", "pulse_frame"):
                                    raw = bytes.fromhex(r["hex"])
                                    ascii_text = "".join(chr(v) if 32 <= v < 127 else "." for v in raw)
                                    print(f"{r['t_us']:>14} CH{r['channel']} HEX {raw.hex(' ')} DEC {list(raw)} ASCII {ascii_text}")
                                elif display and r["kind"] == "pulse_edges":
                                    print(f"{r['t_us']:>14} CH{r['channel']} EDGES {len(r['offsets_us'])} generation={r['generation']}")
                            if len(pending) > MAX_LINE:
                                raise ValueError("unterminated oversized TCP record")
                            file.flush()
                    if not reconnect:
                        break
                except OSError:
                    if not reconnect:
                        raise
                if time.monotonic() < deadline:
                    time.sleep(min(.5, max(0, deadline-time.monotonic())))
        except KeyboardInterrupt:
            pass
        file.flush()
    return count


def replay(records, host="127.0.0.1", port=6638, speed=1.0, ready=None):
    """One PC client, never writes to the refrigerator or ESP32 UARTs."""
    if speed <= 0:
        raise ValueError("speed must be positive")
    with socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((host, port))
        server.listen(1)
        if ready:
            ready(server.getsockname()[1])
        print(f"Replay TCP {server.getsockname()[0]}:{server.getsockname()[1]}", flush=True)
        conn, _ = server.accept()
        with conn:
            conn.settimeout(5)
            previous = None
            previous_session = None
            for r in records:
                t = r.get("t_us")
                session = r.get("session")
                if t is not None and previous is not None and session == previous_session:
                    delay = max(0, t-previous) / 1e6 / speed
                    # Preserve long silences, interruptible by Ctrl-C.
                    time.sleep(delay)
                conn.sendall((json.dumps(r) + "\n").encode("utf-8"))
                if t is not None:
                    previous, previous_session = t, session
