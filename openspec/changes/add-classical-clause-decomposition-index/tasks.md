# Tasks

## 1. Clause schema and deterministic validator

- [ ] 1.1 Add `docs/kb/clauses/README.md` + example clause schema (fields, quote/claim/line anchor rules, condition_expr allowed facts, caveats/paraphrase separation, review statuses, link rules).
- [ ] 1.2 Implement `scripts/kb/clauses.py` loader/validator/serializer with unique IDs, exact quote-in-claim verification, line-anchor check, condition schema validation, forbidden-field checks, review-link checks, deterministic ordering.
- [ ] 1.3 Add `python3 -m scripts.kb.clauses validate` CLI and focused tests for fabricated quote rejection, bad claim/section IDs, invalid condition, duplicate clause IDs, reviewed-without-record rejection, rejected-link rules.

## 2. Index, search and retrieval integration

- [ ] 2.1 Extend `scripts/kb/index.py` with additive clause tables/links and source hashing; bump index schema version if needed; preserve existing claim/entry/assertion/rule tables and validate output.
- [ ] 2.2 Extend `knowledge.search` with `kind="clause"` and filters (`work`, `section_id`, `star`, `palace`, `sihua`, `layer`, `modality`, `polarity`, `review_status`, text query), pagination/cursor/max_bytes, deterministic ranking and optional condition_match.
- [ ] 2.3 Extend `knowledge.get` with `kind="clause"`, source passage/claim anchors, linked assertion/rule IDs and citation validation for clause IDs.
- [ ] 2.4 Extend `agent_tools validate` with clause counts, per-work/section coverage, review status breakdown and orphan/link diagnostics; update docs/TOOL_CONTRACT and skill examples.
- [ ] 2.5 Add index/search/get tests for filters, pagination, citations, orphan rejection, old tests regression and rebuild determinism.

## 3. Extraction batches for public-domain 《紫微斗數全書》

- [ ] 3.1 Batch 1: extract 40–80 draft clauses from 諸星問答論 (14 main stars + auxiliary/affliction + four transformations) with exact quotes and initial condition_expr where defensible.
- [ ] 3.2 Batch 2: extract 30–60 draft clauses from 十二宮 chapters with canonical palace mapping and caveats.
- [ ] 3.3 Batch 3: extract 25–50 draft clauses from 大限/二限/流年/太歲 chapters with temporal layer_scope only where source text supports it.
- [ ] 3.4 Batch 4: extract 30–60 draft clauses from 星垣論/斗數準繩/斗數發微論/賦文; preserve metaphor/ambiguity in caveats and avoid over-structuring.
- [ ] 3.5 Batch 5: generate coverage summary (claims per section, clauses draft/reviewed, linked assertions/rules, gaps); add owner-review checklist; do not bulk-convert all claims into rules.

## 4. Review workflow and documentation

- [ ] 4.1 Add review-record workflow for clauses (hash-bound, reviewer_type agent/human/owner, decision, notes/checks) and ensure reviewed status only via approved record.
- [ ] 4.2 Update `docs/kb/README.md`, `README.md`, `docs/TOOL_CONTRACT.md`, `docs/SPEC.md`, skill/prompt with clause layer usage, citations, limits, and public-domain attribution reminders.
- [ ] 4.3 Add coverage/review report under `docs/reports/` and require owner/human review before marking clauses `reviewed`; keep private repo status until release gates pass.
- [ ] 4.4 Run `python3 -m scripts.check full`, `openspec validate --strict`, and rebuild index; commit/push private branch with completion note.

## 5. Acceptance / follow-ups

- [ ] 5.1 Owner review of clause schema, first batch quality, quote fidelity and coverage; decide whether to expand to other public-domain texts (e.g. 紫微斗數全集/骨髓賦 after license/edition verification).
- [ ] 5.2 Deferred: compiled rules from reviewed clauses, temporal-layer rule base, human/expert semantic audit and any hosted/public deployment.
