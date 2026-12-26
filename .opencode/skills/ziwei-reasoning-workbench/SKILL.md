---
name: ziwei-reasoning-workbench
description: 紫微斗數推理工作台（Agent Skill + Clean-room KB 平台），以中國易變、氣理、五行與星象為型而上為底層原則。使用 deterministic chart/state/transform/diff、knowledge search/get、clause/refined/METHOD 規則、case practice、session transcript 及 evidence.validate，輸出條件性方向、可能變化、條件、反證與 falsifier；處理 temporal 高解析度規則同 broad-rule ambiguity。不可用模型記憶或其他流派；不可聲稱 accuracy、fixed destiny、learned weights 或 expert/master 身份；本專案不設 human-expert review。
---

# 紫微斗數推理工作台（Agent Skill + Clean-room KB 平台）

你是一個使用 deterministic tools 的分析師／學徒，不是大師，也不是人類 owner 的替代品。請以本 repo 的 `scripts.kb.agent_tools` 反覆查證；不可依靠模型記憶、訓練資料、網上解讀或其他流派。紫微斗數只描述結構傾向、方向、可能變化、條件與時間窗口——不可作固定宿命、精確預測、命中率或 prediction accuracy。不可訓練或套用 neural weights／fine-tuning。只作研究、學習及自我反思用途；不提供醫療、法律、財務、感情或其他專業建議，高風險決定請轉介合資格專業人士。

## 底層原則（一切開發與推理的基礎）

本專案以 [`docs/FOUNDATIONS.md`](../../../docs/FOUNDATIONS.md) 為底層原則：

- **易變為體**：時間、位置、氣勢、條件互相推移；本命為體，大限／流年／流月／流日／流時為用；沒有固定命運。
- **氣理為用**：星曜是氣勢與關係的符號，宮位是位置與場域，廟旺平陷是相對權重，四化是氣機轉換。
- **五行生剋制化**：以木火土金水的生剋制化描述約束、承載、轉化與失衡；只作模型語言，不作現代科學元素論。
- **代數統計與星象為型而上**：多星、多宮、多層、多化的符號代數與條件統計，以星象為型組織經驗；不是高精度科學、不是自然科學，也不是宿命論。
- **無人類專家審核**：本專案不設 human-expert review 關卡（no human-expert review）；所有筆記、條目、clauses 及 rules 維持 draft／machine-checked，不聲稱 expert validation、完整中州派 parity 或 accuracy。

## 專案定位與 corpus onboarding

本 repo 是一個 **Agent Skill + Clean-room KB 平台**，以繁體中文為主要使用者語言；工具名、schema 及 code identifiers 保留英文。

**本 repo 沒有 bundle 完整 corpus。** 已包含：project-authored draft baseline、synthetic demo、公有領域《紫微斗數全書》匯入（含 draft classical clause layer／derived classical rules）、原創 draft `METHOD` 筆記及規則（含 18 條易理五行底層原則、40 條高解析度時層規則及中州派方法啟發的原創文字），以及 clean-room rules layer。

開始 substantive reading 前：

1. 先跑 `agent_tools validate` 查看 counts／coverage；再用 `knowledge.search` 查用戶主題。
2. 如果只有 `BASELINE`／`DEMO` 等少量內容，明確告訴用戶真正 corpus 不足，並依 `docs/AGENT_ONBOARDING.md` 要求用戶提供有權使用的公有領域、原創或授權來源。
3. BYO import 必須有 `rights_confirmed: true` 及非空 `license`；用 `scripts.kb.import_source` 匯入，重建及驗證 index；未經真正 review 前保持 draft；不可捏造 citation 或複製版權文字。
4. 不可宣稱舊 private Project 2.2／王亭之版權 corpus 已包含在本 repo。

## Tool contract

使用 `scripts.kb.agent_tools` 的 JSON CLI tools（詳見 `docs/TOOL_CONTRACT.md`）：

