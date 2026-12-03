"""python3 -m scene_graph.s08_report --experiment EXP --scene FloorPlan1 [--report-id summary]

Writes 08_report/<report-id>/summary.csv, summary.md and manifest.json from every score and
the usage log of the experiment.
"""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

from scene_graph.core.manifest import build_manifest, write_manifest
from scene_graph.core.storage import RUNS, new_output_dir, report_dir, usage_log_path
from scene_graph.core.usage_log import UsageLog
from scene_graph.s08_report.tables import batch_totals, build_rows, load_scores, to_csv, to_markdown


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s08_report",
                                     description="Stage 8: summary table of scores and cost.")
    parser.add_argument("--experiment", required=True)
    parser.add_argument("--scene", required=True)
    parser.add_argument("--report-id", help="Folder name under 08_report/ (default: UTC time)")
    parser.add_argument("--output-root", type=Path, default=RUNS)
    args = parser.parse_args(argv)
    report_id = args.report_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    try:
        scores = load_scores(args.experiment, args.scene, args.output_root)
        if not scores:
            raise ValueError("No score.json found; run s06_score first")
        log_path = usage_log_path(args.experiment, args.scene, root=args.output_root)
        usage = UsageLog(log_path).read()
        rows = build_rows(scores, usage)
        markdown = to_markdown(rows, batch_totals(usage), args.scene, args.experiment)
        output = report_dir(args.experiment, args.scene, root=args.output_root) / report_id
        with new_output_dir(output) as folder:
            (folder / "summary.csv").write_text(to_csv(rows), encoding="utf-8")
            (folder / "summary.md").write_text(markdown, encoding="utf-8")
            write_manifest(folder, build_manifest(
                "s08_report", outputs=["summary.csv", "summary.md"],
                inputs={"usage.jsonl": log_path} if log_path.is_file() else {},
                settings=dict(score_count=len(scores))))
    except (OSError, ValueError, KeyError) as exc:
        print(f"Report failed: {exc}", file=sys.stderr)
        return 1
    print(markdown)
    print(f"Output: {output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
