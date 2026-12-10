"""Model settings of an experiment: one entry per config file, known by its label (the file name).

A model config (configs/models/<name>.yaml, or <name>.yaml in a subfolder) names the provider, the model
and its options. Its own `think: "on" | "off" | "auto"` wins over the experiment's --think, so settings
with and without reasoning can be compared in one experiment.
"""

import copy
import hashlib
import json
from pathlib import Path

from scene_graph.core.config import read_config
from scene_graph.core.storage import ROOT, safe_name, shown_path

MODEL_CONFIGS = ROOT / "configs" / "models"
THINK = ("auto", "on", "off")


def model_config_path(value):
    path = Path(value)
    if path.is_file():
        return path
    found = sorted(MODEL_CONFIGS.glob(f"**/{path.name}.yaml")) if path.name == str(value) else []
    if not found:
        raise ValueError(f"No model config {value!r} in {MODEL_CONFIGS} (or a YAML path)")
    if len(found) > 1:
        raise ValueError(f"Several model configs are named {value!r}: {', '.join(map(shown_path, found))}")
    return found[0]


def think_value(value, where):
    if isinstance(value, bool):  # YAML reads an unquoted on / off as true / false
        value = "on" if value else "off"
    if value not in THINK:
        raise ValueError(f"{where}: think must be on, off or auto: {value!r}")
    return value


def read_model_config(value, think="on"):
    """-> dict(label, path, think, settings, sha256). settings is the file's content without `think`."""
    path = model_config_path(value)
    settings = copy.deepcopy(read_config(path))
    if not settings.get("provider") or not settings.get("name"):
        raise ValueError(f"{path}: a model config needs provider and name")
    own = settings.pop("think", None)
    digest = hashlib.sha256(json.dumps(settings, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    return dict(label=safe_name(path.stem), path=shown_path(path), think=think_value(think if own is None else own, path),
                settings=settings, sha256=digest)


def same_setting(a, b):
    return a["sha256"] == b["sha256"] and a["think"] == b["think"]


def model_entries(items, think="on"):
    """--models values -> (models, configs).

    An item is a config (name or path), or a mapping {config, describer, name}: describer is the config
    that describes the photos for this model's text merges (default: the model itself).
    models: [{name, config, describer}] with unique names; configs: label -> read_model_config(...).
    """
    configs, models = {}, []

    def add(value):
        config = read_model_config(value, think)
        known = configs.setdefault(config["label"], config)
        if not same_setting(known, config):
            raise ValueError(f"Two different model configs are both named {config['label']}: "
                             f"{known['path']} and {config['path']}")
        return config["label"]

    for item in items:
        if isinstance(item, dict):
            unknown = set(item) - {"config", "describer", "name"}
            if unknown or not item.get("config"):
                raise ValueError(f"A model entry needs config, and may have describer and name: {item}")
        else:
            item = dict(config=item)
        label = add(item["config"])
        describer = add(item["describer"]) if item.get("describer") else label
        name = item.get("name") or (label if describer == label else f"{describer}__{label}")
        models.append(dict(name=safe_name(name), config=label, describer=describer))
    names = [m["name"] for m in models]
    repeated = sorted({n for n in names if names.count(n) > 1})
    if repeated:
        raise ValueError(f"Models must have different names; repeated: {', '.join(repeated)}")
    return models, configs


__all__ = ["MODEL_CONFIGS", "THINK", "model_config_path", "model_entries", "read_model_config", "same_setting",
           "think_value"]
