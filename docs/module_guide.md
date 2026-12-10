# 模組操作指南

說明如何單獨執行 `scene_graph/` 的每個模組（s01～s08，s07 問答尚未實作）。
要一次跑完整個實驗，請用 `python3 -m scene_graph.run`，見[最小實驗](minimal_experiment.md)。

所有指令都從專案根目錄執行。每個模組的完整參數可用 `python3 -m scene_graph.<模組> --help` 查詢。

## 兩種執行方式

| 方式 | 指定方式 | 設定從哪來 | 已有輸出時 |
|---|---|---|---|
| **用路徑** | 輸入：上游模組的輸出資料夾；輸出：新的 `--output-dir` | 指令參數 | `--output-dir` 已存在就拒絕執行 |
| **在既有實驗內** | `--experiment <實驗資料夾名稱> [--scene 場景 ...]` | 實驗 `manifest.json` 儲存的設定 | 略過已有的輸出，只補缺少的 |

- 兩種方式不能混用：給了 `--experiment`，就不能再給 `--capture`、`--output-dir` 這類路徑參數。
- 在實驗內執行時，路徑都從實驗推出，執行紀錄寫入實驗的 `manifest.json`，並重建 `run_summary.md`。
- `--output-dir` 的內部結構和實驗裡對應的模組資料夾相同，所以兩種方式的輸出可以互相比對。

## 結束碼

| 結束碼 | 意義 |
|---|---|
| `0` | 完成（模型答案無法存成圖時記為建圖失敗，結果仍已寫出，結束碼也是 `0`） |
| `2` | 結果已寫出，但有人工核對項目：s03 的真值待核對、s06 的同分物件配對 |
| `1` | 錯誤，沒有完成：找不到輸入、格式不符、模型無法連線，或參數錯誤（缺少必填參數、兩種方式混用、`--output-dir` 已存在；會印出用法說明） |

## 完整範例：用路徑從 s01 跑到 s08

以下範例把每個模組的輸出放在 `outputs/standalone/fp1/` 底下（`outputs/` 不受 Git 追蹤），
資料夾名稱可以自訂，但每次都要是新的資料夾。

| 代號 | 資料夾 | 由哪個模組產生 |
|---|---|---|
| 拍攝 | `outputs/standalone/fp1/01_capture` | s01 |
| 視角順序 | `outputs/standalone/fp1/02_view_order` | s02 |
| 真值 | `outputs/standalone/fp1/03_ground_truth` | s03 |
| 描述 | `outputs/standalone/fp1/04_describe` | s04 |
| 融合 | `outputs/standalone/fp1/05_merge` | s05 |
| 評分 | `outputs/standalone/fp1/06_score_single`、`06_score_full` | s06 |
| 報告 | `outputs/standalone/fp1/08_report` | s08 |

