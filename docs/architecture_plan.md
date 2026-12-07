# 模組化架構規劃

本文件依「實驗步驟」第一到第九節重新規劃專案架構（附加實驗暫不納入）。
目標：每個模組都能獨立執行與測試，也能用設定檔自由選擇要跑哪些模組、哪些方法。

## 1. 設計原則

1. **一個模組＝一個實驗階段**。模組之間不互相 import 程式碼，只透過磁碟上的資料檔交接。
   只要輸入檔存在（上游產生、手寫或測試假資料皆可），任何模組都能單獨執行：
   用路徑指定輸入與新的 `--output-dir`，或用 `--experiment` 在既有實驗內執行。
   依賴方向固定為 `run → 各模組 → core、models`；模組不 import 執行器或其他模組，測試會檢查。
2. **資料都有固定格式**。每類資料有 JSON Schema，模組讀入與寫出時都要驗證。
   方法換掉時只要輸出格式不變，下游模組不需修改。
3. **同一階段的不同做法用註冊表管理**。例如融合方法在設定檔指定名稱即可切換。
4. **用「流程計畫」決定要跑哪些模組**。已存在的輸出直接沿用，不重算、不覆寫。
5. **共用功能集中在 `core/`**。檔案路徑、manifest、成本紀錄、相機幾何都只有一份實作。

## 2. 命名規則

- 套件名稱：`scene_graph`。
- 實驗階段模組：`sNN_<name>`，`NN` 為兩位數排序編號，`s` 代表 stage。
  Python 模組名稱不能以數字開頭，所以加上字母 `s`；用兩位數讓檔案總管依編號正確排序。
- 共用模組（`core`、`models`、`run`）不屬於某個階段，不加編號。
- 資料目錄使用相同的編號與名稱，但省略 `s`（例如 `01_capture/`），讓資料夾也依階段排序。
- 名稱一律使用簡單英文單字，不用縮寫。

## 3. 模組總覽

| 模組 | 章節 | 做什麼 | 主要輸入 | 主要輸出 | 可切換的做法 |
|---|---|---|---|---|---|
| `s01_capture` | 一 | 在 AI2-THOR 拍照 | 場景清單 | 8 張 RGB、相機資訊、深度圖、遮罩、物件資料 | 選點方式 |
| `s02_view_order` | 一 | 決定視角加入順序 | 01 的遮罩 | 視角順序、每個 N 的覆蓋比例、物件可見分組 | 排序方式 |
| `s03_ground_truth` | 二 | 製作真值 | 01、02 | 可視物件真值、全物件真值 | 規則版本 |
| `s04_describe` | 三 | 單張照片轉文字描述 | 單張 RGB、視角代號 | 物件描述、單視角場景圖 | 描述模型、prompt 版本 |
| `s05_merge` | 四、五 | 多視角融合成一張圖 | 前 N 個視角、參考視角 | 共同格式的全物件場景圖、中間紀錄 | 見 §5.5 |
| `s06_score` | 六 | 場景圖評分與錯誤追蹤 | 預測圖、真值 | P/R/F1、補回／遺失、錯誤來源 | 同義詞表、門檻 |
| `s07_questions` | 八 | 空間問答 | V1 真值、預測圖、V1 原圖 | 題庫、答覆、答對率、有據答對率 | 答題模型 |
| `s08_report` | 七、九 | 彙整分析 | 06、07 的結果與成本紀錄 | 覆蓋曲線、趨緩點、成本與完成率表 | 無 |

資料依賴關係：

```text
s01_capture → s02_view_order → s03_ground_truth ─────────────┐
                    │                                        ▼
                    └──→ s04_describe → s05_merge → s06_score → s08_report
                                           │                      ▲
                                           └──→ s07_questions ────┘
```

- `s05_merge` 的影像方法直接讀 01 的照片，不經過 04。

## 4. 目錄結構

標 `*` 的檔案已實作（最小實驗範圍），其餘為規劃。

