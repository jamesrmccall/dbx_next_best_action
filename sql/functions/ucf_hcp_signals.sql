CREATE OR REPLACE FUNCTION ucf_hcp_signals(p_hcp_id STRING)
RETURNS STRING
RETURN (
  SELECT to_json(named_struct(
    'hcp_id', hcp_id,
    'trx_last_3m', trx_last_3m,
    'nrx_last_3m', nrx_last_3m,
    'avg_share_last_3m', avg_share_last_3m,
    'trx_growth_pct', trx_growth_pct,
    'emails_last_3m', emails_last_3m,
    'calls_last_3m', calls_last_3m,
    'visits_last_3m', visits_last_3m,
    'info_requests_last_3m', info_requests_last_3m,
    'last_sentiment', last_sentiment,
    'site_visits_last_3m', site_visits_last_3m,
    'content_downloads_last_3m', content_downloads_last_3m,
    'webinar_signups_last_3m', webinar_signups_last_3m,
    'form_fills_last_3m', form_fills_last_3m,
    'priority_score', priority_score,
    'intent_score', intent_score,
    'risk_score', risk_score,
    'risk_band', risk_band,
    'days_since_last_touch', days_since_last_touch,
    'last_touch_date', cast(last_touch_date as string),
    'preferred_channel', preferred_channel,
    'next_event_date', cast(next_event_date as string)
  ))
  FROM hcp_signals_gold
  WHERE hcp_id = p_hcp_id
  LIMIT 1
);
