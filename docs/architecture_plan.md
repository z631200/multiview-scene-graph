# 模組化架構

專案分成 4 個模組。模組內保留細部階段 s00～s08，每個階段都能單獨執行，也能用一個指令依序執行。
實際操作見[模組操作指南](module_guide.md)，評分方式見[評分規則](scoring.md)。
第 8 節列出尚未實作的規劃；其餘內容都已實作。

## 1. 設計原則

1. **`m1_ai2thor` 完全獨立。** 它只產生場景資料，和其他程式互不引用；後三個模組根據它產生的場景做實驗。
2. **階段之間只透過檔案交接。** 階段不互相 import；輸入檔存在就能單獨執行。測試會檢查這項規則。
3. **模型看不到真值。** `m3_generate` 不讀取 `03_ground_truth/`，測試會檢查。
4. **資料有固定格式。** 每類資料有 JSON Schema，寫出時驗證。換方法時只要格式不變，下游不需修改。
5. **處理結果由多個實驗共用。** 視角順序和真值只算一次，實驗記錄使用哪一份，不複製。
6. **輸出不覆寫。** 已完成的輸出會略過；不同的設定就建立新資料夾。

## 2. 模組總覽

```text
m1_ai2thor/scenes/ ──→ m2_process ──→ outputs/processed/ ──→ m3_generate ──→ m4_evaluate
                                                                  │                │
                                                                  └─ outputs/experiments/ ─┘
```

| 模組 | 階段 | 做什麼 | 主要輸出 | 用模型 |
|---|---|---|---|---|
| `m1_ai2thor` | — | 在本機或 Colab 拍攝 AI2-THOR 場景 | 照片、深度圖、遮罩、物件資料 | 否 |
| `m2_process` | `s00_raw_objects` | 整合原始觀測、統計像素、標註實例 | 物件表、觀測紀錄、標註圖與相機位置圖 | 否 |
| | `s01_special_objects` | 合併、排除特殊物件 | 處理後的物件與遮罩、變更紀錄 | 否 |
| | `s02_view_order` | 依新增可見物件數排定視角順序 | order1～order4 的對照、覆蓋比例 | 否 |
| | `s03_ground_truth` | 由模擬器資料建立真值場景圖 | 可視真值、全物件真值 | 否 |
| `m3_generate` | `s04_describe` | 每張照片單獨描述 | 物件描述、單視角場景圖 | 是 |
| | `s05_merge` | 把前 N 個視角合成一張場景圖 | 以參考視角表示的全物件場景圖 | 是 |
| `m4_evaluate` | `s06_score` | 和真值比對 | 物件與四種關係的 P、R、F1 | 否 |
| | `s07_questions` | 空間問答（尚未實作，只保留編號） | — | — |
| | `s08_report` | 彙整分數與成本 | 模型比較表、每張圖的分數表 | 否 |

各階段讀取的資料：

| 階段 | 讀取 |
|---|---|
| s00 | m1 的原始拍攝資料（capture-v3 或舊版 capture-v2） |
| s01 | s00 的物件表與原始檔案位置、`configs/processing/` 的規則 |
| s02 | s01 |
| s03 | s01、s02 |
| s04 | s01（照片）、s02 |
| s05 | s01（照片與相機）、s02；`text_basic` 另讀 s04 的描述 |
| s06 | s03 的真值，s04、s05 的場景圖 |
| s08 | s06 的分數、模型呼叫紀錄 |

## 3. 目錄結構

