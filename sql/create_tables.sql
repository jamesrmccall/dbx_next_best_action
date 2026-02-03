-- Run in Databricks SQL
-- Optionally set catalog/schema before running:
--   USE CATALOG main;
--   CREATE SCHEMA IF NOT EXISTS nba_demo;
--   USE SCHEMA nba_demo;

CREATE SCHEMA IF NOT EXISTS nba_demo;
USE SCHEMA nba_demo;

CREATE TABLE IF NOT EXISTS hcp_profile (
  hcp_id STRING,
  first_name STRING,
  last_name STRING,
  specialty STRING,
  institution STRING,
  city STRING,
  state STRING,
  email STRING,
  phone STRING,
  veeva_id STRING
);

CREATE TABLE IF NOT EXISTS hcp_monthly_rx (
  month DATE,
  hcp_id STRING,
  brand STRING,
  trx_count INT,
  nrx_count INT,
  market_share_pct DOUBLE
);

CREATE TABLE IF NOT EXISTS hcp_monthly_interactions (
  month DATE,
  hcp_id STRING,
  emails_sent INT,
  calls_made INT,
  visits INT,
  info_requests INT,
  last_interaction_sentiment STRING
);

CREATE TABLE IF NOT EXISTS hcp_events (
  event_date DATE,
  hcp_id STRING,
  event_type STRING,
  event_name STRING,
  city STRING,
  state STRING
);

CREATE TABLE IF NOT EXISTS hcp_intent_signals (
  month DATE,
  hcp_id STRING,
  site_visits INT,
  content_downloads INT,
  webinar_signups INT,
  form_fills INT
);

CREATE TABLE IF NOT EXISTS sales_rep_patch (
  rep_id STRING,
  rep_name STRING,
  hcp_id STRING,
  territory STRING
);
