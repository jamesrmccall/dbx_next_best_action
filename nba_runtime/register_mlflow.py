import mlflow

from nba_runtime.config import get_settings
from nba_runtime.mlflow_wrappers import UnifiedResponsesAgent


def register_models() -> None:
    mlflow.set_experiment(get_settings().experiment_name)

    with mlflow.start_run(run_name="nba_unified_agent"):
        mlflow.pyfunc.log_model(
            "nba_unified_agent",
            python_model=UnifiedResponsesAgent(),
            input_example={"hcp_id": "HCP-00001", "mode": "nba"},
        )


if __name__ == "__main__":
    register_models()
