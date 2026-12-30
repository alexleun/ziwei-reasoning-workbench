# 工具介面契約

本文件說明 `scripts.kb.agent_tools` 提供的 JSON 命令列工具。所有工具皆在本機執行，輸出為確定性 JSON，不使用網路、學習權重或預測準確率。工具名稱、欄位名稱與程式識別字保留英文。

## 呼叫方式

每個工具讀取一個 JSON 請求，並輸出一個 JSON 回應：

```bash
python3 -m scripts.kb.agent_tools chart.cast --input-json '{"birth": {...}}'
python3 -m scripts.kb.agent_tools knowledge.search --input-file request.json
```

成功時結束碼為 `0`，標準輸出為格式化 JSON；失敗時結束碼非 `0`，標準錯誤輸出包含錯誤碼與訊息。

非互動環境請使用 `--input-json` 或 `--input-file`；`validate`／`benchmark` 在沒有請求資料時會自動以空請求執行，不會因未關閉的管線 stdin 而阻塞，也可使用 `--no-stdin` 明確停用 stdin，或傳入 `--input-json '{}'`。需要 stdin 的其他命令在無可用資料時會快速回傳 `invalid_input`，而不是等待。

回應包含 `schema_version`、`tool`、`ok`、`version`、`provenance` 與 `result`。錯誤回應包含 `error`，其中有 `code`、`message` 與 `details`。所有雜湊採用標準化 JSON 與 SHA-256，格式為 `sha256:<domain>:<hex>`。

## 命盤工具

### `chart.cast`

請求欄位：`birth`（或平面出生欄位）、`pan_type` 或 `pan`（`heaven`、`earth`、`human`）、可選 `query`，以及可選 `compact`。出生資料包含 `calendar`（`solar` 或 `lunar`）、`date`、`time` 或 `time_branch`、`gender`、`location`，可選 `leap`、`dst`、`year_ganzhi`、`correction_mode`、`longitude`、`timezone_offset_minutes`。`query` 可包含 `year`、`age`、`month`、`day`、`hour`、`hour_branch`、`day_ganzhi`、`year_ganzhi` 與 `leap`。

時間校正模式：

- `trad_luoyang`（預設）：沿用 `time.city_offsets` 的傳統城市時差，換算至洛陽時間基準；此表是傳統參數，不是現代時區資料庫。
- `clock`：採用當地民用時鐘時間，只按 `dst` 處理夏令調整，不套用經度時差。
- `true_solar_time`：現代真太陽時；以 `time.city_astronomy` 的城市經度與標準時區換算經度時差，並套用 NOAA/Spencer 均時差近似式。可用 `longitude`、`timezone_offset_minutes` 覆寫；`chart_metadata.correction_mode`、`chart_metadata.equation_of_time_applied`、`chart_metadata.equation_of_time_minutes` 與 `time_correction` 會明確標示是否使用均時差與各項校正。歷史時區或未列於 DST 表的地區仍需使用者覆核。

結果包含完整命盤、`chart_hash`、`input_hash`、`pan_type`、`available_layers` 與 `evidence_id`。使用 `compact: true` 時，以 `chart_summary` 取代完整命盤，並包含 `chart_metadata`、校正摘要、各已排算時間層的 `layer_summaries`（`layer_metadata`、`anchors`、`sihua`、`ming_palace`、`main_stars_by_palace`）與證據識別碼。

### `chart.state`

請求欄位：`chart` 或絕對路徑 `chart_file`、`layer`（`natal`、`big_limit`、`annual`、`monthly`、`daily`、`hourly`）、可選 `pan_type` 或 `pan`、可選 `compact`。缺少指定時間層時回傳 `layer_unavailable`，不會默默回退至本命層。

結果包含 `state`、`state_hash`、`chart_hash`、`layer`、`pan_type`、`available_layers` 與 `evidence_id`。`compact: true` 時以 `state_summary` 取代完整狀態，並保留雜湊與證據識別碼。

時間層中繼資料包括：

- 流月：`solar_date_range` 以農曆月為基礎，包含 `start`、`end`、`day_count`、`lunar_month`、`leap` 與 `basis="lunar_month"`。
- 流日：`solar_date_range` 以農曆日為基礎，`start` 等於 `end`、`day_count` 為 1，包含 `lunar_month`、`lunar_day`、`leap` 與 `basis="lunar_day"`。
- 流時：`time_range` 包含 `start`、`end`（HH:MM）、`branch`、`name`、`day_part`、`basis="shichen_table"` 與 `resolved`。僅提供 `hour_branch=子` 時，`resolved` 為 `false`、`ambiguous_day_part` 為 `true`，並列出 `candidate_ranges`。

