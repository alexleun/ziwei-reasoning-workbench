> 本文件是 deterministic CLI JSON Agent tool contract 的技術參考；tool 名、schema 欄位名保留英文，中文使用說明／快速開始見 `README.md`、`docs/QUICKSTART.md`、`.opencode/skills/ziwei-reasoning-workbench/SKILL.md`。

# Project 2.0 Agent Tool Contract

This document describes the JSON CLI contract implemented by
`scripts.kb.agent_tools` for Project 2.0 (`docs/SPEC.md`,
`2.0.0-draft`), covering M1 core tools plus accepted M1 follow-ups, M2 change
analysis, M3 case practice, M4 reasoning/practice loop and M5 local workbench
integration.

All tools are local/deterministic (no network, no learned weights, no
prediction-accuracy/hit-rate claims). CLI JSON is the Agent contract; the
workbench is a local read-only inspection console over the same deterministic
tools.

## Invocation

Every tool reads one JSON object request and writes one JSON envelope:

```bash
python3 -m scripts.kb.agent_tools chart.cast --input-json '{"birth": {...}}'
python3 -m scripts.kb.agent_tools knowledge.search --input-file request.json
cat request.json | python3 -m scripts.kb.agent_tools chart.state
```

- Success: exit `0`, pretty-printed deterministic JSON envelope on stdout.
- Failure: non-zero exit, structured JSON error envelope on stderr; no partial
  result is written to stdout.

### Response envelope

```json
{
  "schema_version": "2.0.0",
  "tool": "chart.cast",
  "tool_version": "0.1.0",
  "ok": true,
  "version": {
    "engine_version": "0.1.0",
    "source_commit": "0123456789abcdef0123456789abcdef01234567",
    "source_content_hash": "sha256:source:...",
    "tool_schema_version": "2.0.0",
    "spec_version": "2.0.0-draft",
    "chart_schema_version": "1.0",
    "anshing_ruleset_version": "1.0.0",
    "knowledge_version": "0.1.0",
    "assertion_version": "0.1.0",
    "inference_ruleset_version": "0.5.0",
    "knowledge_index_schema_version": 3,
    "knowledge_index_version": "2.1.0",
    "index_hash": "2566..."
  },
  "provenance": {
    "request_hash": "sha256:request:...",
    "result_hash": "sha256:result:...",
    "version_hash": "sha256:version:..."
  },
  "result": {}
}
```

Error:

```json
{
  "schema_version": "2.0.0",
  "tool": "chart.state",
  "tool_version": "0.1.0",
  "ok": false,
  "version": {},
  "provenance": {"request_hash": "sha256:request:...", "version_hash": "sha256:version:..."},
  "error": {"code": "layer_unavailable", "message": "...", "details": {}}
}
```

Hashes use canonical JSON (`ensure_ascii=False`, `sort_keys=True`, compact
separators, no NaN/Inf) and the format `sha256:<domain>:<hex>`. `source_commit`
is the git HEAD when available (`unknown` otherwise); `source_content_hash` hashes
the relevant source files so replay/version checks detect code changes.

### Final v0 defaults (adopted)

- Knowledge/case search: `limit` default 10, max 50; `max_bytes` default 24,000,
  range 2,048–131,072; `query` max 1,000 characters.
- `knowledge.get`: `max_bytes` default **131,072** (the per-response maximum);
  omit it for full records, or pass a sufficient value. A per-response
  `budget_exceeded` error has `details.scope="per_response_max_bytes"`,
  `not_session_budget=true`, `required_bytes`, `max_bytes`, `suggested_max_bytes`
  and a `retry_hint`; it is distinct from `session_budget_exceeded`.
- Cursor: opaque base64url JSON bound to normalized query hash + version hash;
  no TTL (deterministic replay, stale version/query fails `invalid_cursor`);
  offset at/past total fails `cursor_out_of_range`.
- Session budgets: `max_session_bytes` default **2,000,000** accumulated UTF-8
  bytes of serialized tool response/error envelopes; `max_session_calls` default
  **100**; configurable at `session.init`; reaching either fails
  `session_budget_exceeded`. Per-response `knowledge.search`/`knowledge.get`
  size errors use `budget_exceeded` with
  `scope="per_response_max_bytes"`/`not_session_budget=true`,
  `required_bytes`, `max_bytes`, `suggested_max_bytes` and `retry_hint`
  (retry with sufficient `max_bytes`, up to 131,072, or omit `max_bytes`).
  Whole-chart workflows can also use `compact: true`
  on `chart.cast` / `chart.state` / `chart.transform` / `chart.diff` to reduce
  payload size while preserving hashes/evidence IDs.
