-- Gold tables for richer account scoring, prioritization, and NBA context

CREATE OR REPLACE TABLE hcp_rx_agg_3m AS
WITH rx_base AS (
  SELECT
    r.*,
    max(r.month) OVER (PARTITION BY r.hcp_id) AS max_month
  FROM hcp_monthly_rx r
),
rx_window AS (
  SELECT *
  FROM rx_base
  WHERE month BETWEEN add_months(max_month, -2) AND max_month
),
rx_trend AS (
  SELECT
    hcp_id,
    max_month,
    sum(trx_count) AS trx_last_3m,
    sum(nrx_count) AS nrx_last_3m,
    avg(market_share_pct) AS avg_share_last_3m,
    sum(CASE WHEN month = add_months(max_month, -2) THEN trx_count ELSE 0 END) AS trx_m3,
    sum(CASE WHEN month = max_month THEN trx_count ELSE 0 END) AS trx_m1
  FROM rx_window
  GROUP BY hcp_id, max_month
)
SELECT
  hcp_id,
  trx_last_3m,
  nrx_last_3m,
  avg_share_last_3m,
  trx_m3,
  trx_m1,
  CASE WHEN trx_m3 = 0 THEN 0.0 ELSE (trx_m1 - trx_m3) / trx_m3 END AS trx_growth_pct
FROM rx_trend;

CREATE OR REPLACE TABLE hcp_interaction_agg_3m AS
WITH base AS (
  SELECT
    i.*,
    max(i.month) OVER (PARTITION BY i.hcp_id) AS max_month
  FROM hcp_monthly_interactions i
),
windowed AS (
  SELECT *
  FROM base
  WHERE month BETWEEN add_months(max_month, -2) AND max_month
),
lifetime AS (
  SELECT
    hcp_id,
    max(
      CASE
        WHEN coalesce(emails_sent, 0) + coalesce(calls_made, 0) + coalesce(visits, 0) + coalesce(info_requests, 0) > 0
        THEN cast(date_add(month, 27) AS DATE)
      END
    ) AS last_touch_date
  FROM hcp_monthly_interactions
  GROUP BY hcp_id
)
SELECT
  w.hcp_id,
  sum(w.emails_sent) AS emails_last_3m,
  sum(w.calls_made) AS calls_last_3m,
  sum(w.visits) AS visits_last_3m,
  sum(w.info_requests) AS info_requests_last_3m,
  max_by(w.last_interaction_sentiment, w.month) AS last_sentiment,
  coalesce(l.last_touch_date, cast(date_add(max(w.max_month), 27) AS DATE)) AS last_touch_date,
  datediff(current_date(), coalesce(l.last_touch_date, cast(date_add(max(w.max_month), 27) AS DATE))) AS days_since_last_touch
FROM windowed w
LEFT JOIN lifetime l ON w.hcp_id = l.hcp_id
GROUP BY w.hcp_id, l.last_touch_date;

CREATE OR REPLACE TABLE hcp_intent_agg_3m AS
WITH base AS (
  SELECT
    s.*,
    max(s.month) OVER (PARTITION BY s.hcp_id) AS max_month
  FROM hcp_intent_signals s
),
windowed AS (
  SELECT *
  FROM base
  WHERE month BETWEEN add_months(max_month, -2) AND max_month
)
SELECT
  hcp_id,
  sum(site_visits) AS site_visits_last_3m,
  sum(content_downloads) AS content_downloads_last_3m,
  sum(webinar_signups) AS webinar_signups_last_3m,
  sum(form_fills) AS form_fills_last_3m
FROM windowed
GROUP BY hcp_id;

CREATE OR REPLACE TABLE hcp_event_agg AS
SELECT
  hcp_id,
  max(event_date) AS last_event_date,
  min(CASE WHEN event_date >= current_date() THEN event_date END) AS next_event_date
FROM hcp_events
GROUP BY hcp_id;