### `chart.timeline`

批次產生多年度流年或一年十二個月流月摘要，避免逐次呼叫 `chart.cast`／`chart.state`。請求欄位：`birth`（或平面出生欄位）、`mode`（`annual` 或 `monthly`）、年份（`years` 清單、`start_year`／`end_year`，或 `year`；流月使用 `year`）、流月可選 `months`（1–12 整數清單）、可選 `pan_type`／`pan`。流年最多 50 年。

結果包含 `mode`、`years`、`months`、`item_count`、`summary`（包含各時點命宮分支與四化序列）、`items`、`timeline_hash`、`input_hash` 與 `evidence_id`。每個項目包含 `label`、`query`、`year_ganzhi`、`month_ganzhi`、`layer_ming_branch`、`ming_palace`、`sihua`、`main_stars_by_palace`、`solar_date_range`（流月）、`chart_hash`、`state_hash` 與 `evidence_id`。此工具只批次摘要既有時間層，不作預測或準確率承諾。

### `chart.check_boundary`

掃描出生時間對時辰、日期、時間校正模式與歷史 DST 的敏感度。請求欄位：`birth`（或平面出生欄位）、可選 `pan_type`／`pan`、`window_minutes`（預設 60，範圍 1–180）、`step_minutes`（預設 15，範圍 1–60）、`include_correction_modes`（預設 `true`）、`include_dst_sensitivity`（預設 `true`）。

結果包含 `baseline`、`summary`（`shichen_boundary_within_window`、`date_boundary_within_window`、`chart_changes_within_window`、`hour_branches_in_window` 等）、`candidates`（每個偏移的校正時間、時辰、`chart_hash`、`chart_changed`、`changed_fields`）、`segments`、`correction_mode_sensitivity`（比較 `trad_luoyang`／`clock`／`true_solar_time`）、`dst_sensitivity`（比較 `auto`／`yes`／`no` 與歷史 DST 期間）、`warnings`、`boundary_hash`、`input_hash` 與 `evidence_id`。此工具只報告敏感度，不會用生活事件選盤或證明盤面。

### `chart.transform`

請求欄位：`chart` 或 `chart_file`、`layer`（預設 `natal`）、可選 `compact`。執行立極、四化、流曜、借星、關係、對星與互涉分析。結果包含 `transform` 或 `transform_summary`、`layer`、`layer_metadata`、`state_hash`、`transform_hash` 與 `evidence_id`。

### `chart.diff`

提供兩種模式：

- 時間層比較：`chart` 或 `chart_file`、`from_layer`、`to_layer`、可選 `include_states`、`compact`。
- 盤別比較：`birth`、可選 `query`、`from_pan`、`to_pan`、可選 `layer`、`include_states`、`compact`。

結果包含 `kind`、`from`、`to`、`palace_changes`、`unchanged_palaces`、`star_changes`、`sihua_changes`、`relation_changes`、`branch_to_palace_changes`、`borrow_changes`、`summary`、`delta_hash` 與 `evidence_id`。

### `chart.render` 與 `chart.render_html`

請求欄位：`chart` 或 `chart_file`、可選 `include_shensha`、`title`、`output_file`、`format`（`svg` 預設或 `html`）。`format="html"` 或獨立工具 `chart.render_html` 會回傳自包含的本機互動 HTML 檢視器（內嵌 SVG、宮位點選、星曜篩選與已排算時間層資訊，無外部網路資源），結果包含 `html`、`html_hash`、`svg_hash`、`chart_hash` 與 `evidence_id`。預設 SVG 模式結果為 `svg`、`svg_hash`、`chart_hash` 與 `evidence_id`。

## 知識庫工具

### `knowledge.search`

請求欄位：`kind`（`entry`、`claim`、`passage`、`assertion`、`rule`、`clause`）、`query`、`palace`、`star`、`sihua`、`relation`、`domain`、`work`、`section_id`、`entry_id`、`claim_id`、`assertion_id`、`rule_id`、`clause_id`、`condition_field`、`layer`、`modality`、`polarity`、`review_status`、`ambiguity`（僅限規則，值為 `none`、`low`、`medium`、`high`）、`limit`、`cursor`、`max_bytes`、可選 `compact`（精簡卡片）與 `fields`（頂層欄位投影清單），以及可選的 `chart` 或絕對路徑 `chart_file` 與 `chart_layer`。`page_info.card_mode` 會標示 `full`、`compact` 或 `fields`。

