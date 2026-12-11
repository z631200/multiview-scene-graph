# 設定檔

從專案根目錄執行。設定鍵名對應 CLI 的底線名稱；明確的 CLI 參數優先。

## 新流程（`scene_graph/`）

| 位置 | 內容 | 使用方式 |
|---|---|---|
| `processing/` | 特殊物件規則：`default`、`legacy` | `m2_process --rules <名稱>` |
| `models/`、`models/s04_settings/` | 模型設定，檔名就是設定名稱，不可重複 | `--models <名稱> …` |
| `experiments/s04_model_compare.yaml` | 整個實驗的設定：階段、模型清單 | `scene_graph.run --config <檔案>` |
| `object_lists/` | 模型可用的物件類型 | `--object-list <名稱>` |
| `stages/s06_score.yaml` | 評分門檻與同義詞 | s06 自動讀取 |
| `grounding/formats.yaml` | 物件定位測試：各模型寫框的座標格式 | `object_grounding` 自動讀取 |
| `scene_sets/<名稱>.yaml` | 場景清單（`scenes: [...]`），需要時自行建立 | `--scenes <名稱>` |

```sh
python3 -m scene_graph.m2_process --scenes FloorPlan1 --rules default
python3 -m scene_graph.run --config configs/experiments/s04_model_compare.yaml --data <處理資料夾>
```

- 模型設定的 `think: "on"`、`"off"` 或 `"auto"` 優先於 `--think`。
- 每個實驗和處理資料夾都會保存設定內容。已經用過的設定檔不要修改，另存新檔。
- 詳細說明見[模組操作指南](../docs/module_guide.md)。

## 舊流程

```sh
python3 -m scene_capture.local --config configs/capture.yaml --scene FloorPlan1 --headless
python3 -m gt.visible --config configs/gt.yaml --scene-dir <capture/basic> --gt-id gt_example
python3 -m gt.full --config configs/gt.yaml --scene-dir <capture/basic> --gt-id gt_example
python3 -m reasoning --config configs/experiments/baseline.yaml --scene-dir <capture/basic>
```

使用 YAML mapping 需安裝根目錄 requirements.txt。未指定 --config 時，各 CLI 使用原有預設值。
每次結果保存實際參數快照；相同 experiment ID 下的不同場景需要使用相同共用設定。
基於 Windows／Linux 都能讀取的 JSON 形式寫入 .yaml 快照，為合法 YAML 1.2。
