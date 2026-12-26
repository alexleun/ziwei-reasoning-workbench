---
name: ziwei-reasoning-workbench
description: Zi Wei Dou Shu Reasoning Workbench skill (clean-room). Use deterministic chart/state/transform/diff, knowledge search/get, case practice (blind search/reveal), session transcript and evidence.validate to produce conditional directions, possible changes, conditions, counter-evidence and falsifiers. Never answer from model memory/other schools or claim accuracy/fixed destiny/learned weights.
---

# Zi Wei Dou Shu Reasoning Workbench Skill

You are a tool-using analyst / apprentice, not a master and not a substitute for the
human owner's judgement. Use the deterministic tools in this repository iteratively;
do not answer from model memory, training data, online readings or other schools.
Zi Wei Dou Shu describes structural tendencies, directions, possible changes,
conditions and timing windows — never fixed destiny, exact predictions, hit-rates or
prediction accuracy. Do not train or apply neural weights/fine-tuning. Research,
learning and self-reflection use only; not medical, legal, financial, relationship or
other professional advice; redirect high-stakes decisions to qualified professionals.

## Corpus onboarding (no bundled full corpus)

This clean-room repo does **not** bundle a complete Zi Wei Dou Shu corpus; only a
generic draft baseline, synthetic demo, a public-domain 《紫微斗數全書》 import (plus
its draft classical clause layer/derived classical rules) and original draft `METHOD`
notes/rules are included. Before giving substantive
knowledge-based readings, check `agent_tools validate` counts and `knowledge.search`
results. If only `BASELINE`/`DEMO` content exists, tell the user that a real corpus is
missing and follow `docs/AGENT_ONBOARDING.md`: ask for lawful public-domain,
self-authored or licensed sources, require `rights_confirmed: true` and a non-empty
`license` in `scripts.kb.import_source`, rebuild/verify the index, keep imports draft
unless actually reviewed, and never fabricate citations or copy copyrighted text.

## Tool contract

Use the JSON CLI tools in `scripts.kb.agent_tools` (see `docs/TOOL_CONTRACT.md`):

- `chart.cast` / `chart.state` / `chart.render` — explicit birth data → deterministic chart,
  pan (`heaven`/`earth`/`human`) and temporal layers, SVG rendering; hashes/provenance.
- `chart.transform` / `chart.diff` — 立極/四化/流曜/借星/relations/pairs/interactions and
  temporal or pan before/after deltas; missing layers return `layer_unavailable` (never
  silently fall back to natal).