```text
scene_graph/
├── core/
│   ├── schemas/            * 各類資料的 JSON Schema 與跨欄位檢查
│   ├── storage.py          * 依實驗條件決定路徑、台灣時間命名；不覆寫、原子寫入、記錄雜湊
│   ├── experiment.py       * 拍攝批次與實驗資料夾：命名、manifest、模組選擇、沿用複製、RunContext
│   ├── stage_cli.py        * 各模組指令共用：路徑模式與 --experiment 模式、結束碼
│   ├── summary.py          * 由 manifest 與 usage.jsonl 彙整 run_summary.md
│   ├── manifest.py         * 每份輸出附 manifest：輸入、設定、程式版本、狀態
│   ├── scene_files.py      * 依共同格式讀取各階段輸出（模組間不互相 import）
│   ├── relations.py        * 四種關係與 prompt 共用的定義文字
│   ├── registry.py         * 方法註冊表
│   ├── usage_log.py        * 成本紀錄：耗時、呼叫次數、token、費用、硬體
│   ├── camera_math.py      * 相機座標轉換與投影
│   └── config.py           * 讀取 YAML 設定
├── models/                 模型呼叫的統一介面
│   ├── base.py             * chat(system, prompt, images, schema) -> 文字 + 用量
│   ├── json_call.py        * 單次要求 JSON，不重試、不修正；無法存成圖時為建圖失敗；寫入成本紀錄
│   ├── ollama.py           *
│   └── openai_api.py       Qwen 服務與前沿模型 API
├── s01_capture/
│   ├── import_old.py       * 匯入舊 capture-v2 資料
│   ├── scene_list.py       三類房間各 30 間與分組
│   ├── viewpoints.py       八方位選點
│   ├── render.py           拍攝與匯出
│   └── __main__.py         *
├── s02_view_order/
│   ├── greedy_order.py     * 依新增可見物件數排序，輸出覆蓋比例與可見視角
│   ├── stage.py            * 寫入模組資料夾（已有輸出就略過）；experiment_step 從實驗推出路徑
│   └── __main__.py         *
├── s03_ground_truth/
│   ├── relation_rules.py   * on/inside 父物件類型規則
│   ├── measurements.py     * 左右、遠近量值與左中右、近中遠分區
│   ├── truth_graphs.py     * 可視物件真值、全物件真值
│   ├── build.py            *
│   ├── stage.py            * 寫入模組資料夾（已有輸出就略過）；experiment_step 從實驗推出路徑
│   └── __main__.py         *
├── s04_describe/
│   ├── prompts.py          *
│   ├── describe.py         * 兩次呼叫：物件清單、單視角圖
│   ├── stage.py            * 寫入模組資料夾（已有輸出就略過）；experiment_step 從實驗推出路徑
│   └── __main__.py         *
├── s05_merge/
│   ├── base.py             * MergeContext、MergeMethod 與共用檢查
│   ├── run.py              * 執行一個條件並寫出結果；失敗時寫空圖
│   ├── methods.py          * 載入所有方法
│   ├── text_basic.py       *
│   ├── image_direct.py     * 多張圖直接給 VLM
│   ├── text_anchor.py
│   ├── image_oracle_model.py
│   ├── image_3d_yeo.py
│   ├── stage.py            * 寫入模組資料夾（已有輸出就略過）；experiment_step 從實驗推出路徑
│   └── __main__.py         *
├── s06_score/
│   ├── object_match.py     * 物件一對一配對
│   ├── relation_check.py   * 四類關係核對
│   ├── metrics.py          * P/R/F1
│   ├── score.py            * 批次評分（共用左右與遠近的比對範圍）
│   ├── closure.py          遞移補全
│   ├── compare.py          補回、遺失、新增誤報
│   ├── error_trace.py      錯誤來源追查
│   ├── stage.py            * 寫入模組資料夾（已有輸出就略過）；experiment_step 從實驗推出路徑
│   └── __main__.py         *
├── s07_questions/
│   ├── build_bank.py
│   ├── answer.py
│   ├── grade.py
│   └── __main__.py
├── s08_report/
│   ├── tables.py           * 品質與成本彙整表
│   ├── report.py           * 由分數資料夾與成本紀錄寫出報表
│   ├── stage.py            * 實驗內：彙整所有場景到 08_report/<時間>/
│   ├── coverage.py
│   ├── plateau.py
│   └── __main__.py         *
└── run/
    ├── __main__.py         * python3 -m scene_graph.run：一次指令建立一個實驗資料夾並依序執行
    └── stages.py           * 各模組 experiment_step 的對照表與執行順序

configs/
├── scene_sets/             場景範圍清單：<名稱>.yaml（scenes: [...]），名稱即批次的場景範圍
├── models/                 * 各模型的連線與生成設定（qwen3_8_27b.yaml、gemma4_e4b.yaml）
├── stages/                 * s03_ground_truth.yaml（父物件規則）、s06_score.yaml（3% 門檻、同義詞）
└── plans/                  pilot.yaml、main.yaml、score_only.yaml …

tests/
├── scene_fixture.py        * 合成的小場景與假模型，不需模擬器或 Ollama
└── test_core_*.py、test_stage_*.py   *

legacy/                     原 Colab notebook，保持位元組一致
```

