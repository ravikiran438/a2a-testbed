# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""a2a-testbed: spec-derived A2A conformance testing."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("a2a-testbed")
except PackageNotFoundError:  # pragma: no cover - running from a source tree
    __version__ = "0+unknown"
