"""Module 4: evaluate scene graphs. Runs s06 (scores) and s08 (report); s07 (questions) is not implemented yet.

    python3 -m scene_graph.m4_evaluate --experiment <experiment>
    python3 -m scene_graph.m4_evaluate --reuse <experiment> ... [--data <processed folder>] [--name compare]

The first form scores the predictions of an experiment. The second one makes a new experiment, copies the
predictions of one or more experiments and scores them together, so all models share one scoring scope; with
--data they are scored against other processed data of the same photos (for example other object rules).
"""

from scene_graph.core import stage_cli
from scene_graph.m4_evaluate.steps import STEPS


def build_parser():
    parser = stage_cli.new_parser("python3 -m scene_graph.m4_evaluate", __doc__)
    stage_cli.add_experiment_arguments(parser)
    return parser


def main(argv=None, **places):
    return stage_cli.experiment_command(build_parser(), argv, ["s06", "s08"], STEPS, **places)


if __name__ == "__main__":
    raise SystemExit(main())
