CREATE OR REPLACE FUNCTION ucf_next_best_action(p_hcp_id STRING)
RETURNS STRING
RETURN (
  SELECT to_json(named_struct(
    'hcp_id', hcp_id,
    'action', action,
    'confidence', confidence,
    'rationale', rationale
  ))
  FROM hcp_nba_gold
  WHERE hcp_id = p_hcp_id
  LIMIT 1
);
