"""Create local example secrets once; never overwrite existing credentials."""
import argparse
import base64
import os
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--diagnostics", action="store_true", help="also prepare the advanced UART examples")
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
directories = [root / "examples"]
if args.diagnostics:
    directories.append(root / "analysis/examples")
for directory in directories:
    target = directory / "secrets.yaml"
    relative = target.relative_to(root)
    if target.exists():
        print(f"{relative} already exists; preserved")
        continue
    source = target.with_name("secrets.example.yaml").read_text(encoding="utf-8")
    source = source.replace("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=", base64.b64encode(os.urandom(32)).decode())
    source = source.replace("CHANGE_ME_BEFORE_FLASHING", base64.urlsafe_b64encode(os.urandom(24)).decode())
    target.write_text(source, encoding="utf-8")
    print(f"Created {relative}; configure Wi-Fi before flashing")