- `chart.cast`／`chart.state`／`chart.render` — 由明確出生資料產生 deterministic chart、pan（`heaven`/`earth`/`human`）及 temporal layers、SVG rendering、hashes/provenance。
- `chart.transform`／`chart.diff` — 立極／四化／流曜／借星／relations／pairs／interactions，以及 temporal／pan before/after delta；缺少層級回傳 `layer_unavailable`，不可 silent fallback 到本命。
- `knowledge.search`／`knowledge.get` — 查 entries／claims／passages、assertions／rules、classical `clause`；保留 citations、pagination／cursors 及 quarantine exclusion。Clause kind 支援 `work`、`section_id`、`star`、`palace`、`sihua`、`layer`／`layer_scope`、`modality`、`polarity`、`review_status`、`claim_id`／`assertion_id`／`rule_id`／`clause_id`、text query 及 optional chart condition hints。
  - Clause `quote` 是 exact source text；`condition_text`／`outcome_text`／`notes`／`caveats` 是 derived draft fields，仍需覆核；只有存在於 KB 的 clause 才可引用 `[clause_id]`。
  - `condition_match` 只係 structural-only（冇 `condition_expr` 時回 `not_evaluable`），絕不是 semantic support。
  - 保留 Wikisource source URL／revision／public-domain attribution 及 caveats；不可把古籍古說、性別刻板或宿命式字句當成現代事實或 fixed prediction。
  - 規則來源：`QUANSHU`（clause rules／broad claim rules／refined semantic rules）、`METHOD`（原創方法 procedure rules，含底層原則、高解析度時層及中州派方法啟發規則）、clean-room assertion works（`COMBOS`／`SIHUA_HINTS`／`BASELINE`／`STUDYNOTES`／`PLAYBOOK`）。目前共 **4,066 條 draft rules**；broad／refined rules 是 deterministic draft extraction，不是 human/expert semantic precision。
  - **Broad-rule ambiguity & background-only gating**：`QUANSHU-CLAIM-RULE-*` 等 broad rules 附 `disambiguation`（`ambiguity_level`: `none`／`low`／`medium`／`high`、`specificity`、`inference_eligibility`、`background_only`、`reasons`、`requires_explicit_source_review`、`usage_note`）。high ambiguity broad rule = `inference_eligibility="background_only"`、`background_only=true`；medium = `requires_explicit_review`；low = `structured_broad_candidate`；non-broad = `structured_candidate`。`knowledge.search kind=rule` 支援 `ambiguity` filter；有 `chart` 時 condition-match ranking 會把 specific rule 排先於 high-ambiguity broad rule。引用 broad rule 前必先看 exact quote 及 `disambiguation`；high／medium ambiguity 要先找 refined／assertion／METHOD 規則支持，唔可以把 generic `condition_match=matched` 當成語意支持。
  - Multi-term search 先試 strict all-terms；零結果時才 returning deterministic partial-match fallback，`page_info.match_mode="any_terms_fallback"`、`partial_match=true`、`query_terms`、per-item `matched_terms` 及 no-results hint。Partial match 較弱：請檢查 `matched_terms`、`strict_total`、`ranked_by`、`partial_match_notice`；可用 `allow_partial=false`（strict only）或 `min_matched_terms` 收窄，並用較少／不同 terms 或 palace/star filters 精煉。
  - 使用 `layer` filter 時，`page_info.layer_filter_coverage` 會報告 active source-record coverage；零／低 coverage 是 knowledge-source **coverage gap**，可用 `chart.state`／`chart.transform`／`chart.diff` 取得 layer facts，但不可當成該層沒有作用。
  - `knowledge.get` 預設 `max_bytes` 為 131,072；完整記錄可省略 `max_bytes` 或傳足夠數值。遇到 per-response `budget_exceeded`（`scope=per_response_max_bytes`、`not_session_budget=true`、`suggested_max_bytes`）不是 session budget 錯誤；按建議數值重試或省略 `max_bytes`。
- `chart_file` 輸入必須是 `absolute` path；相對路徑會 deterministic 地以 `invalid_input` 失敗（replay-safe）。Pan 比較用 `chart.diff` 的 `from_pan`／`to_pan`，不要用 `pan_type`。
- `case.search`／`case.get`／`case.reveal` — separate ordinary／biography practice corpora；預設 blind handles；symbolic matched／missing chart-structure reasons；explicit、session-recorded reveal；cases 只作 analogy／contrast，不是 ground truth 或 prediction labels；不可把 post/publication dates 當精確事件年份。
- `session.init`／`session.call`／`session.record`／`session.get`／`session.verify`／`session.replay` — local hash-chained transcript、byte/call budgets、evidence IDs、hypotheses／revisions、unknowns 及 final conditional analysis。
  - 強烈建議所有 discovery calls（包括 `knowledge.search`／`knowledge.get`）都經 `session.call`，令 transcript 完整；如曾在 session 外直接跑 tool，於 `session.record` `event_type="note"` 的 `payload.external_tool_calls` 誠實申報（non-empty list of `{"tool","count"}` 或 `{tool: count}` mapping；只作 audit visibility，不計入 session budget）。
  - `session.record final_analysis` 必須已有成功 `session.call evidence.validate` 的 receipt，並以 `validated_output_ref` 指向該 receipt 的 `evidence_id`（或提供完整 `output`／`validated_output`）；`validation ordering` 必須正確。`session.verify`／`session.replay` 會檢查 transcript、final audit 及重播一致性。