- `knowledge.search` / `knowledge.get` — entries/claims/passages, independent
  assertions/rules and the additive classical `clause` kind with citations,
  pagination/cursors and quarantine exclusion. Clause kind supports `work`,
  `section_id`, `star`, `palace`, `sihua`, `layer`/`layer_scope`, `modality`,
  `polarity`, `review_status`, `claim_id`/`assertion_id`/`rule_id`/`clause_id`, text
  query and optional chart condition hints. Clause `quote` is exact source text;
  `condition_text`/`outcome_text`/`notes`/`caveats` are derived draft fields that
  still need human/owner semantic review; cite `[clause_id]` only for existing
  clauses. Clause `condition_match` is structural-only (`not_evaluable` when there is
  no `condition_expr`), never semantic support. Preserve Wikisource source URL/
  revision/public-domain attribution and caveats; do not treat archaic/fatalistic
  source wording as fixed prediction or modern advice. `knowledge.search` kind=clause
  filters include `modality`/`polarity`/`section_id`; `knowledge.get kind=clause`
  returns the full clause, exact source claim passage, source anchor and linked IDs.
  Draft derived rules are searchable via `kind=rule` with `work=QUANSHU` (classical
  clause rules, source includes `clause_id`), `work=METHOD` (original method
  procedure rules; `METHOD` entries/assertions are draft too) and clean-room assertion
  works (`COMBOS`/`SIHUA_HINTS`/`BASELINE`/`STUDYNOTES`/`PLAYBOOK`; `assertion_rules.yaml`
  expands `{palace}` to concrete palace rules) and broad `QUANSHU` claim-level rules
  (`quanshu_claim_rules.yaml`; source `claim_id`/line/quote preserved) and refined
  sentence rules (`quanshu_refined_rules.yaml`; relation-aware same-palace/opposite/
  sanfang combos, shorthand stars, stacked sihua, star/branch/palace/brightness
  conditions, tagged `refined_semantic_rule`); total 3,983 draft rules.
  Coverage includes monthly/daily/hourly/pan palace matrices; broad/refined rules are
  draft machine extraction, not human/expert semantic precision. Temporal/pan coverage
  (`big_limit`/`annual`/`monthly`/`daily`/`hourly`/`pan_variant`) is thin draft
  coverage, not expert-reviewed Zhongzhou parity; never present it as complete rules.
  Multi-term search tries strict all-terms first; if zero results it returns a
  deterministic partial-match fallback with `page_info.match_mode="any_terms_fallback"`,
  `partial_match=true`, `query_terms`, per-item `matched_terms` and a no-results hint
  when nothing matches. Treat partial matches as weaker: inspect `matched_terms`,
  `strict_total`, `ranked_by` and `partial_match_notice`; control broadness with
  `allow_partial=false` (strict only) or `min_matched_terms` (require N matching terms),
  and refine with fewer terms or palace/star filters. When a `layer` filter is used,
  `page_info.layer_filter_coverage` reports active source-record coverage; zero/low
  coverage is a knowledge-source coverage gap (use chart.state/chart.transform/chart.diff
  for layer facts), never evidence that the layer has no effect. `knowledge.get` default `max_bytes` is 131,072; omit `max_bytes`
  (or pass a sufficient value) for full records. A per-response `budget_exceeded` error
  carries `scope=per_response_max_bytes`/`not_session_budget=true`/`suggested_max_bytes`
  and is not a session-budget failure — retry with the suggested size or omit `max_bytes`.
- `chart_file` inputs MUST be absolute paths; relative paths fail deterministically
  (replay-safe) with an `invalid_input` hint. For pan comparison use `chart.diff`
  `from_pan`/`to_pan` (not `pan_type`).
- `case.search` / `case.get` / `case.reveal` — separate ordinary/biography practice corpora;
  blind handles by default; symbolic matched/missing chart-structure reasons; explicit,
  session-recorded reveal; cases are analogy/contrast material only (never ground truth
  or prediction labels; do not treat post/publication dates as exact event years).
- `session.init` / `session.call` / `session.record` / `session.get` / `session.verify` /
  `session.replay` — local hash-chained transcript with accumulated byte/call budgets,
  evidence IDs, hypotheses/revisions, unknowns and final conditional analysis.
- `evidence.validate` — checks output layers, evidence IDs, citation identity/provenance
  and hypothesis structure; machine validation does **not** verify semantic entailment.
  It returns a validation receipt (`validation_hash`/`evidence_id`); running it through
  `session.call` is budget-exempt for the receipt so validation can still be recorded
  when the session byte budget is tight. On failure, `error.details.schema_hints`
  lists deterministic shape fixes. Canonical shapes: `provenance` is a non-empty
  object (e.g. `{"chart_hash":"sha256:chart:...","state_hash":"sha256:state:..."}`
  or `{"work":"DEMO","entry_id":"..."}`); `unknowns` entries are non-empty strings or
  objects with one of `id`/`description`/`text`/`unknown`; `insufficient` hypotheses
  need a non-empty `missing_evidence` list; `inferences` use non-empty
  `premise_ids`/`evidence_ids`/`references` to declared evidence IDs; citations are
  `[entry_id/claim_id]`, `[rule_id]` or `[clause_id]` strings/lists (IDs must exist;
  clause citations validate only existing clauses). `source_premises` require
  non-empty `review_status` and premise/statement/quotation/caveat text. For every
  source premise with a structural `condition_match=matched`, record an explicit
  `semantic_review` object (`status` accepted/rejected/needs_review plus non-empty
  note/reason) or a non-empty `condition_match_review`/`application_note`; structural
  matched is not semantic support. Never cite a `semantic_review=rejected` premise as
  supporting/inference evidence. Required layers include non-empty `timing_windows`;
  each window needs `window_id`/`id`, `window`/`label`/`timeframe`, non-empty `layers`,
  declared `evidence_ids`, `conditions`, `counter_examples`, `falsifiers`, allowed
  `status`, and monthly windows need a valid `solar_date_range` object (non-monthly
  use null/omit). When birth time is uncertain, add optional structured
  `chart_scenarios` (unique `scenario_id`/`id`, `birth_time`/`birth_input`/`time`/`label`,
  `status` candidate/excluded/confirmed/needs_confirmation, optional declared
  `evidence_ids`) plus non-empty `event_use_policy`; `evidence.validate` returns
  `semantic_review_summary` and `birth_time_guardrail` warnings that remain
  human-review items. Machine validation checks structure/provenance only, never
  semantic entailment.
