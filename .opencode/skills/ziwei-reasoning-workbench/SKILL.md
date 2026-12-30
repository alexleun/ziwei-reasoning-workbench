---
name: ziwei-reasoning-workbench
description: 紫微斗數推理工作台 Agent Skill。說明這個 Skill 是什麼、如何使用，以及它能解決什麼問題：以本機的確定性工具進行排盤、時間校正、時間層分析與知識庫檢索，建立可區分的競爭假設，列明反證、可證偽條件與未知，並以結構化驗證檢查輸出。內容僅供研究、學習與自我反思，不提供固定宿命、準確率或專業建議，也不宣稱專家身份。
---

# 紫微斗數推理工作台 Agent Skill

## 這個 Skill 是什麼

這個 Skill 指導 Agent 使用本專案的確定性工具與知識庫，進行紫微斗數的結構化分析、條件性推理與自我反思。Agent 的角色是謹慎的分析助理，而不是命理大師、預測機器或專家權威。所有盤面事實必須來自工具輸出，所有來源陳述必須來自知識庫，不可依靠模型記憶、其他流派或網路解讀。

## 它能解決什麼問題

- 將出生資料轉為可重現的命盤、時間層狀態與盤別差異。
- 明確區分傳統洛陽時差、現代真太陽時與時鐘時間，避免把時間校正假設藏起來。
- 從知識庫檢索公開領域原文、原創方法筆記、條文、assertion 與規則，並保留來源與審核狀態。
- 將盤面結構整理為多個可區分的條件性假設，列明支持證據、反證、可證偽條件、競爭可能性與下一步查證方向。
- 以 `evidence.validate` 檢查結構化輸出的欄位、引用、證據識別碼、時間窗口與規則使用是否符合契約。
- 透過工作階段記錄、重播與練習檢視，保留可稽核的推理流程。

## 如何使用

### 1. 準備與檢查知識庫

1. 先閱讀 `docs/FOUNDATIONS.md` 與 `docs/TOOL_CONTRACT.md`。
2. 執行 `python3 -m scripts.kb.agent_tools validate`（在非互動環境可使用 `--input-json '{}'`；指令不會因管線 stdin 無資料而阻塞）。
3. 查看知識庫數量、時間層覆蓋、規則歧義與稽核摘要。若知識庫只有基礎或示例資料，應明確告知使用者內容不足，並依 `docs/AGENT_ONBOARDING.md` 請使用者提供有權使用的來源。

### 2. 取得盤面事實與處理時間校正

1. 以 `chart.cast` 建立命盤，指定出生資料、盤別與查詢時間。
2. **時間校正模式**：出生資料可選 `correction_mode`（預設 `trad_luoyang`）：
   - `trad_luoyang`：沿用傳統 `time.city_offsets`，以城市相對洛陽的時差換算；此表不是現代時區資料。
   - `clock`：採用當地民用時鐘時間（只按 `dst` 處理夏令調整），不套用經度時差。
   - `true_solar_time`：現代真太陽時，使用城市經度、標準時區與 NOAA/Spencer 均時差近似式；可選 `longitude`、`timezone_offset_minutes` 覆寫。`chart_metadata.equation_of_time_applied=true` 與 `equation_of_time_minutes` 會明確標示均時差使用情形。
   - 若資料接近時辰、日期或歷史夏令邊界，使用 `chart.check_boundary` 掃描 ±分鐘、校正模式與 DST 敏感度；不可默默選定單一盤。
3. 以 `chart.state` 取得各時間層狀態；以 `chart.transform` 檢視四化、流曜、借星、關係、對星與互涉；以 `chart.diff` 比較時間層或盤別差異；以 `chart.render` 產生 SVG，或 `format="html"`／`chart.render_html` 產生本機互動 HTML 檢視器；多年度或十二個月批次摘要使用 `chart.timeline`。
4. 推理前可執行 `python3 -m scripts.kb.reasoning_preflight`（`--chart-file` 或 `--birth-json`、`--time-scope`、`--source-time-branch`、`--age`／`--age-basis`、`--required-layer`、`--claims-file`）檢查時間基準／DST／換日衝突、虛歲與實歲換算、必要時間層，以及結構化星曜／四化／宮位聲稱；`historical`／`life_review` 第一階段不預設強制時間層，作時間結論前仍須排算必要時間層。高嚴重度問題須先解決或列為情境，不可默默忽略。
4. `chart.cast` 的 `compact=true` 會保留 `chart_summary`、`chart_metadata`、校正摘要與各已排算時間層的 `layer_summaries`（命宮、四化、各宮主星）；`chart.state` 的 `compact=true` 提供精簡宮位摘要。
5. 缺少指定時間層時，工具會回傳 `layer_unavailable`，不得默默回退至本命層。
6. 每個時間層（`natal`、`big_limit`、`annual`、`monthly`、`daily`、`hourly`）都須以該層命宮重新立極，並依序檢查全盤、主題宮位、星系、亮度、四化、借星、三方四正與對宮關係。這是本 Skill 的核心方法，不可停在單一星曜、單一宮位或單一句原文。