## 5. 各模組規格

### 5.1 `s01_capture`

- 讀 `configs/scenes/scene_list.yaml`：廚房、客廳、臥室各 30 間，依場景編號分為
  train / val / test = 20 / 5 / 5（三類合計 60 / 15 / 15）。同一房間的影像與衍生資料歸入同一組。
- 在水平 x–z 平面求包住所有可到達位置的最小軸對齊矩形，矩形中心為地圖中心。
- 依北、東北、東、東南、南、西南、西、西北的順序各選一個位置：
  - 各方位依位置在該方向上的投影值排序，例如北取 z 最大、東北取 x + z 最大。
  - 候選位置與任一已選位置的水平距離小於 0.5 公尺時，改選該方位排序中的下一個位置。
- 相機水平（俯仰 0°）朝向矩形中心，使用固定視野角，拍攝 1,600 × 1,600 RGB。
- 每張同時保存相機世界座標、水平朝向、俯仰角、深度圖、實例遮罩、物件 ID、座標、父物件。
- 這一階段的檔名使用拍攝方位（例如 `north.png`），加入順序由 02 決定。
- 拍完後此目錄不再修改。

### 5.2 `s02_view_order`

- 用遮罩計算每個方位看得到的物件。
- 第一個視角：單獨看得到最多物件。之後每次選「加入後物件總數增加最多」的方位。
- 平手時先比單獨可見物件數，再依固定方位順序；沒有新增物件也要加入。
- 輸出：
  - 方位 → `v1`～`v8` 的對照。
  - 每個 N 的累計可見物件數與覆蓋比例（分母為八張合計）。
  - 每個物件在每個參考視角的可見分組：本視角可見、只在其他視角可見、都看不到。
- 下游一律使用 `v1`～`v8`，不再看方位名稱。

### 5.3 `s03_ground_truth`

- 只處理四種關係：`on`、`inside`、`image_left_of`、`closer_to_camera`。
- 每個參考視角輸出兩份，兩者都沿用模擬器物件 ID，且只跟參考視角有關、跟 N 無關：
  - 可視物件真值：只含該視角可見的物件，關係兩端都必須可見。
  - 全物件真值：至少一個拍攝視角看得到的物件；所有拍攝視角都看不到的物件及連到它們的關係不列入。
- `on` / `inside`：存成邊，只看直接父物件（`parentReceptacles`），不往上展開。
  - 父物件類型與關係的對照表放在 `configs/stages/s03_ground_truth.yaml`。
    目前：檯面、地板、層架 → `on`；櫥櫃、冰箱、抽屜 → `inside`。
  - 對照表沒有的類型列入人工待辦（結束碼 `2`）；缺少父物件資訊時標為不可評分。
  - 物理關係與視角無關，各參考視角相同。
