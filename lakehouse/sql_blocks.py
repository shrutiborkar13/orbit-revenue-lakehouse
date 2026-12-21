"""Named SQL blocks: how the repo stores every query a front end uses (dashboard, Genie, memo).

A block starts at a line `-- name: <snake_name>`, may have `-- title: <text>` on the next line, and runs to
the next block. Unit tests check names and table references; tests/databricks/check_bi.py runs every block.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

NAME = re.compile(r"^--\s*name:\s*([a-z0-9_]+)\s*$")
TITLE = re.compile(r"^--\s*title:\s*(.+?)\s*$")
TABLE = re.compile(r"\borbit\.(gold|silver|ops)\.([a-z0-9_]+)\b")
MV = re.compile(r"CREATE\s+OR\s+REFRESH\s+MATERIALIZED\s+VIEW\s+(orbit\.gold\.[a-z0-9_]+)", re.I)


@dataclass(frozen=True)
class SqlBlock:
    name: str
    title: str
    sql: str


def parse_blocks(text: str) -> list[SqlBlock]:
    blocks: list[SqlBlock] = []
    name, title, lines = None, "", []

    def flush():
        if name:
            body = list(lines)
            while body and (not body[-1].strip() or body[-1].strip().startswith("--")):
                body.pop()   # section headers and blank lines before the next block are not part of this one
            sql = "\n".join(body).strip().rstrip(";").strip()
            blocks.append(SqlBlock(name, title, sql))

    for line in text.splitlines():
        m = NAME.match(line.strip())
        if m:
            flush()
            name, title, lines = m.group(1), "", []
            continue
        if name is None:
            continue
        t = TITLE.match(line.strip())
        if t and not lines:
            title = t.group(1)
            continue
        lines.append(line)
    flush()
    return blocks


def referenced_tables(sql: str) -> set[str]:
    return {f"orbit.{schema}.{table}" for schema, table in TABLE.findall(sql)}


def defined_tables(repo_root: Path) -> set[str]:
    """Every gold table the pipeline SQL defines, plus every silver table the silver pipeline publishes."""
    from lakehouse.silver_spec import FEEDS, quarantine_table

    tables = set()
    for f in sorted((repo_root / "pipeline").glob("*.sql")):
        tables |= set(MV.findall(f.read_text()))
    for feed, spec in FEEDS.items():
        tables.add(f"orbit.silver.{quarantine_table(feed)}")
        if spec.clean_table:
            tables.add(f"orbit.silver.{spec.clean_table}")
        if spec.cdc:
            for t in (spec.cdc.scd1_table, spec.cdc.scd2_table):
                if t:
                    tables.add(f"orbit.silver.{t}")
    tables.add("orbit.silver.usage_daily")
    tables.add("orbit.ops.reconciliation_checks")
    return tables
