"""Cuts a release."""
import json
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "config"


def main():
    found = json.loads((CONFIG / "source.json").read_text())
    (CONFIG / "settings.json").write_text(json.dumps({**found, "version": 1}, indent=2) + "\n")


if __name__ == "__main__":
    main()