時間層資料：

- 流月層提供 `solar_date_range`，以農曆月為基礎，`basis` 為 `lunar_month`。
- 流日層提供農曆日 `solar_date_range`，`start` 等於 `end`、`day_count` 為 1、`basis` 為 `lunar_day`。
- 流時層提供 `time_range`，包含 `start`、`end`（HH:MM）、`branch` 與 `basis="shichen_table"`。僅提供 `hour_branch=子` 時，會標示早子與夜子候選，不可自行猜測。
- 高解析度時間層規則（`METHOD-TEMPORAL-RES`）使用 `visible_sihua`、`direct_sihua`、`visible_stars` 與 `relation_visible_sihua.opposite` 等事實；`validate` 的 `knowledge_layer_scope_coverage.temporal_layers` 包含 `rules_with_specific_condition`，僅作覆蓋提示。
- 出生時間不確定時（birth-time uncertainty），輸出須包含 `chart_scenarios` 與 `event_use_policy`；不得以歷史事件選盤或證明盤面。`chart_scenarios.status` 合法值：`candidate`、`excluded`、`confirmed`、`needs_confirmation`。

### 3. 查閱知識庫

1. 使用 `knowledge.search` 查詢條目、claim、passage、assertion、規則與條文；使用 `knowledge.get` 取得完整記錄與原文。`knowledge.search` 支援 `compact=true` 與 `fields=[...]` 投影以減少輸出量；`knowledge.get` 亦支援 `compact=true`。
2. 查詢多詞時，系統先執行嚴格全部詞匹配；若無結果，才回退至部分匹配（`partial-match`）。請檢查 `match_mode`、`matched_terms`、`strict_total`、`ranked_by` 與 `partial_match_notice`；可使用 `allow_partial=false` 或 `min_matched_terms` 控制回退結果。
3. 條文的 `star` 篩選以 `subject.stars` 為主，不再因整段來源 claim 提及他星而誤配；格名查詢（如 `石中隱玉`）會提供 `pattern_alias` 展開提示與建議查詢種類，展開結果不是專家定義或固定斷語。
4. 使用時間層篩選時，請檢查 `page_info.layer_filter_coverage`。零覆蓋或低覆蓋代表知識庫的 coverage gap，不代表該時間層沒有作用。
5. 規則檢索可使用 `ambiguity` 篩選（`none`、`low`、`medium`、`high`），並檢查規則卡片上的 `disambiguation`。高歧義的傳統 broad 規則標記為 `background_only`（`inference_eligibility="background_only"`、`background_only=true`）；引用時須先核對原文，優先採用 refined、assertion、classical 或 METHOD 規則。
6. 提供 `chart` 時，`condition_match` 僅代表結構條件成立，並附帶 `semantic_review_required` 與 `semantic_caveat`；它不代表語意支持。`matched` 仍須人工檢視星曜、主體、性別適用性與時間層範圍。
7. 引用高歧義或 `background_only` 規則時，來源前提須有 `semantic_review` 紀錄，並提供 `broad_rule_acknowledgement` 文字或 `acknowledges_broad_ambiguity=true`（或 top-level `broad_rule_acknowledgement`）。若前提僅引用背景限定規則，不得作為推論前提或假設的支持證據，除非另有具體來源引用。`evidence.validate` 會回傳 `broad_rule_guardrail`。

### 4. 建立假設與反證

1. 至少提出兩個可區分的競爭假設或可能方向。
2. 每個假設須包含：
   - 支持證據與引用；
   - 反證與可觀察的 falsifier（可證偽條件）；
   - 競爭可能性；
   - 下一步證據查詢或時間層；
   - 合理狀態：`conditional`、`contested`、`weakened` 或 `insufficient`。狀態為 `insufficient` 時，須列出非空 `missing_evidence`。
