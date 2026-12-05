"""One fixed documented reference query; explicit unvalidated-device opt-in."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from haier_capture.experimental import probe_version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port")
    parser.add_argument("output", type=Path)
    parser.add_argument("--allow-unvalidated-fridge-probe", action="store_true", required=True)
    parser.add_argument("--variant", choices=["no_crc", "crc"], default="no_crc")
    args = parser.parse_args()
    try:
        result = probe_version(args.port, args.output, args.allow_unvalidated_fridge_probe, variant=args.variant)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 1 if result["errors"] or result["status"] == "partial_write_no_retry" else 0


if __name__ == "__main__":
    raise SystemExit(main())
