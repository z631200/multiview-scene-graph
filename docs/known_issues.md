# 執行問題與解決方式

記錄執行流程時遇到的問題，以及原因、處理方式和目前狀態。
狀態分為：**已解決**、**已緩解**（問題仍可能出現，但已降低或能正確記錄）、**未解決**。

## 模型推理（s04 單張描述、s05 image_direct）

### 開啟思考後推理過長，答案被截斷

- **狀態：** 已緩解
- **現象：**
  - 本機三個模型開啟思考（`--think on`），使用 temperature 0.2、`num_predict` 8192。
  - gemma4:12b 有 3/4 個視角建圖失敗，qwen3.5:9b 有 2/4 個視角建圖失敗。
  - 停止原因是 `length`：推理用完輸出上限，答案沒有寫完。
- **原因：**
  - 推理中出現過度思考：反覆核對物件列表、在推理裡先打一份 JSON 草稿、多次「Wait」自我修正。
  - 以 30-gram 重複 20 次檢查，推理沒有逐字迴圈，主要是推理拉得太長。
  - 低溫配合思考模式容易讓推理越拉越長或陷入迴圈（Pipis et al., ICML 2026；Circular Reasoning, arXiv 2601.05693）。
  - 模型卡建議的取樣溫度是 1.0。Ollama 內建的預設值本來就和模型卡一致，是專案自己的設定檔把溫度壓到 0.2。
- **處理方式：** 依用途選擇以下兩種設定，設定檔放在 `configs/models/s04_settings/`。
  - **A：模型卡設定**（`<模型>_card_s42/43/44.yaml`，搭配 `--think on`）：
    - gemma4：temperature 1.0、top_p 0.95、top_k 64。
    - qwen3.5：temperature 1.0、top_p 0.95、top_k 20、min_p 0、presence_penalty 1.5、repeat_penalty 1.0。
  - **B：不思考＋貪婪**（`<模型>_greedy.yaml`，搭配 `--think off`）：temperature 0、seed 42。
  - 兩種設定的 `num_ctx` 都是 40960，`num_predict` 都是 32768，timeout 都是 1800 秒。
    - qwen3.5 模型卡建議的輸出長度是 32768。
    - 在 RTX 5070 Ti（16 GB）上，40960 的上下文仍可全部放在 GPU 執行。
- **結果：**
  - 改用 A 之後，36 次視角描述只有 1 次失敗。
  - B 沒有失敗。
- **結果位置：** 見文末〈相關實驗〉。

### 答案本身陷入迴圈

- **狀態：** 未解決，目前會記錄為建圖失敗
- **現象：**
  - gemma4:12b、A 設定、seed 42、v1 的 `describe_relations`：推理正常結束。
  - JSON 答案卻不斷重複同一筆 `"relation": "image_left_of", "object": "none"`（358 次），一直寫到 32768 個 token 的上限。
- **原因：**
  - 結構化輸出時，迴圈可能出現在答案裡，不只出現在推理裡。
  - Ollama 內建的重複上限沒有擋下這次迴圈，因為重複的單位是一整筆 JSON，比較長。
- **目前影響：**
  - 該視角會記為建圖失敗，其他視角照常輸出。
  - 這次請求跑到 32768 個 token 才停下，會浪費很多時間。
- **可能做法（尚未實作）：**
  - 串流時偵測答案中的 n-gram 重複，提早停止，並記錄新的停止原因。
  - 在提示詞中要求沒有參照物件時不要輸出該筆關係，避免出現 `"object": "none"`。

### Ollama 因重複而中止回答，已產生的內容遺失

- **狀態：** 已解決
- **現象：**
  - Ollama 0.40.21 遇到一直重複的回答時，會回傳 `token repeat limit reached` 並中止生成。
  - 非串流模式下會收到 HTTP 500；串流模式下會在串流中收到一個錯誤訊息。
  - 原本這會被當成模型連線錯誤，已產生的推理和答案都不會保存。
- **處理方式：**
  - [scene_graph/models/ollama.py](../scene_graph/models/ollama.py) 會辨識這個錯誤，記錄停止原因 `repeat_limit`，並保留已產生的內容。
  - [scene_graph/models/json_call.py](../scene_graph/models/json_call.py) 為 `repeat_limit` 加上說明文字，並和截斷一樣記為建圖失敗。
  - 測試：`tests/test_ollama_stream.py` 的 `test_repeat_limit_keeps_the_partial_reply` 和 `test_other_stream_errors_still_raise`。

### 不同 seed 的結果差異很大

- **狀態：** 已緩解
- **現象：**
  - 同一模型、同一設定，只換 seed，分數差異可以和兩組設定之間的差異一樣大。
  - 例如 gemma4:e4b 在 A 設定下，關係 F1 介於 0.133 到 0.212。
