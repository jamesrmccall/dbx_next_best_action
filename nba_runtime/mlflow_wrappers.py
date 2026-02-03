from typing import Any, Dict

try:
    from mlflow.pyfunc import ResponsesAgent
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        "MLflow ResponsesAgent is required. Ensure mlflow>=2.13 is installed."
    ) from exc

from nba_runtime.agent_core import run_agent


class UnifiedResponsesAgent(ResponsesAgent):
    def predict(self, context: Any, model_input: Dict[str, Any]) -> Dict[str, Any]:
        hcp_id = model_input.get("hcp_id")
        mode = model_input.get("mode", "nba")
        action_hint = model_input.get("action_hint")
        if not hcp_id:
            raise ValueError("model_input must include hcp_id")
        return run_agent(hcp_id, mode=mode, action_hint=action_hint)
