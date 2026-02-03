import mlflow

from nba_runtime.config import EXPERIMENT_NAME
from nba_runtime.mlflow_wrappers import UnifiedResponsesAgent


def register_models() -> None:
    mlflow.set_experiment(EXPERIMENT_NAME)

    with mlflow.start_run(run_name="nba_unified_agent"):
        mlflow.pyfunc.log_model(
            "nba_unified_agent",
            python_model=UnifiedResponsesAgent(),
            input_example={"hcp_id": "HCP-00001", "mode": "nba"},
        )


if __name__ == "__main__":
    register_models()
