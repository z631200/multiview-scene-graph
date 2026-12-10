"""Object type lists that restrict the categories a model may give (--object-list).

A list is a name in configs/object_lists/ (ai2thor), a YAML path, or "off". When a list is on,
the requests that read photos and name objects (s04 describe_objects, s05 image_direct) show the
list and require every category to be one of its names (an enum in the JSON format). Objects that
match no name are left out. With "off" the model names objects freely, as before.
"""

import copy
from dataclasses import dataclass
from pathlib import Path

from scene_graph.core.config import read_config
from scene_graph.core.storage import ROOT

OBJECT_LISTS = ROOT / "configs" / "object_lists"
DEFAULT_OBJECT_LIST = "ai2thor"
OFF = "off"


@dataclass(frozen=True)
class ObjectList:
    name: str
    path: Path
    types: tuple

    def prompt_text(self):
        return ", ".join(self.types)

    def describe(self):
        """For manifests: which list was used and how many names it had."""
        return dict(name=self.name, types=len(self.types))


def object_list_path(value):
    path = Path(value)
    if path.suffix in (".yaml", ".yml", ".json") or path.is_file():
        return path
    return OBJECT_LISTS / f"{value}.yaml"


def load_object_list(value):
    """None or "off" -> None (no list); otherwise an ObjectList from a name or a path."""
    if value is None or str(value).lower() == OFF:
        return None
    if isinstance(value, ObjectList):
        return value
    path = object_list_path(value)
    if not path.is_file():
        raise ValueError(f"No object list {value!r}: {path} does not exist (or use off)")
    data = read_config(path)
    types = data.get("types")
    if not isinstance(types, list) or not types or not all(isinstance(t, str) and t.strip() for t in types):
        raise ValueError(f"Object list {path} needs `types`: a list of names")
    if len(set(types)) != len(types):
        raise ValueError(f"Object list {path} repeats a name")
    return ObjectList(name=str(data.get("name") or path.stem), path=path, types=tuple(types))


def setting(object_list):
    """The value stored in stage manifests: the list's name, or "off"."""
    return object_list.describe() if object_list else OFF


def restrict_categories(schema, object_list, objects_path=("objects",)):
    """Copy of a JSON output format whose object `category` must be one of the list's names."""
    if object_list is None:
        return schema
    schema = copy.deepcopy(schema)
    node = schema
    for key in objects_path:
        node = node["properties"][key]
    node["items"]["properties"]["category"] = {"enum": list(object_list.types)}
    return schema


__all__ = ["DEFAULT_OBJECT_LIST", "OBJECT_LISTS", "OFF", "ObjectList", "load_object_list", "object_list_path",
           "restrict_categories", "setting"]
