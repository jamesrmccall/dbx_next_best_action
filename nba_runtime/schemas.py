import json
import re
from typing import Any, Dict, Literal, Tuple

from pydantic import BaseModel, ValidationError

GenerationMode = Literal["nba", "email"]


class NbaResponseModel(BaseModel):
    action: str | None = None
    confidence: float | None = None
    rationale: str | None = None
    talking_points: list[str] | None = None
    raw: str | None = None
    parse_error: str | None = None


class EmailResponseModel(BaseModel):
    subject: str | None = None
    greeting: str | None = None
    body: str | None = None
    cta: str | None = None
    closing: str | None = None
    raw: str | None = None
    parse_error: str | None = None


def parse_generation_output(mode: GenerationMode, payload: Any) -> Tuple[Dict[str, Any], str | None]:
    raw_text = _payload_to_text(payload)
    candidate = _payload_to_object(payload)
    if candidate is None and raw_text:
        candidate = _extract_json_object(raw_text)

    if mode == "nba":
        model = NbaResponseModel
    else:
        model = EmailResponseModel

    if candidate is None:
        parsed = model(raw=raw_text, parse_error="No JSON object found in model output")
        return parsed.dict(exclude_none=True), raw_text

    try:
        parsed = model(**candidate)
        return parsed.dict(exclude_none=True), raw_text
    except ValidationError as exc:
        parsed = model(raw=raw_text, parse_error=str(exc))
        return parsed.dict(exclude_none=True), raw_text


def _payload_to_object(payload: Any) -> Dict[str, Any] | None:
    if isinstance(payload, dict):
        return payload
    if isinstance(payload, str):
        try:
            decoded = json.loads(payload)
        except json.JSONDecodeError:
            return None
        if isinstance(decoded, dict):
            return decoded
    return None


def _payload_to_text(payload: Any) -> str:
    if isinstance(payload, str):
        return payload
    if isinstance(payload, dict):
        try:
            return json.dumps(payload)
        except TypeError:
            return str(payload)
    return str(payload)


def _extract_json_object(text: str) -> Dict[str, Any] | None:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z0-9_-]*\n", "", stripped)
        stripped = re.sub(r"\n```$", "", stripped)
    stripped = stripped.strip()

    try:
        decoded = json.loads(stripped)
        if isinstance(decoded, dict):
            return decoded
    except json.JSONDecodeError:
        pass

    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        decoded = json.loads(stripped[start : end + 1])
    except json.JSONDecodeError:
        return None
    return decoded if isinstance(decoded, dict) else None