CREATE OR REPLACE TABLE hcp_signals_gold AS
WITH base_signals AS (
  SELECT
    p.hcp_id,
    coalesce(rx.trx_last_3m, 0) AS trx_last_3m,
    coalesce(rx.nrx_last_3m, 0) AS nrx_last_3m,
    coalesce(rx.avg_share_last_3m, 0.0) AS avg_share_last_3m,
    coalesce(rx.trx_m3, 0) AS trx_m3,
    coalesce(rx.trx_m1, 0) AS trx_m1,
    coalesce(rx.trx_growth_pct, 0.0) AS trx_growth_pct,
    coalesce(i.emails_last_3m, 0) AS emails_last_3m,
    coalesce(i.calls_last_3m, 0) AS calls_last_3m,
    coalesce(i.visits_last_3m, 0) AS visits_last_3m,
    coalesce(i.info_requests_last_3m, 0) AS info_requests_last_3m,
    coalesce(i.last_sentiment, 'neutral') AS last_sentiment,
    coalesce(i.last_touch_date, current_date()) AS last_touch_date,
    coalesce(i.days_since_last_touch, 999) AS days_since_last_touch,
    coalesce(s.site_visits_last_3m, 0) AS site_visits_last_3m,
    coalesce(s.content_downloads_last_3m, 0) AS content_downloads_last_3m,
    coalesce(s.webinar_signups_last_3m, 0) AS webinar_signups_last_3m,
    coalesce(s.form_fills_last_3m, 0) AS form_fills_last_3m,
    coalesce(e.next_event_date, date_add(coalesce(i.last_touch_date, current_date()), 21)) AS next_event_date,
    CASE
      WHEN coalesce(i.visits_last_3m, 0) >= greatest(coalesce(i.calls_last_3m, 0), coalesce(i.emails_last_3m, 0), coalesce(i.info_requests_last_3m, 0)) THEN 'Field visit'
      WHEN coalesce(i.calls_last_3m, 0) >= greatest(coalesce(i.emails_last_3m, 0), coalesce(i.info_requests_last_3m, 0)) THEN 'Call'
      WHEN coalesce(i.info_requests_last_3m, 0) >= coalesce(i.emails_last_3m, 0) THEN 'Digital follow-up'
      ELSE 'Email'
    END AS preferred_channel
  FROM hcp_profile p
  LEFT JOIN hcp_rx_agg_3m rx ON p.hcp_id = rx.hcp_id
  LEFT JOIN hcp_interaction_agg_3m i ON p.hcp_id = i.hcp_id
  LEFT JOIN hcp_intent_agg_3m s ON p.hcp_id = s.hcp_id
  LEFT JOIN hcp_event_agg e ON p.hcp_id = e.hcp_id
),
scored_signals AS (
  SELECT
    b.*,
    least(
      100.0,
      greatest(
        0.0,
        (coalesce(b.site_visits_last_3m, 0) * 3.5) +
        (coalesce(b.content_downloads_last_3m, 0) * 5.5) +
        (coalesce(b.webinar_signups_last_3m, 0) * 13.0) +
        (coalesce(b.form_fills_last_3m, 0) * 18.0)
      )
    ) AS intent_score_raw,
    least(
      100.0,
      greatest(
        0.0,
        (CASE WHEN b.trx_growth_pct < 0 THEN abs(b.trx_growth_pct) * 115.0 ELSE 0.0 END) +
        (CASE WHEN lower(b.last_sentiment) = 'negative' THEN 26.0 WHEN lower(b.last_sentiment) = 'neutral' THEN 9.0 ELSE 0.0 END) +
        (CASE WHEN b.days_since_last_touch > 60 THEN 28.0 WHEN b.days_since_last_touch > 35 THEN 14.0 ELSE 0.0 END) +
        (CASE WHEN b.trx_last_3m < 8 THEN 12.0 ELSE 0.0 END)
      )
    ) AS risk_score_raw
  FROM base_signals b
)
SELECT
  s.*,
  s.intent_score_raw AS intent_score,
  s.risk_score_raw AS risk_score,
  least(
    100.0,
    greatest(
      0.0,
      (s.intent_score_raw * 0.56) +
      (s.risk_score_raw * 0.31) +
      (CASE WHEN s.trx_growth_pct > 0.18 THEN 8.0 ELSE 0.0 END) +
      (CASE WHEN s.webinar_signups_last_3m > 1 THEN 5.0 ELSE 0.0 END)
    )
  ) AS priority_score,
  CASE
    WHEN s.risk_score_raw >= 67 THEN 'High'
    WHEN s.risk_score_raw >= 38 THEN 'Medium'
    ELSE 'Low'
  END AS risk_band
