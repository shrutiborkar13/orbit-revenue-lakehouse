from pathlib import Path

from lakehouse.sql_blocks import defined_tables, parse_blocks, referenced_tables

ROOT = Path(__file__).resolve().parents[2]

TEXT = """-- header comment, not a block

-- name: first_one
-- title: How much MRR?
SELECT 1 AS x FROM orbit.gold.kpi_monthly;

-- ===== next section =====

-- name: second
SELECT *
FROM orbit.silver.dim_customer c JOIN orbit.gold.fct_mrr_monthly m USING (customer_id)
"""


def test_parse_blocks():
    blocks = parse_blocks(TEXT)
    assert [b.name for b in blocks] == ["first_one", "second"]
    assert blocks[0].title == "How much MRR?"
    assert blocks[0].sql == "SELECT 1 AS x FROM orbit.gold.kpi_monthly"
    assert blocks[1].title == ""
    assert blocks[1].sql.startswith("SELECT *") and not blocks[1].sql.endswith(";")


def test_referenced_tables():
    assert referenced_tables(parse_blocks(TEXT)[1].sql) == {"orbit.silver.dim_customer", "orbit.gold.fct_mrr_monthly"}


def test_defined_tables():
    tables = defined_tables(ROOT)
    for t in ("orbit.gold.kpi_monthly", "orbit.gold.mrr_bridge_steps", "orbit.gold.renewals_due",
              "orbit.silver.dim_customer", "orbit.silver.contracts", "orbit.silver.quarantine_invoices"):
        assert t in tables, t