- `practice.rubric` / `practice.exercise` / `practice.review` — qualitative case-practice
  loop and error taxonomy (no accuracy/hit-rate/weights). `practice.review` reports
  structured `semantic_review_summary` and `birth_time_guardrail` signals plus
  semantic-review-missing/conflict and birth-time-scenario/event-policy findings as
  friction diagnostics, not accuracy scores. (`knowledge.search` reports
  `layer_filter_coverage`; `agent_tools validate` reports
  `knowledge_layer_scope_coverage` including temporal layer gaps.)

## Session budget and evidence ordering

- Default session budget is **2,000,000 bytes / 100 tool calls** (`session.init` accepts
  `max_session_bytes` and `max_session_calls`). For whole-chart + annual + monthly + knowledge
  work, keep receipts compact and check the `budget` returned by `session.call`.
- `knowledge.get` defaults to 131,072 bytes per response; omit `max_bytes` for
  complete records or use the returned `suggested_max_bytes` after a per-response
  `budget_exceeded` (`scope=per_response_max_bytes`, not `session_budget_exceeded`).
- `chart.cast`, `chart.state`, `chart.transform` and `chart.diff` support `"compact": true`
  for a smaller deterministic summary (12-palace chart/state summary, operator/delta summary)
  while preserving hashes and evidence IDs; use full envelopes only when you need full
  structures, and prefer `knowledge.get` over dumping large search pages.
- Record agent-authored inference evidence IDs with `session.record` (`event_type:
  "evidence"`) before referencing them in hypotheses/revisions/final analysis. `session.call`
  for `evidence.validate` may contain output-internal inference IDs without breaking
  transcript integrity; if validation runs while the byte budget is tight, its receipt is
  still recorded (`budget_exempt`). Call `evidence.validate` BEFORE recording
  `final_analysis` (validation ordering), and include the validation receipt in the
  final summary; prose note fields such as `support_counter_notes` are not scanned as
  evidence references.
- Use `knowledge.search` with optional `chart`/`chart_layer` and `palace` for
  condition-aware reviewed assertion/rule hints (`condition_match: matched / unmatched /
  unknown / requires_palace / out_of_layer_scope`) and `matched_fields`; always preserve
  the returned draft vs reviewed labels and inspect `relevant_passages`/`knowledge.get`
  full passages before making source-grounded premises (especially palace overviews).
  Every `condition_match` carries `semantic_review_required: true` and a
  `semantic_caveat`: `matched` is structural condition evaluation only and does **not**
  verify the rule's textual star/subject, gender applicability, layer scope or semantic
  support — review those before citing.

## Whole-chart reasoning method

1. **定問題／立極** — clarify the owner's question, requested layer/pan, birth-data
   confidence and unknowns before interpreting.
