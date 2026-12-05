"""Loss-aware generic segmentation plus optional reference-format hypothesis."""
from dataclasses import dataclass
from bisect import bisect_left
from .wifi import probe


@dataclass
class Frame:
    session: str
    channel: int
    generation: int
    start_us: int
    end_us: int
    data: bytes
    boundary: str
    settings: tuple


def settings(record):
    return tuple(record.get(k, default) for k, default in
                 (("baud", 9600), ("bits", 8), ("parity", 0), ("stop", 1), ("inverted", 0)))


def extract(records, mode="gap", gap_us=5000, delimiter=None, max_frame=4096):
    """Never concatenate across generation, observed loss, UART error or boot.

    Reference mode emits structurally valid A5 frames even with invalid CRC;
    all original bytes remain in JSONL. Gap mode retains unrecognized traffic.
    Chunk times are estimates, not measured per-byte timestamps.
    """
    states = {}
    output = []
    sequences = {}
    for r in records:
        if "seq" in r:
            sequences.setdefault(str(r.get("session", "unknown")), set()).add(r["seq"])
    holes = {}
    for session, seqs in sequences.items():
        ordered = sorted(seqs)
        holes[session] = [(a, b) for a, b in zip(ordered, ordered[1:]) if b > a + 1]

    def crosses_loss(session, previous, current):
        gaps = holes.get(session, [])
        index = bisect_left(gaps, (previous, -1))
        return index < len(gaps) and gaps[index][0] < current

    def emit(key, state, reason, data=None, offset=0):
        payload = bytes(state["buf"]) if data is None else bytes(data)
        if payload:
            start = state["times"][offset][0]
            end = state["times"][offset+len(payload)-1][1]
            output.append(Frame(key[0], key[1], state["gen"], start, end,
                                payload, reason, state["settings"]))

    def discard(state, size):
        del state["buf"][:size]
        del state["times"][:size]

    for r in records:
        kind = r.get("kind")
        ch = r.get("channel", 255)
        if ch not in (0, 1, 2):
            continue
        key = (str(r.get("session", "unknown")), ch)
        state = states.get(key)
        if kind == "pulse_frame":
            # Embedded CN3 boundaries are measured pulse syncs, never UART gaps.
            if state:
                if mode not in ("reference", "haier_wifi"):
                    emit(key, state, "interrupted_pulse_transport")
                states.pop(key)
            if r.get("structure_ok"):
                output.append(Frame(key[0], ch, r.get("generation", 0), r["start_us"], r["t_us"],
                                    bytes.fromhex(r["hex"]), "CN3_pulse_sync", ("pulse", 1000, 3000, 5000)))
            continue
        if kind in ("config", "error"):
            if state:
                if mode not in ("reference", "haier_wifi"):
                    emit(key, state, "interrupted_" + kind)
                states.pop(key)
            continue
        if kind != "raw":
            continue
        data = bytes.fromhex(r["hex"])
        baud, bits, parity, stop, inv = cfg = settings(r)
        duration = len(data) * (1 + bits + bool(parity) + stop) * 1_000_000 // baud
        # Compensate configured idle wait; raw t_us stays untouched. Without
        # this a final timeout FIFO chunk can appear to follow a false gap.
        last = max(0, int(r["t_us"]) - r.get("rx_idle_us", 0))
        first = max(0, last - duration)
        generation, lost = r.get("generation", 0), r.get("capture_dropped", 0)
        if state and (generation != state["gen"] or lost != state["lost"] or cfg != state["settings"] or
                      crosses_loss(key[0], state["seq"], r.get("seq", state["seq"]))):
            if mode not in ("reference", "haier_wifi"):
                emit(key, state, "interrupted_config_or_loss")
            state = None
        if state and first - state["end"] >= gap_us and mode == "gap":
            emit(key, state, "gap")
            state = None
        if state is None:
            state = dict(buf=bytearray(), times=[], gen=generation, lost=lost, settings=cfg, start=first, end=last, seq=r.get("seq", 0))
            states[key] = state
        if not state["buf"]:
            state["start"] = first
        state["end"] = last
        state["seq"] = r.get("seq", state["seq"])
        state["buf"].extend(data)
        if data:
            state["times"].extend((first+i*duration//len(data), first+(i+1)*duration//len(data)) for i in range(len(data)))
        buf = state["buf"]
        if mode == "haier_wifi":
            while len(buf) >= 2:
                if buf[:2] != b"\xff\xff":
                    discard(state, 1)
                    continue
                status, used, _ = probe(buf)
                if status == "incomplete":
                    break
                if status == "complete":
                    emit(key, state, "FF_FF_length_stuffing", buf[:used])
                    discard(state, used)
                else:
                    discard(state, 1)
            if len(buf) > 1024:
                discard(state, len(buf)-1)
        elif mode == "reference":
            # Search all plausible starts; an incomplete false header cannot
            # trap a later complete frame. No address whitelist or length whitelist.
            while True:
                found = False
                for i in range(len(buf) - 2):
                    n = buf[i + 2]
                    if buf[i] == 0xA5 and n >= 6 and i + n <= len(buf) and buf[i + n - 1] == 0x5A:
                        emit(key, state, "A5_length_5A", buf[i:i + n], offset=i)
                        discard(state, i + n)
                        found = True
                        break
                if not found:
                    break
            if len(buf) > 512:
                discard(state, len(buf)-255)
        elif mode == "delimiter":
            if not delimiter:
                raise ValueError("delimiter mode requires non-empty delimiter")
            while (i := buf.find(delimiter)) >= 0:
                end = i + len(delimiter)
                emit(key, state, "delimiter", buf[:end])
                discard(state, end)
        else:
            while len(buf) > max_frame:
                emit(key, state, "limit_fragment", buf[:max_frame])
                discard(state, max_frame)
            if r.get("timeout") and r.get("rx_idle_us", gap_us) >= gap_us:
                emit(key, state, "uart_timeout")
                buf.clear()
                state["times"].clear()
        if len(buf) > max_frame:
            emit(key, state, "limit_fragment", buf[:max_frame])
            discard(state, max_frame)
    for key, state in states.items():
        if mode not in ("reference", "haier_wifi"):
            emit(key, state, "end_of_capture")
    return sorted(output, key=lambda f: (f.session, f.start_us, f.channel))
