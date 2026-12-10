"""Module 3: make scene graphs with one or more models. Runs s04 (single photos) and s05 (cross-view merge).

    python3 -m scene_graph.m3_generate --data <processed folder> --models gemma4_e4b qwen3_5_9b [--name compare]
        [--merge text_basic:2,3,4 image_direct:4] [--reuse <experiment>]
    python3 -m scene_graph.m3_generate --experiment <experiment>
    python3 -m scene_graph.m3_generate --config configs/experiments/<name>.yaml

The first form makes a new folder outputs/experiments/<time>-s04_to_05[-<name>]/. The second one continues an
experiment with its stored settings. A YAML file may hold any of the options; explicit flags win.
"""

from scene_graph.core import stage_cli
from scene_graph.m3_generate.steps import STEPS


def build_parser():
    parser = stage_cli.new_parser("python3 -m scene_graph.m3_generate", __doc__)
    stage_cli.add_experiment_arguments(parser)
    return parser


def main(argv=None, **places):
    return stage_cli.experiment_command(build_parser(), argv, ["s04", "s05"], STEPS, **places)


if __name__ == "__main__":
    raise SystemExit(main())
