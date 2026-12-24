"""Strict parsing of raw LLM text into :class:`ModelAnswer`."""
from __future__ import annotations

import json

from .schemas import ModelAnswer


def extract_json_object(text: str) -> str | None:
    """Return the first balanced ``{...}`` span of ``text`` (string-aware)."""
    start = text.find("{")
    while start != -1:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        return text[start : i + 1]
        start = text.find("{", start + 1)
    return None


def parse_model_answer(raw: str | None) -> tuple[ModelAnswer | None, str | None]:
    """Parse raw model text -> (ModelAnswer, None) or (None, error_code)."""
    raw = (raw or "").strip()
    if not raw:
        return None, "EMPTY_OUTPUT"
    obj_text = raw if raw.startswith("{") else extract_json_object(raw)
    if obj_text is None:
        return None, "NO_JSON_OBJECT"
    try:
        data = json.loads(obj_text)
    except Exception as exc:  # noqa: BLE001
        return None, f"JSON_DECODE_ERROR: {exc.__class__.__name__}"
    if not isinstance(data, dict):
        return None, "NOT_A_JSON_OBJECT"
    try:
        return ModelAnswer.model_validate(data), None
    except Exception as exc:  # noqa: BLE001
        first_line = str(exc).splitlines()[0][:240] if str(exc) else exc.__class__.__name__
        return None, f"SCHEMA_ERROR: {first_line}"
