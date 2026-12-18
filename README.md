# Multiview Scene Graph

從 AI2-THOR 收集多視角場景，比較 VLM 由單張與多張圖片建立場景圖的能力，並與模擬器產生的真值比對。
程式在 `scene_graph/`，輸出在 `outputs/`。
重新模組化之前的舊流程（`scene_capture/`、`gt/`、`reasoning/` 等）保存在 `legacy-20261211` 分支，
分支名稱的日期是新流程提出的日期（2026-12-11）。

## 文件

- [模組化架構](docs/architecture_plan.md)：4 個模組、階段、資料存放與設計原則。
- [最小實驗](docs/minimal_experiment.md)：從 FloorPlan1 的場景資料到比較多個模型的完整步驟。
- [模組操作指南](docs/module_guide.md)：每個模組與階段的執行方式、參數、輸出與範例。
- [評分規則](docs/scoring.md)：指標公式、共用分母、被排除物件的處理與解讀限制。
- [物件定位測試](docs/object_grounding.md)：請模型指出每個描述的位置，並把框畫在場景照片上。
- [框的真值檢查](docs/grounding_check.md)：把物件定位測試的框和真值遮罩比較，算命中率。
- [流程檢視](docs/pipeline_viewer.html)：以瀏覽器開啟，點階段或箭頭查看輸入、方法與輸出。
- [執行問題與解決方式](docs/known_issues.md)：執行時遇到的問題、原因、處理方式與目前狀態。

## 目錄

```text
scene_graph/
├── m1_ai2thor/                本機拍攝程式、Colab 拍攝 notebook 與場景資料（scenes/），和其他程式互不引用
├── m2_process/                s00 原始觀測、s01 特殊物件、s02 視角順序、s03 真值
├── m3_generate/               用模型產生場景圖：s04 單張描述、s05 多視角融合
├── m4_evaluate/               s06 評分、s08 報告與模型比較（s07 問答尚未實作）
├── core/、models/             共用功能、模型介面與 Ollama 實作
└── run/                       一次執行多個模組
object_grounding/              獨立的物件定位測試，不屬於 s00～s08
grounding_check/               物件定位測試的框和真值遮罩的比較，獨立於上面兩者
configs/                       物件規則、模型設定、實驗設定、物件類型列表、評分規則
outputs/processed/             m2 整理好的資料，多個實驗共用
outputs/experiments/           m3、m4 的實驗
outputs/grounding/             物件定位測試的圖片
outputs/grounding_check/       框的真值檢查結果
samples/                       FloorPlan1 的範例場景資料，舊版 capture-v2，仍可直接處理
docs/、tests/                  文件與測試
```

所有命令從專案根目錄以 `python3 -m` 執行，使用 Python 3.10+。

## 執行

```sh
python3 -m pip install -r requirements.txt -r requirements-ground-truth.txt
# 1. 拍攝場景，寫入 scene_graph/m1_ai2thor/scenes/（另需 requirements-capture.txt；或改用 Colab，見 scene_graph/m1_ai2thor/README.md）
python3 -m scene_graph.m1_ai2thor.capture_local --scenes FloorPlan1
# 2. 執行 s00～s03，建立 outputs/processed/<時間>-FloorPlan1-default/
python3 -m scene_graph.m2_process --scenes FloorPlan1
# 3. 用多個模型設定產生場景圖並評分（需要 Ollama 與 configs/models/ 中的模型）
python3 -m scene_graph.run --stages s04_to_08 --data <處理資料夾> --models gemma4_e4b_greedy qwen3_5_9b_greedy --name compare
# 中斷後接續；已有的輸出會略過
python3 -m scene_graph.run --resume <實驗>
```

M1 僅保存原始拍攝資料（`capture-v3`）。M2 的 s00 從各視角 Metadata 和遮罩建立物件表、可見像素統計、編號分割圖與相機位置圖。s01 才套用合併、背景和最小面積規則。舊版資料無須重拍。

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
│   └── <場景>/00_raw_objects/、01_special_objects/、02_view_order/、03_ground_truth/
└── experiments/<時間>-<階段>[-<名稱>]/
    ├── manifest.json                 設定、所有模型設定、使用的處理資料夾、執行紀錄
    ├── run_summary.md                完成情況、模型比較表、用量
    ├── usage.jsonl                   每次模型呼叫的耗時與 token
    ├── 08_report/<時間>/             comparison（每個設定一列）、summary（每張圖一列）
    └── <場景>/04_describe/、05_merge/、06_score/
```

`m1_ai2thor/scenes/` 只讀；已存在的輸出不覆寫。

## 測試

```sh
python3 -m pip install -r tests/requirements.txt
python3 -m unittest discover -s tests -v
```

不需要實際模型或模擬器；HTTP 測試使用 localhost。
