CREATE OR REPLACE FUNCTION ucf_email_personalization(p_hcp_id STRING)
RETURNS STRING
RETURN (
  SELECT to_json(named_struct(
    'hcp_id', hcp_id,
    'first_name', first_name,
    'last_name', last_name,
    'specialty', specialty,
    'institution', institution,
    'location', location,
    'top_brand', top_brand,
    'last_event', last_event,
    'last_event_type', last_event_type,
    'last_event_date', last_event_date,
    'preferred_channel', preferred_channel,
    'next_event_date', next_event_date
  ))
  FROM hcp_email_personalization_gold
  WHERE hcp_id = p_hcp_id
  LIMIT 1
);