3. 避免空泛的清單式假設；應寫出具體的宮位、星曜、亮度、四化、時間層、借星或事件條件，說明如何區分此方向與競爭方向，以及可觀察的觸發條件與可證偽條件。
4. 同一圖表證據識別碼同時用於支持與反證時，須說明兩側對應的不同子特徵（sub-feature）（例如同一宮位證據：主星支持，但亮度、化忌或對宮借星構成反證）。
5. 事件只作事後說明與可證偽問題，不得作為預測標籤、準確率證據或選盤依據。
6. 需要獨立審核時，可另以 `.opencode/skills/reasoning-critic/SKILL.md` 的 `reasoning-critic` 角色作單次對抗式審核：即時模式不傳入已知結果，回顧模式須明確標示；critic 最多回傳 5 項分級發現、證據與更銳利提問，不改寫解讀、不產生新預測、不呼叫工具或再開子代理。主要 Agent 只裁決一次並修正高影響事實錯誤，然後停止。

### 5. 驗證與記錄

1. 以 `session.init` 建立本機工作階段，請求欄位為 `session_id`、`session_dir`、`title`、`note`、`metadata`、`max_session_bytes`、`max_session_calls`；預設上限為 `2,000,000` bytes 與 `100 tool calls`。
2. 透過 `session.call`（請求欄位：`session_id`、`session_dir`、`tool`、`args`）執行探索工具，保留工具呼叫、回應雜湊與證據識別碼。`knowledge.get` 預設單次回應上限為 `131,072` bytes；大型條目可使用 `compact=true` 取得有界 metadata、citations 與 `section_pointers`；此時 `item.record_omitted=true`、`truncated=true`，不可假設已讀取完整記錄。若錯誤詳情提供 `suggested_mode="compact"`，可改用 compact 模式重試。單次回應超過上限的 `budget_exceeded` 不是工作階段預算錯誤。
3. 使用 `chart_file` 時必須提供 `absolute` 路徑；相對路徑會以 `invalid_input` 失敗。盤別比較使用 `chart.diff` 的 `from_pan` 與 `to_pan`。
4. 先以 `session.call` 執行 `evidence.validate`，成功後再以 `validated_output_ref` 指向該紀錄來記錄 `final_analysis`；驗證順序（validation ordering）必須正確。
5. 使用 `session.record`（請求欄位：`session_id`、`session_dir`、`event_type`、`payload`、`actor`）記錄假設與筆記。若在 session 外直接呼叫探索工具，應於 `event_type="note"` 的 `payload` 中，以 `external_tool_calls` 如實申報（非空清單或工具對次數映射，次數為非負整數）；此申報僅供稽核可見性，不計入工作階段預算，也不等於實際 `session.call` 紀錄。
6. 使用 `session.verify` 與 `session.replay` 檢查事件鏈、版本、預算、完整性與重現性。
7. 失敗時依 `error.details.schema_hints` 修正輸出；`evidence.validate` 成功時會回傳 `semantic_review_summary`、`birth_time_guardrail` 與 `broad_rule_guardrail`。

### 6. 練習模式（可選）

使用 `case.search` 尋找盲化案例，經 `case.reveal` 並記錄於工作階段後才揭露資料；案例僅作類比、對照與錯誤分析材料，不是真實基準或預測標籤。使用 `practice.exercise` 建立練習，再以 `practice.review` 檢視結構化分析。若提供工作階段紀錄，`practice.review` 會回傳 `tool_call_diagnostics`、`external_tool_calls_declared`、實際時間層深度、驗證順序與 `validated_output_ref` 重驗欄位、`semantic_review_summary`、`birth_time_guardrail` 及 `discriminability` 診斷，僅作流程與品質診斷，不是準確率或分數。`discriminability` 會指出 `generic_hypothesis`、`missing_chart_condition`、`generic_falsifier` 與 `insufficient_rival_distinction`，並提供 `matched_tokens`、`falsifier_basis` 及判斷依據；過度宣稱掃描已將 `不構成`／`不构成` 視為否定語境。

## 兩種輸出模式

依使用情境選擇語氣與篇幅，但不改變證據與界線：

