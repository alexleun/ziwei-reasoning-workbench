# 審核記錄目錄

本目錄保存知識庫的審核清單與雜湊綁定審核紀錄。

- `manifest.yaml`：審核目錄設定。
- `records/`：append-only 的 YAML 審核紀錄；每筆紀錄以內容雜湊對應目標條目、assertion、規則或條文。
- `clause-packet.json` 與 `clause-summary.json`：條文審核工具輸出。
- 審核紀錄由 `python3 -m scripts.kb.review_workflow` 或條文工具產生；所有紀錄只會追加，不會改寫原始來源或知識庫內容。
- 審核模式以 `review_mode=owner` 明確標示，不會自動升級為 `human_expert`，也不構成專家驗證、準確率或固定宿命證明。
- 工作階段的來源前提審核決策屬本機資料，儲存於已忽略的 `var/reviews/`，不進入版本控制。
