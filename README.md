# 紫微斗數推理工作台

結合 **Agent Skill** 與 **知識庫** 的紫微斗數研究與條件性推理平台。以中國易變、氣理、五行與「星象為型而上」為底層原則，透過可重現的排盤工具、來源檢索與結構化驗證，協助使用者與 Agent 整理命盤結構、提出可區分的假設、保留反證與未知，而不是提供固定宿命或預測答案。

本專案適合研究、學習與自我反思；所有內容均為草稿，不構成醫療、法律、財務、感情或其他專業建議。

## 主要內容

- **Agent Skill**：定義 Agent 如何立極、觀察全盤、查閱知識庫、建立競爭假設、列舉反證與未知，以及驗證輸出格式。
- **知識庫**：收錄公有領域《紫微斗數全書》條文、原創方法筆記、命盤結構資料、條文分解與規則層，全部保留來源與審核狀態。
- **確定性工具**：提供命盤排算與時間校正模式、時間層狀態、批次時間線、邊界掃描、變化比較、知識檢索、互動 HTML 檢視、案例練習、工作階段記錄與輸出驗證。
- **合法來源匯入**：使用者可匯入自己擁有權利的公開領域、原創或已授權資料，擴充個人知識庫。

目前知識庫收錄 929 筆條目、2,555 筆來源主張、449 筆斷言、4,066 條規則及 190 條條文；所有內容均為草稿，尚未經人類專家審核。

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

完整步驟與非互動指令方式請見 [`docs/QUICKSTART.md`](docs/QUICKSTART.md)；可複製的 JSON 速查表見 [`SKILL.md`](.opencode/skills/ziwei-reasoning-workbench/SKILL.md)。

## 文件

- [`docs/FOUNDATIONS.md`](docs/FOUNDATIONS.md)：底層原則與推理邊界
- [`docs/QUICKSTART.md`](docs/QUICKSTART.md)：安裝、排盤、知識庫查詢與匯入來源
- [`docs/AGENT_ONBOARDING.md`](docs/AGENT_ONBOARDING.md)：Agent 使用與來源匯入指引
- [`docs/TOOL_CONTRACT.md`](docs/TOOL_CONTRACT.md)：工具介面與欄位說明
- [`docs/SAFETY.md`](docs/SAFETY.md)：安全與使用範圍
- [`docs/PRIVACY.md`](docs/PRIVACY.md)：個人資料與本機記錄
- [`docs/kb/README.md`](docs/kb/README.md)：知識庫結構與內容說明
- [`.opencode/skills/ziwei-reasoning-workbench/SKILL.md`](.opencode/skills/ziwei-reasoning-workbench/SKILL.md)：Agent Skill

## 原則與限制

- 紫微斗數以易變、氣理、五行與星象為型詮釋，不是高精度科學、不是自然科學，也不是宿命論。
- 所有推理只描述條件性方向、可能變化、條件與時間窗口，並須列明反證、可證偽條件與未知。
- 本專案不設人類專家審核，所有內容維持草稿狀態，不宣稱專家驗證、準確率、命中率或學習權重。
- 出生資料、個人事件與工作階段記錄屬敏感資料，預設在本機處理，不應提交至版本控制。

## 來源與授權

本專案程式碼以 MIT License 發布，詳見 [`LICENSE`](LICENSE)。知識庫來源、公開領域資料與匯入責任請見 [`NOTICE.md`](NOTICE.md) 及 [`docs/kb/README.md`](docs/kb/README.md)。
