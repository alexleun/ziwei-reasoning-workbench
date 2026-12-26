# 快速開始

本專案是一個結合 Agent Skill 與知識庫的紫微斗數推理平台，使用 Python 3 與本機確定性工具運作。以下步驟適用於已取得本專案的使用者。

## 安裝與驗證

```bash
pip install -r requirements.txt
python3 -m scripts.kb.index build
python3 -m scripts.kb.agent_tools validate
```

`requirements.txt` 需要 `lunar_python` 與 `PyYAML`。驗證指令會顯示目前知識庫數量、時間層覆蓋情形、規則歧義摘要與規則稽核摘要。

## 建立命盤

```bash
python3 -m scripts.kb.agent_tools chart.cast --input-json '{
  "birth": {"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"洛陽"},
  "query": {"year": 2027, "month": 6}
}'
```

之後可使用 `chart.state`、`chart.transform`、`chart.diff` 檢查指定時間層與盤別差異；使用 `chart.render` 產生 SVG。

時間層資料：

- 流月層提供 `solar_date_range`，以農曆月為基礎，`basis` 為 `lunar_month`。
- 流日層提供農曆日對應的 `solar_date_range`，`start` 與 `end` 相同、`day_count` 為 1、`basis` 為 `lunar_day`。
- 流時層提供 `time_range`，包含 `start`、`end`（HH:MM）、`branch` 與 `basis="shichen_table"`。若僅提供 `hour_branch=子`，會列出自早子與夜子候選時段，不會自行猜測。
- 出生時間欄位可使用 `time` 或 `time_branch`；若兩者同時提供，系統會要求擇一。出生時間不確定時，請在分析輸出保留 `chart_scenarios` 與 `event_use_policy`。

## 查詢知識庫

```bash
python3 -m scripts.kb.agent_tools knowledge.search --input-json '{
  "kind": "clause", "work": "QUANSHU", "star": "紫微", "limit": 5
}'

python3 -m scripts.kb.agent_tools knowledge.search --input-json '{
  "kind": "rule", "work": "METHOD", "query": "紫府", "limit": 5
}'

python3 -m scripts.kb.agent_tools knowledge.get --input-json '{
  "kind": "clause", "id": "CL-QUANSHU-V1-010-01"
}'
```

規則檢索可使用 `ambiguity` 篩選（`none`、`low`、`medium`、`high`）。高歧義的傳統條文規則標記為 `background_only`，引用時須先核對原文，並依工具驗證要求提供語意檢視與具體來源。

## 讓 Agent 使用本專案

1. 先閱讀 `.opencode/skills/ziwei-reasoning-workbench/SKILL.md`。
2. 所有盤面事實均透過 `scripts.kb.agent_tools` 的確定性工具取得。
3. 來源前提須引用知識庫中存在的條目、claim、規則或條文識別碼，並保留審核狀態。
4. 推理須提出至少兩個可區分的競爭假設，列明支持、反證、可證偽條件、未知與下一步查證方向。
5. 最後以 `evidence.validate` 檢查結構化輸出；使用工作階段時，先以 `session.call` 執行 `evidence.validate`，再以 `validated_output_ref` 記錄 `final_analysis`，並可用 `session.verify` 與 `session.replay` 檢查完整性與重現性。

## 匯入自有合法來源

本專案未包含完整命理知識庫。若您擁有公開領域、原創或已獲合法授權的資料，請依 [`AGENT_ONBOARDING.md`](AGENT_ONBOARDING.md) 準備 JSON，再執行：

```bash
python3 -m scripts.kb.import_source --input-file your_source.json
python3 -m scripts.kb.index build
python3 -m scripts.kb.agent_tools validate
```

匯入時必須提供 `rights_confirmed: true` 與非空 `license`，並保留來源標示與授權資訊。

## 使用注意

- 所有內容均為草稿，機器驗證只檢查結構、引用、來源與一致性，不驗證語意推論是否正確。
- 出生資料、個人事件、健康資料與工作階段記錄屬敏感資料，請避免提交至版本控制，分享前應移除可識別資料。
- 本專案僅供研究、學習與自我反思，不構成醫療、法律、財務、感情或其他專業建議。
