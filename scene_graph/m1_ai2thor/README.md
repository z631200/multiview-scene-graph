# m1_ai2thor：產生 AI2-THOR 場景資料

這個模組只負責拍攝，和其他模組互不引用。後面的模組只讀取 `scenes/` 裡的檔案。

拍攝有兩種方式，拍攝方法和輸出檔案相同（格式 capture-v3）：

| 方式 | 檔案 | 適用情況 |
|---|---|---|
| 本機 | `capture_local.py` | 電腦有 NVIDIA GPU，且已安裝 AI2-THOR；可一次拍攝多個場景，直接寫入 `scenes/` |
| Colab | `AI2_THOR_Scene_Capture.ipynb` | 本機無法執行模擬器時使用；下載 ZIP 後，手動解壓縮到 `scenes/` |

## 本機拍攝

### 安裝

```sh
python3 -m pip install -r requirements-capture.txt
```

第一次執行時，AI2-THOR 會自動下載模擬器（約數百 MB），存放在 `~/.ai2thor/`。

### 執行

從專案根目錄執行：

```sh
# 一個場景，預設拍 4 張 1600 × 1600 的照片
python3 -m scene_graph.m1_ai2thor.capture_local --scenes FloorPlan1
# 多個場景依序拍攝，每個場景建立一個新資料夾
python3 -m scene_graph.m1_ai2thor.capture_local --scenes FloorPlan1 FloorPlan201 FloorPlan301
# 3 個視角、800 × 800、鏡頭向下 15 度
python3 -m scene_graph.m1_ai2thor.capture_local --scenes FloorPlan1 --num-views 3 --image-size 800 --horizon 15
```

| 參數 | 說明 |
|---|---|
| `--scenes` | 必填，場景名稱，可給多個 |
| `--num-views` | `3` 或 `4`（預設 4） |
| `--image-size` | 正方形圖片的邊長：`400`、`600`、`800`、`1600`（預設 1600） |
| `--horizon` | 鏡頭俯仰角，-30～60 度；正值向下（預設 0） |
| `--display` | X11 畫面，例如 `:1`；預設使用環境變數 `DISPLAY` |
| `--headless` | 改用 CloudRendering（Vulkan、不開視窗），和 Colab 相同；第一次使用會下載另一個模擬器版本 |
| `--gpu-device` | `--headless` 使用的 GPU 編號（預設 0） |
| `--timeout` | 模擬器啟動與動作的逾時秒數（預設 300） |
| `--scenes-root` | 輸出位置（預設本資料夾的 `scenes/`），測試時可指定其他資料夾 |

結束碼：`0` 全部場景完成；`1` 參數錯誤或有場景失敗，其他場景的結果仍會保留。

### 繪圖方式

- **預設是 X11 視窗模式。** 模擬器會在桌面開一個視窗，用 GPU 的 OpenGL 繪圖。圖片尺寸不受螢幕解析度限制。
- **`--headless`** 和 Colab 一樣使用 CloudRendering。需要 NVIDIA 的 Vulkan 驅動（`vulkaninfo --summary` 應列出 GPU）。
- **CPU 軟體繪圖會被拒絕。** 和 notebook 一樣，模擬器若用 llvmpipe 等 CPU 繪圖，程式會停止。
- **物理模擬會暫停。** 模擬器啟動後，notebook 與本機程式都會執行 `PausePhysicsAutoSim`，物件在拍攝期間不會移動。
  FloorPlan8 的地板物件在約 0.5 秒後就開始下墜，帶著上面的物品一起掉落，之後的傳送都會失敗（2026-12-17 確認）。

兩種模式使用不同的模擬器執行檔。2026-12-17 以 FloorPlan1 和 Colab 樣本（`samples/FloorPlan1/`）比對：

- 相機位置、朝向、可見物件和 s02 的視角順序都相同。
- 照片和遮罩邊緣有少量像素不同：RGB 平均差約 1.3/255，遮罩像素數差異在 1% 以內。

### 輸出

```text
scenes/<場景>/<YYMMDD_HHmm>-<場景>-<N>views-<解析度>/
```