條文查詢的 `star` 篩選以 `subject.stars` 為準；只有條文未宣告主體星曜時才回退文字比對，避免因父 claim 的其他句子誤配。格名查詢（例如 `石中隱玉`）若無嚴格結果，會提供 `pattern_alias` 展開、說明與建議查詢（如 `kind=rule`）；展開提示只是檢索輔助，不是專家定義或固定斷語。assertion 搜尋卡片會將超長 `quote` 顯示為預覽並標示 `quote_truncated=true`，完整原文請用 `knowledge.get`。

規則卡片包含 `disambiguation` 中繼資料：

- `ambiguity_level`：`none`、`low`、`medium` 或 `high`。
- `inference_eligibility`：`structured_candidate`、`structured_broad_candidate`、`requires_explicit_review` 或 `background_only`。
- `background_only`：高歧義 broad 規則為 `true`。
- `specificity`、`reasons`、`requires_explicit_source_review` 與 `usage_note`。

當提供 `chart` 時，assertion、rule 與 clause 會附帶 `condition_match`，其中包含 `status`、`layer_in_scope`、`layer`、`palace_used`、精簡證據、`semantic_review_required` 與 `semantic_caveat`。`matched` 僅表示結構條件成立，不是語意支持。提供 `chart` 時，規則的匹配排序會優先於高歧義 broad 規則。

多詞查詢先執行嚴格全部詞匹配；無結果時才使用部分匹配回退，並於 `page_info.match_mode` 標示 `any_terms_fallback`。可使用 `allow_partial=false` 或 `min_matched_terms` 控制回退。`page_info` 亦包含游標、總數、截斷狀態與時間層覆蓋資訊。

### `knowledge.get`

請求欄位：`kind`、`id`（或對應的識別欄位）、可選 `max_bytes`（預設 131,072）、可選 `compact`。回傳完整記錄、來源段落、引用、來源資訊、審核狀態與證據識別碼。缺少項目回傳 `not_found`；隔離項目回傳 `quarantined`。

使用 `compact: true` 時，回傳有界的條目／assertion／claim／clause／規則卡片、`citations` 與條目的 `section_pointers`；`record_omitted` 與 `truncated` 為 `true`，表示未回傳完整記錄。若回應超過 `max_bytes`，錯誤詳情包含 `suggested_mode: "compact"` 與部分 `section_pointers`，可改用 compact 模式重試。

## 案例與練習工具

- `case.search`：依命盤或出生資料搜尋盲化案例，支援 `corpus`、`topic`、`palace`、`star`、`birth_time_confidence`、`limit`、`cursor`、`max_bytes`。案例僅作類比與對照，不是真實基準或預測標籤。
- `case.get`：以盲化 `handle` 取得案例中繼資料與可揭露欄位。
- `case.reveal`：以 `handle` 與 `session_id` 明確揭露指定欄位，並記錄於工作階段。
- `practice.rubric`：回傳題目評分面向與錯誤分類。
- `practice.exercise`：建立盲化練習題。
- `practice.review`：檢視結構化分析、重複使用證據、時間層深度、驗證紀錄、語意檢視摘要、出生時間警示與 `discriminability` 診斷；後者包含 `generic_hypothesis`、`missing_chart_condition`、`generic_falsifier`、`insufficient_rival_distinction` 及 `matched_tokens`／`falsifier_basis`。提供工作階段時另包含 `external_tool_calls_declared` 與 `validated_output_ref` 重驗欄位。僅作流程與品質診斷，不計算準確率。

## 工作階段工具

- `session.init`：建立本機工作階段，請求欄位為 `session_id`、`session_dir`、`title`、`note`、`metadata`、`max_session_bytes`、`max_session_calls`；預設上限為 2,000,000 bytes 與 100 次工具呼叫。
- `session.call`：請求欄位為 `session_id`、`session_dir`、`tool`、`args`（目標工具的完整 JSON 請求物件）。執行可重播工具並記錄請求、回應雜湊、證據識別碼與預算使用量。`evidence.validate` 的位元組不計入工作階段預算。
- `session.record`：請求欄位為 `session_id`、`session_dir`、`event_type`、`payload`、`actor`；記錄 `hypothesis`、`revision`、`unknown`、`evidence`、`final_analysis`、`note`、`case_reveal`、`practice_exercise` 或 `practice_review`。`final_analysis` 須有先前成功的 `evidence.validate` 紀錄，並以 `validated_output_ref` 指向該紀錄。
- `session.get`：檢視工作階段事件與中繼資料。
- `session.verify`：檢查事件鏈、中繼資料、版本、證據引用與預算計數。
- `session.replay`：重播所有工具呼叫並比對結果雜湊與證據識別碼。

