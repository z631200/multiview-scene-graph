# Multiview Scene Graph

從 AI2-THOR 收集多視角場景，比較 VLM 由單張與多張圖片建立場景圖的能力，並與模擬器產生的真值比對。
新流程在 `scene_graph/`，輸出在 `outputs/`；舊程式仍保留，說明見文末「舊流程」。

## 文件

- [新架構規劃](docs/architecture_plan.md)：模組、目錄、資料存放與執行方式。
- [最小實驗](docs/minimal_experiment.md)：FloorPlan1 的條件、規則與指令。
- [模組操作指南](docs/module_guide.md)：單獨執行每個模組的參數、輸入輸出與範例。
- [流程檢視](docs/pipeline_viewer.html)：以瀏覽器開啟，點模組或箭頭查看輸入、方法與輸出。
- [執行問題與解決方式](docs/known_issues.md)：執行時遇到的問題、原因、處理方式與目前狀態。
- 舊程式文件暫存於 `old_docs/`：[操作指南](old_docs/operation_guide.md)、[架構與遷移](old_docs/architecture.md)、
  [GT 輸出與檢視](old_docs/ground_truth_outputs.md)、[Visible GT](old_docs/ground_truth_relations.md)、
  [Full GT](old_docs/full_ground_truth.md)、[本機拍攝](old_docs/local_capture.md)、[Colab 匯出](old_docs/colab_capture.md)、
  [Ollama 推理](old_docs/ollama_guide.md)、[模型輸出格式](old_docs/output_format.md)、
  [研究設計](old_docs/research_design.md)、[固定任務示範](old_docs/demo.md)。

## 目錄

```text
scene_graph/
├── core/                      共用：路徑與命名、實驗資料夾、manifest、成本紀錄、格式
├── models/                    模型介面與 Ollama 實作
├── s01_capture/ … s08_report/ 各模組，可單獨執行（s07 問答尚未實作）
└── run/                       python3 -m scene_graph.run：建立實驗並依序執行模組
configs/                       模型（models/）、各模組規則（stages/）、場景範圍（scene_sets/，尚未建立）
outputs/ai2thor/               拍攝批次
outputs/experiments/           實驗
docs/、tests/                  新架構文件與測試
old_data/、old_docs/           舊流程的資料與文件
scene_capture/、gt/、reasoning/、visualization/、common/、evaluate/   舊流程程式
```

所有命令從專案根目錄以 `python3 -m` 執行，使用 Python 3.10+。

## 新流程

| 模組 | 功能 | 用模型 |
|---|---|---|
| s01 匯入拍攝 | 把舊 capture-v2 資料轉成拍攝批次 | 否 |
| s02 視角順序 | 依新增可見物件數排定 v1～v4 | 否 |
| s03 真值 | 由模擬器資料建立可視與全物件真值 | 否 |
| s04 單張描述 | 每個視角各建一張場景圖 | 是 |
| s05 多視角融合 | 文字融合 `text_basic`、多張圖直接輸入 `image_direct` | 是 |
| s06 評分 | 物件與 on、inside、左右、遠近關係的 P、R、F1 | 否 |
| s08 報告 | 彙整分數與成本 | 否 |

```sh
python3 -m pip install -r requirements.txt -r requirements-ground-truth.txt
# 1. 匯入舊拍攝資料，建立拍攝批次 outputs/ai2thor/261105_2003-FloorPlan1/
python3 -m scene_graph.s01_capture import --source old_data/scenes/sample/FloorPlan1/20261105T120357_736949Z/basic --time 261105_2003
# 2. 建立實驗並執行 s02～s08（需要 Ollama 與 configs/models/ 中的模型）
python3 -m scene_graph.run --stages full --capture 261105_2003-FloorPlan1
# 中斷後接續；已有的輸出會略過
python3 -m scene_graph.run --resume <實驗資料夾名稱>
```

- `--stages`：`full`（s02～s08）、單一模組 `s05`、連續 `s03_to_05`、不連續 `s03_05`。
- 本次不執行但需要的模組輸出，用 `--reuse <實驗>` 從同一拍攝批次的實驗複製，來源記在 manifest。
- 其他參數：`--model`、`--describe-model`、`--think`、`--camera on|off`、`--ref v1`、
  `--merge text_basic:2,3,4 image_direct:4`、`--scenes`。
