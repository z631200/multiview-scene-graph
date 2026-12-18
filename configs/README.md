# 設定檔

從專案根目錄執行。設定鍵名對應 CLI 的底線名稱；明確的 CLI 參數優先。

## 位置

| 位置 | 內容 | 使用方式 |
|---|---|---|
| `processing/` | 特殊物件規則：`default`、`legacy` | `m2_process --rules <名稱>` |
| `models/`、`models/s04_settings/` | 模型設定，檔名就是設定名稱，不可重複 | `--models <名稱> …` |
| `experiments/s04_model_compare.yaml` | 整個實驗的設定：階段、模型清單 | `scene_graph.run --config <檔案>` |
| `object_lists/` | 模型可用的物件類型 | `--object-list <名稱>` |
| `stages/s06_score.yaml` | 評分門檻與同義詞 | s06 自動讀取 |
| `grounding/formats.yaml` | 物件定位測試：各模型寫框的座標格式 | `object_grounding` 自動讀取 |
| `scene_sets/<名稱>.yaml` | 場景清單（`scenes: [...]`），需要時自行建立 | `--scenes <名稱>` |
| `part_groups/<名稱>.yaml` | 部件分組的候選與確認結果（以場景分類）；目前是暫時清單，見 `part_groups/README.md` | `s01_special_objects.part_groups draw --groups <檔案>` |

```sh
python3 -m scene_graph.m2_process --scenes FloorPlan1 --rules default
python3 -m scene_graph.run --config configs/experiments/s04_model_compare.yaml --data <處理資料夾>
```

- 模型設定的 `think: "on"`、`"off"` 或 `"auto"` 優先於 `--think`。
- 每個實驗和處理資料夾都會保存設定內容。已經用過的設定檔不要修改，另存新檔。
- 詳細說明見[模組操作指南](../docs/module_guide.md)。