- `image_left_of` / `closer_to_camera`：不存成邊，只存每個物件的量值與量值來源，評分時推導。
  - 水平位置（以畫面寬度正規化）：
    - 可見物件：遮罩像素水平座標平均值。
    - 不可見物件：物件位置轉到參考相機座標系後的水平投影。
    - 任一物件在相機平面上或相機後方：該配對在此參考視角不可評分。
    - 兩物件水平位置差小於畫面寬度 3%：不可評分。
  - 遠近：
    - 可見物件：遮罩內有效深度的中位數；缺少有效深度時相關配對不可評分。
    - 不可見物件：物件位置到相機的三維直線距離。
  - 量值相等：記為相等，不產生方向。
- 同時輸出供 `s06_score` 物件配對使用的分區：
  - 左／中／右：可見遮罩平均水平座標落在畫面寬度的三等分。
  - 近／中／遠：以該視角所有可見物件深度中位數的三分位數為邊界。

### 5.4 `s04_describe`

- 每次只送一張照片和它的視角代號，各模型使用相同 prompt 與輸出格式。
- 每張照片呼叫兩次，各一次、不重問：
  1. 只給照片，盡可能列出所有物件。程式依列出順序編號 `v1_o1`、`v1_o2`…
  2. 給同一張照片與第一次的物件清單，以這些編號建立推理可視物件場景圖。程式依序編號 `v1_r1`…
  - 任一次無法存成資料（截斷、非 JSON、缺欄位）時，該視角建圖失敗：空圖、無描述，成本照記。
- 物件描述欄位：局部 ID、類別、顏色、可辨識部件（形狀、特徵數量或標記）、
  水平位置（左／中／右）、距離（近／中／遠）、遮擋、簡短影像描述。
- 單視角場景圖：四種關係的邊，記錄主體、客體、關係種類、確定程度（確定／暫定）與簡短影像證據。
  模型無法判斷的關係不輸出。
- 記錄模型版本、生成設定與輸入尺寸。
- 每張照片的結果只算一次，供所有融合方法共用。

### 5.5 `s05_merge`

所有方法實作相同介面：

```python
class MergeMethod:
    name: str
    def run(self, inputs, n, reference_view, use_camera) -> SceneGraph: ...
```

| 方法名稱 | 對應 | 輸入 | 說明 |
|---|---|---|---|
| `text_basic` | 中央文字融合 | 04 的描述 | 模型自行配對，再整合關係 |
| `text_anchor` | 參考物件輔助 | 04 的描述 | 規則計分兩輪配對，再整合關係 |
| `image_oracle_model` | ORacle（Özsoy 等，2024） | 01 的照片 | 轉接原模型輸出到共同格式 |
| `image_3d_yeo` | Yeo 等（2025） | 01 的照片 | 轉接並換算到參考視角 |

- 文字方法固定分兩次呼叫：配對物件、整合關係。
- 模型的回答原樣使用：不重問、不做事後修正、不以 enum 限制可填的 id。
  - 配錯、漏列、同視角併成一個、關係指向不存在的物件等錯誤都保留在圖中，由評分計為錯誤。
  - 無法存成場景圖時（截斷、非 JSON、缺必要欄位、全域 id 重複）為建圖失敗，以空圖評分並記錄原因。
  - 文字融合遇到描述失敗的視角時，該視角沒有物件。
- `use_camera` 控制是否提供相機座標與朝向；模型依相機排除候選時要標「相機推論」。
- 輸出共同格式的全物件場景圖，並保存方法自己的中間紀錄（配對紀錄、失敗原因等）。

### 5.6 `s06_score`

- 步驟 1：單視角圖 vs 可視物件真值。
- 步驟 2：單視角圖 vs 融合圖，兩者都對照同一份全物件真值，算補回、遺失、新增誤報。
- 步驟 3：融合圖 vs 全物件真值。比較各 N 時固定 V1；N = 4、8 時各視角輪流當參考視角。
- 共用規則：同義詞表、一對一物件配對、左右與遠近的共同比對範圍、3% 不計分、遞移補全。
- 建圖失敗時以空圖評分並記錄原因。
- 精確率 = TP / (TP + FP)、召回率 = TP / (TP + FN)、F1 = 2PR / (P + R)。分母為 0 的值不可計算（—）；
  P、R 皆為 0 時 F1 為 0。
