import json
from queue import Queue
import socket
import threading

import pytest
from haier_capture.cli import main
from haier_capture.demo import demo_records
from haier_capture.io import collect, load, replay, validate, write


def test_replay_roundtrip_tcp(tmp_path):
    records = demo_records()
    ready = Queue()
    error = []

    def serve():
        try:
            replay(records, port=0, speed=10000, ready=ready.put)
        except Exception as e:
            error.append(e)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    port = ready.get(timeout=5)
    output = tmp_path / "capture.jsonl"
    assert collect("127.0.0.1", port, output, duration=5, reconnect=False) == len(records)
    thread.join(5)
    assert not thread.is_alive() and not error
    got = load(output)
    assert [r.get("hex") for r in got] == [r.get("hex") for r in records]
    assert "host_received_utc" in got[0]


def test_network_partial_lines_and_partial_tail(tmp_path):
    ready = Queue()
    record = demo_records()[1]

    def serve():
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            ready.put(server.getsockname()[1])
            conn, _ = server.accept()
            with conn:
                line = (json.dumps(record)+"\n").encode()
                for part in (line[:3], line[3:17], line[17:], b'{"partial":'):
                    conn.sendall(part)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    output = tmp_path / "partial.jsonl"
    collect("127.0.0.1", ready.get(timeout=5), output, duration=3, reconnect=False)
    thread.join(5)
    assert len(load(output)) == 1
    with output.open("a") as f:
        f.write('{"v":1')
    with pytest.raises(ValueError):
        load(output)
    assert len(load(output, allow_truncated=True)) == 1


def test_validation_limits_and_cli_end_to_end(tmp_path):
    with pytest.raises(ValueError):
        validate(dict(v=2, kind="hello"))
    r = demo_records()[1]
    r["hex"] = "00"*4097
    with pytest.raises(ValueError):
        validate(r)
    capture = tmp_path / "demo.jsonl"
    report = tmp_path / "report.md"
    assert main(["demo", str(capture)]) == 0
    assert main(["analyze", str(capture), "--output", str(report)]) == 0
    assert report.exists() and report.with_suffix(".json").exists()
    marked = tmp_path / "marked.jsonl"
    assert main(["mark", str(capture), str(marked), "--session", "synthetic", "--at-us", "2000000", "--label", "test"]) == 0
    assert load(marked)[-1]["label"] == "test"


def test_report_never_overwrites_capture(tmp_path):
    capture = tmp_path / "capture.json"
    write(capture, demo_records())
    original = capture.read_bytes()
    with pytest.raises(SystemExit):
        main(["analyze", str(capture), "--output", str(capture.with_suffix(".md"))])
    assert capture.read_bytes() == original


def test_reconnect_duration_is_bounded(tmp_path):
    # Reserve then release an ephemeral port to test refusal, without waiting
    # forever for a disconnected ESP32. No changes to network state required.
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        assert collect("127.0.0.1", port, tmp_path / "offline.jsonl", duration=.1) == 0