```sh
python3 -m scene_graph.s01_capture import --source old_data/scenes/sample/FloorPlan1/20261105T120357_736949Z/basic --output-dir outputs/standalone/fp1/01_capture
python3 -m scene_graph.s02_view_order --capture outputs/standalone/fp1/01_capture --output-dir outputs/standalone/fp1/02_view_order
python3 -m scene_graph.s03_ground_truth --capture outputs/standalone/fp1/01_capture --view-order outputs/standalone/fp1/02_view_order --output-dir outputs/standalone/fp1/03_ground_truth
python3 -m scene_graph.s04_describe --capture outputs/standalone/fp1/01_capture --view-order outputs/standalone/fp1/02_view_order --model qwen3_8_27b --output-dir outputs/standalone/fp1/04_describe
python3 -m scene_graph.s05_merge --capture outputs/standalone/fp1/01_capture --view-order outputs/standalone/fp1/02_view_order --model qwen3_8_27b --describe-dir outputs/standalone/fp1/04_describe/qwen3.8_27b --merge text_basic:2,3,4 image_direct:4 --output-dir outputs/standalone/fp1/05_merge
python3 -m scene_graph.s06_score --truth outputs/standalone/fp1/03_ground_truth --step single_view --predictions outputs/standalone/fp1/04_describe/qwen3.8_27b/v1 outputs/standalone/fp1/04_describe/qwen3.8_27b/v2 outputs/standalone/fp1/04_describe/qwen3.8_27b/v3 outputs/standalone/fp1/04_describe/qwen3.8_27b/v4 --output-dir outputs/standalone/fp1/06_score_single
python3 -m scene_graph.s06_score --truth outputs/standalone/fp1/03_ground_truth --step full --predictions outputs/standalone/fp1/04_describe/qwen3.8_27b/v1 outputs/standalone/fp1/05_merge/text_basic/qwen3.8_27b/camera-on/n2_ref-v1 outputs/standalone/fp1/05_merge/text_basic/qwen3.8_27b/camera-on/n3_ref-v1 outputs/standalone/fp1/05_merge/text_basic/qwen3.8_27b/camera-on/n4_ref-v1 outputs/standalone/fp1/05_merge/image_direct/qwen3.8_27b/camera-on/n4_ref-v1 --output-dir outputs/standalone/fp1/06_score_full
python3 -m scene_graph.s08_report --scores outputs/standalone/fp1/06_score_single outputs/standalone/fp1/06_score_full --usage-log outputs/standalone/fp1/04_describe/usage.jsonl outputs/standalone/fp1/05_merge/usage.jsonl --output-dir outputs/standalone/fp1/08_report
```

