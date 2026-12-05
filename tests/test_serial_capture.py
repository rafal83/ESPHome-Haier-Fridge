import threading
import time

import pytest

from haier_capture.analysis import analyze
from haier_capture.io import load
from haier_capture.serial_capture import collect_serial


class ReceiveOnlyAdapter:
    """No write/BREAK/reset/EEPROM methods: such calls would fail this fixture."""
    def __init__(self, chunks, stopped, fail=False, **settings):
        self.chunks = list(chunks)
        self.stopped = stopped
        self.settings = settings
        self.fail = fail
        self.closed = False
        self.opened = False

    def open(self):
        assert self.dtr is False and self.rts is False
        assert self.settings["port"] is None
        assert not any(self.settings[k] for k in ("xonxoff", "rtscts", "dsrdtr"))
        self.opened = True

    @property
    def in_waiting(self):
        return len(self.chunks[0]) if self.chunks else 0

    def read(self, size):
        if self.fail:
            raise OSError("adapter disconnected")
        if not self.chunks:
            self.stopped.set()
            return b""
        data = self.chunks.pop(0)
        assert size >= len(data)
        return data

    def close(self):
        self.closed = True


def run_capture(tmp_path, chunks, **options):
    stopped = threading.Event()
    adapters = []
    fail = options.pop("fail", False)

    def factory(**settings):
        adapter = ReceiveOnlyAdapter(chunks, stopped, **settings, fail=fail)
        adapters.append(adapter)
        return adapter

    path = tmp_path / "serial.jsonl"
    summary = collect_serial("TEST", path, serial_factory=factory, stop_event=stopped, **options)
    assert adapters[0].closed and adapters[0].opened
    return summary, load(path)


def test_serial_receive_only_metadata_and_binary_roundtrip(tmp_path):
    data = bytes(range(256))
    summary, records = run_capture(tmp_path, [data[:100], data[100:]])
    assert summary["bytes"] == summary["saved_bytes"] == 256
    assert summary["tx_bytes_submitted"] == 0 and not summary["failure"]
    assert records[0]["source"] == "usb_serial" and records[0]["channels"][0]["tap"] == "CN9.W-TX"
    raw = [r for r in records if r["kind"] == "raw"]
    assert b"".join(bytes.fromhex(r["hex"]) for r in raw) == data
    assert all(r["timeout"] == 0 and r["inverted"] is None for r in raw)
    assert all(r["timestamp_source"] == "host_read_monotonic" for r in raw)
    assert records[-1]["kind"] == "stats" and records[-1]["driver_loss_unknown"]
    assert records[-1]["driver_uart_errors"] is None
    assert analyze(records, focus="CN9")["raw_bytes"] == 256


def test_serial_silence_is_recorded_and_inconclusive(tmp_path):
    summary, records = run_capture(tmp_path, [])
    assert summary["bytes"] == 0
    assert [r["kind"] for r in records] == ["hello", "config", "stats"]
    assert analyze(records, focus="CN9")["startup"]["observations"][0]["conclusion"] == "silence_inconclusive_interface_state_unknown"


def test_serial_disconnection_records_error_and_closes_adapter(tmp_path):
    summary, records = run_capture(tmp_path, [], fail=True)
    assert summary["failure"] == ["adapter disconnected"]
    assert summary["read_errors"] == 1
    assert records[-2]["kind"] == "error" and records[-1]["final"]


def test_serial_queue_overflow_is_bounded_and_accounted(tmp_path):
    summary, records = run_capture(tmp_path, [b"\x55" * 512] * 1000, queue_size=1)
    assert summary["queue_high"] <= 1
    assert summary["dropped_records"] > 0
    assert summary["bytes"] == 512000
    assert summary["saved_bytes"] + summary["dropped_bytes"] == summary["bytes"]
    assert records[-1]["dropped_records"] == summary["dropped_records"]


def test_serial_external_stop_drains_and_periodic_stats_preserve_integrity(tmp_path):
    stop_file = tmp_path / "stop"
    adapter = None

    class IdleAdapter(ReceiveOnlyAdapter):
        def read(self, size):
            time.sleep(.01)
            return b""

    def factory(**settings):
        nonlocal adapter
        adapter = IdleAdapter([], threading.Event(), **settings)
        return adapter

    result = []
    path = tmp_path / "idle.jsonl"
    thread = threading.Thread(target=lambda: result.append(collect_serial(
        "TEST", path, serial_factory=factory, stop_file=stop_file)))
    thread.start()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if path.exists():
            # Collector flushes complete lines; tolerate a concurrently written tail.
            records = load(path, allow_truncated=True)
            if any(r["kind"] == "stats" and not r["final"] for r in records):
                break
        time.sleep(.02)
    stop_file.touch()
    thread.join(timeout=3)
    assert not thread.is_alive() and adapter.closed
    assert result[0]["bytes"] == 0
    records = load(path)
    assert any(r["kind"] == "stats" and not r["final"] for r in records)
    report = analyze(records)
    assert report["integrity"]["sessions"][records[0]["session"]]["missing_between"] == 0


@pytest.mark.parametrize("options", [dict(duration=0), dict(duration=float("nan")), dict(baud=0),
                                    dict(bits=9), dict(parity="X"), dict(stop=3), dict(queue_size=0)])
def test_serial_rejects_settings_before_open(tmp_path, options):
    def forbidden(**kwargs):
        pytest.fail("must validate settings before opening")
    with pytest.raises(ValueError):
        collect_serial("TEST", tmp_path / "invalid.jsonl", serial_factory=forbidden, **options)
