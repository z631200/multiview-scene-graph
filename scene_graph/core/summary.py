"""run_summary.md at the experiment root, rebuilt from manifest.json files, usage.jsonl and the latest report.

It is a derived file: every run of the experiment writes it again from the stored outputs.
"""

from collections import Counter

from scene_graph.core.storage import (COMPARISON_FILE, experiment_dir, read_json, report_dir, shown_path, stage_folder,
                                      usage_log_path)
from scene_graph.core.usage_log import UsageLog

SUMMARY_FILE = "run_summary.md"
STAGE_TITLES = {"s04": "s04 單張描述", "s05": "s05 多視角融合", "s06": "s06 評分", "s08": "s08 報告"}
STATUS_WORDS = {"complete": "完成", "needs_review": "待核對", "failed": "失敗", "running": "執行中"}


def _manifests(folder, stage, scenes):
    if stage == "s08":
        return [read_json(p) for p in sorted((folder / stage_folder(stage)).glob("*/manifest.json"))]
    return [read_json(p) for scene in scenes
            for p in sorted((folder / scene / stage_folder(stage)).glob("**/manifest.json"))]


def _object_list(value):
    return "關" if value == "off" else f"{value['name']}（{value['types']} 類）"


def _stage_text(stage, settings, manifests):
    found = lambda key: sorted({m["settings"][key] for m in manifests if m["settings"].get(key)})
    version = f"；提示詞版本 {', '.join(found('prompt_version'))}" if found("prompt_version") else ""
    lists = sorted({_object_list(m["settings"]["object_list"]) for m in manifests if m["settings"].get("object_list")})
    if stage == "s04":
        return f"物件列表 {'、'.join(lists) or '—'}{version}"
    if stage == "s05":
        methods = {}
        for m in manifests:
            methods.setdefault(m["method"], set()).add(m["settings"]["n"])
        text = "、".join(f"{k} N={','.join(map(str, sorted(v)))}" for k, v in sorted(methods.items()))
        return (f"{text or '—'}；參考視角 {settings['reference_view']}；"
                f"相機資訊 {'開' if settings['camera'] == 'on' else '關'}"
                f"{'；image_direct 物件列表 ' + '、'.join(lists) if lists else ''}{version}")
    if stage == "s06":
        return f"{'、'.join(found('step')) or '—'}；規則 `configs/stages/s06_score.yaml`"
    return f"報告 {len(manifests)} 份"


def _model_rows(manifest, manifests):
    """One row per model setting: what it is and how many of its predictions were built."""
    failed_models = manifest["runs"][-1].get("failed_models", {}) if manifest["runs"] else {}
    rows = []
    for model in manifest["models"]:
        config = manifest["model_configs"][model["config"]]
        options = "、".join(f"{k}={v}" for k, v in config["settings"].get("options", {}).items()) or "—"
        cells = []
        for stage, label in (("s04", model["describer"]), ("s05", model["name"])):
            made = Counter(m["status"] for m in manifests[stage] if m["settings"]["model"].get("label") == label)
            cells.append(f"{made['complete']}/{sum(made.values())}" if made else "—")
        note = f"無法執行：{failed_models[model['name']]}" if model["name"] in failed_models else ""
        describer = "相同" if model["describer"] == model["config"] else f"`{model['describer']}`"
        rows.append(f"| `{model['name']}` | {config['settings']['name']} | {describer} | {config['think']} | {options} | "
                    f"{cells[0]} | {cells[1]} | {note} |")
    return rows


def _status_text(manifest, manifests):
    """The last run's status; scores still waiting for review are named even when a later run needed none."""
    word = STATUS_WORDS.get(manifest["status"], manifest["status"])
    waiting = sum(m["status"] == "needs_review" for found in manifests.values() for m in found)
    return f"{word}；{waiting} 份評分待核對" if waiting and manifest["status"] == "complete" else word


def _number(value, digits=0):
    return "—" if value is None else f"{value:,.{digits}f}"


def _usage_table(records):
    groups = {}
    for r in records:
        model = r["model"] or {}
        groups.setdefault((model.get("label") or model.get("name") or "—", r["stage"], r["task"]), []).append(r)

    def cells(rs):
        total = lambda key: (sum(r[key] for r in rs if r.get(key) is not None)
                             if any(r.get(key) is not None for r in rs) else None)
        return (f"{len(rs)} | {sum(r['status'] == 'failed' for r in rs)} | {_number(total('wall_seconds'), 1)} | "
                f"{_number(total('input_tokens'))} | {_number(total('output_tokens'))} | "
                f"{_number(total('thinking_tokens'))} |")
    lines = ["| 模型設定 | 子階段 | 請求 | 呼叫 | 失敗 | 耗時（秒） | 輸入 token | 輸出 token | 其中推理 |",
             "|---|---|---|---|---|---|---|---|---|"]
    lines += [f"| `{model}` | {stage} | {task} | {cells(rs)}" for (model, stage, task), rs in sorted(groups.items())]
    return lines + [f"| **合計** | | | {cells(records)}"]