- `evidence.validate` receipts are **budget-exempt** for session byte accounting
  (`budget_exempt: true` / `budget_exempt_response_bytes`) so validation can still
  be recorded when the byte budget is tight; tool-call count still counts. Tool-call
  args containing output-internal inference IDs no longer break transcript integrity
  (only hypothesis/revision records bind transcript evidence references).
- Birth input accepts either `time` or `time_branch`; if both are supplied, returns
  a clear `invalid_input` error stating whether they are consistent (both in the
  same branch) or inconsistent and requires choosing one value.
- Evidence validation: strict layered schema with at least two distinguishable
  hypotheses and a non-empty `timing_windows` layer; source premises require
  `review_status` and premise/statement/quotation/caveat text; machine checks
  existence/format/provenance only; successful results include
  `validation_hash`/`evidence_id` receipts; failures include deterministic
  `error.details.schema_hints` for provenance, unknowns, `missing_evidence`,
  evidence lists, citations, source premises, timing windows and other shape fixes.
- `chart_file` inputs MUST be absolute paths; relative paths fail deterministically
  with `invalid_input` before filesystem lookup (replay-safe). Pan comparison uses
  `chart.diff` `from_pan`/`to_pan`; passing `pan_type` returns a clear hint.
- `knowledge.search` multi-term queries try strict all-terms first; if zero results,
  a deterministic partial-match fallback returns `page_info.match_mode="any_terms_fallback"`,
  `partial_match=true`, `query_terms`, `strict_total`, `ranked_by`, per-item
  `matched_terms`/`matched_term_count`, a `partial_match_notice` and a no-results
  hint when nothing matches. Callers can pass `allow_partial:false` to suppress
  fallback or `min_matched_terms` to bound broad fallback results. Layer filters
  return `page_info.layer_filter_coverage`; zero/low coverage is a source gap, not
  absence of layer effect. `agent_tools validate` reports
  `knowledge_layer_scope_coverage` for active assertions/rules by layer scope,
  review status and `temporal_layers` gaps (including `rules_with_specific_condition`
  counts; coverage visibility only), and `broad_rule_ambiguity` (broad-rule counts by
  `none`/`low`/`medium`/`high`, high-ambiguity ratio and usage note).
- `evidence.validate` also returns `semantic_review_summary` (human-review status,
  all recorded reviews via `recorded_review_count`/`semantic_review_status_counts`,
  `reviewed_structural_match_count`, and unreviewed/rejected structural matches) and
  `birth_time_guardrail` warnings for uncertain birth time lacking
  `chart_scenarios`/`event_use_policy`; optional source-premise `semantic_review`
  objects record accepted/rejected/needs_review outcomes with note/reason text, and
  optional `chart_scenarios` (unique scenario IDs, birth-time text, status, declared
  evidence refs) require `event_use_policy`. Negated boundary/branch-only phrases
  (e.g. `非時辰邊界`, `非 branch-only`) are not treated as uncertainty markers.

### Error codes and exit codes

| Code | Exit | Meaning |
|---|---:|---|
| `invalid_input` | 2 | malformed/missing/unknown request field or invalid chart/case input |
| `invalid_json` | 2 | request body is not valid JSON |
| `invalid_cursor` | 2 | malformed, query-mismatched or version-stale cursor |
| `cursor_out_of_range` | 2 | cursor offset is at/past total results |
| `budget_exceeded` | 2 | per-response `max_bytes` size failure (not session budget; details `scope=per_response_max_bytes`) |
| `query_too_long` | 2 | search query exceeds 1,000 characters |
| `invalid_handle` | 2 | invalid/unknown blind case handle |
| `layer_unavailable` | 3 | requested temporal layer absent; no natal fallback |
| `not_found` | 4 | requested knowledge/case ID does not exist |
| `quarantined` | 5 | requested knowledge item is quarantined/unavailable |
| `validation_failed` | 6 | structured evidence/citation/hypothesis validation failed |
| `session_integrity_error` | 7 | transcript chain/metadata/reference error or missing record |
| `missing_evidence` | 7 | session record references an evidence ID not in transcript |
| `version_mismatch` | 8 | recorded session version differs from current version tuple |
| `replay_mismatch` | 9 | replayed tool call result/evidence differs from transcript |
| `session_budget_exceeded` | 10 | accumulated session byte/call budget exhausted |
| `index_unavailable` / `internal_error` | 1 | environment/index failure |

## Chart tools

### `chart.cast`

