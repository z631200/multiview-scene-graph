"""run_summary.md at the experiment root, rebuilt from manifest.json files and usage.jsonl.

It is a derived file: every run of the experiment writes it again from the stored outputs.
"""

from collections import Counter

from scene_graph.core.experiment import STAGE_IDS
from scene_graph.core.storage import STAGE_FOLDERS, experiment_dir, read_json, report_dir, shown_path, usage_log_path
from scene_graph.core.usage_log import UsageLog

SUMMARY_FILE = "run_summary.md"
STAGE_TITLES = {"s01": "s01 拍攝", "s02": "s02 視角順序", "s03": "s03 真值", "s04": "s04 單張描述",
                "s05": "s05 多視角融合", "s06": "s06 評分", "s07": "s07 問答", "s08": "s08 報告"}
STATUS_WORDS = {"complete": "完成", "needs_review": "待核對", "failed": "失敗", "running": "執行中"}
PATTERNS = {"s02": "{scene}/02_view_order/manifest.json", "s03": "{scene}/03_ground_truth/manifest.json",
            "s04": "{scene}/04_describe/*/*/manifest.json", "s05": "{scene}/05_merge/**/manifest.json",
            "s06": "{scene}/06_score/**/manifest.json"}


def _manifests(folder, stage, scenes):
    if stage == "s08":
        return sorted(report_dir(folder.name, folder.parent).glob("*/manifest.json"))
    if stage not in PATTERNS:
        return []
    return sorted(p for scene in scenes for p in folder.glob(PATTERNS[stage].format(scene=scene)))


def _object_lists(manifests, method=None):
    """'ai2thor（125 類）' / '關' for the stage manifests that used the object-list setting."""
    used = set()
    for m in manifests:
        value = m["settings"].get("object_list", "off")
        if value is None or (method and m["method"] != method):
            continue
        used.add("關" if value == "off" else f"{value['name']}（{value['types']} 類）")
    return "、".join(sorted(used))


def _settings_text(stage, settings, manifests):
    read = [read_json(p) for p in manifests]
    versions = sorted({m["settings"].get("prompt_version") for m in read if m["settings"].get("prompt_version")})
    version = f"；提示詞版本 {', '.join(versions)}" if versions else ""
    model = settings.get("model")
    describer = settings.get("describe_model") or model
    if stage == "s02":
        return "貪婪覆蓋（greedy_coverage）"
    if stage == "s03":
        return "容器規則 `configs/stages/s03_ground_truth.yaml`"
    if stage == "s04":
        models = sorted({m["settings"]["model"]["name"] for m in read}) or [describer]
        lists = _object_lists(read) or "—"
        return f"描述模型 {', '.join(models)}；推理 {settings.get('think')}；物件列表 {lists}{version}"
    if stage == "s05":
        methods = {}
        for m in read:
            methods.setdefault(m["method"], set()).add(m["settings"]["n"])
        text = "、".join(f"{k} N={','.join(map(str, sorted(v)))}" for k, v in sorted(methods.items()))
        mergers = sorted({m["settings"]["model"]["name"] for m in read}) or [model]
        describers = sorted({m["settings"]["describe_dir"].rstrip("/").split("/")[-1] for m in read
                             if m["settings"].get("describe_dir")}) or ["—（只用圖片）"]
        return (f"描述模型 {', '.join(describers)}；融合模型 {', '.join(mergers)}；{text or '—'}；"
                f"參考視角 {settings.get('reference_view')}；"
                f"相機資訊 {'開' if settings.get('camera') else '關'}"
                f"{'；image_direct 物件列表 ' + lists if (lists := _object_lists(read, 'image_direct')) else ''}"
                f"{version}")
    if stage == "s06":
        steps = sorted({m["settings"]["step"] for m in read})
        return f"{'、'.join(steps) or '—'}；規則 `configs/stages/s06_score.yaml`"
    if stage == "s08":
        return f"報告 {len(read)} 份"
    return "—"


def _number(value, digits=0):
    if value is None:
        return "—"
    return f"{value:,.{digits}f}"


