"""Capture two labelled inputs through an existing Logic 2 server; real devices only."""
import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
import time


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="identify app and physical devices; no capture")
    parser.add_argument("--device-id")
    parser.add_argument("--seconds", type=float, default=5)
    parser.add_argument("--rate", type=int, default=2_000_000)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--channels", type=int, nargs=2, default=[0, 1], help="two physical digital input indices")
    parser.add_argument("--tap-0", default="CN3.D-TX", help="label for first selected input")
    parser.add_argument("--tap-1", default="CN3.D-RX", help="label for second selected input")
    parser.add_argument("--stop-file", type=Path, help="manual capture until this local file exists or --seconds expires")
    args = parser.parse_args(argv)
    if not math.isfinite(args.seconds) or not 0 < args.seconds <= 300 or not 100_000 <= args.rate <= 24_000_000:
        parser.error("capture must be 0..300 seconds and sample rate 100 kHz..24 MHz")
    if args.stop_file is not None and args.stop_file.exists():
        parser.error("stop file already exists; choose a fresh path")
    if len(set(args.channels)) != 2 or any(ch < 0 or ch > 15 for ch in args.channels):
        parser.error("channels must be two distinct digital input indices 0..15")
    from saleae import automation
    with automation.Manager.connect(address="127.0.0.1", port=10430, connect_timeout_seconds=5) as manager:
        devices = manager.get_devices(include_simulation_devices=False)
        info = dict(app=asdict(manager.get_app_info()), devices=[asdict(d) for d in devices])
        print(json.dumps(info, default=str, indent=2), flush=True)
        if args.list:
            return 0
        devices = [d for d in devices if not d.is_simulation and
                   (args.device_id is None or d.device_id == args.device_id)]
        if len(devices) != 1:
            raise ValueError("Exactly one physical device must match; refusing simulation or ambiguous selection")
        directory = (args.output or Path(__file__).resolve().parents[2] / ".local/captures" /
                     ("logic-direct-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))).resolve()
        directory.mkdir(parents=True, exist_ok=False)
        manifest = dict(**info, device_id=devices[0].device_id, simulation=False,
                        started_utc=datetime.now(timezone.utc).isoformat(), duration_requested_s=args.seconds,
                        digital_sample_rate_requested=args.rate,
                        channels={str(ch): tap for ch, tap in zip(args.channels, [args.tap_0, args.tap_1])},
                        mode="digital_input_capture", status="starting")
        manifest["stop_file"] = str(args.stop_file.resolve()) if args.stop_file else None
        def persist():
            (directory / "manifest.json").write_text(json.dumps(manifest, default=str, indent=2), encoding="utf-8")
        persist()
        try:
            with manager.start_capture(
                device_id=devices[0].device_id,
                device_configuration=automation.LogicDeviceConfiguration(
                    enabled_digital_channels=args.channels, digital_sample_rate=args.rate),
                capture_configuration=automation.CaptureConfiguration(
                    capture_mode=automation.ManualCaptureMode() if args.stop_file else
                                 automation.TimedCaptureMode(duration_seconds=args.seconds)),
            ) as capture:
                manifest.update(status="capturing", capture_start_ack_utc=datetime.now(timezone.utc).isoformat())
                persist()
                print(f"Capturing {args.seconds:g} s at {args.rate} samples/s -> {directory}", flush=True)
                if args.stop_file:
                    deadline = time.monotonic() + args.seconds
                    while time.monotonic() < deadline and not args.stop_file.exists():
                        time.sleep(.1)
                    capture.stop()
                else:
                    capture.wait()
                capture.save_capture(filepath=str(directory / "capture.sal"))
                manifest["status"] = "native_saved"
                persist()
                capture.export_raw_data_csv(directory=str(directory), digital_channels=args.channels)
            manifest.update(status="complete", completed_utc=datetime.now(timezone.utc).isoformat())
            persist()
            print(f"Saved native capture and CSV: {directory}", flush=True)
        except Exception as exc:
            manifest.update(status="failed", error=str(exc))
            persist()
            raise
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Logic capture failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