```text
scene_graph/
├── m1_ai2thor/                     不引用其他程式，也不被引用
│   ├── capture_local.py                本機拍攝，直接寫入 scenes/
│   ├── AI2_THOR_Scene_Capture.ipynb    在 Colab 執行，下載 ZIP
│   ├── README.md                       兩種拍攝方式的步驟
│   └── scenes/<場景>/<拍攝資料夾>/      拍攝的原始資料，只讀，不提交到 Git
├── m2_process/
│   ├── steps.py                    本模組的階段與執行方式（m3、m4 相同）
│   ├── s00_raw_objects/           stage.py、draw.py、__main__.py
│   ├── s01_special_objects/
│   │   ├── special_objects.py      套用合併與排除規則
│   │   └── stage.py、__main__.py
│   ├── s02_view_order/             greedy_order.py、stage.py、__main__.py
│   └── s03_ground_truth/           relation_rules.py、measurements.py、truth_graphs.py、build.py、stage.py、__main__.py
├── m3_generate/
│   ├── s04_describe/               prompts.py、describe.py、stage.py、__main__.py
│   └── s05_merge/                  base.py、methods.py、text_basic.py、image_direct.py、run.py、stage.py、__main__.py
├── m4_evaluate/
│   ├── s06_score/                  object_match.py、relation_check.py、score.py、stage.py、__main__.py
│   └── s08_report/                 tables.py、comparison.py、report.py、stage.py、__main__.py
├── core/                           m2～m4 共用
│   ├── storage.py                  資料夾位置與命名；不覆寫、原子寫入、雜湊
│   ├── raw_scene.py                讀取並檢查兩種拍攝格式
│   ├── processed.py                處理資料夾與物件規則
│   ├── experiment.py               實驗資料夾、設定、沿用其他實驗的預測
│   ├── model_configs.py            讀取多個模型設定，決定設定名稱與思考模式
│   ├── runner.py                   依序執行階段；一個模型做完再換下一個
│   ├── stage_cli.py                各階段指令共用的參數
│   ├── scene_files.py、manifest.py、usage_log.py、summary.py、metrics.py …
│   └── schemas/                    各類資料的 JSON Schema
├── models/                         模型介面、Ollama 實作、單次 JSON 請求
└── run/                            一次執行多個模組的階段

configs/
├── processing/                     特殊物件規則：default.yaml、legacy.yaml
├── models/                         模型設定；子資料夾 s04_settings/ 是比較用的 12 個設定
├── experiments/                    整個實驗的設定，例如 s04_model_compare.yaml
├── object_lists/                   模型可用的物件類型列表
└── stages/s06_score.yaml           評分門檻與同義詞
```

依賴方向固定為 `run → 各模組 → core、models`。

## 4. 三種呼叫層級

| 層級 | 指令 | 用途 |
|---|---|---|
| 階段 | `python3 -m scene_graph.m3_generate.s04_describe …` | 單獨做一個階段的實驗 |
| 模組 | `python3 -m scene_graph.m3_generate …` | 執行該模組的所有階段 |
| 多個模組 | `python3 -m scene_graph.run --stages s04_to_08 …` | 一次執行多個模組的階段 |

