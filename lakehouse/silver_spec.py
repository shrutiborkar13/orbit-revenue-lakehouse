"""What silver expects from each bronze feed: column types, quality rules and CDC settings.

Kept free of Spark so it can be unit-tested against the generator's column lists. A rule is a SQL boolean
expression; a row fails when the expression is false or NULL.
"""
from __future__ import annotations

from dataclasses import dataclass

MONEY = "decimal(18,2)"
RATE = "decimal(18,6)"
CURRENCIES = "('USD', 'EUR', 'GBP')"


@dataclass(frozen=True)
class CdcSpec:
    keys: list[str]
    sequence: str
    delete_when: str | None = None     # SQL condition marking a delete record
    scd1_table: str | None = None      # current-state table
    scd2_table: str | None = None      # full-history table


@dataclass(frozen=True)
class FeedSpec:
    bronze_table: str
    columns: dict[str, str]            # silver column -> Spark type, in source order
    rules: dict[str, str]              # rule name -> SQL boolean expression
    cdc: CdcSpec | None = None
    clean_table: str | None = None     # silver table for non-CDC feeds


USAGE_EVENT_COLUMNS = ["event_id", "customer_id", "subscription_id", "event_ts", "metric", "quantity", "region"]

FEEDS: dict[str, FeedSpec] = {
    "usage_events": FeedSpec(
        bronze_table="usage_events_raw",
        columns={"event_id": "string", "customer_id": "int", "subscription_id": "string",
                 "event_ts": "timestamp", "metric": "string", "quantity": "bigint", "region": "string"},
        rules={
            "event_id_present": "event_id IS NOT NULL",
            "customer_id_present": "customer_id IS NOT NULL",
            "event_ts_present": "event_ts IS NOT NULL",
            "metric_known": "metric IN ('api_calls', 'storage_mb', 'seat_sessions')",
            "quantity_not_negative": "quantity >= 0",
        },
        clean_table="usage_events",
    ),
    "usage_daily": FeedSpec(
        bronze_table="usage_daily_raw",
        columns={"customer_id": "int", "subscription_id": "string", "usage_date": "date",
                 "metric": "string", "quantity": "bigint"},
        rules={
            "customer_id_present": "customer_id IS NOT NULL",
            "usage_date_present": "usage_date IS NOT NULL",
            "quantity_not_negative": "quantity >= 0",
        },
        clean_table="usage_daily_history",
    ),
    "subscriptions": FeedSpec(
        bronze_table="subscription_changes_raw",
        columns={"subscription_id": "string", "customer_id": "int", "contract_id": "string", "plan_id": "string",
                 "monthly_price_usd": MONEY, "discount_pct": "decimal(5,2)", "billing_frequency": "string",
                 "currency": "string", "status": "string", "start_date": "date", "cancel_date": "date",
                 "op": "string", "change_ts": "timestamp"},
        rules={
            "subscription_id_present": "subscription_id IS NOT NULL",
            "change_ts_present": "change_ts IS NOT NULL",
            "op_valid": "op IN ('I', 'U', 'D')",
        },
        cdc=CdcSpec(keys=["subscription_id"], sequence="change_ts", delete_when="op = 'D'",
                    scd1_table="subscriptions", scd2_table="subscriptions_history"),
    ),
    "invoices": FeedSpec(
        bronze_table="invoice_changes_raw",
        columns={"invoice_id": "string", "customer_id": "int", "subscription_id": "string", "invoice_date": "date",
                 "due_date": "date", "period_start": "date", "period_end": "date", "usage_period_start": "date",
                 "usage_period_end": "date", "billing_frequency": "string", "currency": "string",
                 "subscription_amount": MONEY, "overage_amount": MONEY, "total_amount": MONEY, "status": "string",
                 "op": "string", "change_ts": "timestamp"},
        rules={
            "invoice_id_present": "invoice_id IS NOT NULL",
            "change_ts_present": "change_ts IS NOT NULL",
            "currency_known": f"currency IN {CURRENCIES}",
            "total_not_negative": "total_amount >= 0",
            "status_valid": "status IN ('OPEN', 'PAID', 'VOID')",
        },
        cdc=CdcSpec(keys=["invoice_id"], sequence="change_ts", scd1_table="invoices"),
    ),
    "payments": FeedSpec(
        bronze_table="payments_raw",
        columns={"payment_id": "string", "invoice_id": "string", "customer_id": "int", "payment_date": "date",
                 "currency": "string", "amount": MONEY, "method": "string"},
        rules={
            "payment_id_present": "payment_id IS NOT NULL",
            "amount_positive": "amount > 0",
            "currency_known": f"currency IN {CURRENCIES}",
        },
        clean_table="payments",
    ),
    "crm_accounts": FeedSpec(
        bronze_table="crm_accounts_raw",
        columns={"customer_id": "int", "company_name": "string", "industry": "string", "segment": "string",
                 "region": "string", "country": "string", "currency": "string", "account_owner": "string",
                 "signup_date": "date", "updated_at": "timestamp", "op": "string", "change_ts": "timestamp"},
        rules={
            "customer_id_present": "customer_id IS NOT NULL",
            "change_ts_present": "change_ts IS NOT NULL",
            "segment_known": "segment IN ('SMB', 'MidMarket', 'Enterprise')",
            "region_known": "region IN ('NA', 'EMEA', 'APAC')",
        },
        cdc=CdcSpec(keys=["customer_id"], sequence="change_ts", scd2_table="dim_customer"),
    ),
    "crm_contracts": FeedSpec(
        bronze_table="crm_contracts_raw",
        columns={"contract_id": "string", "customer_id": "int", "subscription_id": "string", "plan_id": "string",
                 "start_date": "date", "end_date": "date", "term_months": "int", "billing_frequency": "string",
                 "auto_renew": "boolean", "discount_pct": "decimal(5,2)", "included_api_calls": "bigint",
                 "overage_per_1k_usd": "decimal(10,4)", "signed_date": "date", "op": "string",
                 "change_ts": "timestamp"},
        rules={
            "contract_id_present": "contract_id IS NOT NULL",
            "change_ts_present": "change_ts IS NOT NULL",
        },
        cdc=CdcSpec(keys=["contract_id"], sequence="change_ts", scd1_table="contracts"),
    ),
    "fx_rates": FeedSpec(
        bronze_table="fx_rates_raw",
        columns={"rate_date": "date", "currency": "string", "usd_per_unit": RATE},
        rules={
            "rate_date_present": "rate_date IS NOT NULL",
            "currency_known": f"currency IN {CURRENCIES}",
            "rate_positive": "usd_per_unit > 0",
        },
        clean_table="fx_rates",
    ),
    "budget": FeedSpec(
        bronze_table="budget_raw",
        columns={"month": "date", "region": "string", "segment": "string",
                 "budget_mrr_usd": MONEY, "budget_revenue_usd": MONEY},
        rules={
            "month_present": "month IS NOT NULL",
            "budget_positive": "budget_mrr_usd > 0",
        },
        clean_table="budget",
    ),
}


def quarantine_table(feed: str) -> str:
    return f"quarantine_{feed}"