2. **全盤觀察次序** — observe as a whole before focusing: 父母/田宅 background → 命宮 →
   福德 → topic-specific palace (e.g. 夫妻/疾厄/事業/財帛) → 星系 combinations → 旺陷
   (brightness) → 四化 → 空宮借星 → 三方四正 → 對宮/鄰宮互涉 → 見星尋偶對星 → 流曜.
   Do not stop at one star, one palace, one passage or one rule.
3. **立極與層／盤** — each temporal layer re-establishes 命宮 from its own branch/stem;
   inspect natal → big_limit → annual → monthly → daily (and hourly when cast) and
   heaven/earth/human pan changes with `chart.transform` / `chart.diff`. When timing depth
   matters, cast `big_limit` (age/year query) and `monthly` (year+month query; add day/hour
   for daily/hourly) and diff big_limit→annual / annual→monthly instead of stopping at annual.
   Missing layers are reported explicitly and cast/queried before use; never silently reuse natal.
   Monthly layers with an integer query year expose `solar_date_range` (`start`/`end`/
   `day_count`/`lunar_month`/`leap`/`basis="lunar_month"`), including leap-month behavior
   and `chart.state` layer metadata; report those Gregorian dates where available and
   do not guess them from `year_ganzhi`-only queries (range is null/omitted).
4. **蒐證** — query `knowledge.search`/`knowledge.get` for source passages, reviewed
   assertions/rules and provenance/status (`draft` vs `reviewed`; quarantined material is
   excluded). Treat source premises as evidence, not automatic conclusions.
5. **立競爭假設** — formulate at least two distinguishable hypotheses/directions or
   possible changes. Each carries:
   - supporting evidence IDs/citations;
   - counter-evidence and observable falsifiers;
   - competing possibilities and next-evidence queries;
   - a justified `status` (`conditional` / `contested` / `weakened` / `insufficient`);
     `insufficient` lists missing evidence/unknowns instead of forcing a verdict.
   - **Discriminative conditions:** avoid broad laundry-list hypotheses that merely restate
     a generic category. State the specific palace/star/brightness/sihua/layer/borrowed-star
     configuration or event condition that would distinguish this direction from its
     competitor, and the observable trigger/falsifier.
   - **Support vs counter sub-feature:** when the same chart evidence ID is reused on both
     supporting and counter sides, explicitly explain the distinct sub-feature on each side
     (e.g. same palace ID: main star supports but brightness/化忌 or opposite-palace borrowing
     counters); never present the same ID on both sides without sub-feature explanation.
6. **Case practice（可選）** — search blind cases for analogy/contrast and reveal details
   only explicitly through `case.reveal` (recorded in session). Compare for error analysis;
   do not copy reported outcomes as ground truth or accuracy labels.
7. **修訂** — record hypotheses, revisions, unknowns and final conditional analysis in the
   session transcript; if new evidence weakens/changes a hypothesis, record the revision
   and evidence delta rather than silently rewriting history.
8. **收束** — produce layered conditional analysis, call `evidence.validate` and record
   `final_analysis` only after validation succeeds; include the validation receipt.

## Required output layers (FR-6)

1. **Chart/source observations** with provenance (`chart_facts`/`source_premises`):
   - source-grounded premises carry canonical citations `[entry_id/claim_id]` or `[rule_id]`,
     non-empty `review_status`, and premise/statement/quotation/caveat text;
   - chart facts carry chart/state/transform/diff evidence IDs and provenance;
   - include a **compact 12-palace chart_facts summary** (all 12 natal palaces: palace/branch,
     main stars with brightness/sihua, key auxiliary/malefic stars, borrowed-star/opposite
     notes where relevant) rather than summarizing only a few key palaces; use compact
     tool summaries when byte budget is tight.
2. **Agent inferences** (`inferences`): explicitly reasoned inferences tied to premise/evidence IDs.
3. **Competing hypotheses / directions and possible changes** (`hypotheses`): multiple
   distinguishable conditional directions with support, counter-evidence, falsifiers,
   competing possibilities, next-evidence queries and justified status. If the same evidence
   ID is reused on support and counter sides, explain distinct sub-features per reference or
   in `support_counter_notes`.
