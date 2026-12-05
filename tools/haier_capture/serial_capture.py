"""Receive-only USB UART collection; timestamps are host reads, not wire edges."""
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from queue import Empty, Full, Queue
import threading
import time
import uuid


def serial_module():
    try:
        import serial
    except ImportError as exc:
        raise ValueError('USB serial requires: python -m pip install ".[serial]"') from exc
    return serial


def ports():
    serial_module()
    from serial.tools.list_ports import comports
    return [dict(port=p.device, description=p.description, vid=p.vid, pid=p.pid,
                 serial_number=p.serial_number, manufacturer=p.manufacturer) for p in comports()]


def collect_serial(port, output, duration=None, baud=9600, bits=8, parity="N", stop=1,
                   tap="CN9.W-TX", display=False, queue_size=4096, serial_factory=None,
                   stop_event=None, stop_file=None):
    """Never writes UART data, sends BREAK, or alters adapter EEPROM.

    A dedicated reader feeds a bounded queue independently of file/display IO.
    Queue losses are explicit; driver/FIFO losses and parity errors cannot be
    ruled out by pySerial. Opening a port can change output states even with no
    writes; physical RX-only wiring remains the passive configuration.
    """
    if duration is not None and (not math.isfinite(duration) or duration <= 0):
        raise ValueError("duration must be finite and positive")
    if not 300 <= baud <= 115200 or bits not in (7, 8) or parity not in ("N", "E", "O") or stop not in (1, 2):
        raise ValueError("invalid UART settings")
    if queue_size < 1:
        raise ValueError("queue_size must be positive")
    if tap not in ("CN9.W-TX", "CN9.W-RX", "CN3.D-TX", "CN3.D-RX", "CN4.BUS"):
        raise ValueError("unknown tap label")
    if serial_factory is None:
        serial_factory = serial_module().Serial
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    session = "usb-" + uuid.uuid4().hex
    origin = time.monotonic_ns()
    now_us = lambda: (time.monotonic_ns() - origin) // 1000
    deadline = time.monotonic() + duration if duration is not None else float("inf")
    stopped = stop_event if stop_event is not None else threading.Event()
    done = threading.Event()
    pending = Queue(maxsize=queue_size)
    state = dict(bytes=0, saved_bytes=0, chunks=0, dropped_records=0, dropped_bytes=0,
                 queue_high=0, read_errors=0)
    failure = []
    seq = 0
    seq_lock = threading.Lock()
    cfg = dict(baud=baud, bits=bits, parity={"N": 0, "E": 1, "O": 2}[parity], stop=stop,
               inverted=None, generation=1, uart=None, tap=tap)

    def record(kind, **fields):
        nonlocal seq
        with seq_lock:
            r = dict(v=1, session=session, seq=seq, t_us=now_us(), kind=kind,
                     channel=0, source="usb_serial", timestamp_source="host_read_monotonic", **fields)
            seq += 1
        return r

    # Configure control lines BEFORE open. Drivers may still glitch RTS/DTR;
    # leave them disconnected. Flow control is disabled on all three schemes.
    ser = serial_factory(port=None, baudrate=baud, bytesize=bits, parity=parity, stopbits=stop,
                         timeout=.05, write_timeout=0, xonxoff=False, rtscts=False, dsrdtr=False)
    thread = None
    try:
        ser.dtr = False
        ser.rts = False
        ser.port = port
        with path.open("a", encoding="utf-8", newline="\n") as file:
            ser.open()
            if hasattr(ser, "set_buffer_size"):
                try:
                    ser.set_buffer_size(rx_size=65536)
                except (OSError, NotImplementedError):
                    pass  # Buffer request is platform-specific, never a loss guarantee.

            def save(r):
                r["host_received_utc"] = datetime.now(timezone.utc).isoformat()
                file.write(json.dumps(r, ensure_ascii=True) + "\n")

            save(dict(v=1, kind="hello", session=session, source="usb_serial", port=port,
                      capture_started_utc=datetime.now(timezone.utc).isoformat(),
                      timestamp_source="host_read_monotonic", tx_bytes_submitted=0,
                      channels=[dict(channel=0, uart=None, tap=tap)], settings=cfg,
                      queue_capacity=queue_size, chunk_max_bytes=512,
                      limitations=["USB/OS batching can merge or split wire frames; no per-byte timestamps.",
                                   "Adapter inversion state not read or modified; no software inversion.",
                                   "Driver/FIFO loss and UART error counts unavailable; zero loss unproven.",
                                   "Port opening may discard pre-open data; start before the physical event.",
                                   "TX may drive idle and RTS/DTR may glitch even without UART writes."]))
            save(record("config", **cfg))
            file.flush()

            def receive():
                try:
                    while not stopped.is_set() and time.monotonic() < deadline:
                        data = ser.read(min(512, max(1, ser.in_waiting)))
                        if not data:
                            continue
                        r = record("raw", hex=data.hex(), timeout=0,
                                   capture_dropped=state["dropped_records"], **cfg)
                        state["bytes"] += len(data)
                        state["chunks"] += 1
                        try:
                            pending.put_nowait(r)
                            state["queue_high"] = max(state["queue_high"], pending.qsize())
                        except Full:
                            state["dropped_records"] += 1
                            state["dropped_bytes"] += len(data)
                except Exception as exc:
                    state["read_errors"] += 1
                    failure.append(str(exc))
                finally:
                    done.set()

            thread = threading.Thread(target=receive, name="haier-usb-rx", daemon=True)
            thread.start()
            print(f"Receiving {port} {baud} {bits}{parity}{stop}, tap={tap}, session={session}, file={path}", flush=True)
            interrupted = False
            last_stats = time.monotonic()
            while not done.is_set() or not pending.empty():
                if stop_file is not None and Path(stop_file).exists():
                    stopped.set()
                try:
                    r = pending.get(timeout=.1)
                    save(r)
                    state["saved_bytes"] += len(r["hex"]) // 2
                    file.flush()
                    if display:
                        data = bytes.fromhex(r["hex"])
                        printable = "".join(chr(v) if 32 <= v < 127 else "." for v in data)
                        print(f"{r['t_us']:>14} HEX {data.hex(' ')} DEC {list(data)} ASCII {printable}", flush=True)
                except Empty:
                    file.flush()
                except KeyboardInterrupt:
                    interrupted = True
                    stopped.set()
                if time.monotonic() - last_stats >= 1:
                    save(record("stats", **cfg, **state.copy(), tx_bytes_submitted=0,
                                driver_uart_errors=None, driver_loss_unknown=True, final=False))
                    file.flush()
                    last_stats = time.monotonic()
            thread.join(timeout=1)
            for message in failure:
                save(record("error", error="serial_read_failed", detail=message))
            summary = dict(session=session, port=port, output=str(path), **state,
                           tx_bytes_submitted=0, driver_uart_errors=None, driver_loss_unknown=True,
                           interrupted=interrupted, failure=failure)
            save(record("stats", **cfg, **state, tx_bytes_submitted=0,
                        driver_uart_errors=None, driver_loss_unknown=True, final=True))
            file.flush()
            return summary
    finally:
        stopped.set()
        if thread is not None and thread.is_alive():
            if hasattr(ser, "cancel_read"):
                ser.cancel_read()
            thread.join(timeout=1)
        ser.close()
