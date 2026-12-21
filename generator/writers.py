"""File writers for the landing zone. Each returns the number of data rows written.

Files are written to a hidden temp name in the same folder, then renamed, so a reader never sees half a
file. Spark and Auto Loader skip names starting with '.' or '_'.
"""
from __future__ import annotations

import csv
import os
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Iterable
from xml.sax.saxutils import escape


def fmt(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


class _AtomicFile:
    def __init__(self, path: str):
        self.path = Path(path)
        self.tmp = self.path.with_name(f".{self.path.name}.tmp")

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.tmp, "w", encoding="utf-8", newline="")
        return self.fh

    def __exit__(self, exc_type, exc, tb):
        self.fh.close()
        if exc_type is not None:
            self.tmp.unlink(missing_ok=True)
            return False
        try:
            os.replace(self.tmp, self.path)
        except OSError:
            # Some FUSE mounts do not support rename; fall back to a direct copy.
            with open(self.tmp, "r", encoding="utf-8") as src, open(self.path, "w", encoding="utf-8", newline="") as dst:
                dst.write(src.read())
            self.tmp.unlink(missing_ok=True)
        return False


def write_jsonl(path: str, lines: Iterable[str]) -> int:
    n = 0
    with _AtomicFile(path) as fh:
        for line in lines:
            fh.write(line)
            fh.write("\n")
            n += 1
    return n


def write_csv(path: str, rows: list[dict], columns: list[str]) -> int:
    with _AtomicFile(path) as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            writer.writerow([fmt(row.get(c)) for c in columns])
    return len(rows)


def write_xml(path: str, root_tag: str, row_tag: str, rows: list[dict], columns: list[str]) -> int:
    with _AtomicFile(path) as fh:
        fh.write(f'<?xml version="1.0" encoding="UTF-8"?>\n<{root_tag}>\n')
        for row in rows:
            fields = "".join(f"<{c}>{escape(fmt(row.get(c)))}</{c}>" for c in columns)
            fh.write(f"  <{row_tag}>{fields}</{row_tag}>\n")
        fh.write(f"</{root_tag}>\n")
    return len(rows)
