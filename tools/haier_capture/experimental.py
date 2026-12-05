"""Explicitly opted-in, one-shot reference version query; unvalidated on fridges.

Separate from collect_serial, which remains receive-only. No arbitrary encoder,
automatic initialization sequence, retries, or appliance control is provided.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import uuid

from .frames import extract
from .serial_capture import serial_module
from .wifi import compare


VERSION_QUERY = bytes.fromhex("ff ff 0a 00 00 00 00 00 00 61 00 07 72")
VERSION_QUERY_CRC = bytes.fromhex("ff ff 0a 40 00 00 00 00 00 61 00 07 b2 ff 55 01")
VARIANTS = {"no_crc": VERSION_QUERY, "crc": VERSION_QUERY_CRC}
SOURCES = [
    "https://github.com/esphome/esphome/blob/2026.11.2/esphome/components/haier/hon_climate.cpp",
    "https://github.com/esphome/esphome/blob/2026.11.2/esphome/components/haier/smartair2_climate.cpp",
    "https://github.com/paveldn/HaierProtocol/blob/d3334a1be24da142dd7fb68c6d2abfd628bfaded/doc/protocol_reference.rst",
    "https://github.com/paveldn/HaierProtocol/blob/d3334a1be24da142dd7fb68c6d2abfd628bfaded/src/protocol/haier_frame_types.h",
]


def probe_version(port, output, allow_unvalidated=False, serial_factory=None, baseline_s=2, observe_s=15,
                  variant="no_crc"):
    if not allow_unvalidated:
        raise ValueError("requires explicit acceptance of an unvalidated refrigerator probe")
    if not 0 <= baseline_s <= 10 or not 0 <= observe_s <= 30:
        raise ValueError("probe windows out of bounds")
    if variant not in VARIANTS:
        raise ValueError("only the two fixed version-request variants are available")
    request = VARIANTS[variant]
    decoded = compare(request)
    if not (decoded.get("valid") and decoded["type"] == 0x61 and decoded["payload_hex"] == "0007"):
        raise ValueError("fixed version request failed validation")
    if serial_factory is None:
        serial_factory = serial_module().Serial
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Refuse reuse: one run, one auditable transcript, never overwrite evidence.
    with path.open("x", encoding="utf-8", newline="\n") as file:
        session = "usb-probe-" + uuid.uuid4().hex
        start = time.monotonic_ns()
        seq = 0
        records = []
        submitted = 0
        errors = []
        status = "not_sent"

        def save(kind, **fields):
            nonlocal seq
            r = dict(v=1, session=session, kind=kind, channel=0, seq=seq,
                     t_us=(time.monotonic_ns()-start)//1000, source="usb_serial",
                     timestamp_source="host_read_monotonic", experimental=True,
                     host_received_utc=datetime.now(timezone.utc).isoformat(), **fields)
            seq += 1
            records.append(r)
            file.write(json.dumps(r) + "\n")
            file.flush()
            return r

        cfg = dict(baud=9600, bits=8, parity=0, stop=1, inverted=None, generation=1, uart=None)
        ser = serial_factory(port=None, baudrate=9600, bytesize=8, parity="N", stopbits=1,
                             timeout=.02, write_timeout=1, xonxoff=False, rtscts=False, dsrdtr=False)
        try:
            ser.dtr = False
            ser.rts = False
            ser.port = port
            ser.open()
            save("hello", port=port, channels=[dict(channel=0, uart=None, tap="CN9.W-TX")],
                 sources=SOURCES, requested_hex=request.hex(), variant=variant, manufacturer_validated=False,
                 validation_scope="Reference AC request only; refrigerator meaning and effects unknown.",
                 operator_opt_in=True, max_write_calls=1, automatic_retries=0,
                 expected_response_type=0x62, physical_tx_target="CN9.W-RX",
                 limitations="USB host timestamps and driver buffers; no measured wire TX or FIFO error counts.")
            save("config", tap="CN9.W-TX", **cfg)

            def receive(seconds):
                until = time.monotonic() + seconds
                count = 0
                while time.monotonic() < until:
                    data = ser.read(min(512, max(1, ser.in_waiting)))
                    if data:
                        save("raw", hex=data.hex(), tap="CN9.W-TX", timeout=0, capture_dropped=0, **cfg)
                        count += len(data)
                return count

            print(f"Experimental version query: {port} 9600 8N1; baseline {baseline_s}s", flush=True)
            if receive(baseline_s):
                status = "skipped_unsolicited_rx_analyze_first"
            else:
                save("marker", label="version_query_intent", hex=request.hex(),
                     note="Intent only; not proof of TX submission or wire transmission.")
                print(f"One write: {request.hex(' ')}", flush=True)
                try:
                    submitted = ser.write(request)
                except Exception:
                    submitted = None  # Timeout may have submitted an unknown prefix. Never retry.
                    raise
                if not isinstance(submitted, int) or not 0 <= submitted <= len(request):
                    submitted = None
                    raise OSError("driver returned an invalid TX byte count; no retry")
                save("tx", hex=request[:submitted].hex(), requested_hex=request.hex(),
                     tap="CN9.W-RX", submitted_bytes=submitted, measured_wire_transmission=False, **cfg)
                status = "version_query_submitted" if submitted == len(request) else "partial_write_no_retry"
                receive(observe_s)
        except Exception as exc:
            errors.append(str(exc))
            save("error", error="experimental_probe_failed", detail=str(exc), tx_bytes_submitted=submitted)
            status = "failed_no_retry"
        finally:
            ser.close()
        raw_bytes = sum(len(r["hex"])//2 for r in records if r["kind"] == "raw")
        parsed = extract(records, "haier_wifi")
        frames = [compare(f.data) for f in parsed]
        responses = [f for f in frames if f.get("valid") and f["type"] == 0x62]
        echoed = any(f.data == request for f in parsed)
        summary = dict(session=session, port=port, output=str(path), status=status, variant=variant,
                       tx_bytes_submitted=submitted, rx_bytes=raw_bytes, version_response_candidates=responses,
                       possible_exact_echo=echoed, errors=errors,
                       conclusion="candidate_version_response_not_validated_fridge_protocol" if responses else
                                  "no_version_response_observed_protocol_unknown")
        save("stats", tx_bytes_submitted=submitted, bytes=raw_bytes, driver_uart_errors=None,
             driver_loss_unknown=True, final=True, status=status, **cfg)
        return summary
