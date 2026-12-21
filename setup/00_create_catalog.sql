-- Run in the Databricks SQL editor after creating the `orbit` catalog in Catalog Explorer
-- (Catalog > + > Create catalog > name: orbit > Use default storage). In Free Edition, CREATE CATALOG
-- in SQL usually fails without a managed location, so the catalog itself is created in the UI.

CREATE SCHEMA IF NOT EXISTS orbit.landing COMMENT 'Raw files dropped by the generator';
CREATE SCHEMA IF NOT EXISTS orbit.bronze  COMMENT 'Raw, append-only tables loaded by Auto Loader';
CREATE SCHEMA IF NOT EXISTS orbit.silver  COMMENT 'Cleaned, typed, deduplicated tables';
CREATE SCHEMA IF NOT EXISTS orbit.gold    COMMENT 'Finance-ready tables for BI and Genie';
CREATE SCHEMA IF NOT EXISTS orbit.ops     COMMENT 'Run log and reconciliation checks';

CREATE VOLUME IF NOT EXISTS orbit.landing.files COMMENT 'Landing zone: one folder per feed and day';
