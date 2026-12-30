# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""Refresh the TCK requirement snapshot in contracts/tck_mapping.json.

Run with the TCK's own Python (it imports the TCK's requirement modules),
from anywhere:

    /path/to/a2a-tck/.venv/bin/python scripts/snapshot_tck_requirements.py /path/to/a2a-tck

It rewrites ``requirements`` and ``tck.commit`` and reports mapped ids the
TCK no longer defines. ``map`` is edited by hand; afterwards run
scripts/gen_tck_mapping_doc.py.
"""

from __future__ import annotations

import importlib
import json
import pkgutil
import subprocess
import sys
from pathlib import Path

MAPPING = Path(__file__).resolve().parents[1] / "src/a2a_testbed/contracts/tck_mapping.json"


def main(tck_root: Path) -> int:
    sys.path.insert(0, str(tck_root))
    import tck.requirements as package

    found: dict[str, dict[str, str]] = {}
    for module in pkgutil.iter_modules(package.__path__):
        loaded = importlib.import_module(f"tck.requirements.{module.name}")
        for value in vars(loaded).values():
            if not isinstance(value, (list, tuple)):
                continue
            for req in value:
                if all(hasattr(req, a) for a in ("id", "section", "level", "title")):
                    found.setdefault(
                        req.id,
                        {"section": req.section, "level": req.level.value, "title": req.title},
                    )
    commit = subprocess.run(
        ["git", "-C", str(tck_root), "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    data = json.loads(MAPPING.read_text(encoding="utf-8"))
    data["tck"]["commit"] = commit
    data["requirements"] = dict(sorted(found.items()))
    MAPPING.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    gone = sorted({i for ids in data["map"].values() for i in ids} - set(found))
    print(f"{len(found)} requirements at {commit}")
    if gone:
        print("mapped ids the TCK no longer defines:", ", ".join(gone))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]).resolve()))
