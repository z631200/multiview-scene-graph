# 模組操作指南

說明如何執行 `scene_graph/` 的每個模組和階段。從拍攝到比較模型的完整步驟見[最小實驗](minimal_experiment.md)，
架構見[模組化架構](architecture_plan.md)。

所有指令都從專案根目錄執行。每個指令的完整參數可用 `--help` 查詢，例如
`python3 -m scene_graph.m3_generate.s04_describe --help`。

## 指令總覽

| 模組 | 整個模組 | 單獨一個階段 |
|---|---|---|
| m1 拍攝 | `scene_graph.m1_ai2thor.capture_local`，或在 Colab 執行 notebook | — |
| m2 資料處理 | `scene_graph.m2_process` | `.s00_raw_objects`、`.s01_special_objects`、`.s02_view_order`、`.s03_ground_truth` |
| m3 模型生成 | `scene_graph.m3_generate` | `.s04_describe`、`.s05_merge` |
| m4 評分 | `scene_graph.m4_evaluate` | `.s06_score`、`.s08_report` |
| 多個模組 | `scene_graph.run` | — |

階段的指令接在模組後面，例如 `python3 -m scene_graph.m4_evaluate.s06_score`。s07 問答尚未實作。

## 三種執行方式

| 方式 | m2 的階段 | m3、m4 的階段 | 結果位置 |
|---|---|---|---|
| **建立新資料夾** | `--scenes <場景>` | `--data <處理資料夾>`，或 `--reuse <實驗>` | 新的處理資料夾或實驗 |
| **在既有資料夾內** | `--data <處理資料夾>` | `--experiment <實驗>` | 該資料夾；已有的輸出會略過 |
| **用路徑** | 輸入資料夾＋`--output-dir` | 輸入資料夾＋`--output-dir` | 指定的新資料夾 |

- `<處理資料夾>` 是 `outputs/processed/` 內的資料夾名稱，`<實驗>` 是 `outputs/experiments/` 內的資料夾名稱。
- 三種方式的參數不能混用。在既有實驗內執行時，模型等設定一律用實驗儲存的值。
- 用路徑時，`--output-dir` 已存在就拒絕執行；內部結構和實驗內對應的資料夾相同。
- 整個模組的指令和 `scene_graph.run` 沒有路徑方式。
- 所有指令都可以用 `--config <檔案>.yaml` 提供參數，鍵名是底線形式（例如 `object_list`）；指令上的參數優先。

## 結束碼

| 結束碼 | 意義 |
|---|---|
| `0` | 完成。模型答案無法存成圖時記為建圖失敗，結果仍已寫出，結束碼也是 `0` |
| `2` | 結果已寫出，但有人工核對項目：s03 的真值待核對、s06 的同分物件配對 |
| `1` | 錯誤：找不到輸入、參數錯誤、有模型無法連線，或預測尚未完成而不能評分 |

---

## m1 拍攝 `m1_ai2thor`

```sh
# 本機拍攝（需要 NVIDIA GPU 與 requirements-capture.txt），直接寫入 scene_graph/m1_ai2thor/scenes/
python3 -m scene_graph.m1_ai2thor.capture_local --scenes FloorPlan1 FloorPlan201
```

本機無法執行模擬器時，改在 Colab 執行 notebook，下載 ZIP，解壓縮到 `scene_graph/m1_ai2thor/scenes/<場景>/<拍攝資料夾>/`。
兩種方式的拍攝方法與檔案相同，拍攝資料夾名稱都是 `YYMMDD_HHmm-場景-視角數views-解析度`（台灣時間），
例如 `261217_1430-FloorPlan1-4views-1600`。參數與步驟見 [m1_ai2thor/README.md](../scene_graph/m1_ai2thor/README.md)。放入後不再修改。

---

## m2 資料處理 `m2_process`

```sh
# 建立新的處理資料夾，執行 s00～s03
python3 -m scene_graph.m2_process --scenes FloorPlan1
# 補上既有處理資料夾缺少的部分
python3 -m scene_graph.m2_process --data <處理資料夾>
```