Request fields (strict; unknown fields rejected): `birth` object or flat birth
fields (`calendar`, `date`, `time` or `time_branch` — supplying both returns a
clear validation error, `gender`, `location`, optional `leap`, `dst`,
`year_ganzhi`), `pan_type`/`pan` (`heaven`/`earth`/`human`), optional `query`
(`year`, `age`, `month`, `day`, `hour`, `hour_branch`, `day_ganzhi`,
`year_ganzhi`, `leap`), optional `compact` (default false). `case_id` is
rejected; `chart.cast` accepts explicit birth input only. `time` +
`time_branch` returns a clear `invalid_input` error stating consistency/
ambiguity.

Result: `chart`, `chart_hash`, `input_hash`, `pan_type`, `available_layers`,
`evidence_id`. With `compact: true`, full `chart` is omitted and replaced by
`chart_summary` (hashes/evidence retained).

### `chart.state`

Request: `chart` object or absolute `chart_file` path, `layer` (required:
`natal`/`big_limit`/`annual`/`monthly`/`daily`/`hourly`), optional `pan_type`/
`pan` (must match chart pan), optional `compact` (default false). Relative
`chart_file` paths fail deterministically with `invalid_input`. Missing
temporal layer returns `layer_unavailable` (exit 3), never silent natal fallback.
Result: validated `state`, `state_hash`, `chart_hash`, `layer`, `pan_type`,
`available_layers`, `evidence_id`. With `compact: true`, `state` is replaced by
`state_summary` (compact 12-palace summary; same `state_hash`). Monthly layers
cast with an integer query `year` include deterministic `solar_date_range`
(`start`/`end` inclusive Gregorian dates, `day_count`, `lunar_month`, `leap`,
`basis="lunar_month"`) on the layer and in `layer_metadata`; with `year_ganzhi`
only it is null/omitted (no fabricated dates). Daily layers cast with an integer query `year`/`month`/`day` include a deterministic
lunar-day `solar_date_range` (`start == end`, `day_count: 1`, `lunar_month`,
`lunar_day`, `leap`, `basis: "lunar_day"`; null when the lunar date is not derivable).
Hourly layers include `time_range` derived from the `time.shichen` table (`start`/`end`
HH:MM, `branch`, `name`, `day_part`, `basis: "shichen_table"`, `resolved`); when only
`hour_branch=子` is supplied without a concrete time, metadata flags
`resolved=false`, `ambiguous_day_part=true` and `candidate_ranges` instead of guessing.
`chart.state` (and compact summaries), `chart.transform` and `chart.diff` preserve
these ranges in `layer_metadata`.

### `chart.render`

Request: `chart` or absolute `chart_file` path, optional `include_shensha` (bool), `title`,
`output_file` (local path; also returns SVG in JSON). Result: `svg`, `svg_hash`
(`sha256:svg:...`), `chart_hash`, `evidence_id`, optional `output_file`.
Deterministic standalone SVG for visual inspection.

### `chart.transform`

Request: `chart` or `chart_file`, `layer` (default `natal`), optional `compact`
(default false). Runs validated `zwds.transform` operators (立極、四化、流曜、
借星、relations、pairs, interactions). Result: `transform` bundle, `layer`,
`pan_type`, `chart_hash`, `state_hash`, `transform_hash`, `available_layers`,
`evidence_id`. `compact: true` replaces full `transform` with
`transform_summary` (operator trigger/delta summaries; same hashes). Missing
layer returns `layer_unavailable`.

### `chart.diff`

Two modes (do not mix):

- **Layer mode:** `{chart|chart_file, from_layer, to_layer, include_states?,
  compact?}`; `from_layer` defaults `natal`. Example: natal → big_limit → annual
  → monthly → daily → hourly.
- **Pan mode:** `{birth, query?, from_pan, to_pan, layer?, include_states?,
  compact?}`; builds same-birth 天/地/人盤 charts and compares requested layer
  (default natal). Use `from_pan`/`to_pan`; `pan_type` is rejected with a clear
  hint.

Result: `kind` (`layer`/`pan`), `from`/`to` metadata with layer/pan/state_hash/
anchors/sihua, `palace_changes` (changed fields with before/after), `unchanged_palaces`,
`star_changes` (moved/brightness/sihua changes), `sihua_changes`,
`relation_changes`, `branch_to_palace_changes`, `borrow_changes`, `summary`,
`delta_hash`, `evidence_id`, optional full `before_state`/`after_state`.
`compact: true` returns changed palace field names/summary and compact star/
relation/borrow lists (same `delta_hash`/`evidence_id`). Missing layer returns
`layer_unavailable`; deterministic ordering and tie-breaks.

## Knowledge tools

### `knowledge.search`