s01～s03、s06、s08 不用模型；s04、s05 需要 Ollama 與模型設定（見[模型名稱](#模型名稱與資料夾名稱)）。

## 模型名稱與資料夾名稱

`--model` 用 `configs/models/` 裡的**設定檔名稱**，輸出資料夾則用設定檔中的**模型名稱**，冒號改成底線：

| `--model`（設定檔） | 模型名稱 | 輸出資料夾名稱 |
|---|---|---|
| `qwen3_8_27b` | `qwen3.8:27b` | `qwen3.8_27b` |
| `gemma4_e4b` | `gemma4:e4b` | `gemma4_e4b` |

所以 s04 用 `--model qwen3_8_27b`，描述寫在 `<s04 輸出>/qwen3.8_27b/v1/`；
s05 的 `--describe-dir` 要指到 `<s04 輸出>/qwen3.8_27b`。`--model` 也可以給 YAML 檔路徑。

推理等級與上限寫在模型設定檔（`think_level`、`think_token_limit`），不是指令參數。

---

## s01 匯入拍攝 `s01_capture`

把舊流程（`scene_capture`，capture-v2 格式）拍好的資料轉成新格式。來源資料夾只讀不改。
目前只能匯入，不能直接拍攝；拍新場景請先用 `scene_capture`（本機或 Colab）。

| 參數 | 必填 | 說明 |
|---|---|---|
| `--source` | 是 | 舊資料夾，內含 `views.json`（通常是 `.../basic/`） |
| `--output-dir` | | 只輸出一個 `01_capture` 資料夾到這裡，不建立拍攝批次 |
| `--scene` | | 場景名稱，預設取 `views.json` 的場景 |
| `--scope`、`--time`、`--output-root` | | 只用於建立拍攝批次（不給 `--output-dir` 時），見下方 |

```sh
# 單獨一個資料夾
python3 -m scene_graph.s01_capture import --source <basic 資料夾> --output-dir <新資料夾>
# 建立拍攝批次 outputs/ai2thor/<時間>-<範圍>/<場景>/01_capture/（給實驗用）
python3 -m scene_graph.s01_capture import --source <basic 資料夾> --time 261105_2003
```

- **輸出**：`capture.json`、`objects.json`、`images/`、`depth/`、`masks/`、`metadata/`、`manifest.json`。
- s01 沒有 `--experiment` 方式：實驗只參照拍攝批次，不在實驗內拍攝。
- 拍攝批次建立後不再改動。

## s02 視角順序 `s02_view_order`

依「新增可見物件數」把拍攝視角排成 v1、v2 …，之後的「N=3」就是用 v1～v3。

| 參數 | 必填 | 說明 |
|---|---|---|
| `--capture` | 是 | s01 的輸出資料夾 |
| `--output-dir` | 是 | 新資料夾 |

```sh
python3 -m scene_graph.s02_view_order --capture <01_capture> --output-dir <新資料夾>
python3 -m scene_graph.s02_view_order --experiment <實驗> [--scene FloorPlan1]
```

- **輸出**：`view_order.json`（每個 v 對應的拍攝視角、新增數、累計覆蓋率、每個物件被哪些視角看到）、`manifest.json`。

## s03 真值 `s03_ground_truth`

只用模擬器資料建立評分用的真值，不呼叫模型。

| 參數 | 必填 | 說明 |
|---|---|---|
| `--capture` | 是 | s01 的輸出資料夾 |
| `--view-order` | 是 | s02 的輸出資料夾 |
| `--output-dir` | 是 | 新資料夾 |

```sh
python3 -m scene_graph.s03_ground_truth --capture <01_capture> --view-order <02_view_order> --output-dir <新資料夾>
python3 -m scene_graph.s03_ground_truth --experiment <實驗> [--scene FloorPlan1]
```

- **輸出**：`visible/<v>.json`（該視角看得到的物件與關係）、`full/<v>.json`（以 v 為參考視角，
  至少一個視角看得到的所有物件）、`manifest.json`（含人工核對項目數）。
- **規則**：on／inside 依父容器類型決定，規則在 `configs/stages/s03_ground_truth.yaml`；
  不在規則內的容器類型列為人工核對，結束碼 `2`。

## s04 單張描述 `s04_describe`

每個視角單獨描述，每個視角呼叫模型兩次（物件清單、關係）。

| 參數 | 必填 | 預設 | 說明 |
|---|---|---|---|
| `--capture` | 是 | | s01 的輸出資料夾 |
| `--view-order` | 是 | | s02 的輸出資料夾 |
| `--model` | 是 | | 模型設定檔名稱（例如 `qwen3_8_27b`）或 YAML 路徑 |
| `--output-dir` | 是 | | 新資料夾，每個視角寫到 `<output-dir>/<模型資料夾>/<v>/` |
| `--views` | | 所有視角 | 只描述指定視角，例如 `--views v1 v2` |
| `--think` | | `on` | 推理模式：`auto`、`on`、`off` |
| `--object-list` | | `ai2thor` | 物件類型列表：`configs/object_lists/` 中的名稱、YAML 路徑，或 `off`（見[物件類型列表](#物件類型列表---object-list)） |
| `--usage-log` | | `<output-dir>/usage.jsonl` | 呼叫紀錄寫到哪個檔案 |

```sh
python3 -m scene_graph.s04_describe --capture <01_capture> --view-order <02_view_order> --model qwen3_8_27b --output-dir <新資料夾>
python3 -m scene_graph.s04_describe --experiment <實驗> [--scene FloorPlan1] [--views v1 v2]
```

- **輸出**（每個視角）：`description.json`（給文字融合用）、`graph.json`（單視角預測圖）、
  `records/`（每次請求的 prompt 與原始回覆）、`manifest.json`（含提示詞版本）。
- 每個請求只問一次，不重問、不修正。任一次無法存成圖時該視角記為建圖失敗：`graph.json` 是空圖、
  沒有 `description.json`，`manifest.json` 狀態為 `failed`。
- 在實驗內執行時，已有輸出的視角會略過，模型、推理與物件列表設定用實驗儲存的值。

## s05 多視角融合 `s05_merge`

把前 N 個視角合成一張場景圖。

| 參數 | 必填 | 預設 | 說明 |
|---|---|---|---|
| `--capture` | 是 | | s01 的輸出資料夾 |
| `--view-order` | 是 | | s02 的輸出資料夾 |
| `--model` | 是 | | 融合用的模型設定檔名稱或 YAML 路徑 |
| `--merge` | 是 | | 條件，`方法:N,N`，可給多個，例如 `text_basic:2,3,4 image_direct:4` |
| `--output-dir` | 是 | | 新資料夾 |
| `--describe-dir` | `text_basic` 需要 | | s04 的描述：內含 `v1/`、`v2/` …的資料夾，例如 `<s04 輸出>/qwen3.8_27b` |
| `--ref` | | `v1` | 參考視角，必須在前 N 個視角內 |
| `--camera` | | `on` | 是否提供相機位置：`on`、`off` |
| `--think` | | `on` | 推理模式 |
| `--object-list` | | `ai2thor` | 物件類型列表，只用於 `image_direct`；`text_basic` 不看圖，不受影響 |
| `--usage-log` | | `<output-dir>/usage.jsonl` | 呼叫紀錄寫到哪個檔案 |

```sh
python3 -m scene_graph.s05_merge --capture <01_capture> --view-order <02_view_order> --model qwen3_8_27b --describe-dir <s04 輸出>/qwen3.8_27b --merge text_basic:2,3,4 image_direct:4 --output-dir <新資料夾>
python3 -m scene_graph.s05_merge --experiment <實驗> [--merge text_basic:2]
```

| 方法 | 輸入 | 呼叫次數 |
|---|---|---|
| `text_basic` | 前 N 個視角的 s04 描述（文字） | 每個條件 2 次（物件配對、整合） |
| `image_direct` | 前 N 張圖片直接給模型 | 每個條件 1 次 |

- **輸出**：每個條件一個資料夾 `<output-dir>/<方法>/<模型資料夾>/camera-<on|off>/n<N>_ref-<v>/`，
  內含 `graph.json`、`records/`、`manifest.json`。
- 用 `text_basic` 時，某個視角的描述建圖失敗，該視角視為沒有物件。
- 在實驗內執行時，條件預設用實驗的 `--merge` 設定，已有輸出的條件會略過；
  描述模型和融合模型不同時，模型資料夾名稱是 `<描述模型>__<融合模型>`。

## s06 評分 `s06_score`

把預測圖和真值比對，計算 P、R、F1。

| 參數 | 必填 | 說明 |
|---|---|---|
| `--truth` | 是 | s03 的輸出資料夾 |
| `--step` | 是 | `single_view`：對照各自視角的可視真值；`full`：對照參考視角的全物件真值 |
| `--predictions` | 是 | 含 `graph.json` 的資料夾，可給多個（s04 的 `<v>/` 或 s05 的條件資料夾） |
| `--output-dir` | 是 | 新資料夾 |

```sh
python3 -m scene_graph.s06_score --truth <03_ground_truth> --step single_view --predictions <描述>/v1 <描述>/v2 <描述>/v3 <描述>/v4 --output-dir <新資料夾>
python3 -m scene_graph.s06_score --truth <03_ground_truth> --step full --predictions <描述>/v1 <融合條件資料夾…> --output-dir <新資料夾>
python3 -m scene_graph.s06_score --experiment <實驗> [--scene FloorPlan1]
```

- **一起評分**：同一次指令的預測共用左右與遠近的比對範圍，召回率的分母才一致。
  所以 full 要把 v1 的單張描述（N=1）和所有融合條件放在同一次指令。
- **輸出**：`<output-dir>/<step>/<方法>/<模型資料夾>/camera-<on|off>/n<N>_ref-<v>/score.json` 與 `manifest.json`。
- **規則**：`configs/stages/s06_score.yaml`（左右判定門檻、類別同義詞）。
- 同類物件有同分的配對時記為人工核對，結束碼 `2`，分數已寫出。
- 在實驗內執行時會自動找預測：single_view 用所有 s04 描述，full 用參考視角的描述與所有 s05 結果；
  已有的 step 資料夾會略過。

## s07 問答 `s07_questions`

尚未實作。

## s08 報告 `s08_report`

彙整分數與成本。

| 參數 | 必填 | 預設 | 說明 |
|---|---|---|---|
| `--scores` | 是 | | s06 的輸出資料夾，可給多個；其下所有 `score.json` 都列入 |
| `--output-dir` | 是 | | 新資料夾 |
| `--usage-log` | | 無 | s04、s05 的 `usage.jsonl`，可給多個；不給時成本欄是空的 |
| `--title` | | 輸出資料夾名稱 | 報告標題 |

```sh
python3 -m scene_graph.s08_report --scores <s06 輸出…> --usage-log <s04 輸出>/usage.jsonl <s05 輸出>/usage.jsonl --output-dir <新資料夾>
python3 -m scene_graph.s08_report --experiment <實驗>
```

- **輸出**：`summary.md`（物件、on、inside、image_left_of、closer_to_camera、成本各一表）、
  `summary.csv`（另含 tentative、conditional 變體）、`manifest.json`。
- 每列成本包含它用到的描述，所以共用描述的列會重複計入；表下方另列每次呼叫只計一次的總量。
- 在實驗內執行時報告涵蓋所有場景，寫到實驗的 `08_report/<時間>/`；不接受 `--scene`。

---

## 物件類型列表 `--object-list`

看圖並列出物件的請求可以附上物件類型列表，限制模型的 `category`：

| 請求 | 受影響 |
|---|---|
| s04 `describe_objects`（單張照片列物件） | 是 |
| s04 `describe_relations`（用已列出的物件寫關係） | 否，物件已有類別 |
| s05 `image_direct`（多張照片直接建圖） | 是 |
| s05 `text_basic`（只讀文字描述） | 否 |

- **值**：`ai2thor`（預設，`configs/object_lists/ai2thor.yaml`，125 個 AI2-THOR 物件類型）、
  其他 YAML 路徑（格式：`name: <名稱>`、`types: [<名稱>, …]`），或 `off`。
- **開啟時**：提示詞附上整份列表；JSON 輸出格式把 `category` 限定為列表內的名稱（enum），
  列表外的物件不列出。模型給出列表外的名稱時，該請求記為建圖失敗（與其他格式錯誤相同）。
- **`off`**：模型自由命名，提示詞與加入此選項前完全相同。
- **紀錄**：s04 與 `image_direct` 的 `manifest.json` 在 `settings.object_list` 記下列表名稱與類型數
  （關閉時為 `"off"`），`inputs.object_list` 記下列表檔的雜湊；`run_summary.md` 也會列出。
- **實驗**：`python3 -m scene_graph.run --object-list off` 建立不用列表的實驗。加入此選項前建立的實驗沒有這個設定，
  `--resume` 時視為 `off`，與當時的行為一致。
- **沿用**：`--reuse` 複製 s04 或 s05 輸出時，來源實驗的物件列表設定必須相同，否則不建立實驗並以結束碼 `1` 停止。
- 列表名稱是小寫、不含空白（例如 `countertop`），評分時的名稱比對方式相同，可直接對到模擬器類型。
- 修改列表會改變實驗輸入：請另存一個新的列表檔，不要改動已用過的列表。

## 在實驗內執行的注意事項

- 實驗內只接受 `--experiment`、`--scene`，以及 s04 的 `--views`、s05 的 `--merge`。
  模型、推理、參考視角、相機、物件列表等設定一律用實驗儲存的值；`--think`、`--ref`、`--camera` 在這個方式下不起作用，
  `--object-list` 則不能和 `--experiment` 一起給。
- 實驗缺少某個模組需要的輸入時（例如沒有 s02 就跑 s04），會以結束碼 `1` 停止。
- 要用不同設定重跑，請建立新實驗：`python3 -m scene_graph.run --stages ... --reuse <實驗>`。
