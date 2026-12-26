# Design — Classical clause decomposition index

## Core principle

Keep three distinct layers:

1. **Raw source layer**: `docs/kb/sources/<WORK>.txt`, `section_tree.yaml`,
   `claims/<work>_claims.jsonl` — exact public-domain source text and line anchors.
2. **Clause layer**: normalized decomposition of individual classical statements,
   each pointing back to an exact `claim_id` quote.
3. **Reasoning layer**: entries/assertions/rules — executable conditions and
   conclusions. Clauses may link to assertions/rules; assertions/rules should cite
   clause/claim IDs rather than silently paraphrasing.

Raw text is never overwritten by normalized clauses; normalized fields are explicitly
derived `draft` analysis.

## Clause schema (v1)

Each clause record should include:

- `clause_id` (e.g. `CL-QUANSHU-V1-010-01`), unique stable ID
- `work`, `section_id`, `claim_id`, `quote` (verbatim substring of claim `raw_text`),
  `line_start`, `line_end`
- `source_url`, `source_revision` (from source meta where available)
- `subject`: `stars[]`, `palaces[]`, `sihua[]`, `layer_scope[]`
- `condition_text` (original/condensed condition wording, clearly marked)
- `condition_expr` (optional executable condition using existing fact schema;
  must pass `validate_condition` and allowed fact domains)
- `outcome_text`, `outcome_tags[]`
- `modality`, `polarity` (`positive|negative|neutral|caveat|mixed`)
- `caveats[]`, `notes` (keep paraphrase/interpretation separate from `quote`)
- `review_status`: `draft|needs_review|reviewed|rejected`
- `semantic_review`: `{status, note, reviewer_type?}` (agent vs human/owner)
- `assertion_ids[]`, `rule_ids[]` (optional backlinks; IDs must exist if non-empty)
- `review_record_id` optional hash-bound review record reference

Granularity: one clause per self-contained condition/outcome sentence or tightly bound
short paragraph; avoid decomposing a single sentence into fragments that lose
negation/conditional scope; multi-condition clauses keep `condition_expr` as
`all/any/not` tree and `condition_text` explains the original wording.

## Validation rules

`scripts.kb.clauses validate` (and index build integration) SHALL check:

- unique `clause_id`; required non-empty fields; allowed modality/polarity/layer;
- `work`/`section_id`/`claim_id` exist; `quote` is a non-empty substring of claim
  `raw_text` (normalized whitespace comparison); line range matches claim;
- `condition_expr` absent or valid condition tree with allowed fact paths/ops;
- non-empty `outcome_text`; `caveats`/notes strings;
- `review_status=reviewed` requires a valid approved hash-bound review record with
  reviewer metadata; rejected clauses cannot be linked as positive support by default;
- no fixed-prediction fields, no accuracy/hit-rate/fatalism claims, no fabricated
  source URLs/revisions; no orphan assertion/rule links;
- deterministic ordering and stable serialization; no timestamps in clause records.

## Index integration

Extend SQLite index (additive, new schema version if needed):

- `clauses` table with core fields and JSON columns for subjects/condition/outcome/
  tags/caveats/links/review metadata;
- `clause_claims` link table (clause ↔ claim) and optionally `clause_assertions` /
  `clause_rules` views or JSON links;
- `knowledge.search`: add `kind="clause"`; filters: `work`, `section_id`, `star`,
  `palace`, `sihua`, `layer`, `modality`, `polarity`, `review_status`, text query;
  stable ranking, page_info/cursor/max_bytes unchanged pattern; condition_match when
  chart provided and `condition_expr` exists;
- `knowledge.get`: `kind="clause"` returns full clause + source passage/claim anchors
  and linked IDs; citations accepted as `[clause_id]` only when clause exists;
- existing `kind=entry|assertion|rule|claim|passage` output/semantics unchanged;
- `validate` reports clause counts/coverage/review status and orphan counts, while
  existing `knowledge_layer_scope_coverage` remains.

## Extraction and review workflow

1. **Propose**: Agent/user reads a bounded classical section and proposes clauses with
   exact quotes + structured fields; mark `draft`/`needs_review`.
2. **Validate**: deterministic validator rejects fabricated quotes, bad anchors,
   invalid conditions/links; reports coverage gaps.
3. **Import**: append to clause file for work; rebuild index; searchable immediately
   as draft.
4. **Review**: owner/human reviews sampled/all clauses; records hash-bound review record
   with `reviewer_type` (agent/human/owner) and decision; status changes only through
   recorded review; reviewed clauses may be linked to assertions/rules.
5. **Coverage**: report per chapter/section: claims total, clauses draft/reviewed,
   unlinked clauses, linked assertions/rules, missing chapters.

## Staged scope (public-domain 《紫微斗數全書》)

- Batch 1: 諸星問答論 (14 main stars + auxiliary/affliction + four transformations);
  target 40–80 clauses; high-value star/sihua conditions.
- Batch 2: 十二宮 chapters; target 30–60 clauses; map classical palace wording to
  canonical palaces with caveats.
- Batch 3: 大限 / 二限 / 流年 / 太歲 / 流月-related chapters; target 25–50 clauses;
  populate temporal `layer_scope` where text supports it; avoid inventing rules where
  classical wording is generic.
- Batch 4: 星垣論 / 斗數準繩 / 斗數發微論 / 賦文; target 30–60 clauses; preserve
  metaphor/conditional ambiguity in caveats; only structure clear conditions.
- Batch 5: owner/human review sample, fix errors, publish coverage report; decide
  whether to compile selected reviewed clauses into assertions/rules.

## Risks and open decisions

- Old Chinese ambiguity, negation, metaphor and variant editions: clause decomposition
  can overstate precision; keep `quote`, `condition_text`, `caveats` and reviewer notes.
- Different editions/transcriptions may conflict; record source/revision per clause and
  do not merge silently.
- Granularity tradeoff: too fine loses context, too coarse hurts retrieval; start with
  sentence/short-paragraph granularity and revise schema if needed.
- Review capacity: mark everything draft until actual review; do not claim expert
  validation or accuracy.
- Licensing: QUANSHU is public domain per Wikisource; preserve attribution/revision;
  verify jurisdiction/edition before public release; modern annotations excluded.
- Index schema migration: increment index schema version if needed and rebuild
  atomically; keep old sessions/outputs valid where possible.
