# Proposal — Refine broad classical claim rules into semantic draft rules

## Why

The broad claim-level rule layer raised rule count to 2,767, but many rules use
section-context conditions only. The owner wants refinement: derive more specific
condition trees from the actual source sentences (stars, branches, palaces,
brightness, transformations, combinations) while keeping exact anchors and draft
status.

## What changes

- Add deterministic `scripts/kb/compile_quanshu_refined_rules.py` that splits
  QUANSHU claims into sentences, detects explicit stars, palaces, branches,
  brightness terms, four transformations and co-location/combo markers, and emits
  draft refined rules in `docs/kb/rules/inference/quanshu_refined_rules.yaml`.
- Refined conditions combine layer scope with concrete chart-fact predicates such as
  `palace.{palace}.stars contains ...`, `palace.{palace}.branch in [...]`,
  `palace.{palace}.brightness.<star> in [...]`, `direct_sihua.* not_empty` and star
  combination `all` conditions; each rule has exact sentence quote/line/claim/source
  anchors and draft conclusion caveat.
- Bump ruleset to 0.4.0, add `--check` to `scripts.check`, add tests, rebuild index,
  update docs/coverage/report; keep all content draft and clean-room (no human expert
  review or sub-agent review; deterministic machine refinement only).

## Out of scope

- No claim of expert review, accuracy, fixed destiny or complete Zhongzhou-school
  semantic equivalence.
- No copying of Wang Tingzhi or other copyrighted text.
- No public release/deployment.
