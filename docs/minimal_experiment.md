# 最小實驗：FloorPlan1

用一個場景走完整個流程：取得場景資料、整理資料、用多個模型產生場景圖、評分並比較。
每個參數的說明見[模組操作指南](module_guide.md)。

## 實驗條件

| 項目 | 內容 |
|---|---|
| 場景 | FloorPlan1，4 個視角，1600 × 1600 |
| 物件規則 | `default` |
| 模型設定 | `gemma4_e4b_greedy`、`qwen3_5_9b_greedy`（不思考、temperature 0、seed 42） |
| 參考視角 | order1，提供相機資訊 |
| 物件類型列表 | `ai2thor`（125 類） |

每個模型設定共 15 次呼叫：

| 條件 | N | 階段 | 呼叫 |
|---|---|---|---|
| 單張描述 | — | s04 | order1～order4 各 2 次 |
| 文字融合 `text_basic` | 2、3、4 | s05 | 各 2 次，使用 s04 的描述 |
| 照片直接輸入 `image_direct` | 4 | s05 | 1 次 |

## 0. 準備

```sh
python3 -m pip install -r requirements.txt -r requirements-ground-truth.txt
ollama pull gemma4:e4b
ollama pull qwen3.5:9b
```

## 1. 取得場景資料（m1）

在本機拍攝，結果直接寫入 `scene_graph/m1_ai2thor/scenes/FloorPlan1/<拍攝資料夾>/`，
例如 `FloorPlan1/261217_1430-FloorPlan1-4views-1600/`：

```sh
python3 -m pip install -r requirements-capture.txt
python3 -m scene_graph.m1_ai2thor.capture_local --scenes FloorPlan1
```

本機無法執行模擬器時，依 [m1_ai2thor/README.md](../scene_graph/m1_ai2thor/README.md) 在 Colab 拍攝，
下載後解壓縮到同樣的位置。

不重新拍攝時，可以複製專案中已有的 FloorPlan1 資料：

```sh
mkdir -p scene_graph/m1_ai2thor/scenes/FloorPlan1
cp -r samples/FloorPlan1/20261105T120357_736949Z scene_graph/m1_ai2thor/scenes/FloorPlan1/20261105T120357_736949Z
```

## 2. 整理資料（m2）

```sh
python3 -m scene_graph.m2_process --scenes FloorPlan1
```

建立 `outputs/processed/<時間>-FloorPlan1-default/`，最後會顯示資料夾名稱，下一步會用到。
這個步驟不呼叫模型，只需執行一次，之後的實驗都使用同一份。

新拍攝的 `capture-v3` 與範例的 `capture-v2` 都走 s00～s03。先查看 `FloorPlan1/00_raw_objects/` 的
`observations.json` 與標註圖，再查看 `01_special_objects/changes.json`，可分辨原始觀測與規則篩選結果。

FloorPlan1 的結果：

| 排序視角 | 拍攝視角（照片） | 單獨可見 | 新增 | 累計覆蓋 |
|---|---|---|---|---|
| order1 | corner_3（`view_03.png`） | 50 | 50 | 78% |
| order2 | corner_4（`view_04.png`） | 37 | 12 | 97% |
| order3 | corner_2（`view_02.png`） | 20 | 2 | 100% |
| order4 | corner_1（`view_01.png`） | 9 | 0 | 100% |

- 全物件真值有 64 個物件、24 條 `on` 關係，沒有 `inside` 關係。
- 排除 Floor、Window（背景）和 Spatula（每個視角的像素都太少）；SinkBasin 併入 Sink。

## 3. 產生場景圖並評分（m3、m4）

一次執行 s04～s08：

```sh
python3 -m scene_graph.run --stages s04_to_08 --data <處理資料夾> --models gemma4_e4b_greedy qwen3_5_9b_greedy --name minimal
```

也可以分開執行，每一步看過結果再繼續：

```sh
# 建立實驗，只做單張描述
python3 -m scene_graph.m3_generate.s04_describe --data <處理資料夾> --models gemma4_e4b_greedy qwen3_5_9b_greedy --name minimal
# 在同一個實驗內融合
python3 -m scene_graph.m3_generate.s05_merge --experiment <實驗> --merge text_basic:2,3,4 image_direct:4
# 在同一個實驗內評分、產生報告
python3 -m scene_graph.m4_evaluate.s06_score --experiment <實驗>
python3 -m scene_graph.m4_evaluate.s08_report --experiment <實驗>
```

- 只比較 s04 時，跳過 s05 那一步。所有預測要一起評分，所以評分後才想加入 s05 時，用 `--reuse` 建立新實驗。
- 中斷後用 `python3 -m scene_graph.run --resume <實驗>` 接續，已完成的輸出會略過。

## 4. 查看結果

| 檔案 | 內容 |
|---|---|
| `run_summary.md` | 設定、各階段完成數、模型比較表、用量 |
| `08_report/<時間>/comparison.md` | 每個模型設定一列的比較表 |
| `08_report/<時間>/summary.md` | 每張場景圖的 P、R、F1 與計數 |
| `<場景>/04_describe/<設定名稱>/<視角>/records/` | 提示詞與模型的原始回覆 |

s06 的結束碼 `2` 表示有同分的物件配對需要人工核對，分數已經寫出。
分數的計算方式和解讀限制見[評分規則](scoring.md)。

## 5. 比較更多設定

`configs/experiments/s04_model_compare.yaml` 在一個實驗中比較三個模型的 12 個設定
（各有一個不思考、三個開啟思考的 seed）：

```sh
python3 -m scene_graph.run --config configs/experiments/s04_model_compare.yaml --data <處理資料夾>
```

要在已完成的實驗加入新模型，用 `--reuse` 建立新實驗，再一起評分：

```sh
python3 -m scene_graph.run --stages s04_06_08 --reuse <實驗> --models gemma4_e4b_greedy qwen3_5_9b_greedy gemma4_12b_greedy
```

## 現有結果

| 實驗 | 內容 |
|---|---|
| `261211_0023-s04-two_models` | 新架構：`gemma4_e4b_greedy`、`qwen3_5_9b_greedy` 的 s04、s06、s08 |
| `261211_0029-s05-two_models` | 新架構：沿用上一個實驗的描述，執行 s05（`text_basic:2`、`image_direct:4`）、s06、s08 |
| `261204_0023-full--capture-261105_2003-FloorPlan1` | 重構前：gemma4:e4b，推理 auto |
| `261204_1616-s05_06_08--capture-261105_2003-FloorPlan1` | 重構前：qwen3.8:27b，s05 推理上限 8,192 |

重構前的 12 組 s04 設定比較見[執行問題與解決方式](known_issues.md#相關實驗)。