| 參數 | 預設 | 說明 |
|---|---|---|
| `--scenes` | | m1 的場景名稱，可給多個。同一場景有多次拍攝時寫 `<場景>/<拍攝資料夾>` |
| `--rules` | `default` | 物件規則：`configs/processing/` 內的名稱或 YAML 路徑 |
| `--scope` | 場景名稱 | 資料夾名稱中的範圍 |
| `--time` | 現在時間 | 資料夾時間，例如 `261211_1000` |
| `--data` | | 在既有處理資料夾內執行；`--scenes` 此時用來只選部分場景 |

輸出到 `outputs/processed/<時間>-<範圍>-<規則>/`。規則在建立後固定，要用其他規則就建立新資料夾。
單獨呼叫 s01、s02 或 s03 並使用 `--scenes` 時，會一併執行它們需要的前面階段。

### s00 原始觀測整理 `s00_raw_objects`

```sh
python3 -m scene_graph.m2_process.s00_raw_objects --scenes FloorPlan1
python3 -m scene_graph.run --stages s00_to_03 --scenes FloorPlan1
# 用指定路徑保存一份與實驗規則無關的觀測資料
python3 -m scene_graph.m2_process.s00_raw_objects --raw-scene <拍攝資料夾> --output-dir <觀測資料夾>
```

s00 讀取新版 `capture-v3` 的逐視角 Metadata，依 `objectId` 保留每個物件最後一次拍攝的紀錄。舊版
`capture-v2` 從既有 `objects.json` 取得物件，重新依遮罩統計。原始檔只讀，繪圖套件列在 `requirements-ground-truth.txt`。

| `00_raw_objects/` 輸出 | 內容 |
|---|---|
| `objects.json`、`objects.csv` | 完整物件表與座標表。JSON 用 `ai2thor_visible` 保留模擬器原值，`visible_views` 記錄至少有一個遮罩像素的視角 |
| `visible_objects.json` | 至少出現在一個視角的物件 |
| `observations.json` | 原始資料夾、各視角物件像素數及無效深度像素數 |
| `instance_labels.json`、`instance_segmentation_labeled_vNN.png` | 同類多個實例共用跨視角編號，畫在分割圖上 |
| `viewpoints.png` | 可達位置、相機位置及朝向 |
| `manifest.json` | 來源檔案與雜湊、輸出清單 |

舊資料若缺少原始分割圖或可達位置，會略過對應的檢視圖。s00 不套用物件規則。
使用下方路徑指令可對同一份觀測資料套用不同規則，每次指定新的輸出資料夾。s01 會核對 s00 記錄的原始檔雜湊，只有部件合併後的遮罩需要重新計算面積。

### s01 特殊物件處理 `s01_special_objects`

```sh
python3 -m scene_graph.m2_process.s01_special_objects --scenes FloorPlan1
python3 -m scene_graph.m2_process.s01_special_objects --raw-scene <觀測資料夾> --rules default --output-dir <新資料夾>
```

依序套用規則，每條都能在 YAML 中關閉：

| 規則（YAML 鍵） | `default` 的內容 | 關閉 |
|---|---|---|
| 合併部件 `merge_parts` | SinkBasin 併入 Sink、BathtubBasin 併入 Bathtub；遮罩取聯集，父物件改指向主物件 | `{}` |
| 排除背景 `exclude_background` | Floor、Window | `[]` |
| 最小可見比例 `min_visible_fraction` | 0.00004（1600 × 1600 約 102 像素）。低於門檻時視為該視角看不到；所有視角都低於門檻才整個排除 | `0` |
| 父物件關係 `parent_relations` | 父物件類型 → on 或 inside，由 s03 使用 | 必填 |

- `legacy` 只保留父物件規則，等同重構前的做法，用來和舊實驗比較。
- 要改規則時，複製成新的 YAML 檔；不要修改已經用過的檔案。
- **輸出**：`capture.json`（相機，以及原始照片與深度圖的位置和雜湊）、`objects.json`、`masks/`、
  `changes.json`（被合併、排除的物件與原因）。
