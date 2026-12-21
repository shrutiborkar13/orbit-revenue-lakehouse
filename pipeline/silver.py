"""Silver layer: typed, validated, deduplicated and correctly ordered tables built from bronze.

For every feed (settings in lakehouse/silver_spec.py):
  1. a typed view casts the bronze strings and lists the quality rules each row fails (`_failed_rules`);
     the rules are also attached as expectations, so pass/fail counts show in the pipeline UI;
  2. rows that fail any rule go to orbit.silver.quarantine_<feed>, with the rule names;
  3. clean rows go to their silver table: AUTO CDC for change feeds (subscriptions, invoices, contracts,
     customers), a deduplicated streaming table for events and payments, a plain streaming table otherwise.

Pipeline configuration: `catalog` (default orbit). Silver tables are published to <catalog>.silver.
"""
import dlt
from pyspark.sql import functions as F

from lakehouse.silver_spec import FEEDS, quarantine_table

CATALOG = spark.conf.get("catalog", "orbit")
BRONZE = f"{CATALOG}.bronze"
SILVER = f"{CATALOG}.silver"
LINEAGE = ["_source_file", "_ingested_at"]
USAGE_WATERMARK = "4 days"   # 72 h of lateness plus one day of file granularity

# AUTO CDC is the current name of APPLY CHANGES; use whichever this runtime provides.
_auto_cdc = getattr(dlt, "create_auto_cdc_flow", None) or dlt.apply_changes


def _cast(column: str, spark_type: str):
    value = F.when(F.trim(F.col(column).cast("string")) == "", None).otherwise(F.col(column))
    if spark_type == "timestamp":
        return F.to_timestamp(value.cast("string")).alias(column)
    if spark_type == "boolean":
        return F.lower(value.cast("string")).isin("true", "1").alias(column)
    return value.cast(spark_type).alias(column)


def _typed(feed: str):
    spec = FEEDS[feed]
    src = spark.readStream.table(f"{BRONZE}.{spec.bronze_table}")
    if feed == "usage_events":
        # Bronze keeps each JSON line as text; parse it here. Broken lines parse to NULLs and fail the rules.
        schema = "struct<" + ",".join(f"{c}:string" for c in spec.columns) + ">"
        src = src.withColumn("_json", F.from_json("value", schema)).select("*", "_json.*")
    present = set(src.columns)
    cols = [_cast(c, t) if c in present else F.lit(None).cast(t).alias(c) for c, t in spec.columns.items()]
    failed = F.filter(
        F.array(*[F.when(~F.coalesce(F.expr(expr), F.lit(False)), F.lit(name)) for name, expr in spec.rules.items()]),
        lambda x: x.isNotNull(),
    )
    return src.select(*cols, *LINEAGE).withColumn("_failed_rules", failed)


def _register_typed_and_quarantine(feed: str) -> str:
    """Create `<feed>_typed` (view with expectations) and the quarantine table; return the clean view name."""
    spec = FEEDS[feed]

    @dlt.view(name=f"{feed}_typed", comment=f"{feed}: bronze cast to silver types, with failed rule names.")
    @dlt.expect_all(spec.rules)
    def typed():
        return _typed(feed)

    @dlt.table(name=f"{SILVER}.{quarantine_table(feed)}",
               comment=f"{feed} rows that failed at least one quality rule; `_failed_rules` says which.")
    def quarantine():
        return spark.readStream.table(f"{feed}_typed").where(F.size("_failed_rules") > 0)

    @dlt.view(name=f"{feed}_clean", comment=f"{feed} rows that passed every rule.")
    def clean():
        df = spark.readStream.table(f"{feed}_typed").where(F.size("_failed_rules") == 0).drop("_failed_rules")
        cdc = spec.cdc
        if cdc is not None:
            # A record re-delivered with the same key and timestamp is a duplicate; CDC must see it once.
            df = df.dropDuplicates(cdc.keys + [cdc.sequence, "op"])
        return df

    return f"{feed}_clean"


def _register_cdc(feed: str, clean_view: str):
    cdc = FEEDS[feed].cdc
    common = dict(
        source=clean_view,
        keys=cdc.keys,
        sequence_by=F.col(cdc.sequence),
        except_column_list=["op"] + LINEAGE,
    )
    if cdc.delete_when:
        common["apply_as_deletes"] = F.expr(cdc.delete_when)
    if cdc.scd1_table:
        target = f"{SILVER}.{cdc.scd1_table}"
        dlt.create_streaming_table(target, comment=f"Current state per key from {feed} (SCD Type 1).")
        _auto_cdc(target=target, stored_as_scd_type=1, **common)
    if cdc.scd2_table:
        target = f"{SILVER}.{cdc.scd2_table}"
        dlt.create_streaming_table(target, comment=f"Full history from {feed} (SCD Type 2: __START_AT, __END_AT).")
        _auto_cdc(target=target, stored_as_scd_type=2, **common)


# ---- change feeds: AUTO CDC ---------------------------------------------------------------------------
for _feed in ("subscriptions", "invoices", "crm_contracts", "crm_accounts"):
    _register_cdc(_feed, _register_typed_and_quarantine(_feed))


# ---- usage events: deduplicated within a watermark --------------------------------------------------------
_usage_clean = _register_typed_and_quarantine("usage_events")


@dlt.table(name=f"{SILVER}.usage_events",
           comment="Product usage events, one row per event_id; late events up to 72 h are kept.")
def usage_events():
    return (
        spark.readStream.table(_usage_clean)
        .withWatermark("event_ts", USAGE_WATERMARK)
        .dropDuplicatesWithinWatermark(["event_id"])
    )


# ---- payments: one row per payment_id ----------------------------------------------------------------
_payments_clean = _register_typed_and_quarantine("payments")


@dlt.table(name=f"{SILVER}.payments", comment="Payments, one row per payment_id; some match no invoice.")
def payments():
    return spark.readStream.table(_payments_clean).dropDuplicates(["payment_id"])


# ---- plain streaming tables ----------------------------------------------------------------------------
def _register_plain(feed: str):
    clean_view = _register_typed_and_quarantine(feed)

    @dlt.table(name=f"{SILVER}.{FEEDS[feed].clean_table}", comment=f"Clean {feed}.")
    def plain():
        return spark.readStream.table(clean_view)


for _feed in ("fx_rates", "budget", "usage_daily"):
    _register_plain(_feed)


# ---- daily usage: history summaries + aggregated events ------------------------------------------------
@dlt.table(name=f"{SILVER}.usage_daily",
           comment="Usage per customer, day and metric: history summaries, then totals of raw events after them.")
def usage_daily():
    keys = ["customer_id", "subscription_id", "usage_date", "metric"]
    history = (
        spark.read.table(f"{SILVER}.usage_daily_history")
        .select(*keys, "quantity").withColumn("source", F.lit("daily_summary"))
    )
    events = (
        spark.read.table(f"{SILVER}.usage_events")
        .withColumn("usage_date", F.to_date("event_ts"))
        .groupBy(*keys).agg(F.sum("quantity").alias("quantity"))
        .withColumn("source", F.lit("events"))
    )
    cutoff = history.agg(F.max("usage_date").alias("_cutoff"))
    events = (
        events.crossJoin(cutoff)
        .where(F.col("_cutoff").isNull() | (F.col("usage_date") > F.col("_cutoff")))
        .drop("_cutoff")
    )
    return history.unionByName(events)