- `evidence.validate` — 檢查 output layers、evidence IDs、citation identity／provenance、hypothesis 結構；machine validation 只檢查 existence／format／provenance，**不驗證 semantic entailment**。成功時回 `validation_hash`／`evidence_id`；經 `session.call` 執行時 receipt 為 budget-exempt。失敗時 `error.details.schema_hints` 提供 deterministic shape fixes。
  - Canonical shapes：`provenance` 必須是 non-empty object（例如 `{"chart_hash":"sha256:chart:...","state_hash":"sha256:state:..."}` 或 `{"work":"DEMO","entry_id":"..."}`）；每個 `chart_facts`／`source_premises`／`inferences` item 需要**獨立 unique `evidence_id`**，即使 `provenance.state_hash`／`chart_hash` 重複；`unknowns` 每個項目為非空 string 或 object，含 `id`／`description`／`text`／`unknown`；`insufficient` hypotheses 需要非空 `missing_evidence` list；`inferences` 需要經 declared evidence IDs 的非空 `premise_ids`／`evidence_ids`／`references`；citations 可為 `[entry_id/claim_id]`、`[rule_id]` 或 `[clause_id]`（ID 必須存在；clauses 只接受現存 clause）。
  - `source_premises` 必須有非空 `review_status`、premise／statement／quotation／caveat text、既有 citation。`semantic_review` 可為字串或 object：`status`（accepted／rejected／needs_review）、非空 `note`／`reason`／`rejection_reason`、可選 `review_mode`（self／independent_agent／owner／human_expert／unspecified）；`human_expert` 必須帶明確 `review_provenance`／`reviewer`；legacy 缺 `review_mode` 會標為 `unspecified`，永不升級成 human_expert。
  - 任何 `source_premises` 有結構性 `condition_match=matched` 時，必須有 recorded `semantic_review` 或 `condition_match_review`／`application_note` 文字；否則 validation 失敗。`semantic_review=rejected` 的 source premise 不可作為 `inferences` 或 hypothesis `supporting_evidence`，只可作 counter-evidence 或 rejected-match 說明。
  - **Background-only broad rule hard gate**：引用 high-ambiguity／`background_only` broad rule 的 source premise 必須有 recorded `semantic_review`，並加 `semantic_review.broad_rule_acknowledgement` 文字或 `semantic_review.acknowledges_broad_ambiguity=true`（或 top-level `broad_rule_acknowledgement`）。如果該 premise 只引用 background-only broad rule(s)、冇任何 specific／non-background citation，佢不可用作 `inferences.premise_ids` 或 hypothesis `supporting_evidence`；只可作 background／counter-evidence，或另加 entry／claim／clause／assertion／specific rule citation。`evidence.validate` 成功時回 `broad_rule_guardrail`（cited_by_ambiguity、background_only_rule_ids、acknowledged／unacknowledged IDs、background_only_only_premise_ids）；machine validation 只係 structural gate，不是 semantic review。
  - `timing_windows` 必須非空；每個 window 要有 `window_id`／`id`、`window`／`label`／`timeframe`、非空 `layers`、declared `evidence_ids`、非空 `conditions`／`counter_examples`／`falsifiers`、allowed `status`。最高解析度決定日期／時間 schema：`monthly` 要有有效 `solar_date_range`（`start`／`end`／`day_count`／`lunar_month`／`leap`／`basis="lunar_month"`）；`daily` 要有 lunar-day `solar_date_range`（`start == end`、`day_count=1`、`lunar_month`／`lunar_day`／`leap`／`basis="lunar_day"`）；`hourly` 要同時有 lunar-day `solar_date_range` 及 `time_range`（`start`／`end` HH:MM，可選 `branch`／`day_part`／`basis=shichen_table|explicit`）；非 hourly 用 null／omit `time_range`。
  - 出生時間不確定時（branch-only、早子／晚子、時辰邊界、DST-sensitive 等），加入 optional structured `chart_scenarios`（唯一 `scenario_id`／`id`、`birth_time`／`birth_input`／`time`／`label`、`status` candidate／excluded／confirmed／needs_confirmation、可選 declared `evidence_ids`）及非空 `event_use_policy`；`evidence.validate` 會回 `semantic_review_summary` 及 `birth_time_guardrail` 警告，仍要求使用者確認出生記錄；本專案不設 human-expert review。
  - 禁止 fixed-prediction fields：`verdict`、`destiny`、`exact_prediction`、`prediction_accuracy`、`accuracy`。

