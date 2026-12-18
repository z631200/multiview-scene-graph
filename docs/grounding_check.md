# 框的真值檢查（grounding_check）

[物件定位測試](object_grounding.md)只把模型的框畫在照片上，不讀真值。這個檢查讀它的輸出，和同一張照片的真值遮罩比較，
算出模型的框有多準。它只讀檔案，不修正框，也不改物件定位測試的輸出；`scene_graph` 和 `object_grounding` 都不引用它。

## 執行

```sh
python3 -m grounding_check outputs/grounding/<時間>-<名稱> [更多資料夾] [--name <名稱>]
```

每個資料夾的 `records/manifest.json` 記錄了處理資料夾與場景，檢查會用同一份 m2 資料。
框的檔案（`boxes*.json`）的照片和該資料的照片不同時停止。

結束碼：`0` 完成；`1` 錯誤。

## 比較方式

真值是 m2 `01_special_objects` 的遮罩（部件已併入主物件）。每個物件只看模型自己寫的類別和框：

| 欄位 | 意義 |
|---|---|
| `truth_type` | 類別經 s06 同義詞表（`configs/stages/s06_score.yaml`）對到的真值類型；該視角沒有這類物件時為空 |
| `boxes`、`valid_boxes` | 框的數量；有效是 x1 < x2、y1 < y2，且和照片有重疊 |
| `best_iou` | 框和同類型真值物件遮罩外框的最大 IoU |
| `center_on_type` | 第一個有效框的中心落在同類型物件的遮罩上 |
| `hit` | 同一視角、同一類型內依 IoU 由高到低一對一配對，IoU ≥ 0.5 才算命中；兩個框落在同一個櫥櫃只算一次 |
| `several` | 該視角有兩個以上同類型的真值物件，只靠左／中／右分不開 |
| `stated_region`、`box_region` | 模型寫的左／中／右，以及框中心實際所在的三分之一 |

## 輸出

```text
outputs/grounding_check/<YYMMDD_HHmm>[-<名稱>]/
├── summary.md      每個模型一列，所有視角合計
├── views.csv       每個模型、場景、視角一列
├── objects.csv     每個物件一列
└── manifest.json
```

`summary.md` 的欄位：

| 欄位 | 意義 |
|---|---|
| `objects` | 物件數 |
| `exactly_one_box`、`no_valid_box` | 剛好一個框、沒有有效框的比例 |
| `checked` | 有有效框且該視角有同類型真值的物件數，以下比例以它為分母（`region_agrees` 除外） |
| `mean_best_iou`、`best_iou_hit` | 平均最大 IoU、最大 IoU ≥ 0.5 的比例 |
| `center_on_type` | 中心落在同類型遮罩上的比例 |
| `one_to_one_hit` | 一對一配對後命中的比例 |
| `several_checked`、`several_one_to_one_hit` | 同類型有多個真值物件時的物件數與一對一命中比例 |
| `region_agrees` | 有有效框的物件中，模型寫的左／中／右和框中心一致的比例 |

## 解讀限制

- 真值框是遮罩的外框。被遮住而分成兩塊的物件，外框會比看得到的部分大。
- 類別寫錯的物件不會和任何真值比較，只算進 `objects`，不算進 `checked`。
- 一對一配對只用 IoU，不看描述，因此只能說明框能不能分開同類物件，不代表描述正確。