def build_summary(manifest, root):
    folder = experiment_dir(manifest["name"], root)
    settings, scenes, data = manifest["settings"], manifest["scenes"], manifest["data"]
    reused = {}
    for item in manifest["reused"]:
        reused.setdefault(item["stage"], []).append(
            f"`{item['source']}`" + (f"（{'、'.join(item['models'])}）" if item["models"] else ""))
    manifests = {stage: _manifests(folder, stage, scenes) for stage in STAGE_TITLES}
    last = manifest["runs"][-1] if manifest["runs"] else {}
    lines = [f"# 實驗摘要：{manifest['name']}", "", "## 實驗資訊", "", "| 項目 | 內容 |", "|---|---|",
             f"| 處理資料 | `{data['name']}`（規則 {data['rules']}） |",
             f"| 場景 | {'、'.join(scenes)}（{len(scenes)} 個） |",
             f"| 執行的子階段 | {'、'.join(STAGE_TITLES[s] for s in manifest['stages'])} |",
             f"| 整體狀態 | {_status_text(manifest, manifests)} |",
             f"| 建立時間 | {manifest['created_at']} |",
             f"| 最後執行 | {last.get('finished_at', '—')}（共 {len(manifest['runs'])} 次） |"]
    if last.get("error"):
        lines.append(f"| 停止原因 | {last['error']} |")
    lines += ["", "## 模型設定", "", "完整設定存在 `manifest.json` 的 `model_configs`。成功數＝成功的圖／全部的圖。", "",
              "| 名稱 | 模型 | 描述模型 | 思考 | 選項 | s04 成功 | s05 成功 | 備註 |", "|---|---|---|---|---|---|---|---|"]
    lines += _model_rows(manifest, manifests)
    lines += ["", "## 子階段", "", "| 子階段 | 來源 | 主要設定 | 完成 | 失敗 | 待核對 | 結果路徑 |",
              "|---|---|---|---|---|---|---|"]
    for stage in sorted(set(manifest["stages"]) | set(reused)):
        counts = Counter(m["status"] for m in manifests[stage])
        source = "、".join((["本次執行"] if stage in manifest["stages"] else [])
                          + [f"沿用 {text}" for text in reused.get(stage, [])])
        path = f"{'' if stage == 's08' else '<場景>/'}{stage_folder(stage)}/"
        lines.append(f"| {STAGE_TITLES[stage]} | {source} | {_stage_text(stage, settings, manifests[stage])} | "
                     f"{counts['complete']} | {counts['failed']} | {counts['needs_review']} | `{path}` |")
    reports = sorted(report_dir(manifest["name"], root).glob(f"*/{COMPARISON_FILE}"))
    lines += ["", "## 模型設定比較", ""]
    if reports:
        table = reports[-1].read_text(encoding="utf-8").split("\n", 2)[2].strip()  # without its title line
        lines += [table, "", f"完整報表：`{shown_path(reports[-1].parent)}/`"]
    else:
        lines.append("尚無報告，執行 s06 與 s08 後產生。")
    usage = UsageLog(usage_log_path(manifest["name"], root)).read()
    own = [r for r in usage if not r.get("reused_from")]
    copied = [r for r in usage if r.get("reused_from")]
    lines += ["", "## 模型用量", "", "### 本次實驗的呼叫", "",
              "每次呼叫只計一次：多組融合共用同一份描述時，描述的呼叫在這裡只出現一次。", ""]
    lines += _usage_table(own) if own else ["（無）"]
    if copied:
        lines += ["", "### 沿用的呼叫（不計入本次總量）", "", "這些呼叫在來源實驗執行，輸出複製到本實驗；"
                  "報表中各條件的成本仍包含它們。", ""] + _usage_table(copied)
    return "\n".join(lines) + "\n"


def write_summary(manifest, root):
    path = experiment_dir(manifest["name"], root) / SUMMARY_FILE
    path.write_text(build_summary(manifest, root), encoding="utf-8")
    return path
