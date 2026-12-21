import csv
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from decimal import Decimal

from generator.writers import fmt, write_csv, write_jsonl, write_xml

TRICKY = 'Smith, "Jones" & <Co>'


def test_csv_and_xml_escape_special_names(tmp_path):
    rows = [{"customer_id": 1, "company_name": TRICKY}, {"customer_id": 2, "company_name": "Müller Ägypten GmbH"}]
    cols = ["customer_id", "company_name"]
    assert write_csv(str(tmp_path / "a.csv"), rows, cols) == 2
    with open(tmp_path / "a.csv", encoding="utf-8", newline="") as fh:
        back = list(csv.DictReader(fh))
    assert back[0]["company_name"] == TRICKY

    assert write_xml(str(tmp_path / "a.xml"), "accounts", "account", rows, cols) == 2
    root = ET.parse(tmp_path / "a.xml").getroot()
    assert root.tag == "accounts"
    assert [a.find("company_name").text for a in root] == [TRICKY, "Müller Ägypten GmbH"]


def test_jsonl_counts_lines(tmp_path):
    assert write_jsonl(str(tmp_path / "x" / "a.jsonl"), iter(['{"a":1}', '{"a":2}'])) == 2
    assert (tmp_path / "x" / "a.jsonl").read_text() == '{"a":1}\n{"a":2}\n'
    assert not list((tmp_path / "x").glob(".*"))  # no temp file left behind


def test_fmt():
    assert fmt(None) == ""
    assert fmt(True) == "true"
    assert fmt(Decimal("1.50")) == "1.50"
    assert fmt(date(2026, 1, 2)) == "2026-01-02"
    assert fmt(datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)) == "2026-01-02T03:04:05Z"