每個階段又有三種執行方式：建立新資料夾、在既有資料夾內補上缺少的部分，或用路徑指定輸入與輸出。
見[模組操作指南](module_guide.md#三種執行方式)。

## 5. 資料存放

資料夾時間一律使用台灣時間 `YYMMDD_HHmm`；同名時在時間後加流水號，例如 `261211_1030_02`。

```text
outputs/
├── processed/<時間>-<範圍>-<規則>/               例如 261211_0022-FloorPlan1-default
│   ├── manifest.json                             來源場景、規則內容與雜湊、執行紀錄
│   └── <場景>/
│       ├── 00_raw_objects/                       observations.json、物件表、編號、檢視圖
│       ├── 01_special_objects/                   capture.json、objects.json、changes.json、masks/
│       ├── 02_view_order/view_order.json
│       └── 03_ground_truth/visible/<視角>.json、full/<視角>.json
└── experiments/<時間>-<階段>[-<名稱>]/            例如 261211_0023-s04-two_models
    ├── manifest.json                             設定、模型設定的完整內容、使用的處理資料夾、執行紀錄
    ├── run_summary.md                            完成情況、模型比較表、用量；每次執行後重建
    ├── usage.jsonl                               每次模型呼叫的時間與 token
    ├── 08_report/<時間>/                          comparison、summary（.md 與 .csv）
    └── <場景>/
        ├── 04_describe/<設定名稱>/<視角>/
        ├── 05_merge/<方法>/<名稱>/camera-<on|off>/n<N>_ref-<視角>/
        └── 06_score/<single_view|full>/<方法>/<名稱>/camera-<on|off>/n<N>_ref-<視角>/
└── part_groups/<時間>/                            部件分組的圖：<場景>_groups.png、<場景>_groups.txt
```

- **原始資料**：`m1_ai2thor/scenes/` 只讀。`01_special_objects/capture.json` 指向原始照片和深度圖，不複製，
  並記錄雜湊；原始檔改動後會拒絕使用。s02 之後的階段只透過 `01_special_objects/` 讀取場景。
- **階段名稱**：`s04`（單一）、`s04_to_08`（連續）、`s04_06`（不連續）。
- **舊資料**：`outputs/ai2thor/` 是重構前的拍攝批次，新流程不再使用；重構前的實驗（`experiment/v1`）
  不能接續或沿用，但預測圖可以用路徑方式重新評分。

## 6. 一個實驗多個模型設定

- **設定名稱**是設定檔的檔名，用於資料夾、分數、用量和報告，所以同一模型的不同 seed 會分開存放。
- **思考模式**由設定檔的 `think` 決定；沒有寫的才用 `--think`。開、關思考的設定可以放在同一個實驗。
- **設定快照**：所有設定的內容和雜湊存在實驗的 `manifest.json`；接續執行時使用快照，不受設定檔之後的修改影響。
- **執行順序**：一個模型做完所有場景再換下一個，避免模型反覆載入。
- **失敗隔離**：一個模型無法連線時繼續執行其他模型，結束碼 `1`。有預測尚未完成時不評分。
- **描述與融合可用不同模型**：YAML 項目寫成 `{config: 融合設定, describer: 描述設定}`，相同的描述只做一次。
- **模型清單固定**：所有設定共用評分分母，因此建立後不能增加模型。要增加時用 `--reuse` 建立新實驗。
- **沿用的條件**：模型設定、思考模式、物件列表、照片與視角順序、提示詞版本都相同，才允許複製。
  物件規則可以不同，因為模型看到的照片相同；這可以用來比較不同真值規則的影響。

## 7. 模型請求的規則

- 每個請求只問一次：不重問、不修正答案。配錯、漏列、指向不存在的物件等錯誤原樣保留，評分時計為錯誤。
- 除了物件類型列表，不限制模型可填的內容。
- 無法存成場景圖時（截斷、推理超過上限、重複而中止、非 JSON、缺欄位、id 重複）記為建圖失敗：
  空圖、狀態 `failed`，以空圖評分，成本照記。
- 每個輸出資料夾都有 `manifest.json`，記錄輸入檔雜湊、設定、提示詞版本與程式版本。

## 8. 尚未實作的規劃

| 項目 | 內容 |
|---|---|
| m1 八方位拍攝 | 廚房、客廳、臥室各 30 間；八個方位各拍一張。目前每個場景拍 3 或 4 張 |
| s05 `text_anchor` | 參考物件輔助：規則計分兩輪配對，再整合關係 |
| s05 `image_oracle_model` | 轉接 ORacle（Özsoy 等，2024）的輸出 |
| s05 `image_3d_yeo` | 轉接 Yeo 等（2025）的輸出，並換算到參考視角 |
| s06 單視角圖與融合圖比較 | 兩者對照同一份全物件真值，計算補回、遺失、新增誤報 |
| s06 遞移補全、錯誤來源追查 | 補上可推得的關係；追查錯誤來自描述、配對或整合 |
| s06 輪流參考視角 | N = 4、8 時各視角輪流當參考視角 |
| s07 空間問答 | 由 V1 全物件真值出題：四類關係各 4 題、多關係 4 題；報告答對率與有據答對率 |
| s08 覆蓋與趨緩分析 | 依 N 與覆蓋比例對照分數與成本，找出分數不再明顯增加的 N |
| 其他模型服務 | 除 Ollama 外的 API |
