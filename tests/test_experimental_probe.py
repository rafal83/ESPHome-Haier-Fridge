import time

import pytest

from haier_capture.experimental import VERSION_QUERY, VERSION_QUERY_CRC, probe_version
from haier_capture.io import load
from haier_capture.wifi import compare


class ProbeAdapter:
    def __init__(self, reply=b"", partial=None, failure=False, **settings):
        self.settings = settings
        self.reply = reply
        self.pending = b""
        self.partial = partial
        self.failure = failure
        self.writes = []
        self.closed = False

    def open(self):
        assert self.dtr is False and self.rts is False
        assert self.settings["baudrate"] == 9600
        assert not self.settings["xonxoff"] and not self.settings["rtscts"]

    @property
    def in_waiting(self):
        return len(self.pending)

    def read(self, size):
        time.sleep(.0001)
        data, self.pending = self.pending[:size], self.pending[size:]
        return data

    def write(self, data):
        self.writes.append(data)
        if self.failure:
            raise OSError("write failed after unknown prefix")
        self.pending = self.reply
        return len(data) if self.partial is None else self.partial

    def close(self):
        self.closed = True


def test_experimental_opt_in_required_before_open(tmp_path):
    def forbidden(**settings):
        pytest.fail("must not touch hardware without opt-in")
    with pytest.raises(ValueError):
        probe_version("TEST", tmp_path / "not-created.jsonl", serial_factory=forbidden)
    assert not (tmp_path / "not-created.jsonl").exists()


@pytest.mark.parametrize("partial,failure", [(None, False), (2, False), (None, True)])
def test_one_exact_write_only_no_retry_even_when_partial_or_failed(tmp_path, partial, failure):
    adapter = None

    def factory(**settings):
        nonlocal adapter
        adapter = ProbeAdapter(reply=VERSION_QUERY, partial=partial, failure=failure, **settings)
        return adapter

    path = tmp_path / "probe.jsonl"
    result = probe_version("TEST", path, True, factory, baseline_s=.001, observe_s=.005)
    assert adapter.writes == [VERSION_QUERY] and adapter.closed
    assert compare(VERSION_QUERY)["valid"] and compare(VERSION_QUERY)["type"] == 0x61
    assert result["version_response_candidates"] == []  # Echo is not a response.
    records = load(path)
    if failure:
        assert result["tx_bytes_submitted"] is None and result["errors"]
        assert not any(r["kind"] == "tx" for r in records)
    else:
        assert result["possible_exact_echo"]
        submitted = len(VERSION_QUERY) if partial is None else partial
        assert result["tx_bytes_submitted"] == submitted
        assert [r["hex"] for r in records if r["kind"] == "tx"] == [VERSION_QUERY[:submitted].hex()]
    with pytest.raises(FileExistsError):
        probe_version("TEST", path, True, factory, baseline_s=0, observe_s=0)
    assert len(adapter.writes) == 1


def test_unsolicited_input_aborts_without_write(tmp_path):
    adapter = None

    def factory(**settings):
        nonlocal adapter
        adapter = ProbeAdapter(**settings)
        adapter.pending = b"\x55"
        return adapter

    result = probe_version("TEST", tmp_path / "unsolicited.jsonl", True, factory, baseline_s=.005, observe_s=0)
    assert not adapter.writes and adapter.closed
    assert result["rx_bytes"] == 1 and result["status"] == "skipped_unsolicited_rx_analyze_first"


def test_crc_variant_stuffs_crc_ff_and_submits_once(tmp_path):
    adapters = []

    def factory(**settings):
        adapter = ProbeAdapter(**settings)
        adapters.append(adapter)
        return adapter

    decoded = compare(VERSION_QUERY_CRC)
    assert decoded["valid"] and decoded["crc_ok"] and decoded["type"] == 0x61
    assert decoded["logical_hex"].endswith("b2ff01") and VERSION_QUERY_CRC.endswith(b"\xff\x55\x01")
    result = probe_version("TEST", tmp_path / "crc.jsonl", True, factory,
                           baseline_s=0, observe_s=0, variant="crc")
    assert adapters[0].writes == [VERSION_QUERY_CRC]
    assert result["tx_bytes_submitted"] == 16
    with pytest.raises(ValueError):
        probe_version("TEST", tmp_path / "arbitrary.jsonl", True, factory, variant="control")
    assert len(adapters) == 1