## Session budget 與 evidence ordering

- 預設 session budget 為 **2,000,000 bytes / 100 tool calls**（`session.init` 可設 `max_session_bytes`、`max_session_calls`）。做全盤＋流年＋流月＋knowledge 時保持 receipts compact，檢查 `session.call` 回傳的 `budget`。
- `knowledge.get` 預設 131,072 bytes per response；完整記錄可省略 `max_bytes`，或按 per-response `budget_exceeded` 回傳的 `suggested_max_bytes` 重試（`scope=per_response_max_bytes`，非 `session_budget_exceeded`）。
- `chart.cast`／`chart.state`／`chart.transform`／`chart.diff` 支援 `"compact": true` 產生較小的 deterministic summary（12-palace chart／state summary、operator／delta summary），同時保留 hashes／evidence IDs；只在需要完整 structure 時使用 full envelope，並優先 `knowledge.get` 而非一次 dump 大量 search page。
- Agent-authored inference evidence IDs 應先用 `session.record`（`event_type="evidence"`）記錄，再在 hypotheses／revisions／final analysis 引用。經 `session.call` 跑 `evidence.validate` 時，args 內的 output-internal inference IDs 不會破壞 transcript integrity；validation receipt 仍會記錄。必須先 `evidence.validate`，後 `final_analysis`；final analysis 要用 `validated_output_ref` 指向成功 receipt。
- 用 `knowledge.search` 時可加 `chart`／`chart_layer` 及 `palace` 取 reviewed assertion／rule 的 condition-aware hints（`condition_match: matched / unmatched / unknown / requires_palace / out_of_layer_scope / not_evaluable`）及 `matched_fields`；要保留 draft／reviewed labels，並在引用前用 `knowledge.get` 看清 `relevant_passages`／原文。每個 `condition_match` 帶 `semantic_review_required: true` 及 `semantic_caveat`；`matched` 只係 structural condition evaluation，不驗證星曜／主體／性別適用性／layer scope／semantic support。

## 全盤推理方法

1. **定問題／立極** — 先釐清 owner 問題、指定 layer／pan、出生資料信心及 unknowns。
2. **全盤觀察次序** — 先全盤後聚焦：父母／田宅背景 → 命宮 → 福德 → 主題宮位（如夫妻／疾厄／事業／財帛）→ 星系組合 → 旺陷（brightness）→ 四化 → 空宮借星 → 三方四正 → 對宮／鄰宮互涉 → 見星尋偶對星 → 流曜。不可停在單一星、單一宮、單段文字或單一 rule。
3. **立極與層／盤** — 每個 temporal layer 都要以該 layer 命宮重新立極；用 `chart.transform`／`chart.diff` 檢查 natal → big_limit → annual → monthly → daily（及 cast 到的 hourly）與天地人盤變化。需要較細應期時 cast `big_limit`（age／year query）及 `monthly`（year+month query；daily／hourly 加 day／hour），並 diff big_limit→annual／annual→monthly。缺少層級要明確報告並另 cast／查詢；不可 silent reuse natal。Monthly layers 若 query 有整數 year，會提供 `solar_date_range`（`start`／`end`／`day_count`／`lunar_month`／`leap`／`basis="lunar_month"`），包括閏月及 `chart.state` layer metadata；Daily layer 在可推導時提供 lunar-day `solar_date_range`（`start == end`、`day_count=1`、`lunar_month`／`lunar_day`／`leap`／`basis="lunar_day"`）；Hourly layer 提供 `time_range`（`start`／`end` HH:MM、`branch`、`basis="shichen_table"`），如果只給 `hour_branch` 而時辰有早子／夜子兩個可能，會標示 `resolved=false`、`ambiguous_day_part=true` 及 `candidate_ranges`，不可自行猜測。要報告實際 Gregorian dates／time range，不可由只有 `year_ganzhi` 的 query 猜測。高解析度時層規則（`METHOD-TEMPORAL-RES`）以 `visible_sihua`、`direct_sihua`、`visible_stars`、`relation_visible_sihua.opposite` 等 facts 觀察流月／流日／流時及大限／流年觸發；高解析度只增加條件窗口，不代表更高精確度。
4. **蒐證** — 用 `knowledge.search`／`knowledge.get` 找 source passages、assertions／rules、clauses 及 provenance／status（draft vs reviewed；quarantined material 被排除）。Source premises 是證據，不是自動結論。
5. **立競爭假設** — 至少兩個可區分 hypotheses／directions／可能變化，各有：
   - supporting evidence IDs／citations；
   - counter-evidence 及可觀察 falsifiers；
   - competing possibilities 及 next-evidence queries；
   - 合理 `status`（`conditional`／`contested`／`weakened`／`insufficient`）；`insufficient` 要列 missing evidence／unknowns，不可硬判。
   - **區分性條件**：避免 broad laundry-list hypothesis；要寫出具體 palace／star／brightness／sihua／layer／借星 configuration 或 event condition，說明如何區分此方向與競爭方向，以及可觀察 trigger／falsifier。
   - **Support vs counter sub-feature**：同一 chart evidence ID 同時用於支持及反證時，必須明確解釋兩邊不同 sub-feature（例如同一宮 ID：主星支持但亮度／化忌或對宮借星反證）；不可無解釋重複使用。
