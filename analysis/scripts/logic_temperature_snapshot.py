"""Capture a steady temperature-setting state reported by the operator; no TX."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
from haier_capture.pulses import analyze_pulses,markdown_pulses,write_frames_csv
from logic_capture import main as capture_main


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-id', help='physical analyzer id; omit if exactly one is connected')
    parser.add_argument('--label',required=True)
    parser.add_argument('--fridge',required=True,type=int,help='operator-reported displayed setpoint')
    parser.add_argument('--freezer',required=True,type=int,help='operator-reported displayed setpoint')
    args=parser.parse_args()
    if not args.label.replace('-','').isalnum():
        parser.error('label must contain only letters, digits and hyphens')
    directory=ROOT/'.local/captures'/('temperature-'+args.label+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    command=['--seconds','5','--rate','2000000','--output',str(directory)]
    if args.device_id: command.extend(['--device-id',args.device_id])
    capture_main(command)
    annotation=dict(label=args.label,reported_fridge_setpoint_c=args.fridge,reported_freezer_setpoint_c=args.freezer,
                    provenance='operator report; not decoded temperature measurements',source=str(directory/'digital.csv'))
    (directory/'operator-state.json').write_text(json.dumps(annotation,indent=2),encoding='utf-8')
    report=analyze_pulses(directory/'digital.csv',profile='hcr3818enpt-cn3')
    (directory/'decoded.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    (directory/'decoded.md').write_text(markdown_pulses(report),encoding='utf-8')
    write_frames_csv(report,directory/'decoded.frames.csv')
    summary=dict(**annotation,valid_frames=report['checksum_matches'],channels=[dict(channel=c['channel'],groups=c['groups']) for c in report['channels']])
    with (ROOT/'.local/work/temperature-snapshots.jsonl').open('a',encoding='utf-8') as file:
        file.write(json.dumps(summary)+'\n')
    print(json.dumps(summary,indent=2),flush=True)


if __name__=='__main__':
    main()