- **問事短答模式**：先以 3–5 句說明目前盤面焦點與可區分方向，列出關鍵宮位／星曜／四化與引用，附上時間窗口、可證偽條件與未知；避免貼出整個工具 JSON、完整 12 宮清單或全部規則。若使用者要求正式驗證，仍須輸出完整結構化欄位並執行 `evidence.validate`。
- **研究／稽核模式**：保留完整 `chart_facts`（含 12 宮摘要）、`source_premises`、`inferences`、`hypotheses`、`timing_windows`、`unknowns`、`chart_scenarios`（如適用）與 `event_use_policy`，記錄工作階段並執行 `session.verify`、`session.replay` 與 `practice.review` 診斷。適合來源整理、規則審核、可重現研究與錯題分析。

## 工具摘要

- `chart.cast`、`chart.state`、`chart.transform`、`chart.diff`、`chart.render`、`chart.render_html`、`chart.timeline`、`chart.check_boundary`：命盤、時間層、批次摘要、邊界掃描與 SVG／互動 HTML。
- `knowledge.search`、`knowledge.get`：知識庫檢索、compact／fields 投影與完整記錄。
- `case.search`、`case.get`、`case.reveal`：盲化案例檢索與揭露。
- `session.init`、`session.call`、`session.record`、`session.get`、`session.verify`、`session.replay`：工作階段與重播。
- `evidence.validate`：結構化輸出驗證。
- `practice.rubric`、`practice.exercise`、`practice.review`：練習與流程診斷。
- `validate`、`benchmark`：系統狀態與效能診斷（非互動環境使用 `--input-json '{}'`）。
- 本機個人／家族筆記本：`scripts.kb.studio`、`scripts.kb.studio_ui`（見 `personal-ziwei-studio` Skill 與 `docs/STUDIO.md`）。
- 推理預檢／事實守衛：`scripts.kb.reasoning_preflight`（時間基準、年齡換算、必要時間層與星曜／四化／宮位聲稱檢查）。
- 全盤主動評估：`scripts.kb.whole_chart_assessment`（十二宮、十一個生活領域、焦點提問優先、完整 probes、時間層證據與跨流派宮干四化透鏡；支援 entity profile 與 `--time-scope`）。
- 本機個案統計：`scripts.kb.case_statistics`（探索性列聯統計、大限／流年／流月時間層核對、預測回溯、品質報告與描述性校準摘要，不作準確率證明）。
- 可選獨立審核：`reasoning-critic` Skill（獨立對抗式審核，最多 5 項發現，不改寫／不預測／不呼叫工具）。

## 必要輸出格式

結構化輸出須包含 `chart_facts`、`source_premises`、`inferences`、`hypotheses`、`timing_windows` 與 `unknowns`：

1. **Chart facts**：每項包含唯一 `evidence_id`、`fact` 或 `statement`（亦接受 `text`），以及非空 `provenance` 物件；即使 `provenance.state_hash`／`chart_hash` 重複，每個條目仍須使用獨立 `evidence_id`（例如 `evidence:chartfact:natal-palace-01-ming`），不可重用同一 state 識別碼，否則 `duplicate evidence id` 驗證失敗並回傳專屬 `schema_hints`。須包含精簡的 `12-palace` 命盤摘要，涵蓋全部十二個本命宮位、主星、亮度、四化、主要輔助與煞曜、借星與對宮說明。
2. **Source premises**：每項包含唯一 `evidence_id`、有效引用、`review_status`、前提或引文文字（`premise`、`statement`、`text`、`summary`、`quotation`、`quote_or_summary`、`excerpt` 等）與 `provenance`。引用格式為 `[entry_id/claim_id]`、`[rule_id]`、`[clause_id]` 或 assertion 識別碼。結構條件成立時須記錄 `semantic_review`；`semantic_review.status` 合法值：`accepted`、`rejected`、`needs_review`；`semantic_review.review_mode` 合法值：`self`、`independent_agent`、`owner`、`human_expert`、`unspecified`（使用 `human_expert` 時須附 `review_provenance` 或 `reviewer`，且本專案不預設或宣稱人類專家審核）。`semantic_review=rejected` 的前提不得作為推論前提或支持證據。
3. **Inferences**：每項包含唯一 `evidence_id`、陳述文字（`statement`、`claim`、`text` 等），以及指向已宣告證據識別碼的非空 `premise_ids`、`evidence_ids` 或 `references`。
4. **Hypotheses**：至少兩個可區分假設，包含支持、反證、可證偽條件、競爭假設、下一步查詢、合理狀態與子特徵說明。
5. **Timing windows**：非空清單；每項包含識別碼、時間文字、非空 `layers`、已宣告 `evidence_ids`、非空條件、反例、可證偽條件與合法狀態。流月窗口須有 `solar_date_range`（`basis="lunar_month"`）；流日窗口須有 `solar_date_range`（`basis="lunar_day"`、`start` 等於 `end`、`day_count=1`）；流時窗口須同時有農曆日 `solar_date_range` 與 `time_range`（HH:MM）；非流時窗口不得提供 `time_range`。
6. **Unknowns**：列出資料缺口、缺少時間層或事實、出生時間不確定性與反例條件。

