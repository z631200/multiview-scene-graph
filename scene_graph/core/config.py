"""Read YAML settings and merge them under explicit command-line flags."""

import argparse
import json
from pathlib import Path

from scene_graph.core.storage import ROOT

STAGE_CONFIGS = ROOT / "configs" / "stages"


def read_config(path):
    """Read a JSON or YAML mapping. JSON needs no extra package."""
    text = Path(path).read_text(encoding="utf-8-sig")
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        try:
            import yaml
        except ImportError as exc:
            raise ValueError("YAML config requires PyYAML: pip install -r requirements.txt") from exc
        try:
            value = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise ValueError(f"Invalid YAML in {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Config must be a mapping: {path}")
    return value


def stage_defaults(stage):
    """Defaults from configs/stages/<stage>.yaml, or an empty mapping when the file is absent."""
    path = STAGE_CONFIGS / f"{stage}.yaml"
    return read_config(path) if path.is_file() else {}


def parse_args(parser, argv=None, stage=None):
    """Apply stage defaults, then --config, then explicit flags (highest priority)."""
    if not any(action.dest == "config" for action in parser._actions):
        parser.add_argument("--config", type=Path, help="YAML settings; explicit flags override it")
    probe = argparse.ArgumentParser(add_help=False)
    probe.add_argument("--config", type=Path)
    known, _ = probe.parse_known_args(argv)
    settings = dict(stage_defaults(stage)) if stage else {}
    try:
        if known.config:
            settings.update(read_config(known.config))
        _apply_defaults(parser, settings)
    except (ValueError, OSError, TypeError, argparse.ArgumentTypeError) as exc:
        parser.error(str(exc))
    return parser.parse_args(argv)


def _apply_defaults(parser, settings):
    actions = {action.dest: action for action in parser._actions}
    unknown = set(settings) - (set(actions) - {"help", "config"})
    if unknown:
        raise ValueError(f"Unknown config keys: {sorted(unknown)}")
    for key, value in settings.items():
        action = actions[key]
        if isinstance(action, (argparse._StoreTrueAction, argparse._StoreFalseAction)):
            if type(value) is not bool:
                raise ValueError(f"{key} must be true or false")
        elif value is not None:
            many = action.nargs in ("+", "*")
            if many and not isinstance(value, list):
                raise ValueError(f"{key} must be a list")
            values = value if many else [value]
            if any(isinstance(item, bool) for item in values):
                raise ValueError(f"{key} must not be true or false")
            converted = [action.type(item) if action.type else item for item in values]
            if action.choices and any(item not in action.choices for item in converted):
                raise ValueError(f"Invalid choice for {key}")
            value = converted if many else converted[0]
        parser.set_defaults(**{key: value})
        if value is not None:
            action.required = False
