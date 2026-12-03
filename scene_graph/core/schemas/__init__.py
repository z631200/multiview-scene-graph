"""Shared data formats: JSON Schema files plus cross-field checks a schema cannot express.

    from scene_graph.core.schemas import validate, SchemaError
    validate("scene_graph", graph)   # raises SchemaError listing every problem
"""

from functools import lru_cache
import json
from pathlib import Path

SCHEMA_DIR = Path(__file__).resolve().parent
KINDS = ("scene_graph", "description", "usage", "capture", "view_order", "object_list", "score")


class SchemaError(ValueError):
    def __init__(self, kind, errors):
        self.kind = kind
        self.errors = list(errors)
        super().__init__(f"Invalid {kind}:\n" + "\n".join(f"- {e}" for e in self.errors))


@lru_cache(maxsize=None)
def load_schema(kind):
    if kind not in KINDS:
        raise KeyError(f"Unknown data format '{kind}'. Known: {', '.join(KINDS)}")
    return json.loads((SCHEMA_DIR / f"{kind}.schema.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def _validator(kind):
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:
        raise ImportError("Data validation requires jsonschema: pip install -r requirements.txt") from exc
    schema = load_schema(kind)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate(kind, data):
    """Raise SchemaError when `data` does not follow the `kind` format; return `data` otherwise."""
    errors = []
    for error in sorted(_validator(kind).iter_errors(data), key=lambda e: list(e.absolute_path)):
        location = "/".join(str(part) for part in error.absolute_path) or "(root)"
        errors.append(f"{location}: {error.message}")
    if not errors:
        errors = _EXTRA_CHECKS.get(kind, lambda _: [])(data)
    if errors:
        raise SchemaError(kind, errors)
    return data


def _duplicates(values):
    seen, repeated = set(), []
    for value in values:
        if value in seen and value not in repeated:
            repeated.append(value)
        seen.add(value)
    return repeated


def _check_scene_graph(graph):
    errors = []
    node_ids = [node["id"] for node in graph["nodes"]]
    edge_ids = [edge["id"] for edge in graph["edges"]]
    errors += [f"duplicate node id {i}" for i in _duplicates(node_ids)]
    errors += [f"duplicate edge id {i}" for i in _duplicates(edge_ids)]
    known = set(node_ids)
    for edge in graph["edges"]:
        for end in ("source", "target"):
            if edge[end] not in known:
                errors.append(f"edge {edge['id']}: {end} {edge[end]} is not a node")
        if edge["source"] == edge["target"]:
            errors.append(f"edge {edge['id']}: source and target are the same")
    signatures = [(e["source"], e["relation"], e["target"]) for e in graph["edges"]]
    errors += [f"repeated edge {s}" for s in _duplicates(signatures)]
    if graph["reference_view"] not in graph["input_views"]:
        errors.append("reference_view must be one of input_views")
    for object_id in graph.get("measurements", {}):
        if object_id not in known:
            errors.append(f"measurements: {object_id} is not a node")
    for item in graph.get("unscorable", []):
        errors += [f"unscorable: {o} is not a node" for o in item["objects"] if o not in known]
    return errors


def _check_description(description):
    errors = []
    prefix = description["view"] + "_o"
    object_ids = [item["id"] for item in description["objects"]]
    errors += [f"duplicate object id {i}" for i in _duplicates(object_ids)]
    errors += [f"object id {i} must start with {prefix}" for i in object_ids if not i.startswith(prefix)]
    known = set(object_ids)
    relation_ids = [item["id"] for item in description["relations"]]
    errors += [f"duplicate relation id {i}" for i in _duplicates(relation_ids)]
    for relation in description["relations"]:
        for end in ("subject", "object"):
            if relation[end] not in known:
                errors.append(f"relation {relation['id']}: {end} {relation[end]} is not a listed object")
        if relation["subject"] == relation["object"]:
            errors.append(f"relation {relation['id']}: subject and object are the same")
    return errors


def _check_usage(record):
    if record["finished_at"] < record["started_at"]:
        return ["finished_at is earlier than started_at"]
    return []


def _check_capture(capture):
    names = [view["name"] for view in capture["views"]]
    return [f"duplicate view name {name}" for name in _duplicates(names)]


def _check_view_order(order):
    errors = []
    views = [item["view"] for item in order["views"]]
    if views != [f"v{i}" for i in range(1, len(views) + 1)]:
        errors.append("views must be v1, v2, ... in order")
    errors += [f"capture view {name} is used twice"
               for name in _duplicates([item["capture_view"] for item in order["views"]])]
    known = set(views)
    for object_id, seen in order["visible_in"].items():
        errors += [f"visible_in {object_id}: unknown view {v}" for v in seen if v not in known]
    return errors


def _check_object_list(object_list):
    prefix = object_list["view"] + "_o"
    local_ids = [item["local_id"] for item in object_list["objects"]]
    errors = [f"duplicate local id {i}" for i in _duplicates(local_ids)]
    errors += [f"local id {i} must start with {prefix}" for i in local_ids if not i.startswith(prefix)]
    errors += [f"object {i} is listed twice"
               for i in _duplicates([item["object_id"] for item in object_list["objects"]])]
    return errors


_EXTRA_CHECKS = {
    "scene_graph": _check_scene_graph,
    "description": _check_description,
    "usage": _check_usage,
    "capture": _check_capture,
    "view_order": _check_view_order,
    "object_list": _check_object_list,
}
