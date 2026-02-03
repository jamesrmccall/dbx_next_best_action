CREATE OR REPLACE FUNCTION ucf_hcp_segment(p_hcp_id STRING)
RETURNS STRING
RETURN (
  SELECT to_json(named_struct(
    'hcp_id', hcp_id,
    'segment', segment
  ))
  FROM hcp_segment_gold
  WHERE hcp_id = p_hcp_id
  LIMIT 1
);
