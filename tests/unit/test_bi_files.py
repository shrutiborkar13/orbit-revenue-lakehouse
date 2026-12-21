import re
from pathlib import Path

import pytest

from lakehouse.sql_blocks import defined_tables, parse_blocks, referenced_tables

ROOT = Path(__file__).resolve().parents[2]
SQL_FILES = sorted((ROOT / "bi").rglob("*.sql"))
KNOWN = defined_tables(ROOT)


def test_bi_files_exist():
    names = {p.relative_to(ROOT).as_posix() for p in SQL_FILES}
    assert {"bi/dashboard_datasets.sql", "bi/genie/example_queries.sql", "bi/genie/benchmarks.sql",
            "bi/cfo_memo_numbers.sql"} <= names


@pytest.mark.parametrize("path", SQL_FILES, ids=lambda p: p.name)
def test_block_names_unique(path):
    names = [b.name for b in parse_blocks(path.read_text())]
    assert names, path
    assert len(names) == len(set(names)), path


@pytest.mark.parametrize("path", SQL_FILES, ids=lambda p: p.name)
def test_bi_queries_reference_known_tables(path):
    for b in parse_blocks(path.read_text()):
        tables = referenced_tables(b.sql)
        assert tables, (path.name, b.name, "no orbit table")
        assert tables <= KNOWN, (path.name, b.name, tables - KNOWN)


@pytest.mark.parametrize("path", SQL_FILES, ids=lambda p: p.name)
def test_one_statement_per_block(path):
    for b in parse_blocks(path.read_text()):
        assert ";" not in re.sub(r"'[^']*'", "", b.sql), (path.name, b.name)


@pytest.mark.parametrize("path", SQL_FILES, ids=lambda p: p.name)
def test_latest_queries_skip_partial_month(path):
    for b in parse_blocks(path.read_text()):
        if b.name.startswith("latest_"):
            assert "NOT is_partial" in b.sql, (path.name, b.name)


@pytest.mark.parametrize("name", ["example_queries.sql", "benchmarks.sql"])
def test_genie_has_ten_titled_questions(name):
    blocks = parse_blocks((ROOT / "bi" / "genie" / name).read_text())
    assert len(blocks) == 10
    assert all(b.title.endswith("?") for b in blocks)
    assert len({b.title for b in blocks}) == 10


def test_genie_instructions_carry_every_metric():
    metrics = re.findall(r"^\| ([^|]+?) \| .+ \| .+ \|$", (ROOT / "docs" / "metrics.md").read_text(), re.M)
    metrics = [m for m in metrics if m not in ("Metric", "---")]
    assert len(metrics) >= 15
    instructions = (ROOT / "bi" / "genie" / "instructions.md").read_text()
    for m in metrics:
        assert m in instructions, m