- `--object-list`：s04 與 `image_direct` 看圖列物件時，`category` 只能用
  `configs/object_lists/ai2thor.yaml` 的 125 個 AI2-THOR 類型（預設）；`--object-list off` 讓模型自由命名。
  詳見[模組操作指南](docs/module_guide.md#物件類型列表---object-list)。
- 結束碼：`0` 完成、`2` 結果已輸出但有人工待辦、`1` 錯誤。

每個模組也能單獨執行，不需要實驗資料夾：輸入用上游的輸出資料夾，結果寫到新的 `--output-dir`。
也可以用 `--experiment <實驗>` 在既有實驗內執行，路徑與設定從實驗推出。
每個模組的參數、輸入輸出、結束碼與完整範例見[模組操作指南](docs/module_guide.md)。

```sh
python3 -m scene_graph.s02_view_order --capture outputs/ai2thor/261105_2003-FloorPlan1/FloorPlan1/01_capture --output-dir <新資料夾>
python3 -m scene_graph.s05_merge --experiment <實驗> --merge text_basic:2
```

輸出結構（資料夾時間為台灣時間 `YYMMDD_HHmm`，同一分鐘重名加 `_02`）：

```text
outputs/
├── ai2thor/<時間>-<場景範圍>/
│   ├── manifest.json                 實際拍攝的場景與拍攝設定
│   └── <場景>/01_capture/
└── experiments/<時間>-<實驗類型>--capture-<批次>/
    ├── manifest.json                 設定、場景、模組、沿用來源、執行紀錄
    ├── run_summary.md                實驗資訊、各模組設定與完成／失敗／待核對數、模型用量
    ├── usage.jsonl                   每次模型呼叫的耗時與 token
    ├── 08_report/<時間>/summary.md   分數與成本報表
    └── <場景>/02_view_order/、03_ground_truth/、04_describe/、05_merge/、06_score/
```

拍攝批次建立後不再改動；已存在的輸出不覆寫。

## 舊流程

以下程式與文件來自重新模組化之前，仍可執行，預設輸出到 `data/`（Git 忽略）。

### 產生 GT

```sh
# YAML 設定與 Visible GT 的依賴；Full GT 使用純 CLI 時只需標準函式庫。
python3 -m pip install -r requirements.txt -r requirements-ground-truth.txt
SCENE_DIR="old_data/scenes/sample/FloorPlan1/20261105T120357_736949Z/basic"
python3 -m gt.visible --scene-dir "$SCENE_DIR" --gt-id gt_example
python3 -m gt.full --scene-dir "$SCENE_DIR" --gt-id gt_example
```

兩者共用參數：`--config`、`--view`、`--gt-id`、`--output-dir`、`--no-html`。
相同 `--gt-id` 可把兩種 GT 放在同一組結果：

```text
data/scenes/[sample/]<scene>/<capture_id>/
├── basic/                         原始資料，拍攝後保持不變
└── gt/<gt_id>/
    ├── visible/
    └── full/                      與 visible 相同結構
        ├── graphs/view_1.json ...
        ├── measurements/view_1.json ...
        ├── config.yaml
        ├── definitions.json
        ├── input_manifest.json
        ├── validation_report.json
        ├── review_tasks.json
        └── inspect.html
```

直接以瀏覽器開啟 `inspect.html`。圖以 `complete`／`needs_review` 標示狀態，
有人工待辦時程式結束碼為 `2`，結果仍已輸出。這批 Full GT 的 view_3 完成，其他視角
的相機後方左右配對保留待辦。既有可直接瀏覽的範例為 `gt/gt_v1/visible/inspect.html`
及 `gt/gt_v1/full/inspect.html`。

```sh
python3 -m visualization --run-dir "$SCENE_DIR/../gt/gt_v1/full" --view view_3 --types Apple Bowl CounterTop
```

### 拍攝資料

```sh
python3 -m pip install -r requirements.txt -r requirements-capture.txt
python3 -m scene_capture.local --config configs/capture.yaml --scene FloorPlan1 --headless
```

需具備 AI2-THOR 與可用的渲染環境。Linux `--headless` 使用 Vulkan，不需 X11。
預設保存到 `data/scenes/<scene>/<UTC capture_id>/basic/`，設定快照在同一 capture 目錄。
Colab 使用 `scene_capture/colab/AI2_THOR_Scene_Capture.ipynb`，下載後解壓縮至相同的 basic 結構。

### 模型推理

```sh
# 準備 Ollama 服務及已安裝的影像模型後執行。
python3 -m reasoning --config configs/experiments/baseline.yaml --scene-dir "$SCENE_DIR"
# 只檢查輸入並保存提示，不呼叫模型。
python3 -m reasoning --scene-dir "$SCENE_DIR" --dry-run
```

預設輸出 `data/runs/exp_<UTC>/<scene>/`，包含單視角觀察、各視角 JSON、
`full/central_llm/` 的對應與逐視角 JSON，以及原始 prompts／responses。
實驗根目錄有設定快照、場景索引與 `summary.csv`（目前只彙總狀態，不含未實作的評分）。
同一實驗可用 `--experiment-id exp_001` 加入不同場景；相同場景不得覆寫。
單視角的自然語言關係忠實保留，尚未新增自動的四關係語意轉換。

### Sample 與 Git

既有範例暫存於 `old_data/scenes/sample/`、`old_data/runs/sample/`，由 Git 追蹤，可上傳 GitHub；
其他場景與實驗預設忽略。`old_data/migration_manifest.json` 記錄舊位置到新位置的對應。
原 Colab 範例原始檔保持位元組一致；歷史模型回答仍完整保存在 sample 實驗的 `legacy/`。
原始來源場景缺失的歷史實驗以 `unidentified_scene` 標記，不推測它與目前 GT 的對應。

## 測試

```sh
python3 -m pip install -r tests/requirements.txt
python3 -m unittest discover -s tests -v
```

不需要實際模型或模擬器。拍攝測試以假 controller 驗證匯出；HTTP 測試使用 localhost。
