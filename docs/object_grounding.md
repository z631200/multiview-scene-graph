# 物件定位測試（object_grounding）

模型的描述有時看不出指的是哪個物件，例如「White upper cabinets line the back wall of the kitchen.」。
這個測試請模型指出每個物件的位置，再由程式把框畫在場景照片上，供人直接查看。

程式只畫圖：不讀真值、不判斷對錯，也不修正模型的框。它和 s00～s08 分開，不影響既有實驗與評分。

## 流程

每個視角各做兩次問答：

| 步驟 | 輸入 | 輸出 |
|---|---|---|
| 第一次問答 | 照片 | 物件清單與描述，提示詞和 s04 的第一個請求相同 |
| 第二次問答 | 同一張照片＋第一次的完整結果 | 每個物件編號的框，一個編號可有多個框 |
| 畫圖（程式） | 照片＋框 | 畫好框的場景圖片 |

第二次是新的獨立請求，不帶第一次的對話或思考內容，也不提供其他視角。

加上 `--single` 時只問一次：s04 列物件的提示詞，每個物件多一個 `boxes` 欄位。物件編號和 s04 相同，
用來測試「s04 列物件時一併給框」是否可行。

## 執行

需要 Ollama，以及 m2 整理好的資料（`outputs/processed/`）。

```sh
python3 -m pip install -r requirements.txt -r requirements-grounding.txt
```

重新問兩次，可指定一個、多個或全部視角：

```sh
python3 -m object_grounding --data <處理資料夾> --scene FloorPlan1 --views order1 --models gemma4_12b_greedy
python3 -m object_grounding --data <處理資料夾> --scene FloorPlan1 --views order1 order3 --models gemma4_12b_greedy qwen3_5_9b_greedy
python3 -m object_grounding --data <處理資料夾> --scene FloorPlan1 --views all --models gemma4_12b_greedy
```

只問一次（物件清單與框在同一個回答）：

```sh
python3 -m object_grounding --data <處理資料夾> --scene FloorPlan1 --views all --models gemma4_12b_card_s42 --single
```

沿用既有 s04 的結果當作第一次回答，只問第二次。要查已經出現過的句子時用這種方式：

```sh
python3 -m object_grounding --data <處理資料夾> --scene FloorPlan1 --views order1 --first-answer outputs/experiments/<實驗>/FloorPlan1/04_describe/<模型>
```

| 參數 | 說明 |
|---|---|
| `--views` | 必填：`order1`、`order1 order3` 或 `all`；改名前整理的資料用 `v1`… |
| `--models` | 模型設定名稱，可多個；和 `--first-answer` 二選一 |
| `--first-answer` | s04 的模型資料夾，可多個。名稱重複時用 `名稱=資料夾` |
| `--single` | 只用於 `--models`：物件清單和框在同一次問答 |
| `--repeat N` | 問框的請求（`--single` 時是唯一的請求）問 N 次，每次種子加 1，各畫一張圖；溫度為 0 時只問一次 |
| `--name` | 加在輸出資料夾名稱後面 |
| `--think`、`--object-list` | 只用於 `--models`，意義和 s04 相同 |

沿用既有結果時，模型、溫度、種子與思考設定取自該結果的 `manifest.json`。
`--data` 要用視角名稱相同的資料：v1… 的舊結果配舊的處理資料夾。
開始前會核對照片與模型版本，不同就停止。s04 的 manifest 沒有記錄思考長度上限，因此這裡不設上限。

結束碼：`0` 完成；`1` 錯誤，或有圖片無法產生（其他圖片仍會保留）。

## 輸出

```text
outputs/grounding/<YYMMDD_HHmm>[-<名稱>]/
├── <模型或來源>_<視角>.png      結果圖片；重複詢問時為 <模型或來源>_<視角>_run<次數>.png
└── records/                      設定、提示詞、模型原始回答與用量，供查證，平常不用看
    └── <模型或來源>/<視角>/boxes[_run<次數>].json   物件清單和每個編號的框（模型原值與像素），供 grounding_check 讀取
```

- 圖上的編號 `o5` 就是物件清單的 `order1_o5`；照片下方列出每個編號的類別與描述，顏色和框相同。
- 一個編號的框不是剛好一個時，描述後面會註明數量；`no boxes` 表示模型沒有給框。

## 座標與框

- 模型給的座標只換算單位與 x、y 順序，不裁切、不調換角落，也不刪除重疊或明顯錯誤的框。超出照片的部分自然不會顯示。
- 回答不是 JSON 或缺少必要欄位時無法畫圖，該次記為失敗，不重問。

各模型寫座標的方式不同，設定在 `configs/grounding/formats.yaml`：

| 模型 | 順序 | 範圍 |
|---|---|---|
| gemma4 | [y1, x1, y2, x2] | 0～1000 |
| qwen3.5 | [x1, y1, x2, y2] | 0～1000 |

- 2026-12-11 以 FloorPlan1 order1（`view_03.png`）的冰箱、微波爐等物件確認過。新增模型時要先確認格式再加入，沒有設定的模型會報錯。
- 每個框要寫成獨立的 `{"box_2d": [...]}`。若要求「清單中的清單」，gemma4:12b 會全部回傳空清單。
- 2026-12-17 以 `--single` 和官方建議設定（`*_card_s42`）試跑 6 個場景、24 個視角：
  qwen3.5:9b 有 1 個視角（FloorPlan1 order1）把座標寫成 0～1，換算後框全落在左上角；
  兩個模型都有 1 個視角（FloorPlan202 order2）列了物件但每個框都是空清單，gemma4:12b 的思考內容裡其實有框。
  依規定這些框照原樣畫出，不修正。

## 解讀限制

- 第二次是看著第一次的文字回答，代表模型怎麼理解這句話，不能證明寫描述時看的就是這些物件。
- 框不準可能是模型的定位能力不足，不一定是描述錯。
