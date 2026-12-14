"""Unit tests for pure helpers (FR-011)."""

from __future__ import annotations

from media_transfer import format_well, parse_column, parse_row
from optimize_transfers import parse_well


def test_FR_011_parse_column():
    assert parse_column("A1") == 1
    assert parse_column("H12") == 12


def test_FR_011_parse_row():
    assert parse_row("A1") == "A"
    assert parse_row("h12") == "H"


def test_FR_011_format_well():
    assert format_well(1, "A") == "A1"
    assert format_well(12, "H") == "H12"


def test_FR_011_optimize_parse_well():
    assert parse_well("B07") == ("B", 7)
