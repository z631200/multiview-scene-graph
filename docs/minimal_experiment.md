# 最小實驗：FloorPlan1

使用 `old_data/` 內既有的 FloorPlan1（4 個視角、1600 × 1600），參考視角固定為 V1，
所有模型呼叫使用 Ollama `gemma4:e4b`（[configs/models/gemma4_e4b.yaml](../configs/models/gemma4_e4b.yaml)）。
每個條件執行一次，用成本紀錄觀察執行時間。

| 條件 | N | 模組 | 模型呼叫 |
|---|---|---|---|
| 單張描述 | — | s04 | v1～v4 各 1 次 |
| 文字融合 `text_basic` | 2、3、4 | s05 | 每組 2 次（配對、整合），沿用 s04 的描述 |
| 多張圖直接給 VLM `image_direct` | 4 | s05 | 1 次 |
| 真值物件清單 Oracle `true_objects` | 4 | s05 | 1 次 |

評分共 10 組：單視角 v1～v4 對照各自的可視物件真值（4 組），
以及 N = 1（v1 單視角圖）、文字融合 N = 2、3、4、`image_direct`、`true_objects` 對照 V1 全物件真值（6 組）。

## 準備

```sh
python3 -m pip install -r requirements.txt -r requirements-ground-truth.txt
ollama pull gemma4:e4b
```

## 1. 不需模型的步驟

```sh
python3 -m scene_graph.s01_capture import --source old_data/scenes/sample/FloorPlan1/20261105T120357_736949Z/basic
python3 -m scene_graph.s02_view_order --scene FloorPlan1
python3 -m scene_graph.s03_ground_truth --scene FloorPlan1
```

輸出在 `data/scenes/FloorPlan1/` 的 `01_capture/`、`02_view_order/greedy/`、`03_ground_truth/truth/`。
舊資料夾只會被讀取，不會修改。

## 2. 模型呼叫（共 12 次，格式不合時另有重試）

```sh
EXP=minimal_fp1
python3 -m scene_graph.s04_describe --experiment $EXP --scene FloorPlan1
for N in 2 3 4; do
  python3 -m scene_graph.s05_merge --method text_basic --experiment $EXP --scene FloorPlan1 --n $N
done
python3 -m scene_graph.s05_merge --method image_direct --experiment $EXP --scene FloorPlan1 --n 4
python3 -m scene_graph.s05_merge --method true_objects --experiment $EXP --scene FloorPlan1 --n 4
```

- 預設提供相機座標（`--camera on`）；文字請求開啟推理模式，影像請求不開（`--think auto`）。
- 每次請求的 prompt 與原始回覆存在各輸出資料夾的 `records/`。
- 請求前已知的 id（配對的 local id、text_basic 關係兩端與來源、image_direct 的視角）以 JSON 格式的 enum 限定。
- 可修正的格式錯誤不重問模型，依固定規則修正：同視角重複的成員依序拆開、漏列的 local id 各自成為物件、
  重複的 seen_in 留第一筆、引用不存在物件的關係刪除。修正內容存於 `records/*.repairs.json`，
  次數記在 usage、`manifest.json` 的 `repairs` 與報表的 repairs 欄。只有無法解析或修正的回答才重試。
- 失敗的條件仍會寫出資料夾：空圖、`manifest.json` 狀態為 `failed`，評分時以空圖計分。
- 已存在的輸出不會覆寫；s04 會略過已完成的視角，可重跑補齊。

## 3. 評分與彙整

```sh
RUN=data/runs/$EXP/FloorPlan1
D=$RUN/04_describe/gemma4_e4b
M=$RUN/05_merge
python3 -m scene_graph.s06_score --step single_view --experiment $EXP --scene FloorPlan1 \
  --predictions $D/v1 $D/v2 $D/v3 $D/v4
python3 -m scene_graph.s06_score --step full --experiment $EXP --scene FloorPlan1 \
  --predictions $D/v1 \
  $M/text_basic/gemma4_e4b/camera-on/n2_ref-v1 \
  $M/text_basic/gemma4_e4b/camera-on/n3_ref-v1 \
  $M/text_basic/gemma4_e4b/camera-on/n4_ref-v1 \
  $M/image_direct/gemma4_e4b/camera-on/n4_ref-v1 \
  $M/true_objects/gemma4_e4b/camera-on/n4_ref-v1
python3 -m scene_graph.s08_report --experiment $EXP --scene FloorPlan1
```

- 同一次 `s06_score` 的預測共用左右與遠近的比對範圍，所以 full 的 6 組要一起評分。
- 結束碼 `2` 表示同類物件有同分的配對，需人工核對；分數已寫出。
- `true_objects` 的物件依成員 local id 在真值清單中的模擬器 id（多數決）配對，不產生人工待辦。
- F1 = 2TP / (2TP + FP + FN)：有真值但沒預測時為 0；完全沒有真值也沒預測時為 `-`，不計入平均。
- `08_report/<時間>/summary.md` 列出 10 組的物件與四類關係 F1，以及每組的耗時、呼叫次數與 token。
  每列成本包含它用到的描述，所以共用描述的列會重複計入；表下方另列整批只計一次的總量。

## 這次未做

文字融合的參考物件輔助、ORacle、Yeo、Oracle 第二組（給定配對）、輪流參考視角、
評分步驟 2（補回／遺失）、遞移補全、錯誤追蹤、問答與覆蓋分析。