- 被排除的物件不會讓模型扣分，見[評分規則](scoring.md#6-被排除的物件)。

#### 部件分組（暫時清單，s01 尚未套用）

> **暫時清單（2026-12-18）**：`configs/part_groups/` 的清單由目前的規則自動產生，全部仍是 `status: candidate`，
> 規則還要修改（見下方「待處理的問題」），改好後會另存新清單取代，不在原檔上修改。
> 各清單涵蓋的場景、分組數與分組圖位置見 [configs/part_groups/README.md](../configs/part_groups/README.md)。

模擬器把一個家具拆成多個物件（Shelf、Drawer、Cabinet、StoveBurner、StoveKnob）。分組工具先產生候選清單，
看過照片確認後，之後再由 s01 合併。

`draw` 需要 Pillow：`python3 -m pip install -r requirements-grounding.txt`（`candidates` 不需要）。

```sh
# 產生候選清單（預設是 m1_ai2thor/scenes/ 內所有場景；同一場景多次拍攝時用最新一次）
python3 -m scene_graph.m2_process.s01_special_objects.part_groups candidates --output configs/part_groups/<名稱>.yaml
# 把每組畫在照片上，寫到 outputs/part_groups/<時間>/
python3 -m scene_graph.m2_process.s01_special_objects.part_groups draw --groups configs/part_groups/<名稱>.yaml --scenes FloorPlan2
```

| 規則 | 條件 | 合併後 |
|---|---|---|
| `inside` | 部件的外框在有 `assetId` 的家具內（容差 0.05 m）；放在該部件上的物件不算 | 併入該家具；部件類型也算對（`also`） |
| `stove` | 場景中所有 StoveBurner、StoveKnob | 一個物件；StoveKnob 也算對 |
| `adjacent` | 沒有家具包住、同類型、外框間距在 `--gap`（預設 0.12 m）內 | 每組相連的部件算一個物件 |

- 每組一開始是 `status: candidate`，看過照片後改成 `confirmed`。清單用過後不修改，另存新檔。
- 圖的畫法：每個模擬器物件各用一種顏色；合併成一組的物件用白色框線包住，代號標在框的左上角；
  沒有合併的部件只上色，代號標在部件上。框是該組成員在這張照片中所有像素的外框，被遮住的成員不算在內。
- 代號：C 櫃子、D 抽屜、S 層架、B 爐子，其他用類型的前兩個字母。
  每個場景另有 `<場景>_groups.txt` 列出每組的成員。兩組在照片上靠得太近時，代號可能互相遮住，以成員清單為準。
- `--gap` 預設 0.12 m：FloorPlan13 同一面牆的三個雙門吊櫃單元彼此相距 0.101、0.104 m，照片上是一整排吊櫃，0.10 m 會把它們拆成三組。
- `adjacent` 是一路連下去的：A 靠 B、B 靠 C，A、B、C 就是一組，即使 A 和 C 相隔很遠。成員多的組要特別看照片。
  例如 FloorPlan2 的 D1 把爐子下方左右三排抽屜（11 個）連成一組；照片上像一整排下櫃，也可以看成三個抽屜櫃。
- `stove` 把整個場景的爐子部件併成一組；一個場景有兩台爐子時要手動分開。
- Curtains 不需要分組：模擬器的每個 Curtains 已經是一扇窗的左右兩片窗簾。相鄰的 Curtains 屬於不同的窗戶，
  例如 FloorPlan214、225、320（2026-12-17 逐一著色確認）。
- `configs/part_groups/candidates_ai2thor.yaml` 是最早的試作清單（FloorPlan1、2、201、202、301、302，門檻 0.10 m），
  這 6 個場景的分組與下方批次清單相同，已不再使用。

**目前的候選清單**（暫時版本，2026-12-17 產生，門檻 0.12 m，全部仍是 `status: candidate`）

| 清單 | 場景 | 備註 |
|---|---|---|
| `candidates_floorplan1_10.yaml` | 廚房 FloorPlan1～10，缺 FloorPlan8 | FloorPlan8 拍攝時地板會掉落，加上暫停物理模擬後才拍成 |
| `candidates_floorplan8.yaml` | FloorPlan8 | |
| `candidates_floorplan11_20.yaml` | 廚房 FloorPlan11～20 | FloorPlan13 沿用暫停物理模擬前的拍攝，物件位置與重新載入的場景相差不到 1 cm |
| `candidates_floorplan21_30.yaml` | 廚房 FloorPlan21～30 | |
| `candidates_floorplan201_210.yaml`～`221_230.yaml` | 客廳 FloorPlan201～230 | FloorPlan223、230 沒有部件組 |
| `candidates_floorplan301_310.yaml`～`321_330.yaml` | 臥室 FloorPlan301～330 | FloorPlan307 同 FloorPlan13，沿用較早的拍攝 |

廚房以 `adjacent`、`stove` 為主；客廳和臥室的部件多半屬於某件家具，以 `inside` 為主。

**待處理的問題**（看過照片確認，規則尚未修改；確認清單時這些組要手動調整）

1. 層板外框高出家具頂面，沒有併入家具。模擬器的 Shelf 外框包含層板上方擺放物品的空間，
   放在家具最上層的層板會高出家具外框，超過 0.05 m 容差。每個都只在 y 方向超出：

   | 場景 | 層板 | 家具 | 高出 |
   |---|---|---|---|
   | FloorPlan319 | S1 的兩片 | ShelvingUnit Sh1 | 0.103 m |
   | FloorPlan324 | S1 | ShelvingUnit Sh1 | 0.176 m |
   | FloorPlan325 | S1 | ShelvingUnit Sh1 | 0.235 m |
   | FloorPlan322 | S1、S2（各兩片） | 兩張 SideTable Si1、Si2 | 0.219～0.228 m |

   FloorPlan303（0.143 m）、307（0.145 m）、320（Desk，0.063 m）也是同一情況。
   可能的改法：只放寬家具上方的容差。

2. `inside` 把床下的家具算成床的部件。FloorPlan318 的兩張是高架床，Be1 把床下書桌旁的櫃子
   （1 個 Cabinet、4 個 Drawer）、Be2 把床下的三層抽屜櫃併進床。這些櫃子沒有自己的整體物件，
   外框又剛好在床的外框內。照片上是獨立的家具，不屬於床。可能的改法：Bed 不當整體。

3. `adjacent` 把上櫃、下櫃經由高櫃連成一組。FloorPlan24 的 C2 有 10 個櫃子，是同一面牆的水槽下櫃（y 0.39）、
   吊櫃（y 1.93）和右側高櫃（y 0.67、1.70）；C3 的 8 個櫃子是冰箱上方的吊櫃加左側高櫃。
   照片上（corner_1、corner_2）看得出是幾件不同的櫃子。FloorPlan22 的 C1（14 個吊櫃）
   和 FloorPlan5 的 C1（13 個櫃子）則是沿兩面牆跨過牆角連成一組。

4. 沒有整體物件的嵌入式家具依類型拆開。`adjacent` 只合併同類型，櫃門、抽屜、層板在同一件家具上也會分成不同組：
   - FloorPlan227：電視牆旁高櫃和右側矮長櫃共有 13 片層板、8 個櫃門、7 個抽屜，分成 S1、S2、D1～D3、C1～C4
     共 9 組，另有 5 片單獨的層板（S3～S7）。
   - FloorPlan327：粉紅收納櫃頂上的層板 S1 和同一座櫃子的 6 個抽屜 D1 分成兩組。

5. 壁掛層架的層板上下相距超過 0.12 m，被拆開。FloorPlan327 的 S2、S3、S4 是同一座壁掛層架的 3 片層板，
   共用一塊木背板；FloorPlan204 的 S1～S4 是牆上的 4 片玻璃層板。
   放寬 `--gap` 會連帶影響廚房，需要另外處理（例如只看水平方向，或依背板判斷）。

6. FloorPlan210：分組與模擬器資料一致：Dr1 是一座 4 抽屜小櫃，Dr2 是電視下方的 4 抽屜櫃。
   corner_4 中 Dr1 在 Dr2 後方，兩個框重疊，Dr1 的代號被 Dr2 遮住，要以 `FloorPlan210_groups.txt` 為準。

**在不同電腦上使用**

- `m1_ai2thor/scenes/` 不進版本控制，每台電腦的拍攝批次可能不同。清單中的 `capture` 只記錄產生清單時用的批次。
- `draw` 用的是這台電腦上該場景最新的拍攝批次，不一定是 `capture` 記錄的那一次；要指定時寫
  `--scenes FloorPlan1/<拍攝資料夾>`。同一場景每次拍攝的部件代號相同（FloorPlan1 兩次拍攝的 29 個部件完全一致），
  所以清單可以沿用。
- 場景不在這台電腦上時，`draw` 會停止並顯示錯誤；先下載該場景（見 `scene_graph/m1_ai2thor/README.md`）。
- 圖上的字使用 Pillow 內建字型，各作業系統顯示相同。

### s02 視角順序 `s02_view_order`

```sh
python3 -m scene_graph.m2_process.s02_view_order --data <處理資料夾>
python3 -m scene_graph.m2_process.s02_view_order --objects <01_special_objects> --output-dir <新資料夾>
```

- **方法**：order1 是單獨看得到最多物件的視角，之後每次加入新增物件最多的視角。之後的「N=3」就是 order1～order3。
- **視角名稱**：`view_01`… 是拍攝編號（`corner_1`… 是 M2 給同一張照片的名稱），`order1`… 是排序後的名稱，
  兩者的數字不對應，例如 FloorPlan1 的 order1 是 `view_03.png`。對照記錄在 `view_order.json` 與 `capture.json`。
- **舊名稱**：2026-12-11 改名以前整理的資料與實驗，排序後的視角叫 v1、v2…，順序相同（v1 就是 order1）。
  舊資料仍可讀取、接續與評分，命令要用舊名稱，例如 `--views v1`；沒有指定 `--ref` 時自動用第一個視角。
  視角名稱會寫進提示詞，模型的回答可能因此不同，所以新舊資料的預測不能互相沿用（`--reuse`），比較時也要分開。
- **輸出**：`view_order.json`：每個 v 對應的拍攝視角、新增數、累計覆蓋比例、每個物件被哪些視角看到。

### s03 真值 `s03_ground_truth`

```sh
python3 -m scene_graph.m2_process.s03_ground_truth --data <處理資料夾>
python3 -m scene_graph.m2_process.s03_ground_truth --objects <01_special_objects> --view-order <02_view_order> --output-dir <新資料夾>
```

- **輸出**：`visible/<視角>.json`（該視角看得到的物件與關係）、`full/<視角>.json`（以該視角為參考視角，
  至少一個視角看得到的所有物件）。
- **on／inside**：依直接父物件的類型決定。不在規則內的類型列為人工核對，結束碼 `2`。
- **左右、遠近**：只存每個物件的位置和距離，評分時才換算成關係。

---

## m3 模型生成 `m3_generate`

```sh
# 建立新實驗，執行 s04、s05
python3 -m scene_graph.m3_generate --data <處理資料夾> --models gemma4_e4b qwen3_5_9b --name compare
# 接續既有實驗
python3 -m scene_graph.m3_generate --experiment <實驗>
```

### 共用參數

| 參數 | 預設 | 說明 |
|---|---|---|
| `--data` | 沿用來源的資料夾 | `outputs/processed/` 內的處理資料夾 |
| `--models` | | 一個或多個模型設定，見[模型設定](#模型設定) |
| `--think` | `on` | 設定檔沒有寫 `think` 時使用：`auto`、`on`、`off` |
| `--object-list` | `ai2thor` | 模型可用的物件類型，見[物件類型列表](#物件類型列表---object-list) |
| `--merge` | `text_basic:2,3,4 image_direct:4` | 融合條件（s05） |
| `--ref` | `order1` | 參考視角（s05） |
| `--camera` | `on` | 是否提供相機位置（s05）：`on`、`off` |
| `--reuse` | | 從其他實驗複製已完成的預測，可給多個，見[沿用預測](#沿用預測---reuse) |
| `--scenes` | 全部 | 只使用部分場景 |
| `--name` | | 加在實驗資料夾名稱後面的簡短名稱 |
| `--time` | 現在時間 | 資料夾時間，例如 `261211_1030` |

### s04 單張描述 `s04_describe`

每個視角單獨描述，每個視角呼叫模型兩次（物件清單、關係）。

```sh
# 只用 s04 比較多個設定
python3 -m scene_graph.m3_generate.s04_describe --data <處理資料夾> --models gemma4_e4b_greedy qwen3_5_9b_greedy --name two_models
# 在既有實驗內補上缺少的視角
python3 -m scene_graph.m3_generate.s04_describe --experiment <實驗> --views order1 order2
# 用路徑
python3 -m scene_graph.m3_generate.s04_describe --objects <01_special_objects> --view-order <02_view_order> --models gemma4_e4b --output-dir <新資料夾>
```

- 另有 `--views`（只描述指定視角）；路徑方式可用 `--usage-log` 指定呼叫紀錄的檔案。
- **輸出**：`<設定名稱>/<視角>/` 內的 `description.json`（給文字融合用）、`graph.json`（單視角場景圖）、
  `records/`（每次請求的提示詞與原始回覆）、`manifest.json`。
- 任一次請求無法存成圖時，該視角記為建圖失敗：`graph.json` 是空圖，沒有 `description.json`。

### s05 多視角融合 `s05_merge`

把前 N 個視角合成一張場景圖。

```sh
# 描述沿用另一個實驗
python3 -m scene_graph.m3_generate.s05_merge --data <處理資料夾> --models qwen3_5_9b_greedy --merge text_basic:4 --reuse <有 s04 描述的實驗>
# 在只做過 s04 的實驗內接著融合
python3 -m scene_graph.m3_generate.s05_merge --experiment <實驗> --merge text_basic:2 image_direct:4
# 用路徑
python3 -m scene_graph.m3_generate.s05_merge --objects <01_special_objects> --view-order <02_view_order> --models qwen3_5_9b_greedy --merge text_basic:2,3 --describe-dir <s04 輸出>/qwen3_5_9b_greedy --output-dir <新資料夾>
```

| 方法 | 輸入 | 呼叫次數 |
|---|---|---|
| `text_basic` | 前 N 個視角的 s04 描述（文字） | 每個條件 2 次（物件配對、整合關係） |
| `image_direct` | 前 N 張照片直接給模型 | 每個條件 1 次 |

- `--merge` 寫成 `方法:N,N`，可給多個。參考視角必須在前 N 個視角內。
- `text_basic` 缺少描述時會在建立資料夾前停止，請先跑 s04 或用 `--reuse`。
- 在既有實驗內，`--merge`、`--ref`、`--camera` 只有在還沒有任何 s05 輸出時能更改；之後要改就建立新實驗。
- 描述建圖失敗的視角，在 `text_basic` 中視為沒有物件。
- **輸出**：`<方法>/<名稱>/camera-<on|off>/n<N>_ref-<視角>/` 內的 `graph.json`、`records/`、`manifest.json`。

### 模型設定

`--models` 的每一項是 `configs/models/`（含子資料夾）內的設定檔名稱，或 YAML 路徑。
**設定名稱就是設定檔的檔名**，用於資料夾、分數、用量和報告。名稱重複時拒絕建立實驗。

```yaml
provider: ollama
name: qwen3.5:9b          # Ollama 的模型名稱
url: http://localhost:11434
timeout: 1800
think: "on"               # 可省略；寫了就優先於 --think
options: {temperature: 1.0, seed: 42, num_ctx: 40960, num_predict: 32768}
```

- 比較同一模型的不同設定時，每個設定各用一個檔案。`configs/models/s04_settings/` 有 12 個範例。
- 描述和融合要用不同模型時，在實驗 YAML 中寫：

```yaml
models:
  - qwen3_5_9b                                      # 描述、融合都用同一個模型
  - {config: qwen3_5_9b, describer: gemma4_e4b}     # gemma 描述、qwen 融合；名稱是 gemma4_e4b__qwen3_5_9b
```

- 建立實驗時會把設定完整存進 `manifest.json`，之後修改設定檔不影響既有實驗。
- 有模型無法連線時，其他模型照常執行，結束碼 `1`；排除問題後用 `--experiment` 或 `--resume` 接續。

### 沿用預測 `--reuse`

把其他實驗已完成的 s04、s05 輸出**複製**到新實驗，只執行缺少的部分。常見用途：

```sh
# 增加一個模型，再全部一起評分
python3 -m scene_graph.run --stages s04_06_08 --reuse <實驗> --models gemma4_e4b_greedy qwen3_5_9b_greedy gemma4_12b_greedy
# 把兩個實驗的預測放在一起評分
python3 -m scene_graph.m4_evaluate --reuse <實驗 A> <實驗 B> --name joined
# 用其他物件規則的真值重新評分
python3 -m scene_graph.m4_evaluate --reuse <實驗> --data <用其他規則處理的資料夾>
```

- 沒有給的設定沿用第一個來源實驗；沒有給 `--models` 時，包含所有來源實驗的模型。
- 模型設定、思考模式、物件列表、照片與視角順序、提示詞版本都必須相同，否則不建立實驗，結束碼 `1`。
- 呼叫紀錄一起複製並標記 `reused_from`：各條件的成本包含它們，本次實驗的總量不計。
- 重構前的實驗（資料夾名稱含 `--capture-`）不能沿用，但可以用 s06 的路徑方式重新評分。

### 物件類型列表 `--object-list`

看圖並列出物件的請求會附上物件類型列表，限制模型的 `category`：

| 請求 | 受影響 |
|---|---|
| s04 `describe_objects`（單張照片列物件） | 是 |
| s04 `describe_relations`（用已列出的物件寫關係） | 否，物件已有類別 |
| s05 `image_direct`（多張照片直接建圖） | 是 |
| s05 `text_basic`（只讀文字描述） | 否 |

- **值**：`ai2thor`（預設，125 個 AI2-THOR 物件類型）、其他 YAML 路徑
  （格式：`name: <名稱>`、`types: [<名稱>, …]`），或 `off`（模型自由命名）。
- 輸出格式把 `category` 限定為列表內的名稱；模型給出列表外的名稱時，該請求記為建圖失敗。
- 列表名稱是小寫、不含空白（例如 `countertop`），評分時可直接對到模擬器類型。
- 要修改列表時另存新檔，不要改動已用過的列表。

---

## m4 評分 `m4_evaluate`

```sh
# 對實驗評分並產生報告
python3 -m scene_graph.m4_evaluate --experiment <實驗>
```

計分方式、共用分母與被排除物件的處理見[評分規則](scoring.md)。

### s06 評分 `s06_score`

```sh
python3 -m scene_graph.m4_evaluate.s06_score --experiment <實驗>
# 用路徑；<名稱>= 用來區分同一模型的不同設定，也可用來評分舊實驗
python3 -m scene_graph.m4_evaluate.s06_score --truth <03_ground_truth> --step single_view --predictions seed_42=<描述資料夾 A>/order1 seed_43=<描述資料夾 B>/order1 --output-dir <新資料夾>
```

| 路徑方式的參數 | 說明 |
|---|---|
| `--truth` | s03 的輸出資料夾 |
| `--step` | `single_view`：對照各視角的可視真值；`full`：對照參考視角的全物件真值 |
| `--predictions` | 含 `graph.json` 的資料夾，可給多個 |

- **要比較的預測必須一起評分**，左右與遠近才會共用同一個分母。在實驗內會自動包含所有模型。
- 實驗還有預測沒有完成時不評分。評分後又增加預測時會停止，並提示用 `--reuse` 建立新實驗。
- **輸出**：`<step>/<方法>/<名稱>/camera-<on|off>/n<N>_ref-<視角>/score.json`。
- 評分門檻與同義詞在 `configs/stages/s06_score.yaml`。

### s08 報告 `s08_report`

```sh
python3 -m scene_graph.m4_evaluate.s08_report --experiment <實驗>
python3 -m scene_graph.m4_evaluate.s08_report --scores <s06 輸出> --usage-log <s04 輸出>/usage.jsonl --output-dir <新資料夾>
```

- **輸出**：
  - `comparison.md`、`comparison.csv`：每個模型設定一列，列出成功數、物件與四種關係的 F1、token 和耗時。
  - `summary.md`、`summary.csv`：每張圖一列，列出 P、R、F1 與各種計數。
- 在實驗內每次執行都會新增 `08_report/<時間>/`，`run_summary.md` 顯示最新的比較表。
- 路徑方式的 `--usage-log` 可寫 `<名稱>=<檔案>`，只把該紀錄用在指定名稱的設定；不給時成本欄是空的。
- 每列成本包含它用到的描述，所以共用描述的列會重複計入；`run_summary.md` 的用量表每次呼叫只計一次。

### s07 問答

尚未實作，只保留編號。

---

## 一次執行多個模組 `scene_graph.run`

```sh
# 從場景資料到報告，全部執行：建立一個處理資料夾和一個實驗
python3 -m scene_graph.run --stages full --scenes FloorPlan1 --models gemma4_e4b_greedy qwen3_5_9b_greedy
# 使用已有的處理資料夾，執行 m3 和 m4
python3 -m scene_graph.run --stages s04_to_08 --data <處理資料夾> --models gemma4_e4b_greedy qwen3_5_9b_greedy
# 用設定檔描述整個實驗
python3 -m scene_graph.run --config configs/experiments/s04_model_compare.yaml --data <處理資料夾>
# 中斷後接續，已完成的輸出會略過
python3 -m scene_graph.run --resume <實驗>
```

- `--stages`：`full`（全部）、`s05`（單一）、`s04_to_08`（連續）、`s04_06`（不連續）。
- 其他參數和 m2、m3 的共用參數相同。
