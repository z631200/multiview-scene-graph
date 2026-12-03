"""Ask a model for JSON, check it, and retry with the errors; every attempt is logged and saved."""

from pathlib import Path

from scene_graph.core.storage import write_json
from scene_graph.models.base import ModelError

SYSTEM = ("You describe household scenes for a research experiment. Use only what the supplied images "
          "and text show. Answer with JSON only, following the requested format exactly.")


class ModelOutputError(RuntimeError):
    """The model never produced output that passed the checks."""


def think_for(mode, images):
    """auto: reason only for text-only tasks (merging), not for image description."""
    return mode == "on" or (mode == "auto" and not images)


def ask_json(model, prompt, *, schema, check, usage_log, usage, records_dir, name,
             images=(), retries=2, think="auto", repair=None, repairs=None):
    """Return the first reply whose JSON passes `check` (a function returning error strings).

    usage: dict(stage=..., scene=..., task=..., method=..., condition=...) for the usage log.
    records_dir/<name>_<attempt>.prompt.txt and .reply.json keep every exchange.
    repair: optional function answer -> (fixed answer, list of fixes). When a parsed answer fails
    `check`, it is repaired first; if the repaired answer passes, it is used without asking again,
    the fixes go to <name>_<attempt>.repairs.json, the log record's `repairs`, and the `repairs` list.
    Only answers that cannot be parsed or repaired are retried.
    """
    records_dir = Path(records_dir)
    records_dir.mkdir(parents=True, exist_ok=True)
    text, errors = prompt, []
    for attempt in range(1, retries + 2):
        if errors:
            text = (prompt + "\n\nYour previous answer had these problems. Answer again in full, fixing them "
                    "using only the original evidence:\n" + "\n".join(f"- {e}" for e in errors[:30]))
        (records_dir / f"{name}_{attempt}.prompt.txt").write_text(text, encoding="utf-8")
        with usage_log.timed(model=model.describe(), attempt=attempt, **usage) as record:
            reply = model.chat(SYSTEM, text, images=images, schema=schema, think=think_for(think, images))
            record.update(input_tokens=reply.input_tokens, output_tokens=reply.output_tokens, images=len(images))
            raw = dict(reply.raw)
            raw.pop("context", None)
            write_json(records_dir / f"{name}_{attempt}.reply.json", raw)
            answer = None
            if not reply.finished:
                errors = ["The answer was cut off before it finished; give a shorter answer."]
            else:
                try:
                    answer = reply.json()
                    errors = list(check(answer))
                    if errors and repair is not None:
                        fixed, fixes = repair(answer)
                        if not check(fixed):
                            write_json(records_dir / f"{name}_{attempt}.repairs.json",
                                       dict(errors=errors, fixes=fixes))
                            record.update(repairs=len(fixes), note=f"repaired {len(fixes)}: " + "; ".join(errors[:3]))
                            if repairs is not None:
                                repairs.append(dict(task=name, attempt=attempt, errors=errors, fixes=fixes))
                            answer, errors = fixed, []
                except ValueError as exc:
                    errors = [str(exc)]
                except (KeyError, TypeError, AttributeError) as exc:
                    errors = [f"The answer does not follow the requested JSON format ({type(exc).__name__}: {exc})"]
            if errors:
                record.update(status="failed", note="invalid output: " + "; ".join(errors[:3]))
        if not errors:
            return answer
    raise ModelOutputError(f"{name}: no valid answer after {retries + 1} attempts: " + "; ".join(errors[:5]))


__all__ = ["ModelError", "ModelOutputError", "ask_json", "think_for", "SYSTEM"]
