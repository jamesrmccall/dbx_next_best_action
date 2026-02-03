CREATE OR REPLACE FUNCTION ucf_hcp_segment(p_hcp_id STRING)
RETURNS STRING
RETURN (
  WITH rx_base AS (
    SELECT
      r.*,
      max(r.month) OVER (PARTITION BY r.hcp_id) AS max_month
    FROM hcp_monthly_rx r
    WHERE r.hcp_id = p_hcp_id
  ),
  rx_window AS (
    SELECT *
    FROM rx_base
    WHERE month BETWEEN add_months(max_month, -2) AND max_month
  ),
  rx_summary AS (
    SELECT
      sum(trx_count) AS trx_last_3m
    FROM rx_window
  ),
  rx_trend AS (
    SELECT
      sum(CASE WHEN month = add_months(max_month, -2) THEN trx_count ELSE 0 END) AS trx_m3,
      sum(CASE WHEN month = max_month THEN trx_count ELSE 0 END) AS trx_m1
    FROM rx_window
  )
  SELECT to_json(named_struct(
    'hcp_id', p_hcp_id,
    'segment', CASE
      WHEN coalesce(rx_summary.trx_last_3m, 0) < 5 THEN 'New'
      WHEN coalesce(rx_trend.trx_m3, 0) = 0 AND coalesce(rx_trend.trx_m1, 0) > 0 THEN 'Growth'
      WHEN coalesce(rx_trend.trx_m3, 0) = 0 THEN 'Stable'
      WHEN (rx_trend.trx_m1 - rx_trend.trx_m3) / rx_trend.trx_m3 >= 0.2 THEN 'Growth'
      WHEN (rx_trend.trx_m1 - rx_trend.trx_m3) / rx_trend.trx_m3 <= -0.2 THEN 'At-Risk'
      ELSE 'Stable'
    END
  ))
  FROM rx_summary
  CROSS JOIN rx_trend
);