## `evidence.validate`

請求欄位：`output`，必須包含 `chart_facts`、`source_premises`、`inferences`、`hypotheses`、`timing_windows` 與 `unknowns`。

主要規則：

- `chart_facts`：每一項須有唯一 `evidence_id`、`fact` 或 `statement`，以及非空 `provenance` 物件。即使 `provenance.state_hash`／`chart_hash` 重複，每個項目仍須使用獨立 `evidence_id`；重複時會回傳專屬 `duplicate evidence_id` 提示與 `schema_hints`。
- `source_premises`：每一項須有唯一 `evidence_id`、非空 `review_status`、前提文字（接受 `premise`、`statement`、`text`、`content`、`summary`、`quotation`、`quote_or_summary`、`excerpt` 等欄位）、`provenance` 與有效引用。引用格式為 `[entry_id/claim_id]`、`[rule_id]`、`[clause_id]` 或 assertion 識別碼。
- 若來源前提具有 `condition_match.status="matched"`，須記錄 `semantic_review`（包含 `status` 與 `note` 等文字）或 `condition_match_review` 文字。`semantic_review.status` 合法值為 `accepted`、`rejected`、`needs_review`；`semantic_review.review_mode` 合法值為 `self`、`independent_agent`、`owner`、`human_expert`、`unspecified`（使用 `human_expert` 時須附 `review_provenance` 或 `reviewer`）。`semantic_review=rejected` 的前提不得作為推論前提或假設的支持證據。
- 高歧義或 `background_only` 規則的引用須有語意檢視紀錄，並提供 `broad_rule_acknowledgement` 文字或 `acknowledges_broad_ambiguity=true`。若來源前提僅引用背景限定規則，不得作為推論前提或假設的支持證據，除非另有具體來源引用。
- `inferences`：每一項須有唯一 `evidence_id`、陳述文字，以及非空 `premise_ids`、`evidence_ids` 或 `references`。
- `hypotheses`：至少兩個可區分的假設，包含唯一識別碼、方向或陳述、合法 `status`、`supporting_evidence`、`counter_evidence`、非空 `falsifiers`、`competing_hypotheses` 與非空 `next_evidence_queries`。狀態為 `insufficient` 時須有非空 `missing_evidence`。
- `timing_windows`：非空清單；每一項須有識別碼、時間文字、非空 `layers`、已宣告的 `evidence_ids`、非空 `conditions`、`counter_examples`、`falsifiers` 與合法 `status`。最高解析度決定日期與時間欄位：
  - `monthly`：需要 `solar_date_range`，`basis="lunar_month"`。
  - `daily`：需要 `solar_date_range`，`basis="lunar_day"`、`start` 等於 `end`、`day_count=1`，並包含 `lunar_month`、`lunar_day` 與 `leap`。
  - `hourly`：需要農曆日 `solar_date_range` 與 `time_range`（`start`、`end` 為 HH:MM 或 24:00，且 `start < end`）。
  - 非 hourly 的時間窗口不得提供 `time_range`。
- 出生時間不確定時，可加入 `chart_scenarios` 與 `event_use_policy`；`chart_scenarios` 為非空清單，每一項包含唯一識別碼、出生時間文字（`birth_time`／`birth_input`／`time`／`label`）、合法 `status`（`candidate`、`excluded`、`confirmed`、`needs_confirmation`），可選 `evidence_ids`。
- 禁止固定預測欄位：`verdict`、`destiny`、`exact_prediction`、`prediction_accuracy` 與 `accuracy`。

成功時回傳 `valid: true`、`validation_hash`、`evidence_id`、`semantic_review_summary`、`birth_time_guardrail` 與 `broad_rule_guardrail`。失敗時結束碼為 `6`，錯誤詳情包含 `errors`、`schema_hints`、`broad_rule_guardrail`、`validation_hash` 與 `evidence_id`。機器驗證不驗證語意推論，也不代表人類專家審核。

## 診斷工具