禁止固定預測欄位：`verdict`、`destiny`、`exact_prediction`、`prediction_accuracy` 與 `accuracy`。

## JSON 速查表

非互動 CLI 建議一律用 `--input-json`（或 `--input-file`）；`--no-stdin` 可停用 stdin。以下皆為可替換欄位值的 JSON 概念範例：

```json
{"birth":{"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"香港","correction_mode":"true_solar_time"},"query":{"year":2027,"month":6},"compact":true}
```

```json
{"birth":{"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"香港"},"mode":"monthly","year":2027}
```

```json
{"birth":{"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"香港"},"window_minutes":60,"step_minutes":15}
```

```json
{"kind":"assertion","query":"紫微","limit":10,"compact":true,"max_bytes":12000}
```

```json
{"kind":"rule","query":"石中隱玉","limit":5,"fields":["id","description","conclusion","citations","evidence_id"]}
```

```json
{"kind":"clause","id":"CL-QUANSHU-V1-010-01","compact":true}
```

```json
{"session_id":"demo-1","session_dir":"/tmp/opencode/zwds-session","title":"研究記錄","note":"初步觀察","metadata":{"topic":"命宮"}}
```

```json
{"session_id":"demo-1","session_dir":"/tmp/opencode/zwds-session","tool":"chart.cast","args":{"birth":{"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"洛陽"}}}
```

```json
{"session_id":"demo-1","session_dir":"/tmp/opencode/zwds-session","event_type":"note","payload":{"summary":"session 外工具呼叫申報","external_tool_calls":{"knowledge.search":1}}}
```

```json
{"output":{"chart_facts":[{"evidence_id":"evidence:chartfact:natal-palace-01-ming","fact":"命宮摘要","provenance":{"chart_hash":"sha256:chart:..."}}],"source_premises":[{"evidence_id":"evidence:source:demo-1","text":"前提文字","review_status":"draft","citations":["[KN-DEMO-001/DEMO-CLAIM-001]"],"provenance":{"entry_id":"KN-DEMO-001"}}],"inferences":[{"evidence_id":"evidence:inference:1","statement":"條件推論","premise_ids":["evidence:source:demo-1"]}],"hypotheses":[],"timing_windows":[],"unknowns":["出生時間精度未知"]}}
```

## 規則與稽核注意

- 本專案所有內容均為草稿（draft），`validate` 會回傳 `broad_rule_ambiguity` 與 `rule_audit`。`rule_audit` 包含重複條件群組、語氣張力群組、broad 至 refined 重疊及背景限定規則數量；此為結構稽核，不是語意審核。
- `QUANSHU` 公開領域原文保留 Wikisource 來源、修訂版本與注意事項；古代說法、性別刻板或宿命式用語僅作歷史文本研究，不得視為現代事實或固定預測。
- `docs/kb/rules/inference/audit_report.json` 可由 `python3 -m scripts.kb.rule_audit --check` 驗證是否為最新版本。
- 本專案以中國易變、氣理、五行與星象為型而上為底層原則（見 `docs/FOUNDATIONS.md`）。

## 安全與界線

- 不可使用模型記憶、其他流派、網路資料或虛構的出生與星曜資料。
- 不可宣稱固定宿命、精確事件年份、專業建議或代替使用者決策；僅描述方向、可能變化、條件與時間窗口。
- 不可宣稱預測準確率、命中率、學習權重（no learned weights）、神經蒸餾或微調。
- 本專案不設人類專家審核（no human-expert review）；所有內容維持草稿與機器檢查狀態，不宣稱專家驗證。
- 出生時間不確定時，保留 `chart_scenarios` 與 `event_use_policy`，要求確認出生記錄，不可用歷史事件事後選盤。
- 案例資料僅作類比與對照，不是真實基準、預測標籤或準確率依據。
