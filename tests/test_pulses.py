import csv
import json

import pytest

from haier_capture.cli import main
from haier_capture.pulses import analyze_pulses, load_runs


# Observed HCR3818ENPT frames, not a universal Haier map.
MESSAGES = [bytes.fromhex(s) for s in (
    'aa0009060c23000002000000000000048000006e',
    '5a0000000000000000000000000000000000005a',
    'aa0000060c230000030000000000000480000066',
    '5a00000001000000000513505f414200000000a5')]


def waveform(messages, glitch=False):
    events = {0: 0}
    time = 1_000_000
    events[time] = 1
    time += 5_000_000
    events[time] = 0
    time += 1_000_000
    for data in messages:
        bits = [bool(byte & (1 << bit)) for byte in data for bit in range(7, -1, -1)] + [0]
        for index, bit in enumerate(bits):
            events[time] = 1
            if glitch and index == 0:
                events[time + 200_000] = 0
                events[time + 202_000] = 1
            time += 3_000_000 if bit else 1_000_000
            events[time] = 0
            time += 1_000_000
        events[time] = 1
        time += 5_000_000
        events[time] = 0
        time += 1_000_000
    events[time] = 0
    return events


def capture(path, a, b=None):
    b = b or {0: 0}
    values = [0, 0]
    with path.open('w', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['Time [s]', 'Channel 0', 'Channel 1'])
        for time in sorted(a.keys() | b.keys()):
            values = [a.get(time, values[0]), b.get(time, values[1])]
            writer.writerow([f'{time/1e9:.9f}', *values])


def test_observed_messages_msb_sum8_and_two_channels(tmp_path):
    path = tmp_path / 'logic.csv'
    capture(path, waveform(MESSAGES[:2]), waveform(MESSAGES[2:]))
    report = analyze_pulses(path)
    assert report['structure_frames'] == report['checksum_matches'] == 4
    assert report['unique_payloads'] == 4
    assert [f['dec'] for f in report['channels'][0]['frames']] == [list(m) for m in MESSAGES[:2]]
    assert all(f['trailing_symbol'] == 0 for c in report['channels'] for f in c['frames'])


def test_corrupt_checksum_preserved_not_silently_discarded(tmp_path):
    bad = MESSAGES[0][:-1] + bytes([MESSAGES[0][-1] ^ 1])
    path = tmp_path / 'corrupt.csv'
    capture(path, waveform([bad]))
    report = analyze_pulses(path)
    assert report['structure_frames'] == 1 and report['checksum_matches'] == 0
    assert report['channels'][0]['frames'][0]['dec'] == list(bad)


def test_glitch_filter_explicit_recovery_and_source_unchanged(tmp_path):
    path = tmp_path / 'glitch.csv'
    capture(path, waveform([MESSAGES[0]], glitch=True))
    original = path.read_bytes()
    filtered = analyze_pulses(path)
    assert filtered['checksum_matches'] == 1
    assert filtered['channels'][0]['frames'][0]['glitch_corrected']
    assert len(filtered['channels'][0]['glitches_removed']) == 1
    assert analyze_pulses(path, glitch_us=0)['structure_frames'] == 0
    assert path.read_bytes() == original


def test_partial_capture_never_becomes_complete_frame(tmp_path):
    path = tmp_path / 'partial.csv'
    events = waveform([MESSAGES[0]])
    times = sorted(events)[:-4]  # remove the closing separator
    capture(path, {t: events[t] for t in times})
    report = analyze_pulses(path)
    assert report['structure_frames'] == 0
    assert report['channels'][0]['frames'] or report['channels'][0]['fragments']


def test_invalid_low_invalidates_structure_even_with_matching_sum(tmp_path):
    path = tmp_path / 'low.csv'
    events = waveform([MESSAGES[0]])
    # Lengthen the first low preceding a data symbol by 1 ms.
    events = {t + (1_000_000 if t >= 7_000_000 else 0): v for t,v in events.items()}
    capture(path, events)
    report = analyze_pulses(path)
    assert report['structure_frames'] == 0
    assert 'invalid_low' in report['channels'][0]['frames'][0]['errors']


def test_csv_validation_and_cli_source_protection(tmp_path):
    path = tmp_path / 'logic.csv'
    capture(path, waveform([MESSAGES[0]]))
    original = path.read_bytes()
    with pytest.raises(SystemExit):
        main(['analyze-pulses', str(path), '--output', str(path)])
    assert path.read_bytes() == original
    output = tmp_path / 'report.md'
    assert main(['analyze-pulses', str(path), '--output', str(output)]) == 0
    assert json.loads(output.with_suffix('.json').read_text())['checksum_matches'] == 1
    path.write_text('Time [s],Channel 0,Channel 1\n0,0,0\n1,1,1\n0.5,0,0\n')
    with pytest.raises(ValueError):
        load_runs(path)