Kind: `entry` (default), `claim`, `passage`, `assertion`, `rule`, `clause`. Filters:
`query`/`q` (≤1,000 chars), `palace`, `star`, `sihua`, `relation`, `domain`,
`work`, `section_id`, `entry_id`, `claim_id`, `assertion_id`, `rule_id`,
`clause_id`, `condition_field`/`fact` (assertion/rule/clause), `layer`/
`layer_scope` (assertion/rule/clause), `modality`, `polarity` (clause),
`review_status`, `ambiguity` (`none`/`low`/`medium`/`high`, kind=rule only),
`limit`, `cursor`, `max_bytes`, plus optional `chart`/absolute `chart_file` path and
`chart_layer` (default `layer` or `natal`) for condition-aware matching hints.

Assertions, rules and clauses are searched independently by ID, condition fields,
palace/star/sihua/relation/section or text. Rules include seed rules plus draft
`classical_rules.yaml` (QUANSHU clause-derived; `source[].clause_id` records the exact
clause), draft `method_rules.yaml` (original `METHOD` procedure rules) and draft
`assertion_rules.yaml` (765 concrete/palace-expanded rules from existing clean-room
assertions; `knowledge_refs` and source anchors preserved), `quanshu_claim_rules.yaml`
(1,768 broad claim-level rules from structurally mapped QUANSHU claims with exact
quote/line/claim anchors and deterministic `conclusion.disambiguation` metadata:
`ambiguity_level` none/low/medium/high, `inference_eligibility`
(structured_candidate / structured_broad_candidate / requires_explicit_review /
background_only), `background_only` boolean, `specificity`, `reasons`,
`requires_explicit_source_review`, `usage_note`) and `quanshu_refined_rules.yaml`
(1,216 refined semantic sentence rules with relation-aware combos, shorthand stars,
stacked sihua and palace/branch/brightness conditions); work/layer
filters surface `QUANSHU`/`METHOD` and temporal/pan layer coverage. Clause search adds filters `section_id`,
`clause_id`, `modality`, `polarity`; clause items carry exact `quote` + `claim_id`/
line/source anchors, `subject` (stars/palaces/sihua/layer_scope), `condition_text`,
optional executable `condition_expr`, `outcome_text`/`outcome_tags`, `caveats`,
`notes`, `semantic_review`, `review_status`, linked `assertion_ids`/`rule_ids`,
`source_anchor`, `provenance` and citation `[clause_id]`. Clause `condition_expr` is
optional: qualitative clauses keep `condition_text` only and return
`condition_match.status="not_evaluable"` when a chart is supplied. When `chart` is
supplied, assertion/rule/clause items include `condition_match` (`status`:
`matched`/`unmatched`/`unknown`/`requires_palace`/`out_of_layer_scope`/
`not_evaluable`, `layer_in_scope`, `layer`, `palace_used`, compact `evidence`, plus
`semantic_review_required:true` and a deterministic `semantic_caveat`; rule hints also
carry `rule_ambiguity`); matched in-scope items rank higher, and for rule kind matched
specific/non-broad rules outrank matched high-ambiguity broad rules; `{palace}`
conditions return `requires_palace` unless
`palace` is supplied. `matched` is structural condition evaluation only — it does
not verify the rule/clause textual star/subject, gender applicability, layer scope
or semantic support, and the status legend says so. Rule cards include `disambiguation`; `ambiguity` filter returns
only matching levels and `validate` reports `broad_rule_ambiguity` and `rule_audit`
coverage/audit summaries. High-ambiguity broad rules are `background_only` and are
gated in `evidence.validate` (see below). Quarantined entries and
claims/assertions/rules linked only to them are excluded from results/counts;
direct `knowledge.get` returns `quarantined`.

Results include deterministic ranking/tie-break, `matched_fields`, citations
(`[entry_id/claim_id]`, `[rule_id]` or `[clause_id]`), `review_status`/`status_label`, clearer
`reviewed`/`draft`/`status_group`/`status_note` labels plus top-level
`status_legend`, source anchor, provenance, `evidence_id` and `version_hash`.
Entry cards include `relevant_passages` (fuller query-scored passages; up to 4
for palace overviews) in addition to `excerpt`; use `knowledge.get` for complete
records/passages. `page_info` includes `limit`, `returned`, `offset`, `total`,
`remaining`, `truncated`, `truncated_by_bytes`, `next_cursor`, `max_bytes`,
`match_mode` (`no_query`/`all_terms`/`any_terms_fallback`), `query_terms`,
`partial_match`, `strict_total`, `allow_partial`, `min_matched_terms`, `ranked_by`,
`partial_fallback_suppressed`, `fallback_reason`, `partial_match_notice`,
`layer_filter_coverage` and (when present) `no_results_hint`; query items include
`matched_terms`/`matched_term_count`. Multi-term queries use strict all-terms
first and only fall back to deterministic any-term partial matching when strict
matching returns zero; `allow_partial:false` forces strict-only and
`min_matched_terms` narrows fallback matches. `layer_filter_coverage` shows active
source-record counts for a requested `layer`; zero coverage is a KB source gap.
An item/response that cannot fit `max_bytes` fails `budget_exceeded` with
`scope="per_response_max_bytes"`, `not_session_budget=true`, `required_bytes`,
`max_bytes`, `suggested_max_bytes` and `retry_hint` (not a session budget error).