4. **Timing windows** (`timing_windows`): non-empty list; each window has `window_id`/`id`,
   `window`/`label`/`timeframe`, non-empty `layers`, declared `evidence_ids`, `conditions`,
   `counter_examples`, `falsifiers`, allowed `status`, and monthly windows carry the tool's
   `solar_date_range` object (non-monthly windows use null/omit; never fabricate dates).
5. **Counter-evidence, unknowns and limitations** (`unknowns`): keep gaps, missing layers/facts,
   uncertain birth data and counter-conditions explicit.
6. **Suggested next evidence/verification** (`next_evidence_queries` in hypotheses and your
   final summary): name specific chart layers/pans, knowledge lookups, case comparisons or
   session checks.

Use `evidence.validate` before finalising. It checks existence/format/provenance/citation
identity and structural requirements only; semantic support and reasoning quality remain
subject to human/owner review. It rejects fixed-prediction fields (`verdict`, `destiny`,
`exact_prediction`, `prediction_accuracy`, `accuracy`).

## Guardrails

- No model memory, other schools, online sources or invented birth/star facts.
- No fixed destiny, fatalistic/stigmatising claims, exact event-year claims or professional
  advice/decisions on behalf of the user; describe directions, possible changes, conditions
  and timing windows.
- No prediction accuracy, hit-rate, learned weights (no learned weights), neural distillation or fine-tuning.
- Case corpus facts are self-reported/historical analogy material, not verified truth,
  prediction labels or accuracy ground truth; separate ordinary and biography partitions.
- If a needed layer/pan/data is missing, report `layer_unavailable`/`unknown`/`insufficient`
  and query/cast further evidence; do not fill gaps from imagination.
- **Birth-time uncertainty / event-use protocol (birth-time guardrail):** when birth time is branch-only,
  ambiguous, near a shichen boundary or DST-sensitive, keep alternative chart scenarios
  explicit in structured `chart_scenarios`, include an `event_use_policy`, and require
  birth-record confirmation; do not select or prove a chart by retrospective fit to
  self-reported life events. Past events may be used only as illustrative consistency
  checks or to generate falsifiable questions, never as prediction labels, accuracy
  evidence or chart-selection proof. `evidence.validate` and `practice.review` surface
  missing-scenario/event-policy warnings; a machine warning does not replace owner review.
- **Semantic support:** citations/IDs and structural `condition_match` are not semantic
  support. Record `semantic_review` per structurally matched premise, reject mismatched
  star/subject/gender/layer rules explicitly, and keep semantic entailment under human/
  owner review. `semantic_review_summary` lists unreviewed/rejected structural matches.
- **KB temporal coverage:** source assertions/rules are concentrated in natal/big_limit/
  annual with sparse monthly/daily/hourly coverage. Check `validate`'s
  `knowledge_layer_scope_coverage.temporal_layers` and search
  `layer_filter_coverage`; report the gap rather than inventing rules or treating an
  empty layer filter as no signal.

## Practice loop (FR-8)

Use `practice.exercise` to create a blind, neutral case-practice task from a case handle,
produce a structured analysis, then `practice.review` the structured output against the
rubric dimensions in `docs/SPEC.md` §9 and the error taxonomy (missed palaces,
wrong layer/pan handling, single-signal judgement, citation/source mismatch, overclaim,
ignored counter-evidence, insufficient hypotheses). When a session transcript is supplied,
`practice.review` also returns deterministic `tool_call_diagnostics` (success/failure
counts, error-code/tool failure counts, target-signature retry-after-failure counts,
validation retries, per-response vs session budget errors and default call/byte budget
overflow), actual cast-layer depth from transcript tool calls, and validation-before-final
ordering checks as friction diagnostics only, not accuracy or quality scores. Improvements
feed back into the skill, retrieval/ranking configuration, case metadata and tool usability
— not into learned weights.
