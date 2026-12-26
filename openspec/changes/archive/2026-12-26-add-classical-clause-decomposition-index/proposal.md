# Proposal — Add classical clause decomposition index

## Why

Clean-room KB now imports public-domain 《紫微斗數全書》 as raw source lines/claims and
chunked entries (2,085 claims / 459 entries), but most classical clauses are not yet
decomposed into structured subject / condition / outcome / layer / caveat records.
Only 27 draft assertions and 27 project-authored rules exist. Basic text retrieval works,
but classical condition-based inference and audit of which source sentence supports
which rule remain weak.

## What changes

Add an additive **clause decomposition layer** over existing claims, without replacing
raw source texts, claims, entries, assertions or rules:

- Define a deterministic clause schema and validator:
  exact source quote + `work`/`section_id`/`claim_id`/line anchors; subject
  (stars/palaces/sihua/layer); condition/outcome text; optional executable
  `condition_expr`; modality/polarity/caveats; draft/reviewed state; semantic review;
  optional links to assertion/rule IDs.
- Add clause index data (`docs/kb/clauses/` or equivalent) and SQLite tables/links;
  extend `knowledge.search` / `knowledge.get` with `kind=clause` and filters;
  preserve existing behavior and output shapes for other kinds.
- Add deterministic validation (exact quote in source claim, valid fact paths,
  no fabricated anchors, no forbidden fixed-prediction/fatalism fields, duplicate IDs,
  review status consistency, hash-bound review records).
- Add staged extraction plan for public-domain 《紫微斗數全書》:
  1) 諸星問答論、四化、輔佐煞曜; 2) 十二宮; 3) 大限/流年/太歲;
  4) 格局/賦文/其他 chapters; 5) review/acceptance and coverage reporting.
- Add owner/human review workflow (draft → needs_review → reviewed/rejected) and
  metrics (coverage by section/work, review status, orphan clauses, linked rules).

## Out of scope

- No automatic acceptance of clauses as expert truth; no accuracy/fixed-destiny claims.
- No bulk unverified conversion of every classical sentence into executable rules.
- No modern copyrighted annotations/translations or third-party commentary; only
  public-domain source text with preserved attribution/revisions.
- No public release or deployment; private repo review remains.
