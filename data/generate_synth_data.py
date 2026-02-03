import json
import os
import random
from datetime import date
from typing import List

from pyspark.sql import SparkSession


def load_config(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def month_starts_2025() -> List[date]:
    return [date(2025, m, 1) for m in range(1, 13)]


def build_spark() -> SparkSession:
    return SparkSession.builder.getOrCreate()


def main() -> None:
    random.seed(7)

    catalog = os.environ.get("NBA_CATALOG", "main")
    schema = os.environ.get("NBA_SCHEMA", "nba_demo")
    config_path = os.environ.get("NBA_SEED_CONFIG", "data/seed_config.json")

    config = load_config(config_path)
    brands = config["brands"]
    specialties = config["specialties"]
    states = config["states"]
    cities = config["cities"]
    institutions = config["institutions"]

    spark = build_spark()
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {catalog}.{schema}")
    spark.sql(f"USE {catalog}.{schema}")

    hcp_count = int(os.environ.get("NBA_HCP_COUNT", "1000"))
    rep_count = int(os.environ.get("NBA_REP_COUNT", "20"))

    # HCP profile
    hcp_profiles = []
    for i in range(1, hcp_count + 1):
        first = f"HCP{i}"
        last = f"Demo{i}"
        specialty = random.choice(specialties)
        city = random.choice(cities)
        state = random.choice(states)
        institution = random.choice(institutions)
        hcp_profiles.append(
            {
                "hcp_id": f"HCP-{i:05d}",
                "first_name": first,
                "last_name": last,
                "specialty": specialty,
                "institution": institution,
                "city": city,
                "state": state,
                "email": f"{first.lower()}.{last.lower()}@example.com",
                "phone": f"555-010{i % 10}{i % 10}",
                "veeva_id": f"VEEVA-{i:06d}",
            }
        )

    spark.createDataFrame(hcp_profiles).write.mode("overwrite").option(
        "overwriteSchema", "true"
    ).saveAsTable("hcp_profile")

    # Monthly Rx
    rx_rows = []
    for hcp in hcp_profiles:
        base = random.randint(0, 20)
        for month in month_starts_2025():
            for brand in brands:
                trx = max(0, int(random.gauss(base, 5)))
                nrx = max(0, int(trx * random.uniform(0.2, 0.5)))
                share = min(1.0, max(0.0, random.uniform(0.05, 0.45)))
                rx_rows.append(
                    {
                        "month": month,
                        "hcp_id": hcp["hcp_id"],
                        "brand": brand,
                        "trx_count": trx,
                        "nrx_count": nrx,
                        "market_share_pct": share,
                    }
                )

    spark.createDataFrame(rx_rows).write.mode("overwrite").option(
        "overwriteSchema", "true"
    ).saveAsTable("hcp_monthly_rx")

    # Monthly interactions
    interaction_rows = []
    for hcp in hcp_profiles:
        for month in month_starts_2025():
            emails = random.randint(0, 6)
            calls = random.randint(0, 3)
            visits = random.randint(0, 2)
            info_requests = random.randint(0, 2)
            sentiment = random.choice(["positive", "neutral", "neutral", "negative"])
            interaction_rows.append(
                {
                    "month": month,
                    "hcp_id": hcp["hcp_id"],
                    "emails_sent": emails,
                    "calls_made": calls,
                    "visits": visits,
                    "info_requests": info_requests,
                    "last_interaction_sentiment": sentiment,
                }
            )

    spark.createDataFrame(interaction_rows).write.mode("overwrite").option(
        "overwriteSchema", "true"
    ).saveAsTable("hcp_monthly_interactions")

    # Events
    event_rows = []
    event_types = ["Conference", "Speaker Program", "Webinar"]
    event_names = ["Cardio Summit", "Endo Update", "Primary Care Forum"]
    for hcp in hcp_profiles:
        for _ in range(random.randint(0, 3)):
            event_rows.append(
                {
                    "event_date": date(2025, random.randint(1, 12), random.randint(1, 28)),
                    "hcp_id": hcp["hcp_id"],
                    "event_type": random.choice(event_types),
                    "event_name": random.choice(event_names),
                    "city": random.choice(cities),
                    "state": random.choice(states),
                }
            )

    spark.createDataFrame(event_rows).write.mode("overwrite").option(
        "overwriteSchema", "true"
    ).saveAsTable("hcp_events")

    # Intent signals
    intent_rows = []
    for hcp in hcp_profiles:
        for month in month_starts_2025():
            intent_rows.append(
                {
                    "month": month,
                    "hcp_id": hcp["hcp_id"],
                    "site_visits": random.randint(0, 8),
                    "content_downloads": random.randint(0, 5),
                    "webinar_signups": random.randint(0, 2),
                    "form_fills": random.randint(0, 1),
                }
            )

    spark.createDataFrame(intent_rows).write.mode("overwrite").option(
        "overwriteSchema", "true"
    ).saveAsTable("hcp_intent_signals")

    # Sales rep patch (one rep per HCP)
    rep_rows = []
    shuffled_hcps = hcp_profiles[:]
    random.shuffle(shuffled_hcps)
    chunk_size = max(1, int(len(shuffled_hcps) / rep_count))
    for rep_idx in range(1, rep_count + 1):
        rep_id = f"REP-{rep_idx:03d}"
        rep_name = f"Rep {rep_idx}"
        territory = f"Territory-{(rep_idx % 5) + 1}"
        start = (rep_idx - 1) * chunk_size
        end = rep_idx * chunk_size if rep_idx < rep_count else len(shuffled_hcps)
        chunk = shuffled_hcps[start:end]
        for hcp in chunk:
            rep_rows.append(
                {
                    "rep_id": rep_id,
                    "rep_name": rep_name,
                    "hcp_id": hcp["hcp_id"],
                    "territory": territory,
                }
            )

    spark.createDataFrame(rep_rows).write.mode("overwrite").option(
        "overwriteSchema", "true"
    ).saveAsTable("sales_rep_patch")


if __name__ == "__main__":
    main()