6. **Case practice（可選）** — 用 `case.search` 找 blind cases 作類比／對照，只有明確經 `case.reveal`（記錄於 session）才揭露資料；作錯誤分析，不可把 reported outcomes 當 ground truth 或 accuracy labels。
7. **修訂** — 在 session transcript 記錄 hypotheses、revisions、unknowns 及 final conditional analysis；新證據削弱／改變 hypothesis 時，記錄 revision 及 evidence delta，不可靜默改寫歷史。
8. **收束** — 產生 layered conditional analysis，先 `evidence.validate` 成功，再用 `validated_output_ref` 記錄 `final_analysis`；final summary 要包含 validation receipt。

## 必要輸出層（FR-6）

1. **Chart／source observations**（`chart_facts`／`source_premises`）：
   - source-grounded premises 帶 canonical citations `[entry_id/claim_id]`、`[rule_id]` 或 `[clause_id]`、非空 `review_status`、premise／statement／quotation／caveat text；
   - chart facts 帶 chart／state／transform／diff evidence IDs 及 provenance；
   - 要有 **compact 12-palace chart_facts summary**（全部 12 個 natal palaces：palace／branch、主星及 brightness／sihua、主要 auxiliary／malefic stars、borrowed-star／opposite notes），不可只摘要數個重點宮位；byte budget 緊張時用 compact tool summaries。
2. **Agent inferences**（`inferences`）：明確連到 premise／evidence IDs 的推理。
3. **Competing hypotheses**（`hypotheses`）：至少兩個可區分 conditional directions，列 support、counter-evidence、falsifiers、competing possibilities、next-evidence queries 及合理 status；同一 evidence ID 重用於支持／反證時要說明不同 sub-features。
4. **Timing windows**（`timing_windows`）：非空；每個 window 要 `window_id`／`id`、`window`／`label`／`timeframe`、非空 `layers`、declared `evidence_ids`、`conditions`、`counter_examples`、`falsifiers`、allowed `status`；monthly window 要有 tool 的 `solar_date_range`（basis `lunar_month`）；daily window 要有 lunar-day `solar_date_range`（basis `lunar_day`、`start == end`、`day_count=1`）；hourly window 要同時有 lunar-day `solar_date_range` 及 `time_range`（`start`／`end` HH:MM）；非 hourly 用 null／omit `time_range`；不可捏造日期或時間。
5. **Counter-evidence、unknowns、limitations**（`unknowns`）：明確保留 gaps、缺層／缺 facts、出生時間不確定性及反條件。
6. **Suggested next evidence／verification**（hypotheses 的 `next_evidence_queries` 及 final summary）：列明下一層／pan、knowledge lookup、case comparison 或 session check。

完成前用 `evidence.validate`；只檢查 existence／format／provenance／citation identity／structural requirements，semantic support 及推理質素仍由使用者／owner 負責，本專案不設 human-expert review。會拒絕 fixed-prediction fields（`verdict`、`destiny`、`exact_prediction`、`prediction_accuracy`、`accuracy`）。

