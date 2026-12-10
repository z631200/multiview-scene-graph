"""Ask a model once for JSON. No retries and no repairs: the answer is used as the model gave it.

The request fails (ModelOutputError) only when the answer cannot be stored as data at all:
cut off, not JSON, not matching the requested format (missing fields, wrong types), or a
caller check that finds something a graph cannot hold (for example two objects with one id).
Every request is logged in usage.jsonl and saved as <name>.prompt.txt / <name>.reply.json.
"""

from pathlib import Path

from jsonschema import Draft202012Validator

from scene_graph.core.storage import write_json
from scene_graph.models.base import ModelError

SYSTEM = ("You describe household scenes for a research experiment. Use only what the supplied images "
          "and text show. Answer with JSON only, following the requested format exactly.")


class ModelOutputError(RuntimeError):
    """The model's answer cannot be stored as a graph (build failure)."""


def think_for(mode, images):
    """on: reasoning for every request; auto: only for text-only tasks; off: never."""
    return mode == "on" or (mode == "auto" and not images)


STOP_MESSAGES = {
    "length": "the answer was cut off at the output limit (num_predict)",
    "thinking_limit": "reasoning passed the thinking token limit; the request was stopped",
    "incomplete": "the reply stream ended before the answer finished",
    "repeat_limit": "Ollama stopped the reply because it kept repeating the same tokens",
}


def format_errors(answer, schema):
    """Places where the answer does not follow the requested JSON format."""
    errors = sorted(Draft202012Validator(schema).iter_errors(answer), key=lambda e: list(e.absolute_path))
    return [f"{'/'.join(map(str, e.absolute_path)) or '(top)'}: {e.message}" for e in errors]


def ask_json(model, prompt, *, schema, usage_log, usage, records_dir, name, images=(), think="auto", check=None,
             label=None):
    """Return the parsed answer of a single request.

    usage: dict(stage=..., scene=..., task=..., method=..., condition=...) for the usage log.
    label: model setting (config file name) the call belongs to, for the usage log.
    check: optional function answer -> list of errors that make the answer unusable.
    """
    records_dir = Path(records_dir)
    records_dir.mkdir(parents=True, exist_ok=True)
    (records_dir / f"{name}.prompt.txt").write_text(prompt, encoding="utf-8")
    with usage_log.timed(model=dict(model.describe(), **({"label": label} if label else {})), attempt=1, **usage) as record:
        reply = model.chat(SYSTEM, prompt, images=images, schema=schema, think=think_for(think, images))
        record.update(input_tokens=reply.input_tokens, output_tokens=reply.output_tokens, images=len(images),
                      thinking_tokens=reply.thinking_tokens)
        raw = dict(reply.raw)
        raw.pop("context", None)
        write_json(records_dir / f"{name}.reply.json", raw)
        answer = None
        if not reply.finished:
            errors = [STOP_MESSAGES.get(reply.stop_reason, "the answer was cut off before it finished")]
        else:
            try:
                answer = reply.json()
            except ValueError as exc:
                errors = [f"not JSON: {exc}"]
            else:
                errors = format_errors(answer, schema)
                if not errors and check is not None:
                    errors = list(check(answer))
        if errors:
            record.update(status="failed", note="build failure: " + "; ".join(errors[:3]))
    if errors:
        raise ModelOutputError(f"{name}: " + "; ".join(errors[:5]))
    return answer


def duplicate_ids(items, label="object id"):
    """Errors for ids used by more than one item (a graph cannot hold them)."""
    seen, repeated = set(), []
    for item in items:
        if item["id"] in seen and item["id"] not in repeated:
            repeated.append(item["id"])
        seen.add(item["id"])
    return [f"{label} {i} is used by more than one item" for i in repeated]


__all__ = ["ModelError", "ModelOutputError", "ask_json", "duplicate_ids", "format_errors", "think_for", "SYSTEM"]