- 物件與四類關係各自報告，不計算關係的平均分數。

### 5.7 `s07_questions`

- 從 V1 全物件真值出題：四類關係各 4 題單一關係題、4 題多關係題，每房目標 32 題。
- 只保留答案唯一的題目；用亂數種子 42 抽題；同一房間的題庫在各方法與各 N 共用。
- 答題時提供題目、V1 原圖與遞移補全後的場景圖（去掉暫定與衝突的邊）。
- 指標：答對率、有據答對率，分母皆為實際總題數。

### 5.8 `s08_report`

- 覆蓋分析：依 N 與覆蓋比例對照物件 F1、關係 F1、補回／遺失、問答與成本。
- 趨緩點：物件 F1 與關係 F1 從 N 到 N + 1 的變動都小於 1 個百分點時，記為初步趨緩點。
  關係不計算平均分數，趨緩點如何綜合四類關係待定。
- 成本：依房間、方法、N、參考視角彙整耗時、呼叫次數、token、費用與建圖完成率。

## 6. 共同格式

| 格式 | 產生者 | 主要內容 |
|---|---|---|
| `capture` | 01 | 方位、相機資訊、各檔案路徑、物件資料 |
| `view_order` | 02 | 方位與 v1～v8 對照、覆蓋比例、可見分組 |
| `description` | 04 | 結構化物件欄位、單視角關係邊 |
| `scene_graph` | 03、04、05 | 節點、on/inside 邊、左右與遠近（真值存數值、預測存邊）、參考視角、來源 |
| `score` | 06 | 配對結果、各類關係的命中／誤報／漏報／不可評分、P/R/F1 |
| `question_bank` / `answers` | 07 | 題目、標準答案、所需關係、模型答覆與引用證據 |
| `usage` | 所有呼叫模型或計時的模組 | 每次呼叫一行：模組、方法、條件、時間、token、費用、是否失敗、是否共用 |

預測圖與真值圖使用同一種 `scene_graph` 格式，`s06_score` 不需要知道圖是哪個方法產生的。

## 7. 資料存放

資料夾時間一律使用台灣時間 `YYMMDD_HHmm`；同一分鐘重名時在時間後加流水號，例如 `261206_1700_02`。

```text
outputs/
├── ai2thor/<時間>-<場景範圍>/                    拍攝批次，例如 261105_2003-FloorPlan1
│   ├── manifest.json                             實際拍攝的場景清單與拍攝設定
│   └── <場景>/01_capture/                        RGB、深度、實例遮罩、相機參數、模擬器物件
└── experiments/<時間>-<實驗類型>--capture-<批次>/  例如 261206_1700-s03_05--capture-261105_2003-FloorPlan1
    ├── manifest.json                             設定、場景、執行的模組、沿用來源、每次執行紀錄
    ├── run_summary.md                            自動彙整（每次執行後重建）
    ├── usage.jsonl                               所有場景的模型呼叫；沿用的呼叫標記 reused_from
    ├── 08_report/<時間>/                         跨場景的報表
    └── <場景>/
        ├── 02_view_order/
        ├── 03_ground_truth/visible/<v>.json、full/<v>.json
        ├── 04_describe/<model>/<v>/
        ├── 05_merge/<method>/<model>/camera-<on|off>/n<k>_ref-v<r>/
        ├── 06_score/<single_view|full>/<method>/<model>/camera-<on|off>/n<k>_ref-v<r>/
        └── 07_questions/<method>/<model>/n<k>/
```

- **場景範圍**：單一場景名稱（`FloorPlan1`），或 `configs/scene_sets/<名稱>.yaml` 定義的清單（例如 `living_rooms`、`full_scene`）。
- **實驗類型**：`full`（s02～s08）、`s05`（單一模組）、`s03_to_05`（連續）、`s03_05`（不連續）。
  `--capture-` 之後是拍攝批次的完整名稱。
