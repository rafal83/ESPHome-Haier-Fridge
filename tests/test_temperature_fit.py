import importlib.util
from pathlib import Path


spec=importlib.util.spec_from_file_location('temperature_fit',Path(__file__).resolve().parents[1]/'analysis/scripts/fit_temperature_fields.py')
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def snapshot(label, fridge, freezer, raw_fridge=None):
    # Synthetic fitting fixture; freezer conversion is not a real-device claim.
    channels=[]
    for channel in (0,1):
        data=bytearray(20)
        data[0]=0xaa
        data[3]=fridge+1 if raw_fridge is None else raw_fridge
        data[4]=freezer+30
        data[-1]=sum(data[:-1])&255
        channels.append(dict(channel=channel,groups=[dict(header='AA',count=3,checksum_matches=3,
                        variables={},samples=[dict(hex=data.hex(' '),count=3)])]))
    return dict(label=label,reported_fridge_setpoint_c=fridge,reported_freezer_setpoint_c=freezer,channels=channels)


def test_fitting_uses_other_compartment_as_cross_control_and_excludes_checksum():
    samples=[snapshot(f'{f}-{z}',f,z) for f in (3,5,7) for z in (-18,-20,-22)]
    found=module.fit_snapshots(samples)
    assert len(found)==4
    assert {(c['channel'],c['target'],c['offset']) for c in found} == {
        (ch,key,offset) for ch in (0,1) for key,offset in
        [('reported_fridge_setpoint_c',3),('reported_freezer_setpoint_c',4)]}
    assert all(c['raw_equals_temperature_times']=='1' for c in found)
    assert all(c['offset']!=19 for c in found)


def test_disputed_annotation_excluded_instead_of_forcing_a_fit():
    samples=[snapshot(str(f),f,-18) for f in (3,5,7)]
    samples.append(snapshot('disputed6',6,-18,raw_fridge=8))
    assert module.fit_snapshots(samples)==[]
    found=module.fit_snapshots(samples,excluded={'disputed6'})
    assert len(found)==2
    assert all(c['offset']==3 and c['plus']=='1' for c in found)


def test_bad_checksum_or_variable_field_cannot_support_fit():
    samples=[snapshot(str(f),f,-18) for f in (3,5,7)]
    for sample in samples:
        for ch in sample['channels']:
            ch['groups'][0]['checksum_matches']=0
    assert module.fit_snapshots(samples)==[]
    samples=[snapshot(str(f),f,-18) for f in (3,5,7)]
    for sample in samples:
        for ch in sample['channels']:
            ch['groups'][0]['variables']={'3':[4,6]}
    assert module.fit_snapshots(samples)==[]
