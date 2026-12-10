"""One row per model setting, so the settings of an experiment can be compared side by side.

Counts (hits, false positives, false negatives) of all scenes and views are added up before P, R and F1 are
computed. The four relations stay separate: no average over them is taken. Relation scores use confirmed
edges and share one scope, so every setting of a table has the same left/right and near/far denominator.
"""

import csv
import io

from scene_graph.core.metrics import counts
from scene_graph.m4_evaluate.s08_report.tables import RELATION_COLUMNS

ITEMS = ("object", *RELATION_COLUMNS)
COSTS = ("output_tokens", "thinking_tokens", "seconds")


def build_comparison(rows):
    """rows: tables.build_rows(...) -> one dict per condition and model."""
    groups = {}
    for r in rows:
        key = (r["step"], r["method"], r["n"], r["reference_view"] if r["step"] == "full" else "each",
               r["camera"], r["model"])
        groups.setdefault(key, []).append(r)
    result = []
    for (step, method, n, reference, camera, model), found in groups.items():
        row = dict(step=step, method=method, n=n, reference_view=reference, camera=camera, model=model,
                   graphs=len(found), built=sum(r["status"] != "failed" for r in found))
        for item in ITEMS:
            total = counts(*(sum(r[f"{item}_{k}"] for r in found)
                             for k in ("hits", "false_positives", "false_negatives")))
            row.update({f"{item}_{k}": total[k] for k in ("precision", "recall", "f1")})
        for cost in COSTS:
            values = [r[cost] for r in found if r[cost] is not None]
            row[cost] = sum(values) if values else None
        result.append(row)
    order = {"single_view": 0, "full": 1}
    return sorted(result, key=lambda r: (order[r["step"]], r["method"], r["n"], r["reference_view"], r["camera"],
                                         r["model"]))


def _number(value, digits=3):
    return "—" if value is None else f"{value:,.{digits}f}"


def comparison_markdown(comparison):
    """Tables in Chinese; run_summary.md shows this text as it is."""
    lines = ["各視角與場景的命中、誤報、漏報先加總，再計算 F1。四種關係分開列出，不取平均；只計 confirmed 的邊。",
             "同一張表的所有設定一起評分，左右與遠近共用同一個分母（見 `docs/scoring.md`）。—：分母為 0 或沒有資料。"]
    tables = {}
    for r in comparison:
        tables.setdefault((r["step"], r["method"], r["n"], r["reference_view"], r["camera"]), []).append(r)
    for (step, method, n, reference, camera), rows in tables.items():
        if step == "single_view":
            title, unit = "單張描述，對照各視角的可見真值", "成功視角"
        else:
            name = "單張描述" if method == "describe" else f"{method}，相機資訊{'開' if camera else '關'}"
            title, unit = f"{name}，N={n}，對照參考視角 {reference} 的完整真值", "成功"
        lines += ["", f"**{title}**", "",
                  f"| 模型設定 | {unit} | 物件 F1 | on F1 | inside F1 | 左右 F1 | 遠近 F1 | 輸出 token | 其中推理 | 耗時（秒） |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for r in rows:
            cells = [r["model"], f"{r['built']}/{r['graphs']}", *(_number(r[f"{item}_f1"]) for item in ITEMS),
                     _number(r["output_tokens"], 0), _number(r["thinking_tokens"], 0), _number(r["seconds"], 1)]
            lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def comparison_csv(comparison):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(comparison[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(comparison)
    return buffer.getvalue()
