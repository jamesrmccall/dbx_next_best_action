import json
from pathlib import Path


def test_seed_config_contains_realistic_name_pools() -> None:
    config_path = Path(__file__).resolve().parents[1] / "data" / "seed_config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))

    assert len(config["first_names"]) >= 10
    assert len(config["last_names"]) >= 10
    assert len(config["rep_first_names"]) >= 8
    assert len(config["rep_last_names"]) >= 8
    assert all("HCP" not in name for name in config["first_names"])
    assert all("Demo" not in name for name in config["last_names"])


def test_seed_config_geo_rows_are_city_state_pairs() -> None:
    config_path = Path(__file__).resolve().parents[1] / "data" / "seed_config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))

    geo_rows = config["geo"]
    assert len(geo_rows) >= 10
    assert all("city" in row and "state" in row for row in geo_rows)
    assert all(len(row["state"]) == 2 for row in geo_rows)
