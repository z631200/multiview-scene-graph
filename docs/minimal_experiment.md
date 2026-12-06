# 最小實驗：FloorPlan1

使用 `old_data/` 內既有的 FloorPlan1（4 個視角、1600 × 1600），參考視角固定為 V1，
所有模型呼叫使用 Ollama `qwen3.8:27b`（[configs/models/qwen3_8_27b.yaml](../configs/models/qwen3_8_27b.yaml)），
每個請求都開啟推理模式（think 等級 `low`），推理以串流計數，超過 8,192 token 即中止該請求。
每個條件執行一次，用成本紀錄觀察執行時間。

| 條件 | N | 模組 | 模型呼叫 |
|---|---|---|---|
| 單張描述 | — | s04 | v1～v4 各 2 次（物件清單、單視角圖） |
| 文字融合 `text_basic` | 2、3、4 | s05 | 每組 2 次（配對、整合），沿用 s04 的描述 |
| 多張圖直接給 VLM `image_direct` | 4 | s05 | 1 次 |

共 15 次模型呼叫。評分共 9 組：單視角 v1～v4 對照各自的可視物件真值（4 組），
以及 N = 1（v1 單視角圖）、文字融合 N = 2、3、4、`image_direct` 對照 V1 全物件真值（5 組）。

## 規則

- 真值：層架（Shelf）上的物件記為 `on`。全物件真值只含至少一個拍攝視角看得到的物件，
  4 個視角都看不到的物件及連到它們的關係不列入。
- 每個請求只呼叫一次，不重問，也不修正模型的回答，不以 enum 限制可填的 id。
  - 配錯、漏列、同視角併成一個、關係指向不存在的物件、自己指向自己等錯誤原樣保留，評分時計為錯誤。
  - 無法存成場景圖（推理超過上限、輸出截斷、非 JSON、缺必要欄位、全域 id 重複）時為建圖失敗：
    空圖、`manifest.json` 狀態為 `failed`，評分時以空圖計分，耗時與 token 照記。
  - s04 兩次呼叫任一次失敗，該視角建圖失敗；文字融合遇到這個視角時視為沒有物件。
- 評分：P = TP / (TP + FP)、R = TP / (TP + FN)、F1 = 2PR / (P + R)。分母為 0 時不可計算（—）。
  物件與四類關係各自報告，不計算平均。

## 準備

```sh
python3 -m pip install -r requirements.txt -r requirements-ground-truth.txt
ollama pull qwen3.8:27b
```

## 1. 不需模型的步驟

```sh
python3 -m scene_graph.s01_capture import --source old_data/scenes/sample/FloorPlan1/20261105T120357_736949Z/basic
python3 -m scene_graph.s02_view_order --scene FloorPlan1
python3 -m scene_graph.s03_ground_truth --scene FloorPlan1 --truth-id truth_v2
```

輸出在 `data/scenes/FloorPlan1/` 的 `01_capture/`、`02_view_order/greedy/`、`03_ground_truth/truth_v2/`。
舊資料夾只會被讀取，不會修改；已存在的輸出不會覆寫。

## 2. 模型呼叫

```sh
EXP=minimal_fp1_qwen_8k
python3 -m scene_graph.s04_describe --experiment $EXP --scene FloorPlan1
for N in 2 3 4; do
  python3 -m scene_graph.s05_merge --method text_basic --experiment $EXP --scene FloorPlan1 --n $N
done
python3 -m scene_graph.s05_merge --method image_direct --experiment $EXP --scene FloorPlan1 --n 4
```

- 預設提供相機座標（`--camera on`）；所有請求開啟推理模式（`--think on`），
  等級與上限在模型設定的 `think_level`、`think_token_limit`。
- 每次請求在 `usage.jsonl` 另記 `thinking_tokens`；回覆檔 `records/*.reply.json` 含推理文字與 `stop_reason`
  （`stop`、`length`＝輸出上限、`thinking_limit`＝推理上限、`incomplete`）。
- 每次請求的 prompt 與原始回覆存在各輸出資料夾的 `records/`。
- s04 會略過已有輸出的視角。

## 3. 評分與彙整

```sh
RUN=data/runs/$EXP/FloorPlan1
D=$RUN/04_describe/qwen3.8_27b
M=$RUN/05_merge
python3 -m scene_graph.s06_score --step single_view --experiment $EXP --scene FloorPlan1 --truth-id truth_v2 \
  --predictions $D/v1 $D/v2 $D/v3 $D/v4
python3 -m scene_graph.s06_score --step full --experiment $EXP --scene FloorPlan1 --truth-id truth_v2 \
  --predictions $D/v1 \
  $M/text_basic/qwen3.8_27b/camera-on/n2_ref-v1 \
  $M/text_basic/qwen3.8_27b/camera-on/n3_ref-v1 \
  $M/text_basic/qwen3.8_27b/camera-on/n4_ref-v1 \
  $M/image_direct/qwen3.8_27b/camera-on/n4_ref-v1
python3 -m scene_graph.s08_report --experiment $EXP --scene FloorPlan1
```

- 同一次 `s06_score` 的預測共用左右與遠近的比對範圍，所以 full 的 5 組要一起評分。
- 結束碼 `2` 表示同類物件有同分的配對，需人工核對；分數已寫出。
- `08_report/<時間>/summary.md` 分別列出物件、on、inside、image_left_of、closer_to_camera 的
  P、R、F1 與命中、誤報、漏報、不可評分數，以及每組的耗時、呼叫次數、失敗次數與 token。
  每列成本包含它用到的描述，所以共用描述的列會重複計入；表下方另列整批只計一次的總量。

## 這次未做

文字融合的參考物件輔助、ORacle、Yeo、Oracle 對照、輪流參考視角、
評分步驟 2（補回／遺失）、遞移補全、錯誤追蹤、問答與覆蓋分析。