- `validate`：檢查版本與來源資訊、索引狀態、隔離排除、工具可用性、知識庫時間層覆蓋、條文覆蓋、規則歧義摘要與規則稽核摘要。`clause_coverage` 與 `python3 -m scripts.kb.clauses coverage` 共用同一組指標：`uncovered_section_count`、`section_coverage_ratio`、`sections_without_clauses`，以及各 work 的 `sections_covered_ratio`、`uncovered_sections`、`condition_expr_count`、`linked_clause_count`、`unlinked_clause_count` 與 `orphan_link_count`；原有欄位保持不變。
- `benchmark`：量測代表性工具呼叫的延遲與回應大小；結果只作診斷，不是確定性工具輸出。

## 附屬本機工具（非 agent_tools JSON 契約）

- `scripts.kb.studio`：本機個人／家族筆記本 CLI（人物、情境、Thread、Reading、Observation、Note、搜尋、比較、匯出、備份與設定）。資料只寫入 `var/studio/`；詳見 [`STUDIO.md`](STUDIO.md)。
- `scripts.kb.studio_ui`：本機 Companion UI 伺服器；預設綁定 `0.0.0.0:8790`，可用 `--host`／`--port`／`--token` 或環境變數覆蓋。
- `scripts.kb.whole_chart_assessment`：全盤主動假設評估 CLI；接受 `chart.cast` 輸出或命盤 JSON，支援 `--subject-type human|entity`、`--focus-domain`（可重複或逗號分隔）、`--time-scope`、`--include-health` 與 `--max-questions`；回傳 `chart_overview.temporal_layers`／`sihua_map`、完整 `follow_up_probes`、每個領域的 `temporal_evidence` 與校準後 `focused_check`。
- `scripts.kb.reasoning_preflight`：確定性推理預檢與事實守衛 CLI；接受 `--chart-file` 或 `--birth-json`、`--question`、`--time-scope`、`--subject-type`、`--source-time-branch`、`--age`／`--age-basis`、重複 `--required-layer` 與 `--claims-file`；輸出時間校正摘要、年齡換算、可用／必要時間層、問題清單（`issues`）與 `claim_checks`。只檢查結構與事實，不判斷解讀品質。
- `scripts.kb.case_statistics`：本機個案統計 SQLite CLI（`init`、`add-case`、`import`、`summary`、`query`、`temporal`、`add-prediction`、`predictions`、`backtest`、`analyze`、`quality`、`calibration`、`import-studio`、`sync-reading`、`export`、`validate`）；僅供探索性列聯統計、時間層核對與描述性回溯，不作準確率／機率校準證明。`import-studio` 與 `sync-reading` 必須明確傳 `--consent`，只寫入匿名化的 `OWNER-ANON-*` 個案且不儲存 `display_name`／`person_id`。
- `.opencode/skills/reasoning-critic/SKILL.md`：可選獨立 critic 角色（非 CLI）；只審核提供的盤面／時間事實與候選內容，最多 5 項發現，不改寫、不預測、不呼叫工具或再開子代理；主要 Agent 裁決一次後停止。

這些附件工具不是 `session.call` 可重播清單的一部分；如需在 Agent 工作階段外使用，請依 Skill 指引記錄。

## 錯誤碼

| 錯誤碼 | 結束碼 | 說明 |
|---|---:|---|
| `invalid_input` | 2 | 請求欄位錯誤、缺少必要欄位或命盤／案例輸入無效 |
| `invalid_json` | 2 | 請求內容不是有效 JSON |
| `invalid_cursor` | 2 | 游標格式錯誤、查詢不符或版本過期 |
| `cursor_out_of_range` | 2 | 游標位置超出結果範圍 |
| `budget_exceeded` | 2 | 單次回應超過 `max_bytes` |
| `query_too_long` | 2 | 查詢字串超過 1,000 字元 |
| `invalid_handle` | 2 | 案例盲化代碼無效或不存在 |
| `layer_unavailable` | 3 | 缺少指定時間層；不回退至本命層 |
| `not_found` | 4 | 指定知識項目或案例不存在 |
| `quarantined` | 5 | 指定知識項目已被隔離 |
| `validation_failed` | 6 | 結構化證據、引用或假設驗證失敗 |
| `session_integrity_error` | 7 | 工作階段事件鏈、中繼資料、引用或紀錄錯誤 |
| `missing_evidence` | 7 | 工作階段紀錄引用不存在的證據識別碼 |
| `version_mismatch` | 8 | 工作階段版本與目前版本不符 |
| `replay_mismatch` | 9 | 重播結果或證據與紀錄不符 |
| `session_budget_exceeded` | 10 | 工作階段位元組或呼叫次數超過上限 |
| `index_unavailable`／`internal_error` | 1 | 索引或執行環境錯誤 |