### `knowledge.get`

Request: `kind` (`entry`/`claim`/`passage`/`assertion`/`rule`/`clause`), `id` (or
kind-specific ID field, including `clause_id`), optional `max_bytes` (default
**131,072**). Returns complete record/passages/citations/provenance/evidence ID.
For `kind="clause"` it returns the full clause record, exact source claim passage
(`passages`/`source_passage`), claim/line/source anchors plus `source_url`/
`source_revision`, linked `assertion_ids`/`rule_ids`, semantic review state and
`[clause_id]` citation. Exact quote text and derived draft condition/outcome fields
remain separate. Missing → `not_found`; quarantined material → `quarantined`. If the response exceeds `max_bytes`,
returns `budget_exceeded` with `scope="per_response_max_bytes"`,
`not_session_budget=true`, `required_bytes`, `max_bytes`, `suggested_max_bytes`,
`retryable`, `max_allowed_max_bytes` and `retry_hint`; retry with the suggested
size or omit `max_bytes`.

## Case practice tools (M3)

Cases are **analogy/practice material only**, not verified ground truth,
prediction labels or accuracy ground truth. Ordinary self-reported cases and
non-astrology biography cases remain separate corpora/partitions.

### `case.search`

Request fields (strict): `chart` or absolute `chart_file` path or `birth` (+ optional
`pan_type`/`pan`, `query`), `layer` (default `natal`), `corpus`
(`ordinary` default / `biography` / `all`), `topic`/`topics` (explicit filter
only), `palace`/`focus_palace`, `star`, `birth_time_confidence`,
`limit`, `cursor`, `max_bytes`.

- Requested layer missing from query chart returns `layer_unavailable`.
  Case charts lacking that layer are reported as missing features, not silently
  compared as natal.
- Ranking uses **fixed static constants** (`FEATURE_WEIGHTS`,
  `BIRTH_QUALITY_WEIGHTS`) over chart-structural features (ming/shen branch,
  wuxing ju, life/body master, main-star combo, sihua, palace main-star pattern,
  empty-palace count, focus palace) and birth-time confidence. Topic is
  filter-only; source popularity/platform and gender are not scoring features.
- Each item is blind by default: `handle` (`case:<corpus>:<hex>`), `corpus`,
  `quality_flags`, `provenance_flags`, `feature_summary`, `similarity` with
  `score`, `score_breakdown`, `matched_features`, `missing_features`,
  `quality_feature`, fixed weights, `evidence_id`, `version_hash`, and
  `analogy_only`/`ground_truth:false`/`prediction_label:false`/`timing_note`.
  Blind results omit case ID/name/birth/source/life facts/notes. Ordinary cases
  expose blind-safe quality flags: `birth_time_boundary_sensitive` (birth time
  within 10 minutes of a shichen boundary) with `birth_time_boundary_note`,
  `birth_time_discrepancy_likely` when notes/life_facts mention a different time
  branch than `birth_data` (with a curation notice to verify attribution before
  practice), and `known_bias` includes `public_interpretation_not_ground_truth`
  when `source_kind="public_web_case"` (curation notes identify it as
  interpretation-example material). Collection-tier ordinary cases include
  blind-safe `quality_flags.curation` notes/hints distinguishing likely poster
  question vs third-party forum reply vs pasted chart/format text (optional case
  `curation_notes` can override; not ground truth).
- Pagination/cursor/budget metadata same shape as knowledge search.

### `case.get`

Request: `handle`. Returns blind case metadata, `available_reveal_fields`,
`reveal_requires_session` and reveal policy. Invalid/raw-case-ID handles fail
`invalid_handle`.

### `case.reveal`

Request: `handle`, optional `fields` (subset of corpus allowlist; ordinary
includes `curation`; defaults to identity/birth/topics/life_facts/notes/source/
curation for ordinary and identity/birth/sources/events/notes/alignment for
biography), optional `reason`, required existing `session_id` (+ optional
`session_dir`). Returns only selected fields with `contrast_only:true`,
`analogy_only:true`, `ground_truth:false`, `prediction_label:false`,
`not_for_accuracy_ground_truth:true`, timing note and `reveal_event`; appends a
hash-chained `case_reveal` event to the local session transcript (verify sees
it). Biography events retain certainty fields and a relative/approximate timing
note; post/publication dates are not treated as exact event years.