- **拍攝批次**一律參照，不複製；實驗需要但本次不執行的模組輸出（例如 `s05` 需要 s02、s04），
  用 `--reuse <實驗>` 從同一拍攝批次的另一個實驗**複製**進來，manifest 記錄來源；
  複製來的呼叫紀錄保留在 usage.jsonl 並標記 `reused_from`：各條件的成本包含它們，整批總量不計。
- 每個輸出目錄都有 `manifest.json`，記錄它使用的輸入、設定（s04、s05 含提示詞版本）與程式版本。
- 已存在的輸出不覆寫；中斷的實驗用 `--resume` 接續，已完成的輸出會略過。
- 舊流程的輸出在 `old_data/outputs/`。

## 8. 執行方式

一次指令建立一個實驗資料夾，依序執行指定模組：

```sh
python3 -m scene_graph.s01_capture import --source <舊 basic 資料夾> --time 261105_2003
python3 -m scene_graph.run --stages full --capture 261105_2003-FloorPlan1
python3 -m scene_graph.run --stages s05 --capture 261105_2003-FloorPlan1 --reuse 261204_0023-full--capture-261105_2003-FloorPlan1 --merge image_direct:4
python3 -m scene_graph.run --resume <實驗資料夾名稱>
```

主要參數：`--model`、`--describe-model`、`--think`、`--camera on|off`、`--ref v1`、
`--merge text_basic:2,3,4 image_direct:4`、`--scenes`（場景或場景範圍）。

### 單獨執行一個模組

每個模組都有兩種執行方式。

**用路徑**：不需要實驗資料夾，輸入是上游的輸出資料夾，結果寫到新的 `--output-dir`（已存在就拒絕）。
`--output-dir` 對應實驗裡的模組資料夾，內部結構相同（例如 s05 寫到 `<output-dir>/<method>/<model>/camera-on/n4_ref-v1/`）。
s04、s05 的呼叫紀錄預設寫到 `<output-dir>/usage.jsonl`，可用 `--usage-log` 指定。

```sh
python3 -m scene_graph.s01_capture import --source <舊 basic 資料夾> --output-dir C
python3 -m scene_graph.s02_view_order --capture C --output-dir O
python3 -m scene_graph.s03_ground_truth --capture C --view-order O --output-dir T
python3 -m scene_graph.s04_describe --capture C --view-order O --model qwen3_8_27b --output-dir D
python3 -m scene_graph.s05_merge --capture C --view-order O --model qwen3_8_27b --describe-dir D/qwen3.8_27b --merge text_basic:2,3,4 image_direct:4 --output-dir M
python3 -m scene_graph.s06_score --truth T --step single_view --predictions D/qwen3.8_27b/v1 D/qwen3.8_27b/v2 --output-dir S1
python3 -m scene_graph.s06_score --truth T --step full --predictions D/qwen3.8_27b/v1 M/text_basic/... --output-dir S2
python3 -m scene_graph.s08_report --scores S1 S2 --usage-log D/usage.jsonl M/usage.jsonl --output-dir R
```

**在既有實驗內**：`--experiment <實驗資料夾名稱> [--scene ...]`，路徑與設定都從實驗推出，
已有的輸出會略過，執行紀錄寫入實驗 manifest，並重建 `run_summary.md`。

```sh
python3 -m scene_graph.s05_merge --experiment <實驗資料夾名稱> --merge text_basic:2
```

## 9. 測試

- 每個模組各自一組測試，使用 `tests/fixtures/` 的小型假資料。
- 不需要模擬器或真實模型；模型呼叫以假的 `models/base.py` 實作替代。
- 執行：`python3 -m unittest discover -s tests -v`。

## 10. 專案規則

- 從專案根目錄以 `python3 -m` 執行所有命令。
- `01_capture/` 拍完不再改動；真值寫入實驗內的 `<場景>/03_ground_truth/`。
- 既有輸出目錄不覆寫。
- 原 Colab notebook 放在 `legacy/`，保持位元組一致。
- 結束碼 `2` 表示仍有人工待辦，但結果已輸出。