FROM scored_signals s;

CREATE OR REPLACE TABLE hcp_segment_gold AS
SELECT
  hcp_id,
  CASE
    WHEN priority_score >= 70 AND trx_growth_pct >= 0.16 THEN 'Growth'
    WHEN risk_score >= 67 OR trx_growth_pct <= -0.2 THEN 'At-Risk'
    WHEN trx_last_3m < 6 THEN 'New'
    ELSE 'Stable'
  END AS segment
FROM hcp_signals_gold;

CREATE OR REPLACE TABLE hcp_nba_gold AS
SELECT
  s.hcp_id,
  CASE
    WHEN s.priority_score >= 78 AND s.intent_score >= 66 AND s.preferred_channel IN ('Call', 'Field visit') THEN 'Call'
    WHEN s.priority_score >= 72 AND s.intent_score >= 60 AND s.preferred_channel = 'Field visit' THEN 'Visit'
    WHEN s.priority_score >= 55 THEN 'Email'
    ELSE 'Deprioritize'
  END AS action,
  round(
    least(
      0.96,
      greatest(
        0.41,
        0.48 + ((s.priority_score / 100.0) * 0.28) + ((s.intent_score / 100.0) * 0.16)
      )
    ),
    3
  ) AS confidence,
  CASE
    WHEN s.priority_score >= 78 AND s.intent_score >= 66 AND s.preferred_channel IN ('Call', 'Field visit')
      THEN 'High intent and strong priority indicators suggest immediate direct outreach.'
    WHEN s.priority_score >= 72 AND s.intent_score >= 60 AND s.preferred_channel = 'Field visit'
      THEN 'Elevated engagement with field preference indicates a timely in-person discussion.'
    WHEN s.priority_score >= 55
      THEN 'Moderate momentum supports a personalized email to advance engagement this cycle.'
    ELSE 'Current risk and intent indicators suggest deferring outreach until signals strengthen.'
  END AS rationale
FROM hcp_signals_gold s;

CREATE OR REPLACE TABLE hcp_email_personalization_gold AS
WITH rx_base AS (
  SELECT
    r.*,
    max(r.month) OVER (PARTITION BY r.hcp_id) AS max_month
  FROM hcp_monthly_rx r
),
rx_window AS (
  SELECT *
  FROM rx_base
  WHERE month BETWEEN add_months(max_month, -2) AND max_month
),
brand_rank AS (
  SELECT
    hcp_id,
    brand,
    sum(trx_count) AS trx,
    row_number() OVER (PARTITION BY hcp_id ORDER BY sum(trx_count) DESC) AS rn
  FROM rx_window
  GROUP BY hcp_id, brand
),
top_brand AS (
  SELECT hcp_id, brand
  FROM brand_rank
  WHERE rn = 1
),
event_rank AS (
  SELECT
    hcp_id,
    event_name,
    event_type,
    event_date,
    row_number() OVER (PARTITION BY hcp_id ORDER BY event_date DESC) AS rn
  FROM hcp_events
),
last_event AS (
  SELECT hcp_id, event_name, event_type, event_date
  FROM event_rank
  WHERE rn = 1
)
SELECT
  p.hcp_id,
  p.first_name,
  p.last_name,
  p.specialty,
  p.institution,
  concat(p.city, ', ', p.state) AS location,
  top_brand.brand AS top_brand,
  last_event.event_name AS last_event,
  last_event.event_type AS last_event_type,
  cast(last_event.event_date as string) AS last_event_date,
  s.preferred_channel AS preferred_channel,
  cast(s.next_event_date as string) AS next_event_date
FROM hcp_profile p
LEFT JOIN top_brand ON p.hcp_id = top_brand.hcp_id
LEFT JOIN last_event ON p.hcp_id = last_event.hcp_id
LEFT JOIN hcp_signals_gold s ON p.hcp_id = s.hcp_id;
