"""Write summary.csv, summary.md and manifest.json from score folders and usage logs."""

from scene_graph.core.manifest import build_manifest, write_manifest
from scene_graph.core.storage import new_output_dir
from scene_graph.core.usage_log import UsageLog
from scene_graph.s08_report.tables import batch_totals, build_rows, load_scores, to_csv, to_markdown


def write_report(score_folders, usage_logs, output_dir, title):
    """usage_logs: usage.jsonl files whose calls made the scored graphs (missing files are left out)."""
    scores = load_scores(score_folders)
    if not scores:
        raise ValueError("No score.json found; run s06 first")
    logs = [path for path in usage_logs if path.is_file()]
    usage = [record for path in logs for record in UsageLog(path).read()]
    rows = build_rows(scores, usage)
    with new_output_dir(output_dir) as folder:
        (folder / "summary.csv").write_text(to_csv(rows), encoding="utf-8")
        (folder / "summary.md").write_text(to_markdown(rows, batch_totals(usage), title), encoding="utf-8")
        write_manifest(folder, build_manifest(
            "s08_report", outputs=["summary.csv", "summary.md"],
            inputs={"usage.jsonl": logs[0]} if len(logs) == 1 else {f"usage/{i}": p for i, p in enumerate(logs, 1)},
            settings=dict(score_count=len(scores), scenes=sorted({s["scene"] for s, _ in scores}))))
    return rows
