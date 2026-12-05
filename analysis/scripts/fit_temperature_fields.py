"""Find affine byte/setpoint hypotheses from annotated Logic snapshots.

Excludes disputed labels, header/checksum and bytes varying within one snapshot.
Uses both changed and unchanged compartment setpoints as cross-controls.
"""
import argparse
from fractions import Fraction
import json
from pathlib import Path


def fit_snapshots(snapshots, excluded=()):
    snapshots=[s for s in snapshots if s['label'] not in excluded]
    candidates=[]
    for channel in (0,1):
        for target in ('reported_fridge_setpoint_c','reported_freezer_setpoint_c'):
            if len({s[target] for s in snapshots})<3:
                continue
            for offset in range(1,19):
                points=[]
                for snapshot in snapshots:
                    groups=snapshot['channels'][channel]['groups']
                    group=next((g for g in groups if g['header']=='AA'),None)
                    if group is None or group.get('count',0)<1 or group.get('checksum_matches')!=group['count']:
                        break
                    values={bytes.fromhex(s['hex'])[offset] for s in group['samples']}
                    if len(values)!=1 or str(offset) in group.get('variables',{}) or offset in group.get('variables',{}):
                        break
                    points.append((snapshot[target],values.pop(),snapshot['label']))
                if len(points)!=len(snapshots):
                    continue
                first=points[0]
                second=next(p for p in points if p[0]!=first[0])
                scale=Fraction(second[1]-first[1],second[0]-first[0])
                intercept=first[1]-scale*first[0]
                if scale and all(y==scale*x+intercept for x,y,label in points):
                    candidates.append(dict(channel=channel,target=target,offset=offset,
                        raw_equals_temperature_times=str(scale),plus=str(intercept),points=points,
                        note='Hypothesis on observed settings only; measured temperatures not inferred.'))
    return candidates


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,default=Path('.local/work/temperature-snapshots.jsonl'))
    parser.add_argument('--corrections',type=Path,default=Path('.local/work/temperature-corrections.jsonl'))
    parser.add_argument('--output',type=Path,default=Path('.local/work/temperature-field-candidates.json'))
    args=parser.parse_args()
    snapshots=[json.loads(line) for line in args.input.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    corrections=[json.loads(line) for line in args.corrections.read_text(encoding='utf-8-sig').splitlines() if line.strip()] if args.corrections.exists() else []
    excluded={r['affected_label'] for r in corrections}
    result=dict(excluded_labels=sorted(excluded),snapshot_count=len(snapshots),candidates=fit_snapshots(snapshots,excluded))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
