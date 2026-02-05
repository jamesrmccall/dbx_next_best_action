from dataclasses import dataclass

from nba_runtime import sql_tools


@dataclass
class _Settings:
    catalog: str = "main"
    schema: str = "nba_demo"


def test_fetch_contacts_returns_enriched_additive_fields(monkeypatch) -> None:
    def _fake_execute_sql(_statement: str, timeout_s: int = 60):
        del timeout_s
        return {
            "result": {
                "schema": [
                    {"name": "hcp_id"},
                    {"name": "name"},
                    {"name": "specialty"},
                    {"name": "institution"},
                    {"name": "lastInteraction"},
                    {"name": "segment"},
                    {"name": "territory"},
                    {"name": "priority_score"},
                    {"name": "intent_score"},
                    {"name": "risk_score"},
                    {"name": "risk_band"},
                    {"name": "last_touch_date"},
                    {"name": "days_since_last_touch"},
                    {"name": "preferred_channel"},
                    {"name": "next_event_date"},
                ],
                "data_array": [
                    [
                        "HCP-00001",
                        "Avery Chen",
                        "Cardiology",
                        "Summit Heart Institute",
                        "12 days ago",
                        "Growth",
                        "Pacific Coast",
                        84.2,
                        78.4,
                        42.1,
                        "Medium",
                        "2025-11-28",
                        12,
                        "Call",
                        "2026-02-20",
                    ]
                ],
            }
        }

    monkeypatch.setattr(sql_tools, "execute_sql", _fake_execute_sql)
    monkeypatch.setattr(sql_tools, "get_settings", lambda: _Settings())

    contacts = sql_tools.fetch_contacts("REP-001")

    assert len(contacts) == 1
    row = contacts[0]
    assert row["hcp_id"] == "HCP-00001"
    assert row["lastInteraction"] == "12 days ago"
    assert row["priority_score"] == 84.2
    assert row["intent_score"] == 78.4
    assert row["risk_score"] == 42.1
    assert row["risk_band"] == "Medium"
    assert row["preferred_channel"] == "Call"
