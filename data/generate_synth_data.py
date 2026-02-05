import json
import os
import random
from datetime import date
from typing import Any, Dict, List

from pyspark.sql import SparkSession


def load_config(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def month_starts_2025() -> List[date]:
    return [date(2025, m, 1) for m in range(1, 13)]


def build_spark() -> SparkSession:
    return SparkSession.builder.getOrCreate()


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


def _weighted_choice(rng: random.Random, options: List[str], weights: List[float]) -> str:
    return rng.choices(options, weights=weights, k=1)[0]


def _build_institution_name(rng: random.Random, prefixes: List[str], suffixes: List[str]) -> str:
    return f"{rng.choice(prefixes)} {rng.choice(suffixes)}"


def _generate_events_for_hcp(
    rng: random.Random,
    event_catalog: List[Dict[str, str]],
    geo_rows: List[Dict[str, str]],
    hcp_id: str,
    archetype: str,
) -> List[Dict[str, Any]]:
    event_count_weights = {
        "Growth": [0.10, 0.24, 0.36, 0.30],
        "Stable": [0.20, 0.33, 0.30, 0.17],
        "At-Risk": [0.28, 0.34, 0.25, 0.13],
        "New": [0.34, 0.35, 0.21, 0.10],
    }
    event_count = rng.choices([1, 2, 3, 4], weights=event_count_weights[archetype], k=1)[0]
    rows: List[Dict[str, Any]] = []
    for _ in range(event_count):
        event_ref = rng.choice(event_catalog)
        location = rng.choice(geo_rows)
        year = 2025 if rng.random() < 0.68 else 2026
        month = rng.randint(1, 12)
        day = rng.randint(1, 26)
        rows.append(
            {
                "event_date": date(year, month, day),
                "hcp_id": hcp_id,
                "event_type": event_ref["event_type"],
                "event_name": event_ref["event_name"],
                "city": location["city"],
                "state": location["state"],
            }
        )
    return rows


def main() -> None:
    rng = random.Random(7)

    catalog = os.environ.get("NBA_CATALOG", "main")
    schema = os.environ.get("NBA_SCHEMA", "nba_demo")
    config_path = os.environ.get("NBA_SEED_CONFIG", "data/seed_config.json")

    config = load_config(config_path)
    brands = config["brands"]
    specialty_profiles: Dict[str, Dict[str, Any]] = config["specialty_profiles"]
    first_names: List[str] = config["first_names"]
    last_names: List[str] = config["last_names"]
    rep_first_names: List[str] = config["rep_first_names"]
    rep_last_names: List[str] = config["rep_last_names"]
    geo_rows: List[Dict[str, str]] = config["geo"]
    institution_prefixes: List[str] = config["institution_prefixes"]
    institution_suffixes: List[str] = config["institution_suffixes"]
    event_catalog: List[Dict[str, str]] = config["event_catalog"]

    spark = build_spark()
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {catalog}.{schema}")
    spark.sql(f"USE {catalog}.{schema}")

    hcp_count = int(os.environ.get("NBA_HCP_COUNT", "1000"))
    rep_count = int(os.environ.get("NBA_REP_COUNT", "20"))

    specialty_names = list(specialty_profiles.keys())
    archetypes = ["Growth", "Stable", "At-Risk", "New"]
    archetype_weights = [0.28, 0.39, 0.22, 0.11]

    hcp_profiles = []
    hcp_traits: Dict[str, Dict[str, Any]] = {}

    for i in range(1, hcp_count + 1):
        specialty = rng.choice(specialty_names)
        specialty_meta = specialty_profiles[specialty]
        geo = rng.choice(geo_rows)
        first = rng.choice(first_names)
        last = rng.choice(last_names)
        archetype = _weighted_choice(rng, archetypes, archetype_weights)

        digital_affinity = _clamp(
            specialty_meta["digital_affinity"] + rng.uniform(-0.12, 0.12), 0.05, 0.95
        )
        field_affinity = _clamp(
            specialty_meta["field_affinity"] + rng.uniform(-0.1, 0.1), 0.05, 0.95
        )
        base_low, base_high = specialty_meta["base_trx_range"]
        base_trx = rng.randint(base_low, base_high)

        hcp_id = f"HCP-{i:05d}"
        institution = _build_institution_name(rng, institution_prefixes, institution_suffixes)
        hcp_profiles.append(
            {
                "hcp_id": hcp_id,
                "first_name": first,
                "last_name": last,
                "specialty": specialty,
                "institution": institution,
                "city": geo["city"],
                "state": geo["state"],
                "email": f"{first.lower()}.{last.lower()}.{i}@example.com",
                "phone": f"555-{200 + (i % 700):03d}-{1000 + (i % 9000):04d}",
                "veeva_id": f"VEEVA-{i:06d}",
            }
        )
        hcp_traits[hcp_id] = {
            "specialty": specialty,
            "archetype": archetype,
            "base_trx": base_trx,
            "digital_affinity": digital_affinity,
            "field_affinity": field_affinity,
            "region": geo["region"],
        }

    spark.createDataFrame(hcp_profiles).write.mode("overwrite").option(
        "overwriteSchema", "true"
    ).saveAsTable("hcp_profile")

    # Build event schedules first so we can inject event intent boosts later.
    event_rows: List[Dict[str, Any]] = []
    event_month_map: Dict[str, set[tuple[int, int]]] = {}
    for hcp in hcp_profiles:
        trait = hcp_traits[hcp["hcp_id"]]
        hcp_events = _generate_events_for_hcp(
            rng=rng,
            event_catalog=event_catalog,
            geo_rows=geo_rows,
            hcp_id=hcp["hcp_id"],
            archetype=trait["archetype"],
        )
        event_rows.extend(hcp_events)
        event_month_map[hcp["hcp_id"]] = {(row["event_date"].year, row["event_date"].month) for row in hcp_events}

    spark.createDataFrame(event_rows).write.mode("overwrite").option(
        "overwriteSchema", "true"
    ).saveAsTable("hcp_events")

    rx_rows: List[Dict[str, Any]] = []
    interaction_rows: List[Dict[str, Any]] = []
    intent_rows: List[Dict[str, Any]] = []

    for hcp in hcp_profiles:
        hcp_id = hcp["hcp_id"]
        trait = hcp_traits[hcp_id]
        archetype = trait["archetype"]
        base_trx = trait["base_trx"]
        digital_affinity = trait["digital_affinity"]
        field_affinity = trait["field_affinity"]
        hcp_event_months = event_month_map.get(hcp_id, set())

        for month_index, month in enumerate(month_starts_2025()):
            trend_noise = rng.gauss(0.0, 0.06)
            if archetype == "Growth":
                trend_factor = 0.74 + (month_index * 0.042) + trend_noise
            elif archetype == "Stable":
                trend_factor = 0.96 + (month_index * 0.007) + trend_noise
            elif archetype == "At-Risk":
                trend_factor = 1.2 - (month_index * 0.04) + trend_noise
            else:  # New
                trend_factor = 0.38 + (month_index * 0.058) + trend_noise

            event_boost = 1.0
            if (month.year, month.month) in hcp_event_months:
                event_boost += 0.12
            if (month.year, max(1, month.month - 1)) in hcp_event_months:
                event_boost += 0.05
            if (month.year, min(12, month.month + 1)) in hcp_event_months:
                event_boost += 0.03

            total_trx = max(0, int(base_trx * trend_factor * event_boost + rng.gauss(0, 2.3)))
            if archetype == "New":
                nrx_ratio = _clamp(0.36 + rng.uniform(-0.08, 0.11), 0.18, 0.65)
            else:
                nrx_ratio = _clamp(0.24 + rng.uniform(-0.07, 0.08), 0.14, 0.55)

            if archetype == "Growth":
                focus_share = _clamp(0.31 + (month_index * 0.012) + rng.uniform(-0.03, 0.03), 0.11, 0.62)
            elif archetype == "At-Risk":
                focus_share = _clamp(0.28 - (month_index * 0.01) + rng.uniform(-0.03, 0.03), 0.09, 0.44)
            elif archetype == "Stable":
                focus_share = _clamp(0.29 + rng.uniform(-0.03, 0.03), 0.11, 0.53)
            else:
                focus_share = _clamp(0.24 + (month_index * 0.008) + rng.uniform(-0.025, 0.025), 0.08, 0.49)

            competitor_pool = max(0.01, 1.0 - focus_share)
            competitor_weights = [rng.uniform(0.18, 1.0) for _ in range(len(brands) - 1)]
            weight_total = sum(competitor_weights)

            shares = [focus_share]
            shares.extend([(w / weight_total) * competitor_pool for w in competitor_weights])
            normalized_total = sum(shares)
            shares = [value / normalized_total for value in shares]

            for brand_index, brand in enumerate(brands):
                brand_trx = max(0, int(total_trx * shares[brand_index] + rng.gauss(0, 1.5)))
                brand_nrx = max(0, int(brand_trx * nrx_ratio))
                rx_rows.append(
                    {
                        "month": month,
                        "hcp_id": hcp_id,
                        "brand": brand,
                        "trx_count": brand_trx,
                        "nrx_count": brand_nrx,
                        "market_share_pct": shares[brand_index],
                    }
                )

            intent_baseline = 0.22 + (digital_affinity * 0.56)
            intent_boost = 0.12 if (month.year, month.month) in hcp_event_months else 0.0
            intent_multiplier = intent_baseline + intent_boost
            if archetype == "Growth":
                intent_multiplier += 0.15
            elif archetype == "At-Risk":
                intent_multiplier -= 0.06

            site_visits = max(0, int(rng.gauss(6.4 * intent_multiplier, 1.7)))
            downloads = max(0, int(rng.gauss(3.6 * intent_multiplier, 1.1)))
            webinar_signups = max(0, int(rng.gauss(1.5 * intent_multiplier, 0.7)))
            form_fills = max(0, int(rng.gauss(0.9 * intent_multiplier, 0.55)))

            intent_rows.append(
                {
                    "month": month,
                    "hcp_id": hcp_id,
                    "site_visits": site_visits,
                    "content_downloads": downloads,
                    "webinar_signups": webinar_signups,
                    "form_fills": form_fills,
                }
            )

            outreach_intensity = 0.35 + (field_affinity * 0.5) + (intent_multiplier * 0.2)
            emails = max(0, int(rng.gauss(3.3 * (0.6 + digital_affinity), 1.2)))
            calls = max(0, int(rng.gauss(2.2 * outreach_intensity, 0.8)))
            visits = max(0, int(rng.gauss(1.8 * field_affinity, 0.65)))
            info_requests = max(0, int(rng.gauss(1.5 * intent_multiplier, 0.6)))

            sentiment_weights = {
                "Growth": [0.58, 0.33, 0.09],
                "Stable": [0.34, 0.5, 0.16],
                "At-Risk": [0.14, 0.39, 0.47],
                "New": [0.22, 0.54, 0.24],
            }
            sentiment = rng.choices(
                ["positive", "neutral", "negative"], weights=sentiment_weights[archetype], k=1
            )[0]

            interaction_rows.append(
                {
                    "month": month,
                    "hcp_id": hcp_id,
                    "emails_sent": emails,
                    "calls_made": calls,
                    "visits": visits,
                    "info_requests": info_requests,
                    "last_interaction_sentiment": sentiment,
                }
            )

    spark.createDataFrame(rx_rows).write.mode("overwrite").option(
        "overwriteSchema", "true"
    ).saveAsTable("hcp_monthly_rx")

    spark.createDataFrame(interaction_rows).write.mode("overwrite").option(
        "overwriteSchema", "true"
    ).saveAsTable("hcp_monthly_interactions")

    spark.createDataFrame(intent_rows).write.mode("overwrite").option(
        "overwriteSchema", "true"
    ).saveAsTable("hcp_intent_signals")

    # Sales rep patch (one rep per HCP) with region-aware territory naming.
    territory_names = [
        "Pacific Coast",
        "Mountain West",
        "South Atlantic",
        "Gulf States",
        "Great Lakes",
        "Northeast Corridor",
    ]
    rep_rows = []
    shuffled_hcps = hcp_profiles[:]
    rng.shuffle(shuffled_hcps)
    chunk_size = max(1, int(len(shuffled_hcps) / rep_count))

    rep_names: List[str] = []
    for rep_idx in range(1, rep_count + 1):
        rep_first = rng.choice(rep_first_names)
        rep_last = rng.choice(rep_last_names)
        rep_names.append(f"{rep_first} {rep_last}")

    for rep_idx in range(1, rep_count + 1):
        rep_id = f"REP-{rep_idx:03d}"
        rep_name = rep_names[rep_idx - 1]
        territory = territory_names[(rep_idx - 1) % len(territory_names)]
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
