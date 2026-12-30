# 紫微斗數推理工作台

結合 **Agent Skill** 與 **知識庫** 的紫微斗數研究與條件性推理平台。以中國易變、氣理、五行與「星象為型而上」為底層原則，透過可重現的排盤工具、來源檢索與結構化驗證，協助使用者與 Agent 整理命盤結構、提出可區分的假設、保留反證與未知，而不是提供固定宿命或預測答案。

本專案適合研究、學習與自我反思；所有內容均為草稿，不構成醫療、法律、財務、感情或其他專業建議。

## 主要內容

- **Agent Skill**：定義 Agent 如何立極、觀察全盤、查閱知識庫、建立競爭假設、列舉反證與未知，以及驗證輸出格式；另提供可選的獨立 `reasoning-critic` 審核角色（即時／回顧模式分離、最多 5 項發現、不改寫、不呼叫工具）。
- **知識庫**：收錄公有領域《紫微斗數全書》條文、原創方法筆記、命盤結構資料、條文分解與規則層，全部保留來源與審核狀態。
- **確定性工具**：提供命盤排算與時間校正模式、時間層狀態、批次時間線、邊界掃描、變化比較、知識檢索、互動 HTML 檢視、案例練習、工作階段記錄與輸出驗證；`scripts.kb.reasoning_preflight` 另提供時間基準、虛歲／實歲換算、必要時間層與星曜／四化／宮位聲稱的確定性預檢。
- **本機個人／家族筆記本**：提供本機 Studio 儲存、CLI 與 Companion UI，整理人物、盤別情境、問事紀錄、修訂、提問回覆與後續觀察；支援 `layer_hashes`、假設／反證、提問者回覆與 critic 裁決紀錄，資料只保存在 gitignored 的 `var/studio/`。
- **全盤主動評估**：掃描十二宮與十一個生活領域，產生條件性訊號、優先提問、跨流派宮干四化透鏡與非人類／實體盤功能映射；支援焦點領域排序、完整 probes、時間層證據與歷史回顧措辭。
- **本機個案統計**：以 SQLite 整理具合法來源與同意狀態的個案事件與預測紀錄，提供探索性列聯查詢、時間層（大限／流年／流月）核對、預測回溯、品質報告、校準摘要、明確同意的 Studio 匿名匯入與匯出驗證；不作準確率或機率校準證明。
- **合法來源匯入**：使用者可匯入自己擁有權利的公開領域、原創或已授權資料，擴充個人知識庫。

目前知識庫收錄 929 筆條目、2,555 筆來源主張、449 筆斷言、4,066 條規則及 239 條條文；所有內容均為草稿，尚未經人類專家審核。

## 快速開始

```bash
pip install -r requirements.txt
python3 -m scripts.kb.agent_tools validate
```

建立命盤：

```bash
python3 -m scripts.kb.agent_tools chart.cast --input-json '{
  "birth": {"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"洛陽"},
  "query": {"year": 2027, "month": 6}
}'
```

查詢知識庫：

```bash
python3 -m scripts.kb.agent_tools knowledge.search --input-json '{
  "kind": "clause", "work": "QUANSHU", "star": "紫微", "limit": 5
}'
```

完整步驟與非互動指令方式請見 [`docs/QUICKSTART.md`](docs/QUICKSTART.md)；個人／家族本機筆記本請見 [`docs/STUDIO.md`](docs/STUDIO.md)；可複製的 JSON 速查表見 [`SKILL.md`](.opencode/skills/ziwei-reasoning-workbench/SKILL.md)。

## 文件

- [`docs/FOUNDATIONS.md`](docs/FOUNDATIONS.md)：底層原則與推理邊界
- [`docs/QUICKSTART.md`](docs/QUICKSTART.md)：安裝、排盤、知識庫查詢與匯入來源
- [`docs/AGENT_ONBOARDING.md`](docs/AGENT_ONBOARDING.md)：Agent 使用與來源匯入指引
- [`docs/TOOL_CONTRACT.md`](docs/TOOL_CONTRACT.md)：工具介面與欄位說明
- [`docs/SAFETY.md`](docs/SAFETY.md)：安全與使用範圍
- [`docs/PRIVACY.md`](docs/PRIVACY.md)：個人資料與本機記錄
- [`docs/STUDIO.md`](docs/STUDIO.md)：本機個人／家族筆記本、全盤主動評估與個案統計
- [`docs/REASONING_PROTOCOL.md`](docs/REASONING_PROTOCOL.md)：推理預檢、提問者迴圈、獨立 critic 與受控案例測試流程
- [`docs/kb/README.md`](docs/kb/README.md)：知識庫結構與內容說明
- [`.opencode/skills/ziwei-reasoning-workbench/SKILL.md`](.opencode/skills/ziwei-reasoning-workbench/SKILL.md)：Agent Skill
- [`.opencode/skills/personal-ziwei-studio/SKILL.md`](.opencode/skills/personal-ziwei-studio/SKILL.md)：個人／家族本機筆記本 Skill
- [`.opencode/skills/reasoning-critic/SKILL.md`](.opencode/skills/reasoning-critic/SKILL.md)：獨立對抗式推理審核 Skill

## 原則與限制

- 紫微斗數以易變、氣理、五行與星象為型詮釋，不是高精度科學、不是自然科學，也不是宿命論。
- 所有推理只描述條件性方向、可能變化、條件與時間窗口，並須列明反證、可證偽條件與未知。
- 本專案不設人類專家審核，所有內容維持草稿狀態，不宣稱專家驗證、準確率、命中率或學習權重。
- 出生資料、個人事件與工作階段記錄屬敏感資料，預設在本機處理，不應提交至版本控制。

## 來源與授權

本專案程式碼以 MIT License 發布，詳見 [`LICENSE`](LICENSE)。知識庫來源、公開領域資料與匯入責任請見 [`NOTICE.md`](NOTICE.md) 及 [`docs/kb/README.md`](docs/kb/README.md)。
