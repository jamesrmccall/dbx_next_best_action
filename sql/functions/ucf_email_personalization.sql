CREATE OR REPLACE FUNCTION ucf_email_personalization(p_hcp_id STRING)
RETURNS STRING
RETURN (
  WITH max_month AS (
    SELECT max(month) AS max_month
    FROM hcp_monthly_rx
    WHERE hcp_id = p_hcp_id
  ),
  rx_window AS (
    SELECT r.*
    FROM hcp_monthly_rx r
    JOIN max_month m ON r.month BETWEEN add_months(m.max_month, -2) AND m.max_month
    WHERE r.hcp_id = p_hcp_id
  ),
  top_brand AS (
    SELECT brand, sum(trx_count) AS trx
    FROM rx_window
    GROUP BY brand
    ORDER BY trx DESC
    LIMIT 1
  ),
  last_event AS (
    SELECT event_name, event_type, event_date
    FROM hcp_events
    WHERE hcp_id = p_hcp_id
    ORDER BY event_date DESC
    LIMIT 1
  ),
  profile AS (
    SELECT first_name, last_name, specialty, institution, city, state
    FROM hcp_profile
    WHERE hcp_id = p_hcp_id
  )
  SELECT to_json(named_struct(
    'hcp_id', p_hcp_id,
    'first_name', profile.first_name,
    'last_name', profile.last_name,
    'specialty', profile.specialty,
    'institution', profile.institution,
    'location', concat(profile.city, ', ', profile.state),
    'top_brand', top_brand.brand,
    'last_event', last_event.event_name,
    'last_event_type', last_event.event_type,
    'last_event_date', cast(last_event.event_date as string)
  ))
  FROM profile
  LEFT JOIN top_brand ON true
  LEFT JOIN last_event ON true
);