## Reasoning skill and practice loop (M4)

The 2.0 skill lives at `.opencode/skills/ziwei-reasoning-workbench/SKILL.md`;
`scripts/kb/llm_consult.py` system prompt is aligned. The agent produces layered
structured output (`chart_facts`, `source_premises`, `inferences`, `hypotheses`,
`unknowns`) with 立極/whole-chart observation, temporal/pan changes, competing
conditional directions, support/counter-evidence/falsifiers/competing possibilities
and next-evidence queries; never fixed destiny/accuracy/weights.

### `practice.rubric`

No required fields. Returns the 10 SPEC §9 qualitative rubric dimensions, the
FR-8 error taxonomy (missed_palaces, wrong_layer_pan_handling,
single_signal_judgement, citation_source_mismatch, overclaim,
ignored_counter_evidence, insufficient_hypotheses plus structural_validation/
case_ground_truth_misuse/duplicate_support_counter_evidence/
validation_transcript_incomplete/validation_ordering), feedback targets and
explicit no-accuracy/no-hit-rate/no-weights policy.

### `practice.exercise`

Request: optional `handle` or `corpus` (`ordinary` default / `biography`). Returns
a deterministic blind practice exercise ID, blind case card (no case facts),
neutral whole-chart/layer/possibility questions, target layers, required output
layers, rubric/error taxonomy, owner-reference policy and instructions. Case
facts are not included before answering.

### `practice.review`

Request: `output` structured analysis object, optional `exercise_id`,
`required_palaces` (default `["命宮"]`), `layer`, `pan_type`, `case_handle`,
`focus_palace`, `owner_notes`, plus optional existing `session_id`/`session_dir`
for transcript completeness checks. Reuses `evidence.validate`; adds deterministic
qualitative findings over the FR-8 taxonomy (including duplicate support/counter
evidence reuse without sub-feature explanation and validation receipt transcript
incompleteness/ordering) and rubric dimensions, plus `layer_depth` tracking
(`mentioned_layers` lexical mentions, `actual_cast_layers` from successful chart
tool calls when a session is supplied, `actual_deepest_layer`, `layer_depth_basis`,
and effective deepest/big_limit/annual/monthly-or-deeper flags),
`validation_transcript` completeness (validation receipt ID, recorded in
transcript, final analysis presence, `validation_before_final_analysis`/
`validation_ordering_ok`, event count, total `validation_call_count` attempts,
`validation_ok_call_count`, `validation_failed_call_count`, and
`schema_hints_seen_count`/`schema_hints_seen` from failed validation receipts), and
`duplicate_support_counter`
diagnostics (overlap ratio/per-hypothesis details; accepts per-reference
`sub_feature` or substantive top-level `support_counter_notes`), structured
`semantic_review_summary` (recorded/reviewed/unreviewed/rejected matches; findings
`semantic_support_review_missing`/`semantic_support_conflict`) and
`birth_time_guardrail` (uncertainty markers, scenario/event-policy presence;
findings `birth_time_scenarios_missing`/`event_use_policy_missing`). Overclaim scanning
ignores negated/disclaimer/data-quality contexts (e.g. 並非必然, 不代表必然, 非必然,
不可當作必然, 不保證, not guaranteed, non-guaranteed, document accuracy, birth-data
accuracy). When a session transcript is supplied it also returns deterministic
`tool_call_diagnostics`: `total_calls`, `successful_calls`, `failed_calls`,
`failure_counts_by_error_code`, `failure_counts_by_tool`, `calls_by_tool`,
`retry_after_failure_count` (same tool + target signature after an earlier failure,
ignoring `max_bytes`/`compact`), `validation_retry_count`,
`per_response_budget_exceeded_count` (`budget_exceeded`),
`session_budget_exceeded_count` (`session_budget_exceeded`), response-byte totals
and `default_call_budget_overflow`/`default_byte_budget_overflow` against current
defaults (2,000,000 bytes / 100 calls); `checked=false` with zero counts when no
session is supplied. Diagnostics are friction measures only, not accuracy/quality
scores. `improvement_actions` map findings to `feedback_target`
(skill/retrieval/case_metadata/tool_usability) and
`qualitative_only`/`no_accuracy_claim`/`no_weights`/`no_hit_rate_metric` flags.
Machine flags do not establish semantic entailment; semantic support remains
user/owner responsibility and there is no human-expert review gate.

## Session and transcript tools

