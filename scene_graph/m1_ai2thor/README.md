# m1_ai2thor：產生 AI2-THOR 場景資料

這個模組只負責拍攝，沒有 Python 程式，也不依賴其他模組。後面的模組只讀取 `scenes/` 裡的檔案。

## 拍攝與下載

1. 在 Google Colab 開啟 [AI2_THOR_Scene_Capture.ipynb](AI2_THOR_Scene_Capture.ipynb)。
2. 執行階段選 GPU。在「Workspace」格把 `SCENE` 改成要拍攝的場景（例如 `FloorPlan1`），`NUM_VIEWS` 為 4，
   再依序執行全部儲存格。一次拍攝一個場景。
3. 最後一格會下載 ZIP。檔名含拍攝時間（UTC）。
4. 建立資料夾 `scenes/<場景>/<拍攝時間>/`，把 ZIP 內的檔案直接解壓縮到裡面。

```text
scenes/
└── FloorPlan1/
    └── 20261105T120357_736949Z/
        ├── views.json              相機、尺寸與檔案清單（格式 capture-v2）
        ├── objects.json            模擬器的物件資料
        ├── view_01.png …           照片
        ├── depth_01.npy …          深度圖（公尺）
        └── instance_masks_01.npz、segmentation_mapping_01.json、metadata_01.json …
```

`<場景>` 必須和 `views.json` 的 `scene` 相同。`<拍攝時間>` 可自訂，只用來區分同一場景的多次拍攝。

## 規則

- `scenes/` 的檔案放入後不再修改。處理結果記錄了照片與深度圖的雜湊，改動後會拒絕使用。
- `scenes/` 不提交到 Git（每個場景約 55 MB）。FloorPlan1 的相同檔案另存於
  `old_data/scenes/sample/FloorPlan1/20261105T120357_736949Z/basic/`，可複製過來。
- notebook 維持原始檔，不修改內容。

下一步：`python3 -m scene_graph.m2_process --scenes FloorPlan1`