- **處理方式：**
  - 使用取樣設定時，至少跑 3 個 seed（42、43、44），報告平均值和範圍。
  - 目前只有 FloorPlan1 一個場景、四個視角，結論只能當作趨勢；需要更多場景才能下結論。

### 開啟思考的執行時間很長

- **狀態：** 已緩解（timeout 已放寬；時間成本仍在）
- **現象：**
  - qwen3.5:9b 在 A 設定下，單一請求最多推理 26,543 個 token，花了 267 秒。
  - 三個 seed 合計約 35 分鐘；B 設定每個請求最多約 22 秒。
- **處理方式：**
  - 設定檔的 timeout 放寬到 1800 秒，避免請求在推理途中逾時。
  - 需要快速迭代時使用 B 設定，比較推理效果時再跑 A 設定。

## 物件類別

### 模型輸出的類別名稱不在模擬器的物件類型裡

- **狀態：** 已解決
- **現象：** 模型自由命名類別，例如同義詞或複合名稱，評分時無法對到 AI2-THOR 的物件類型。
- **處理方式：**
  - 新增物件類型列表 `configs/object_lists/ai2thor.yaml`，共 125 類。
  - s04 和 s05 image_direct 可用 `--object-list` 控制是否提供列表；預設開啟。
  - 開啟時，輸出格式中的 `category` 只能從列表中選擇。
  - 關閉時（`--object-list off`），提示詞和舊版逐字相同。
  - 列表設定會記錄在實驗 manifest。舊實驗沒有這個欄位，視為 `off`。
  - 用 `--reuse` 沿用 s04 或 s05 時，物件列表必須相同。
  - 詳見[模組操作指南](module_guide.md#物件類型列表---object-list)。

### 類別名稱寫法不一致（例如 `counter top` 和 `countertop`）

- **狀態：** 已解決
- **處理方式：**
  - 評分時，列表名稱轉成小寫並去掉空白後，對應到模擬器中的物件類型。
  - 測試資料 `tests/scene_fixture.py` 已改成 `countertop`。

## 測試與環境

### 拍攝相關測試失敗

- **狀態：** 未解決（暫緩）
- **現象：** `test_scene_capture` 和 `test_local_capture` 共 20 個測試失敗。
- **原因：** commit `8865992` 為了支援 Vulkan GPU 修改了 Colab 拍攝程式，測試沒有跟著更新。
- **處理方式：** 尚未處理；其他測試都通過。

### Git Bash 裡的 `python3` 不是 Anaconda 的 Python

- **狀態：** 已解決（環境設定）
- **現象：** 在 Windows 的 Git Bash 中，`python3` 指向 Microsoft Store 的別名，無法執行專案。
- **處理方式：**
  - 改用 Anaconda 的 Python，例如 `/c/Users/z6312/anaconda3/python.exe -m ...`。
  - 仍然從專案根目錄以 `-m` 執行模組。

## 相關實驗

所有實驗都在 `outputs/experiments/` 底下，使用拍攝批次 `261105_2003-FloorPlan1`。
s02 沿用自 `261204_0023-full--capture-261105_2003-FloorPlan1`。

| 實驗 | 模型 | 設定 |
|---|---|---|
| `261209_1326`、`1329`、`1335` | gemma4:e4b、gemma4:12b、qwen3.5:9b | 開啟思考、temperature 0.2、`num_predict` 8192（修改前） |
| `261209_1806`、`1811`、`1828` | gemma4:e4b、gemma4:12b、qwen3.5:9b | B：不思考＋貪婪 |
| `261209_1807`、`1809`、`1810` | gemma4:e4b | A：模型卡設定，seed 42、43、44 |
| `261209_1813`、`1819`、`1824` | gemma4:12b | A：模型卡設定，seed 42、43、44 |
| `261209_1830`、`1841`、`1854` | qwen3.5:9b | A：模型卡設定，seed 42、43、44 |

- **實驗資料夾：**
  - 完整名稱是 `<時間>-s04--capture-261105_2003-FloorPlan1`。
  - 每個實驗都有 `manifest.json`（設定）、`run_summary.md`（摘要與 token 用量）和 `usage.jsonl`（每次呼叫的用量）。
- **每個視角：** `FloorPlan1/04_describe/<模型>/v1～v4/`
  - `description.json`：模型答案。
  - `graph.json`：建出的場景圖。
  - `manifest.json`：這個視角的設定與狀態。
  - `records/*.prompt.txt`、`records/*.reply.json`：提示詞，以及完整回覆（包含推理過程）。
- **評分：**
  - 位置：`outputs/standalone/s04_settings_261209/<實驗>/single_view/<模型>/`。
  - 由 s06 single_view 以路徑方式產生，真值使用 `261204_0023` 的 s03 輸出。
