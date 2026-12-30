# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""Which A2A TCK requirements each a2a-testbed contract covers.

The mapping lives in ``contracts/tck_mapping.json`` with a snapshot of the
TCK's requirement list (ids, spec sections, levels, titles), pinned to a
TCK commit, so reports and the verdict comparison work offline.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

MAPPING_PATH = Path(__file__).resolve().parents[1] / "contracts" / "tck_mapping.json"


@lru_cache(maxsize=1)
def mapping() -> dict[str, Any]:
    return json.loads(MAPPING_PATH.read_text(encoding="utf-8"))


def tck_ids(contract_id: str) -> list[str]:
    """TCK requirement ids ``contract_id`` covers in whole or in part."""
    return list(mapping()["map"].get(contract_id, []))


def requirements() -> dict[str, dict[str, str]]:
    return mapping()["requirements"]


def tck_commit() -> str:
    return mapping()["tck"]["commit"]