Sessions are local tool-owned directories under `var/sessions/<session_id>/`
(overridable by `session_dir` or env `ZWDS_SESSION_DIR`; `var/` is gitignored).
Each has append-only `transcript.jsonl` (hash-chained canonical JSONL) and
`session.json` metadata (head hash/event count/budget counters).

Event envelope: `{session_id, seq, prev_hash, event_type, actor, timestamp_utc,
payload, version, event_hash}`; `event_hash = sha256("session-event", envelope
without event_hash)`, genesis `prev_hash="GENESIS:<session_id>"`.

- `session.init` — `{session_id?, session_dir?, title?, metadata?,
  max_session_bytes?, max_session_calls?}`; creates transcript/metadata and
  returns budget. Defaults **2,000,000 bytes / 100 calls**.
- `session.call` — `{session_id, session_dir?, tool, args}`; executes a
  replayable tool, enforces call budget and budgeted-byte budget
  (`session_budget_exceeded`, exit 10) before appending receipt; records tool,
  args, `args_hash`, request/result hashes, `response_bytes`, `budget_exempt`,
  ok/error and evidence IDs; failed `evidence.validate` calls also record a compact
  deterministic `error_summary` (`error_count`, first error samples and
  `schema_hints`) so validation-failure hints remain audit-visible without storing
  the full output; returns nested `tool_response` and updated `budget`
  (`total_response_bytes`, `budget_exempt_response_bytes`,
  `budgeted_response_bytes`, `tool_call_count`). `evidence.validate` receipts are
  budget-exempt for bytes so validation can be recorded even when the byte budget
  is tight.
- `session.record` — `{session_id, session_dir?, event_type, payload, actor?}`;
  event types include `hypothesis`, `revision`, `unknown`, `evidence`,
  `final_analysis`, `note`, `case_reveal`, `practice_exercise`, `practice_review`.
  Hypotheses/revisions require IDs and allowed status (`conditional`,
  `contested`, `weakened`, `insufficient`); referenced `evidence:*` IDs in
  explicit reference fields (`supporting_evidence`, `counter_evidence`,
  `evidence_ids`, `premise_ids`, `references`) must exist in transcript. Prose
  note fields such as `support_counter_notes` are not scanned as references.
- `session.get` — view transcript events (`event_type`, `seq_from`, `seq_to`
  filters) with metadata/budget/head hash.
- `session.verify` — checks JSONL chain, metadata/event count, version context,
  event payload requirements, hypothesis/revision evidence references and
  recomputed budget counters (`tool_call_count`, `total_response_bytes`,
  `budget_exempt_response_bytes`, `budgeted_response_bytes`) against metadata;
  tool-call args (e.g. `evidence.validate` structured output with output-internal
  inference IDs) are not treated as transcript evidence references; optional
  `require_final:true`. Tamper/truncation/missing record → `session_integrity_error`;
  version drift → `version_mismatch`.
- `session.replay` — re-executes every recorded `tool_call` with same args/version
  and compares result hashes/evidence IDs; mismatch → `replay_mismatch` (exit 9);
  success returns per-call results and deterministic `replay_hash`.

## `evidence.validate`

Request `{"output": {...}}` with required layers:

- `chart_facts`: `{evidence_id, fact|statement, provenance}`
- `source_premises`: `{evidence_id, citation|citations, review_status, premise|statement|quotation|caveat text, provenance}`; citations
  checked against index (`[entry_id/claim_id]` must exist/belong; `[rule_id]`/
  `[clause_id]`/assertion/claim IDs must exist and not be quarantined). Optional `semantic_review`
  is a non-empty string or object with non-empty `status` (recommended
  `accepted`/`rejected`/`needs_review`) plus `note`/`reason`/`rejection_reason` text;
  per-premise `condition_match_review`/`application_note` text also counts as a
  recorded review. Citing a high-ambiguity/background-only broad rule additionally
  requires recorded `semantic_review` plus `broad_rule_acknowledgement` text or
  `semantic_review.acknowledges_broad_ambiguity: true` (top-level
  `broad_rule_acknowledgement` also accepted). A premise whose citations are only
  background-only broad rule(s) cannot be used as `inferences[*].premise_ids` or
  hypothesis `supporting_evidence` unless a specific/non-background citation is added.
- Optional `chart_scenarios`: non-empty list (each has unique `scenario_id`/`id`,
  `birth_time`/`birth_input`/`time`/`label` text, `status` in
  `candidate`/`excluded`/`confirmed`/`needs_confirmation`, optional declared
  `evidence_ids`) and when present requires non-empty `event_use_policy` (string or
  object with `policy`/`text`/`statement`). These make birth-time uncertainty and
  event-use guardrails structured; missing fields under uncertainty are returned as
  `birth_time_guardrail` warnings, not silent success.
