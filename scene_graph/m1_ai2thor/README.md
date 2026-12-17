# m1_ai2thor：產生 AI2-THOR 場景資料

這個模組只負責拍攝，沒有 Python 程式，也不依賴其他模組。後面的模組只讀取 `scenes/` 裡的檔案。

## 拍攝與下載

1. 在 Google Colab 開啟 [AI2_THOR_Scene_Capture.ipynb](AI2_THOR_Scene_Capture.ipynb)。
2. 執行階段選 GPU。在「Workspace」格設定 `SCENE`（例如 `FloorPlan1`）、`NUM_VIEWS`（3 或 4）與 `IMAGE_SIZE`（正方形圖片的邊長），
   再依序執行全部儲存格。一次拍攝一個場景。
3. 執行「下載結果」格取得 ZIP。Colab 輸出資料夾與 ZIP 共用名稱 `YYMMDD_HHmm-場景名稱-視角數views-解析度`。
   例如 `261217_1430-FloorPlan1-4views-1600.zip` 表示台灣時間 2026 年 12 月 17 日 14:30 建立的拍攝批次，
   包含 4 個 1600 × 1600 的一般視角，俯視圖不計入視角數。
4. 在 `scenes/<場景>/` 下建立與 ZIP 同名的資料夾（去掉 `.zip`），把 ZIP 內的檔案直接解壓縮到裡面。

時間取自「Workspace」建立資料夾的當下。若同一個 Colab 輸出目錄已有同名資料夾或 ZIP，會在時間後加上
`_02`、`_03` 等流水號，例如 `261217_1430_02-FloorPlan1-4views-1600.zip`。

```text
scenes/
└── FloorPlan1/
    └── 261217_1430-FloorPlan1-4views-1600/
        ├── views.json              相機、尺寸與檔案清單（格式 capture-v2）
        ├── objects.json            模擬器的物件資料
        ├── view_01.png …           照片
        ├── depth_01.npy …          深度圖（公尺）
        └── instance_masks_01.npz、segmentation_mapping_01.json、metadata_01.json …
```

`<場景>` 必須和 `views.json` 的 `scene` 相同。舊版 UTC 時間資料夾仍可直接使用，無須改名。

## 規則

- `scenes/` 的檔案放入後不再修改。處理結果記錄了照片與深度圖的雜湊，改動後會拒絕使用。
- `scenes/` 不提交到 Git（每個場景約 55 MB）。FloorPlan1 的相同檔案另存於
  `samples/FloorPlan1/20261105T120357_736949Z/`，可複製過來。

下一步：`python3 -m scene_graph.m2_process --scenes FloorPlan1`