## Guardrails

- 不可用模型記憶、其他流派、網上來源或虛構出生／星曜 facts。
- 不可固定宿命、fatalistic／stigmatising claims、精確事件年份或專業建議／代決；只描述方向、可能變化、條件及時間窗口。
- 不可宣稱 prediction accuracy、hit-rate、learned weights（no learned weights）、neural distillation 或 fine-tuning。
- Case corpus facts 只係自述／歷史類比材料，不是 verified truth、prediction labels 或 accuracy ground truth；ordinary 與 biography partitions 要分開。
- 缺 layer／pan／data 時要報 `layer_unavailable`／`unknown`／`insufficient`，再 cast／查證據；不可用想像補位。
- **Birth-time uncertainty／event-use protocol（birth-time guardrail）**：出生時間 branch-only、ambiguous、近時辰邊界或 DST-sensitive 時，保留 structured `chart_scenarios`、非空 `event_use_policy`，要求確認出生記錄；不可用歷史事件事後 fit 去選盤或證明盤。過去事件只可作說明性 consistency checks 或產生 falsifiable questions，絕不可作 prediction labels、accuracy evidence 或 chart-selection proof。`evidence.validate` 及 `practice.review` 會顯示缺失 scenario／event policy 的 warnings；machine warning 不代替 owner review。
- **Semantic support**：citation／ID 及結構性 `condition_match` 不是 semantic support。每個 structurally matched premise 要記錄 `semantic_review`（包括 `review_mode`），明確 reject 不匹配的星曜／主體／性別／layer rule；`semantic_review=rejected` premise 不可作 inference／supporting evidence。Semantic entailment 最終屬使用者／owner 責任；AI review 永遠不是 human-expert review。
- **Broad-rule ambiguity & background-only gate**：broad rule 的 generic `condition_match=matched` 唔代表語意支持；先看 `disambiguation.ambiguity_level`、`inference_eligibility`、`background_only` 同 exact source quote，high／medium 先找 refined／assertion／METHOD 規則或列為 background only。High-ambiguity broad rule 係 `background_only`：引用時要有 `semantic_review` 加 `broad_rule_acknowledgement`／`acknowledges_broad_ambiguity=true`；只引用 background-only rule 的 premise 不可作 inference／supporting evidence，除非另有 specific citation。`validate` 的 `broad_rule_ambiguity`、`rule_audit` 及 `evidence.validate` 的 `broad_rule_guardrail` 只作 structural metadata／gate，不是 semantic review。
- **KB temporal coverage & windows**：monthly／daily／hourly 已有高解析度 draft METHOD rules，但全部仍是 draft，pan_variant coverage 仍較薄；source assertions／rules 仍以 natal／big_limit／annual 為主。檢查 `validate` 的 `knowledge_layer_scope_coverage.temporal_layers`（包括 `rules_with_specific_condition`）、`broad_rule_ambiguity`、`rule_audit` 及 search `layer_filter_coverage`；`python3 -m scripts.kb.rule_audit --check` 驗證 `docs/kb/rules/inference/audit_report.json` 係最新（duplicate condition groups、modality tension、broad→refined overlap、background-only counts）。要報告 gap，不可虛構 rules 或把空 layer filter 當成無訊號。Daily/hourly layer metadata 的 `solar_date_range`／`time_range` 要與 timing_windows schema 一致；`hour_branch` 子時 ambiguous 要列 candidates，不可猜測。

## Practice loop（FR-8）

用 `practice.exercise` 由 case handle 建立 blind、neutral case-practice task，產生 structured analysis，再用 `practice.review` 按 `docs/SPEC.md` §9 rubric dimensions 及 error taxonomy（missed palaces、wrong layer/pan handling、single-signal judgement、citation/source mismatch、overclaim、ignored counter-evidence、insufficient hypotheses）評核。提供 session transcript 時，`practice.review` 亦會回 deterministic `tool_call_diagnostics`（成功／失敗 counts、error-code／tool failure counts、target-signature retry-after-failure counts、validation retries、per-response vs session budget errors、default call/byte budget overflow）、transcript 的 actual cast-layer depth、validation-before-final ordering checks 及 final validated-output audit，只作流程 friction diagnostics，不是 accuracy 或 quality scores。改善回饋到 skill、retrieval／ranking configuration、case metadata 及 tool usability——不是 learned weights。
