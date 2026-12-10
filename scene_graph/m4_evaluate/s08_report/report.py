"""Write summary.md / .csv, comparison.md / .csv and manifest.json from score folders and usage logs."""

from pathlib import Path

from scene_graph.core.manifest import build_manifest, write_manifest
from scene_graph.core.storage import COMPARISON_FILE, new_output_dir
from scene_graph.core.usage_log import UsageLog
from scene_graph.m4_evaluate.s08_report.comparison import build_comparison, comparison_csv, comparison_markdown
from scene_graph.m4_evaluate.s08_report.tables import batch_totals, build_rows, load_scores, to_csv, to_markdown


def write_report(score_folders, usage_logs, output_dir, title):
    """usage_logs: usage.jsonl files whose calls made the scored graphs (missing files are left out), or
    (model name in the scores, file) pairs for a log that belongs to one model only."""
    scores = load_scores(score_folders)
    if not scores:
        raise ValueError("No score.json found; run s06 first")
    logs = [log if isinstance(log, tuple) else (None, log) for log in usage_logs]
    logs = [(label, Path(path)) for label, path in logs if Path(path).is_file()]
    usage = [dict(record, _only=label) for label, path in logs for record in UsageLog(path).read()]
    rows = build_rows(scores, usage)
    comparison = build_comparison(rows)
    files = {"summary.csv": to_csv(rows), "summary.md": to_markdown(rows, batch_totals(usage), title),
             "comparison.csv": comparison_csv(comparison),
             COMPARISON_FILE: f"# 模型設定比較：{title}\n\n" + comparison_markdown(comparison)}
    with new_output_dir(output_dir) as folder:
        for name, text in files.items():
            (folder / name).write_text(text, encoding="utf-8", newline="\n")
        write_manifest(folder, build_manifest(
            "s08_report", outputs=list(files),
            inputs={"usage.jsonl": logs[0][1]} if len(logs) == 1 else
                   {f"usage/{i}": path for i, (_, path) in enumerate(logs, 1)},
            settings=dict(score_count=len(scores), scenes=sorted({s["scene"] for s, _ in scores}),
                          models=sorted({r["model"] for r in rows}))))
    return rows
