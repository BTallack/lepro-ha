"""Prints what the Bluetooth integration of the installed Home Assistant needs, for pip."""

import json
from pathlib import Path

import homeassistant

for name in ("bluetooth", "bluetooth_adapters", "usb"):
    manifest = json.loads((Path(homeassistant.__file__).parent / "components" / name / "manifest.json").read_text())
    print("\n".join(manifest.get("requirements", [])))