def test_same_timestamp_last_state_wins_without_fictitious_edges(tmp_path):
    path = tmp_path / 'duplicate-time.csv'
    path.write_text('Time [s],Channel 0,Channel 1\n0,0,0\n0.1,1,0\n0.1,0,0\n0.2,0,0\n')
    runs, end, rows = load_runs(path)
    assert runs == [[], []] and end == 200_000_000 and rows == 4


def test_model_profile_opt_in_and_door_roundtrip(tmp_path):
    closed = MESSAGES[0]
    opened = bytearray(closed)
    opened[10] |= 1
    opened[-1] = sum(opened[:-1]) & 255
    path = tmp_path / 'doors.csv'
    capture(path, waveform([closed, opened, closed]))
    generic = analyze_pulses(path)
    assert generic['profile'] is None and generic['field_observations'] == []
    mapped = analyze_pulses(path, profile='hcr3818enpt-cn3')
    assert [o['fields']['fridge_door_open'] for o in mapped['field_observations']] == [False, True, False]
    assert mapped['profile']['board'] == 'Hodgen 0061800967'


def test_profile_rejects_bad_checksum_other_headers_and_unknown_models():
    from haier_capture.profiles import decode_fields
    profile = 'hcr3818enpt-cn3'
    assert decode_fields(MESSAGES[0], profile) == {'fridge_door_open': False, 'auto_set': True,
                                                'fridge_setpoint_c': 5, 'freezer_setpoint_c': -18}
    assert decode_fields(MESSAGES[1], profile) == {}
    assert decode_fields(MESSAGES[0][:-1] + b'\x00', profile) == {}
    assert decode_fields(MESSAGES[0][:-1], profile) == {}
    with pytest.raises(ValueError):
        decode_fields(MESSAGES[0], 'another-fridge')


def test_frames_csv_exports_invalid_checksum_without_fields_and_protects_source(tmp_path):
    path = tmp_path / 'capture.csv'
    bad = MESSAGES[0][:-1] + b'\x00'
    capture(path, waveform([MESSAGES[0], bad]))
    original = path.read_bytes()
    with pytest.raises(SystemExit):
        main(['analyze-pulses', str(path), '--frames-csv', str(path), '--output', str(tmp_path/'report.md')])
    assert path.read_bytes() == original
    output = tmp_path/'frames.csv'
    assert main(['analyze-pulses', str(path), '--frames-csv', str(output), '--profile', 'hcr3818enpt-cn3',
                 '--output', str(tmp_path/'report.md')]) == 0
    with output.open() as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 2 and rows[0]['byte_10'] == '0'
    assert json.loads(rows[0]['fields_json']) == {'fridge_door_open': False, 'auto_set': True,
                                                'fridge_setpoint_c': 5, 'freezer_setpoint_c': -18}
    assert rows[1]['sum8_ok'] == 'False' and json.loads(rows[1]['fields_json']) == {}


@pytest.mark.parametrize('flags,expected', [(3,True),(2,True),(1,False),(0,False),(0xF3,True)])
def test_auto_set_mask_independent_of_lock_and_other_bits(flags, expected):
    from haier_capture.profiles import decode_fields
    data=bytearray(MESSAGES[2])
    data[8]=flags
    data[-1]=sum(data[:-1])&255
    fields=decode_fields(data,'hcr3818enpt-cn3')
    assert fields['auto_set'] is expected and fields['fridge_door_open'] is False
    assert set(fields)=={'auto_set','fridge_door_open','fridge_setpoint_c','freezer_setpoint_c'}


@pytest.mark.parametrize('raw_fridge,fridge,raw_freezer,freezer', [
    (2,1,12,-18),(4,3,12,-18),(6,5,12,-18),(8,7,12,-18),(10,9,12,-18),
    (6,5,8,-22),(6,5,10,-20),(6,5,14,-16),(6,5,16,-14)])
def test_observed_manual_setpoints_decode_without_cross_compartment_change(raw_fridge,fridge,raw_freezer,freezer):
    from haier_capture.profiles import decode_fields
    data=bytearray(MESSAGES[0])
    data[3],data[4],data[8]=raw_fridge,raw_freezer,0
    data[-1]=sum(data[:-1])&255
    fields=decode_fields(data,'hcr3818enpt-cn3')
    assert fields==dict(fridge_door_open=False,auto_set=False,fridge_setpoint_c=fridge,freezer_setpoint_c=freezer)


@pytest.mark.parametrize('raw_fridge,raw_freezer',[(0,0),(7,7),(255,255)])
def test_unobserved_temperature_codes_are_not_extrapolated(raw_fridge,raw_freezer):
    from haier_capture.profiles import decode_fields
    data=bytearray(MESSAGES[0])
    data[3],data[4]=raw_fridge,raw_freezer
    data[-1]=sum(data[:-1])&255
    fields=decode_fields(data,'hcr3818enpt-cn3')
    assert fields==dict(fridge_door_open=False,auto_set=True)
