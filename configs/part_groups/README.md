# 部件分組清單

> **暫時清單（2026-12-18）**：這些清單由目前的分組規則自動產生，全部仍是 `status: candidate`，
> 還沒有任何一組確認過，s01 也尚未套用。規則還要修改（見
> [模組操作指南的「待處理的問題」](../../docs/module_guide.md#部件分組暫時清單s01-尚未套用)），
> 改好後會另存新清單取代這些檔案，不在原檔上修改。

產生與畫圖的方法見[模組操作指南](../../docs/module_guide.md#部件分組暫時清單s01-尚未套用)。

| 清單 | 場景 | 門檻 | 部件組（inside / stove / adjacent） | 單獨部件 | 分組圖 |
|---|---|---|---|---|---|
| `candidates_floorplan1_10.yaml` | 廚房 FloorPlan1～10，缺 8 | 0.12 m | 5 / 9 / 33 | 23 | `outputs/part_groups/261217_1606` |
| `candidates_floorplan8.yaml` | 廚房 FloorPlan8 | 0.12 m | 0 / 1 / 6 | 2 | `outputs/part_groups/261217_1624` |
| `candidates_floorplan11_20.yaml` | 廚房 FloorPlan11～20 | 0.12 m | 3 / 10 / 47 | 27 | `outputs/part_groups/261217_1656` |
| `candidates_floorplan21_30.yaml` | 廚房 FloorPlan21～30 | 0.12 m | 4 / 10 / 37 | 23 | `outputs/part_groups/261217_1701` |
| `candidates_floorplan201_210.yaml` | 客廳 FloorPlan201～210 | 0.12 m | 19 / 0 / 1 | 5 | `outputs/part_groups/261217_1753` |
| `candidates_floorplan211_220.yaml` | 客廳 FloorPlan211～220 | 0.12 m | 25 / 0 / 1 | 4 | `outputs/part_groups/261217_2104` |
| `candidates_floorplan221_230.yaml` | 客廳 FloorPlan221～230 | 0.12 m | 15 / 0 / 9 | 6 | `outputs/part_groups/261217_2107` |
| `candidates_floorplan301_310.yaml` | 臥室 FloorPlan301～310 | 0.12 m | 18 / 0 / 3 | 6 | `outputs/part_groups/261217_2126` |
| `candidates_floorplan311_320.yaml` | 臥室 FloorPlan311～320 | 0.12 m | 19 / 0 / 1 | 1 | `outputs/part_groups/261217_2144` |
| `candidates_floorplan321_330.yaml` | 臥室 FloorPlan321～330 | 0.12 m | 27 / 0 / 5 | 7 | `outputs/part_groups/261217_2152` |
| `candidates_ai2thor.yaml` | FloorPlan1、2、201、202、301、302 | 0.10 m | 9 / 2 / 9 | 12 | 不再使用 |

- 以上共涵蓋廚房 FloorPlan1～30、客廳 FloorPlan201～230、臥室 FloorPlan301～330，每個場景只在一份 `candidates_floorplan*` 清單中出現。
- `candidates_ai2thor.yaml` 是最早的試作清單。它的 6 個場景在 0.10 m 與 0.12 m 下分組相同，
  也都已包含在上面的批次清單中，請改用批次清單。
- 分組圖在 `outputs/` 下，不進版本控制，只存在產生它的電腦上；其他電腦用 `part_groups draw` 重畫。
