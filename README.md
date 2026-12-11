# Multiview Scene Graph

從 AI2-THOR 收集多視角場景，比較 VLM 由單張與多張圖片建立場景圖的能力，並與模擬器產生的真值比對。
新流程在 `scene_graph/`，輸出在 `outputs/`；舊程式仍保留，說明見文末「舊流程」。

## 文件

- [模組化架構](docs/architecture_plan.md)：4 個模組、階段、資料存放與設計原則。
- [最小實驗](docs/minimal_experiment.md)：從 FloorPlan1 的場景資料到比較多個模型的完整步驟。
- [模組操作指南](docs/module_guide.md)：每個模組與階段的執行方式、參數、輸出與範例。
- [評分規則](docs/scoring.md)：指標公式、共用分母、被排除物件的處理與解讀限制。
- [物件定位測試](docs/object_grounding.md)：請模型指出每個描述的位置，並把框畫在場景照片上。
- [流程檢視](docs/pipeline_viewer.html)：以瀏覽器開啟，點階段或箭頭查看輸入、方法與輸出。
- [執行問題與解決方式](docs/known_issues.md)：執行時遇到的問題、原因、處理方式與目前狀態。
- 舊程式文件暫存於 `old_docs/`：[操作指南](old_docs/operation_guide.md)、[架構與遷移](old_docs/architecture.md)、
  [GT 輸出與檢視](old_docs/ground_truth_outputs.md)、[Visible GT](old_docs/ground_truth_relations.md)、
  [Full GT](old_docs/full_ground_truth.md)、[本機拍攝](old_docs/local_capture.md)、[Colab 匯出](old_docs/colab_capture.md)、
  [Ollama 推理](old_docs/ollama_guide.md)、[模型輸出格式](old_docs/output_format.md)、
  [研究設計](old_docs/research_design.md)、[固定任務示範](old_docs/demo.md)。

## 目錄

```text
scene_graph/
├── m1_ai2thor/                Colab 拍攝 notebook 與下載的場景資料（scenes/），和其他程式互不引用
├── m2_process/                整理場景資料：s01 特殊物件、s02 視角順序、s03 真值
├── m3_generate/               用模型產生場景圖：s04 單張描述、s05 多視角融合
├── m4_evaluate/               s06 評分、s08 報告與模型比較（s07 問答尚未實作）
├── core/、models/             共用功能、模型介面與 Ollama 實作
└── run/                       一次執行多個模組
object_grounding/              獨立的物件定位測試，不屬於 s01～s08
configs/                       物件規則、模型設定、實驗設定、物件類型列表、評分規則
outputs/processed/             m2 整理好的資料，多個實驗共用
outputs/experiments/           m3、m4 的實驗
outputs/grounding/             物件定位測試的圖片
docs/、tests/                  新架構文件與測試
old_data/、old_docs/           舊流程的資料與文件
scene_capture/、gt/、reasoning/、visualization/、common/、evaluate/   舊流程程式
```

所有命令從專案根目錄以 `python3 -m` 執行，使用 Python 3.10+。

## 新流程

```sh
python3 -m pip install -r requirements.txt -r requirements-ground-truth.txt
# 1. 在 Colab 拍攝並解壓縮到 scene_graph/m1_ai2thor/scenes/（見 scene_graph/m1_ai2thor/README.md）
# 2. 整理場景資料，建立 outputs/processed/<時間>-FloorPlan1-default/
python3 -m scene_graph.m2_process --scenes FloorPlan1
# 3. 用多個模型設定產生場景圖並評分（需要 Ollama 與 configs/models/ 中的模型）
python3 -m scene_graph.run --stages s04_to_08 --data <處理資料夾> --models gemma4_e4b_greedy qwen3_5_9b_greedy --name compare
# 中斷後接續；已有的輸出會略過
python3 -m scene_graph.run --resume <實驗>
```

每個階段都能單獨執行：

```sh
# 只用 s04 比較多個設定，再對同一個實驗評分
python3 -m scene_graph.m3_generate.s04_describe --data <處理資料夾> --models gemma4_e4b_greedy qwen3_5_9b_greedy
python3 -m scene_graph.m4_evaluate.s06_score --experiment <實驗>
# 不使用實驗資料夾：用路徑指定輸入，結果寫到新的 --output-dir
python3 -m scene_graph.m2_process.s02_view_order --objects <01_special_objects> --output-dir <新資料夾>
```

- 一個實驗可以放多個模型設定。設定名稱就是 `configs/models/` 內的檔名；結果在 `run_summary.md` 的比較表。
- 同一個實驗的所有模型一起評分，左右與遠近共用分母。要加入新模型時用 `--reuse <實驗>` 建立新實驗。
- `--stages`：`full`（全部）、單一階段 `s05`、連續 `s04_to_08`、不連續 `s04_06`。
- 結束碼：`0` 完成、`2` 結果已輸出但有人工待辦、`1` 錯誤或有模型無法連線。

輸出結構（資料夾時間為台灣時間 `YYMMDD_HHmm`，同名加 `_02`）：

```text
outputs/
├── processed/<時間>-<範圍>-<規則>/
│   ├── manifest.json                 來源場景與物件規則
│   └── <場景>/01_special_objects/、02_view_order/、03_ground_truth/
└── experiments/<時間>-<階段>[-<名稱>]/
    ├── manifest.json                 設定、所有模型設定、使用的處理資料夾、執行紀錄
    ├── run_summary.md                完成情況、模型比較表、用量
    ├── usage.jsonl                   每次模型呼叫的耗時與 token
    ├── 08_report/<時間>/             comparison（每個設定一列）、summary（每張圖一列）
    └── <場景>/04_describe/、05_merge/、06_score/
```

`m1_ai2thor/scenes/` 只讀；已存在的輸出不覆寫。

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
Colab 使用 `scene_graph/m1_ai2thor/AI2_THOR_Scene_Capture.ipynb`，下載後解壓縮至相同的 basic 結構。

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
