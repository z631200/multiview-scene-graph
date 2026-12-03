"""True object lists for oracle conditions: one list per view, numbered left to right.

Each entry has a local id, the simulator category, image region, distance band and mask box.
The simulator id is kept for scoring; merge methods must not show it to a model.
"""

from scene_graph.s03_ground_truth.measurements import region


def object_list(scene, view, objects, stats, bands):
    ordered = sorted(stats, key=lambda i: (stats[i]["horizontal"], i))
    entries = [dict(local_id=f"{view}_o{index}", object_id=object_id, category=objects[object_id]["objectType"],
                    horizontal=region(stats[object_id]["horizontal"]), distance=bands[object_id],
                    box=stats[object_id]["box"])
               for index, object_id in enumerate(ordered, 1)]
    return dict(schema="object_list/v1", scene=scene, view=view, objects=entries)
