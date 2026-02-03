import mlflow

from nba_runtime.config import get_settings
from nba_runtime.mlflow_wrappers import UnifiedResponsesAgent


def main() -> None:
    mlflow.set_experiment(get_settings().experiment_name)
    agent = UnifiedResponsesAgent()
    sample_inputs = [
        {"hcp_id": "HCP-00001", "mode": "nba"},
        {"hcp_id": "HCP-00001", "mode": "email", "action_hint": "Email"},
    ]

    for item in sample_inputs:
        with mlflow.start_run(run_name=f"eval_{item['mode']}"):
            output = agent.predict(None, item)
            mlflow.log_dict(output, "output.json")


if __name__ == "__main__":
    main()
