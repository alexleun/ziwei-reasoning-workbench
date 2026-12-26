# 快速開始（公眾 clone 版）

本專案係一個 **紫微斗數 Agent Skill + Clean-room KB 平台**。以下步驟假設你已經合法 clone 本 repo，並使用 Python 3。

## 1. 安裝依賴

```bash
pip install -r requirements.txt
```

`requirements.txt` 目前只需要 `lunar_python` 與 `PyYAML`。

## 2. 驗證 clean-room KB

```bash
python3 -m scripts.kb.agent_tools validate
python3 -m scripts.kb.clauses validate
python3 -m scripts.kb.compile_classical_rules --check
python3 -m scripts.kb.compile_quanshu_claim_rules --check
python3 -m scripts.kb.compile_quanshu_refined_rules --check
python3 -m unittest discover -s tests -q
```

預期 `validate` 會顯示目前 **929 entries／2,555 claims／449 assertions／4,066 rules／190 clauses**，全部新內容仍然係 draft。`validate` 亦會顯示 `knowledge_layer_scope_coverage.temporal_layers`、`broad_rule_ambiguity` 同 `rule_audit`。

## 3. 第一次排盤

```bash
python3 -m scripts.kb.agent_tools chart.cast --input-json '{
  "birth": {"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"洛陽"},
  "query": {"year": 2027, "month": 6}
}'
```

之後可用 `chart.state`、`chart.transform`、`chart.diff` 檢查指定層級及盤別差異。出生時間只有時辰地支時，請用 `time_branch` 並明確標示 early/late zi 與 DST 不確定性。

流月 layer 的 `solar_date_range` 以 `basis="lunar_month"` 表示；流日層有 lunar-day `solar_date_range`（`basis="lunar_day"`、`start==end`、`day_count=1`）；流時層有 `time_range`（`start`/`end` HH:MM、`branch`、`basis="shichen_table"`）。只給 `hour_branch=子` 時會列 `早子`／`夜子` candidates 而不猜測。用 `query` 加 `day` / `hour` 可以 cast 到 daily / hourly 層。

## 4. 查詢 KB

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

## 5. 用 Agent Skill

1. 先讓 Agent 閱讀 `.opencode/skills/ziwei-reasoning-workbench/SKILL.md`。
2. 所有盤面事實用 `scripts.kb.agent_tools` deterministic tools 取得。
3. source premises 要引用現有 `[entry_id/claim_id]`、`[rule_id]` 或 `[clause_id]`，保留 `review_status`（大多為 draft）。
4. 推斷要提出至少兩個競爭 hypothesis，列支持、反證、falsifier、unknowns；不可宣稱 accuracy、命中率或 fixed destiny。引用 broad QUANSHU rule 前先看 `disambiguation`；high／medium ambiguity 規則要先核對 exact quote，優先使用 refined／assertion／METHOD 規則。High-ambiguity broad rules 係 `background_only`：引用時要有 `semantic_review` 加 `broad_rule_acknowledgement` 或 `acknowledges_broad_ambiguity=true`，而且唔可以齋靠 background-only premise 做 inference／supporting evidence。
5. 最後用 `evidence.validate` 檢查 structured output；如使用 session，重點係：
   - `session.call` 執行 `evidence.validate`；
   - `session.record` 的 `final_analysis` 必須帶 `validated_output_ref` 指向該 validation receipt；
   - `session.verify`／`session.replay` 可檢查 transcript 完整性及重播一致性。

## 6. 匯入自己嘅合法來源（BYO）

本 repo **唔包含完整 corpus**。如你有公有領域、原創或已獲授權的資料，依 [`AGENT_ONBOARDING.md`](AGENT_ONBOARDING.md) 準備 JSON，然後執行：

```bash
python3 -m scripts.kb.import_source --input-file your_source.json
python3 -m scripts.kb.index build
python3 -m scripts.kb.agent_tools validate
```

匯入時必須 `rights_confirmed: true` 及非空 `license`；請保留來源 attribution，唔好匯入無權使用的版權書或現代註解。

## 7. 公開使用注意

- 目前 repo 預設為 private／local-first；真正公開發佈及 visibility 變更由 owner 決定。
- 所有公有領域古籍、METHOD 筆記、clauses、rules、assertions 仍為 draft；machine validation 只檢查結構、citation 與 provenance，不驗證語意蘊含。
- 出生資料、個人事件、健康資料及 session transcript 屬敏感資料；避免 commit 到 git，分享前先移除可識別資料。
- 本工具只作研究、學習及自我反思；不構成醫療、法律、財務、感情或其他專業建議。
