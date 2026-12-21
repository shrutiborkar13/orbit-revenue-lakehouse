"""Bronze layer: one Auto Loader streaming table per landing feed.

Bronze keeps the data exactly as it arrived. Every column stays a string (Auto Loader's default for CSV,
JSON and XML without type inference) and usage events are stored as raw text lines, so a malformed line
is kept, not lost; silver parses, types and quarantines. Each row also carries where and when it was loaded.

Pipeline configuration: `landing_root` (default /Volumes/orbit/landing/files). Default schema: orbit.bronze.
"""
import dlt
from pyspark.sql import functions as F

LANDING = spark.conf.get("landing_root", "/Volumes/orbit/landing/files")


def _autoload(feed: str, file_format: str, extension: str, **options):
    reader = (
        spark.readStream.format("cloudFiles")
        .option("cloudFiles.format", file_format)
        .option("pathGlobFilter", f"*.{extension}")
    )
    if file_format in ("csv", "json", "xml"):
        reader = reader.option("cloudFiles.schemaEvolutionMode", "addNewColumns")
    for key, value in options.items():
        reader = reader.option(key, value)
    return (
        reader.load(f"{LANDING}/{feed}/")
        .withColumn("_source_file", F.col("_metadata.file_path"))
        .withColumn("_ingested_at", F.current_timestamp())
    )


@dlt.table(comment="Raw product usage events, one row per JSON line as received (including malformed lines).")
def usage_events_raw():
    return _autoload("usage_events", "text", "jsonl")


@dlt.table(comment="Daily usage summaries for history days before raw events were kept.")
def usage_daily_raw():
    return _autoload("usage_daily", "csv", "csv", header="true")


@dlt.table(comment="Subscription change records (op I/U/D, change_ts) from the billing database.")
def subscription_changes_raw():
    return _autoload("subscriptions", "csv", "csv", header="true")


@dlt.table(comment="Invoice change records: new, voided, re-issued and paid invoices.")
def invoice_changes_raw():
    return _autoload("invoices", "csv", "csv", header="true")


@dlt.table(comment="Payments received, including some that match no invoice.")
def payments_raw():
    return _autoload("payments", "csv", "csv", header="true")


@dlt.table(comment="CRM account change records from the daily XML export.")
def crm_accounts_raw():
    return _autoload("crm_accounts", "xml", "xml", rowTag="account")


@dlt.table(comment="CRM contract change records from the daily XML export.")
def crm_contracts_raw():
    return _autoload("crm_contracts", "xml", "xml", rowTag="contract")


@dlt.table(comment="Daily FX rates, USD per unit of currency.")
def fx_rates_raw():
    return _autoload("fx_rates", "csv", "csv", header="true")


@dlt.table(comment="Budget by month, region and segment.")
def budget_raw():
    return _autoload("budget", "csv", "csv", header="true")