def _usage_table(records):
    groups = {}
    for r in records:
        key = (r["stage"], r["task"], (r["model"] or {}).get("name") or "—")
        groups.setdefault(key, []).append(r)
    lines = ["| 模組 | 請求 | 模型 | 呼叫 | 失敗 | 耗時（秒） | 輸入 token | 輸出 token | 推理 token |",
             "|---|---|---|---|---|---|---|---|---|"]
    total = lambda rs, k: sum(r[k] for r in rs if r.get(k) is not None) if any(r.get(k) is not None for r in rs) else None
    for (stage, task, model), rs in sorted(groups.items()):
        lines.append(f"| {stage} | {task} | {model} | {len(rs)} | {sum(r['status'] == 'failed' for r in rs)} | "
                     f"{_number(total(rs, 'wall_seconds'), 1)} | {_number(total(rs, 'input_tokens'))} | "
                     f"{_number(total(rs, 'output_tokens'))} | {_number(total(rs, 'thinking_tokens'))} |")
    lines.append(f"| **合計** | | | {len(records)} | {sum(r['status'] == 'failed' for r in records)} | "
                 f"{_number(total(records, 'wall_seconds'), 1)} | {_number(total(records, 'input_tokens'))} | "
                 f"{_number(total(records, 'output_tokens'))} | {_number(total(records, 'thinking_tokens'))} |")
    return lines


def build_summary(manifest, root):
    folder = experiment_dir(manifest["name"], root)
    settings, scenes, reused = manifest["settings"], manifest["scenes"], manifest.get("reused", {})
    reused_text = "；".join(f"{STAGE_TITLES[s]} ← `{v['source']}`" + (f"（{v['note']}）" if v.get("note") else "")
                            for s, v in sorted(reused.items())) or "無"
    last = manifest["runs"][-1] if manifest.get("runs") else {}
    lines = [f"# 實驗摘要：{manifest['name']}", "", "## 實驗資訊", "", "| 項目 | 內容 |", "|---|---|",
             f"| 拍攝批次 | `{manifest['capture_batch']}` |",
             f"| 場景 | {'、'.join(scenes)}（{len(scenes)} 個） |",
             f"| 執行模組 | {'、'.join(STAGE_TITLES[s] for s in manifest['stages'])} |",
             f"| 沿用來源 | {reused_text} |",
             f"| 整體狀態 | {STATUS_WORDS.get(manifest['status'], manifest['status'])} |",
             f"| 建立時間 | {manifest['created_at']} |",
             f"| 最後執行 | {last.get('finished_at', '—')}（共 {len(manifest.get('runs', []))} 次） |"]
    if manifest.get("notes"):
        lines += [f"| 備註 | {note} |" for note in manifest["notes"]]
    lines += ["", "## 模組", "",
              "| 模組 | 來源 | 主要設定 | 完成 | 失敗 | 待核對 | 結果路徑 |", "|---|---|---|---|---|---|---|"]
    for stage in sorted(set(manifest["stages"]) | set(reused)):
        if stage == "s01":
            continue
        found = _manifests(folder, stage, scenes)
        counts = Counter(read_json(p)["status"] for p in found)
        source = f"沿用 `{reused[stage]['source']}`" if stage in reused else "本次執行"
        if stage == "s07":
            lines.append(f"| {STAGE_TITLES[stage]} | 尚未實作 | — | — | — | — | — |")
            continue
        path = f"`<場景>/{STAGE_FOLDERS[STAGE_IDS[stage]]}/`" if stage != "s08" else "`08_report/`"
        lines.append(f"| {STAGE_TITLES[stage]} | {source} | {_settings_text(stage, settings, found)} | "
                     f"{counts['complete']} | {counts['failed']} | {counts['needs_review']} | {path} |")
    usage = UsageLog(usage_log_path(manifest["name"], root)).read()
    own = [r for r in usage if not r.get("reused_from")]
    copied = [r for r in usage if r.get("reused_from")]
    lines += ["", "## 模型用量", "", "### 本次實驗的呼叫", "",
              "每次呼叫只計一次：多組融合共用同一份描述時，描述的呼叫在這裡只出現一次。", ""]
    lines += _usage_table(own) if own else ["（無）"]
    if copied:
        lines += ["", "### 沿用的呼叫（不計入本次總量）", "", "這些呼叫在來源實驗執行，輸出複製到本實驗；"
                  "報表中各條件的成本仍包含它們。", ""] + _usage_table(copied)
    reports = sorted(report_dir(manifest["name"], root).glob("*/summary.md"))
    if reports:
        lines += ["", "## 結果", "", f"最新報表：`{shown_path(reports[-1])}`"]
    return "\n".join(lines) + "\n"


def write_summary(manifest, root):
    path = experiment_dir(manifest["name"], root) / SUMMARY_FILE
    path.write_text(build_summary(manifest, root), encoding="utf-8")
    return path