- `inferences`: `{evidence_id, statement|claim, premise_ids|evidence_ids|references}`
  with non-empty refs to declared evidence IDs
- `hypotheses`: at least two distinguishable hypotheses with unique IDs,
  `direction`/`label`/`claim`, allowed status, `supporting_evidence`,
  `counter_evidence`, non-empty `falsifiers`, `competing_hypotheses`, non-empty
  `next_evidence_queries`; conditional/contested/weakened require supporting
  evidence; `insufficient` requires non-empty `missing_evidence`; refs must exist
  in declared evidence layers.
- `timing_windows`: non-empty list; each window has `window_id`/`id`,
  `window`/`label`/`timeframe`, non-empty `layers`, declared `evidence_ids`,
  non-empty `conditions`, `counter_examples`, `falsifiers`, allowed `status`. The
  highest-resolution layer determines date/time schema: `monthly` requires
  `solar_date_range` (`start`/`end`/`day_count`/`lunar_month`/`leap`/`basis="lunar_month"`);
  `daily` requires lunar-day `solar_date_range` (`start == end`, `day_count == 1`,
  `lunar_month`, `lunar_day`, `leap`, `basis="lunar_day"`); `hourly` requires both
  lunar-day `solar_date_range` and `time_range` (`start`/`end` HH:MM or `24:00`,
  optional `branch`, `day_part`, `basis` in `shichen_table`/`explicit`; start < end).
  Non-hourly windows use null/omit `time_range`; non-monthly windows without daily
  granularity use null/omit `solar_date_range`.
- `unknowns`: list of strings/objects.

Forbidden fixed-prediction fields (`verdict`, `destiny`, `exact_prediction`,
`prediction_accuracy`, `accuracy`) are rejected. Every response states
`semantic_entailment: "not_verified_by_machine"` and
`human_review_required: true`; success returns deterministic `validation_hash`,
`evidence_id`, `semantic_review_summary` (total recorded reviews/status counts,
structural review counts, unreviewed/rejected IDs, warnings; machine cannot verify
semantics), `birth_time_guardrail` (uncertainty markers, scenario/event-policy
presence, warnings) and `broad_rule_guardrail` (cited broad rule IDs, counts by
ambiguity, background-only IDs, acknowledged/unacknowledged IDs and
background-only-only premise IDs); failure is exit 6 with errors (including
`broad_rule_guardrail` when applicable) and validation_hash/evidence_id in
`error.details`. Running this tool via
`session.call` does not require output-internal inference evidence IDs to be
pre-registered in the transcript and is budget-exempt for byte accounting.

## Local workbench (`scripts.kb.workbench`)

Binds only `127.0.0.1`/localhost (`make_server` rejects other hosts). Preserves
deterministic chart/SVG/Yishu trace/entries/gaps display and adds:

- `GET /api/health`, `GET /api/sessions`, `GET /api/session?session_id=...`
- `POST /api/analyze`, `/api/knowledge/search`, `/api/session/init`,
  `/api/session/verify`, `/api/case/search`, `/api/case/get`, `/api/case/reveal`,
  `/api/practice/exercise`, `/api/practice/review`

Workbench is a development/research inspection console, not a public service and
not a replacement for the Agent CLI contract.

## Diagnostics

- `validate` — checks version/source provenance, index readiness, quarantine
  exclusion counts, availability of M1–M4 tool modules, and reports
  `knowledge_layer_scope_coverage` (active assertions/rules by `layer_scope` and
  review status, plus `temporal_layers` per-layer assertion/rule counts,
  layers without assertions/rules and deterministic warnings) so temporal source
  gaps are visible without claiming semantic verification or layer inactivity.
  It also reports `counts.clauses_active`/`clauses_total`, `clause_coverage`
  (total, review/semantic-review breakdowns, per-work claims/sections/clauses
  coverage, covered sections with linked assertion/rule IDs, uncovered section
  count, `condition_expr_count`, linked/unlinked counts and deterministic
  `orphan_links` diagnostics), `broad_rule_ambiguity` and `rule_audit` (duplicate
  condition groups, largest group, modality-tension groups, same-claim
  broad→refined overlap, background-only counts). The committed audit report is
  `docs/kb/rules/inference/audit_report.json`; `python3 -m scripts.kb.rule_audit --check`
  verifies it. These are coverage/structural diagnostics only, not expert review.
- `benchmark` — measures representative chart/state/render/transform/diff/knowledge/
  case calls (`iterations`, `warmup`) and returns latency/result-byte metrics;
  latency is diagnostic and not a deterministic tool output.
