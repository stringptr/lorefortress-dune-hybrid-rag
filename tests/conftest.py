"""Shared fixtures for the unit suite.

The corpus under data/ is gitignored, so tests that validate committed artefacts
against parsed entries must skip on a clean checkout instead of failing.
"""

from __future__ import annotations

import pytest

from scripts import config


@pytest.fixture
def corpus_entries() -> list[dict]:
    path = config.PARSED / "entries.jsonl"
    if not path.exists():
        pytest.skip(f"no parsed corpus at {path}; run `hybridrag parse` first")
    from scripts.parse import load_entries

    return load_entries()