- **資料夾名稱**：和 Colab 的 ZIP 同樣的規則，時間為台灣時間，同名時加 `_02`、`_03`。
- **檔案**：和 Colab ZIP 的內容相同，另外加一個 `capture_local.json`，記錄繪圖模式、GPU、模擬器版本與拍攝參數。
- **寫入過程**：檔案先寫到 `<資料夾>.partial/`，全部完成並檢查後才改成正式名稱，後面的模組不會讀到不完整的資料。
- **拍攝失敗**：`.partial` 資料夾會保留並顯示位置，但會刪掉其中的 `views.json`，因此 m2 不會把它當成場景。確認後自行刪除。

### 獨立性

- `capture_local.py` 不引用 `scene_graph` 的其他程式，其他模組也不引用它，測試會檢查。
- 本機與 Colab 共用相同的原始檔案規格。修改拍攝方法時兩邊要一起改，測試會比較兩者的檔案清單與 JSON。

## Colab 拍攝

1. 在 Google Colab 開啟 [AI2_THOR_Scene_Capture.ipynb](AI2_THOR_Scene_Capture.ipynb)。
2. 執行階段選 GPU。在「Workspace」格設定 `SCENE`（例如 `FloorPlan1`）、`NUM_VIEWS`（3 或 4）與 `IMAGE_SIZE`（正方形圖片的邊長），
   再依序執行全部儲存格。一次拍攝一個場景。
3. 執行「下載結果」格取得 ZIP。Colab 輸出資料夾與 ZIP 共用名稱 `YYMMDD_HHmm-場景名稱-視角數views-解析度`。
   例如 `261217_1430-FloorPlan1-4views-1600.zip` 表示台灣時間 2026 年 12 月 17 日 14:30 建立的拍攝批次，
   包含 4 個 1600 × 1600 的一般視角，俯視圖不計入視角數。
4. 在 `scenes/<場景>/` 下建立與 ZIP 同名的資料夾（去掉 `.zip`），把 ZIP 內的檔案直接解壓縮到裡面。

時間取自「Workspace」建立資料夾的當下。若同一個 Colab 輸出目錄已有同名資料夾或 ZIP，會在時間後加上
`_02`、`_03` 等流水號，例如 `261217_1430_02-FloorPlan1-4views-1600.zip`。

## 資料夾內容

```text
scenes/
└── FloorPlan1/
    └── 261217_1430-FloorPlan1-4views-1600/
        ├── views.json              相機、尺寸與檔案清單（格式 capture-v3）
        ├── reachable_positions.json   可達位置
        ├── instance_segmentation_v01.png …   原始實例分割圖
        ├── view_01.png …           照片；view_00.png 是只供觀看的俯視圖
        ├── depth_01.npy …          深度圖（公尺）
        ├── instance_masks_01.npz、segmentation_mapping_01.json、metadata_01.json …
        └── capture_local.json      只有本機拍攝才有
```

`<場景>` 必須和 `views.json` 的 `scene` 相同。舊版 UTC 時間資料夾仍可直接使用，無須改名。

每個一般視角有 6 個檔案（照片、深度、遮罩、原始分割圖、遮罩索引、Metadata）。另存俯視圖、可達位置與拍攝清單。
4 視角的 ZIP 共 27 個檔案，本機另存 `capture_local.json`。每個 `metadata_*.json` 保留模擬器原生的 `visible`。
遮罩索引只記錄物件 ID、遮罩鍵和顏色。像素計數、跨視角整合、物件表、標註圖及相機位置圖由
[M2 的 s00](../../docs/module_guide.md#s00-原始觀測整理-s00_raw_objects) 產生。既有 `capture-v2` 仍可讀取。

## 規則

- `scenes/` 的檔案放入後不再修改。處理結果記錄了照片與深度圖的雜湊，改動後會拒絕使用。
- `scenes/` 不提交到 Git（每個場景約 55 MB）。FloorPlan1 的舊版範例存於
  `samples/FloorPlan1/20261105T120357_736949Z/`，可複製過來。
- 同一個場景拍攝多次時，m2 要用 `<場景>/<拍攝資料夾>` 指定其中一次。

下一步：`python3 -m scene_graph.m2_process --scenes FloorPlan1`
