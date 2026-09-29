"""Golden parser tests (guide §6.13).

Runs the production extract -> classify -> parse on every saved fixture that has
a human-approved `<key>.expected.json` next to it. Candidates written by
`python -m data_collection test-extract` are `<key>.candidate.json`; rename one to
`.expected.json` only after checking it by hand.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from data_collection.page_pipeline import extract_classify_parse

FIXTURES = Path(__file__).parent / "fixtures"
EXPECTED = sorted(FIXTURES.glob("*/*.expected.json"))


@pytest.mark.parametrize("expected_path", EXPECTED, ids=[p.stem for p in EXPECTED])
def test_parser_matches_expected(expected_path: Path):
    exp = json.loads(expected_path.read_text(encoding="utf-8"))
    meta = exp["_meta"]
    raw = (expected_path.parent / meta["raw_file"]).read_bytes()
    out = extract_classify_parse(raw, meta["content_type"], meta["final_url"],
                                 date.fromisoformat(meta["today"]), meta.get("url"))
    assert out["classification"].page_type == meta["page_type"]
    assert out["parse"] is not None, out["parser_note"]
    assert out["parse"]["facts"] == exp["facts"]
    assert out["parse"]["page_flags"] == exp["page_flags"]
    assert out["parse"]["footnotes"] == exp["footnotes"]


def test_fixture_inventory_is_consistent():
    """Every expected file points at a raw file that exists."""
    for p in EXPECTED:
        meta = json.loads(p.read_text(encoding="utf-8"))["_meta"]
        assert (p.parent / meta["raw_file"]).exists(), p
