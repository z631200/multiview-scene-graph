"""Processed scenes: which raw scenes of m1_ai2thor were prepared, and with which rules.

A raw scene is scenes/<scene>/<capture time>/ holding the files of one Colab download (views.json,
view_01.png, ...). m2_process turns chosen raw scenes into one new folder under outputs/processed/;
experiments refer to that folder and never change it.
"""

from dataclasses import dataclass
from pathlib import Path

from scene_graph.core.config import read_config
from scene_graph.core.storage import (PROCESSED, ROOT, SCENES, check_stamp, folder_name, processed_dir, processed_name,
                                      processed_stage_dir, read_json, safe_name, sha256_file, shown_path, stamp,
                                      taiwan_now, unique_name, write_json)

PROCESSED_SCHEMA = "processed/v1"
MANIFEST = "manifest.json"
RULES = ROOT / "configs" / "processing"
SCENE_SETS = ROOT / "configs" / "scene_sets"
DEFAULT_RULES = "default"
RELATIONS = ("on", "inside")


# Processing rules

def load_rules(value=DEFAULT_RULES):
    """Rules from a name in configs/processing/ or a YAML path -> (rules, path). A rule set to off, null,
    0 or an empty list or mapping does nothing."""
    path = Path(value)
    if not path.is_file():
        path = RULES / f"{value}.yaml"
        if not path.is_file():
            raise ValueError(f"No processing rules {value!r}: {path} does not exist")
    data = read_config(path)
    known = {"name", "merge_parts", "exclude_background", "min_visible_fraction", "parent_relations"}
    if set(data) - known:
        raise ValueError(f"{path}: unknown rules {sorted(set(data) - known)}")
    rules = dict(name=str(data.get("name") or path.stem), merge_parts=data.get("merge_parts") or {},
                 exclude_background=data.get("exclude_background") or [],
                 min_visible_fraction=data.get("min_visible_fraction") or 0, parent_relations=data.get("parent_relations"))
    names = lambda items: all(isinstance(i, str) and i for i in items)
    if not isinstance(rules["merge_parts"], dict) or not names([*rules["merge_parts"], *rules["merge_parts"].values()]):
        raise ValueError(f"{path}: merge_parts must map part types to main types")
    if not isinstance(rules["exclude_background"], list) or not names(rules["exclude_background"]):
        raise ValueError(f"{path}: exclude_background must be a list of object types")
    fraction = rules["min_visible_fraction"]
    if isinstance(fraction, bool) or not isinstance(fraction, (int, float)) or not 0 <= fraction < 1:
        raise ValueError(f"{path}: min_visible_fraction must be a number from 0 to 1")
    relations = rules["parent_relations"]
    if not isinstance(relations, dict) or not relations:
        raise ValueError(f"{path}: parent_relations must be a non-empty mapping")
    bad = {k: v for k, v in relations.items() if v not in RELATIONS}
    if bad:
        raise ValueError(f"{path}: relations must be on or inside: {bad}")
    return rules, path


# Raw scenes

def scene_set(scope):
    """Scenes of a scope: configs/scene_sets/<scope>.yaml (scenes: [...]) or one scene name."""
    path = SCENE_SETS / f"{safe_name(scope)}.yaml"
    if not path.is_file():
        return [scope]
    scenes = read_config(path).get("scenes")
    if not isinstance(scenes, list) or not scenes or not all(isinstance(s, str) and s for s in scenes):
        raise ValueError(f"{path}: scenes must be a non-empty list of scene names")
    if len(set(scenes)) != len(scenes):
        raise ValueError(f"{path}: repeated scene names")
    return scenes


def find_raw_scene(name, root=SCENES):
    """'FloorPlan1' or 'FloorPlan1/<capture time>' -> (scene, raw folder)."""
    parts = str(name).replace("\\", "/").strip("/").split("/")
    if len(parts) > 2 or any(part != safe_name(part) for part in parts):
        raise ValueError(f"A scene must look like FloorPlan1 or FloorPlan1/<capture time>: {name!r}")
    scene, folder = parts[0], Path(root) / parts[0]
    captures = sorted(p.parent for p in folder.glob("*/views.json"))
    if len(parts) == 2:
        captures = [c for c in captures if c.name == parts[1]]
    if not captures:
        raise ValueError(f"No raw scene {name} in {root}; unzip the Colab download into {scene}/<capture time>/")
    if len(captures) > 1:
        raise ValueError(f"{scene} has several captures; choose one: "
                         + ", ".join(f"{scene}/{c.name}" for c in captures))
    recorded = read_json(captures[0] / "views.json").get("scene")
    if recorded != scene:
        raise ValueError(f"{captures[0]} holds scene {recorded}, not {scene}; move it to {recorded}/")
    return scene, captures[0]


# Processed folders

def create_processed(scenes, rules=DEFAULT_RULES, *, scope=None, time=None, root=PROCESSED, scenes_root=SCENES):
    """Make a new processed folder (manifest only) for the chosen raw scenes and return its manifest."""
    rule_values, rules_file = load_rules(rules)
    found = [find_raw_scene(s, scenes_root) for item in scenes for s in scene_set(item)]
    names = [scene for scene, _ in found]
    if len(set(names)) != len(names):
        raise ValueError(f"A scene is listed twice: {', '.join(names)}")
    if not scope:
        scope = names[0] if len(names) == 1 else str(scenes[0]) if len(scenes) == 1 else f"{len(names)}_scenes"
    name = unique_name(Path(root), lambda t: processed_name(scope, rule_values["name"], t),
                       check_stamp(time) if time else stamp())
    manifest = dict(schema=PROCESSED_SCHEMA, name=name, created_at=taiwan_now().isoformat(),
                    scenes=[dict(scene=scene, source=shown_path(folder), views_sha256=sha256_file(folder / "views.json"))
                            for scene, folder in found],
                    rules=dict(rule_values), rules_file=dict(path=shown_path(rules_file), sha256=sha256_file(rules_file)),
                    runs=[], status="running")
    processed_dir(name, root).mkdir(parents=True)
    save_processed(manifest, root)
    return manifest


def load_processed(name, root=PROCESSED):
    path = processed_dir(folder_name(name), root) / MANIFEST
    if not path.is_file():
        raise ValueError(f"No processed data {folder_name(name)} (missing {path}); make it with "
                         "python3 -m scene_graph.m2_process --scenes <scene>")
    data = read_json(path)
    if data.get("schema") != PROCESSED_SCHEMA:
        raise ValueError(f"Unsupported processed manifest: {path}")
    return data


def save_processed(manifest, root=PROCESSED):
    write_json(processed_dir(manifest["name"], root) / MANIFEST, manifest)


def scene_names(manifest):
    return [item["scene"] for item in manifest["scenes"]]


@dataclass
class ProcessingContext:
    """What an m2 stage needs: the processed folder, its rules and its raw scenes."""
    manifest: dict
    root: Path = PROCESSED

    @property
    def rules(self):
        return self.manifest["rules"]

    def raw_scene(self, scene):
        item = next(i for i in self.manifest["scenes"] if i["scene"] == scene)
        return ROOT / item["source"]

    def stage_dir(self, scene, stage):
        return processed_stage_dir(self.manifest["name"], scene, stage, self.root)
