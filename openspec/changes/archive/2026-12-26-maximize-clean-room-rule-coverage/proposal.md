# Proposal — Maximize clean-room rule coverage from public-domain claims and original method notes

## Why

The clean-room workbench now has 951 draft rules, but the public-domain 《紫微斗數全書》
contains 2,085 source claims and the original METHOD notes cover only 25 framework
items. Much of the classical corpus is not yet represented as source-anchored rules,
and monthly/daily/hourly/pan coverage remains thin. The owner wants to narrow the
structured rule count/coverage gap further using the abundant public-domain text and
original project-authored method notes (Wang Tingzhi methods referenced/rewritten in
our own words, not copied).

## What changes

- Add deterministic **broad claim-level classical rule compiler**
  (`scripts/kb/compile_quanshu_claim_rules.py`) generating
  `docs/kb/rules/inference/quanshu_claim_rules.yaml` from structurally mapped
  QUANSHU claims (star Q&A, palace chapters, temporal chapters, verse/geju/method
  sections; skipping headings/short lines; exact quote/line/claim anchors; section
  context conditions; all draft).
- Expand original `METHOD` work with 48 additional project-authored notes/rules
  covering monthly/daily/hourly and pan-variant palace matrices, raising METHOD to
  73 entries/assertions/rules; regenerate `method_rules.yaml`.
- Bump ruleset version to 0.3.0; rebuild index; update validation/tests/docs/reports.
- Expected total: **2,767 draft rules** (27 seed + 134 classical clause + 73 METHOD +
  765 assertion-derived + 1,768 QUANSHU claim-level), exceeding the old private
  project's 2,259-rule count while remaining clean-room/draft.

## Out of scope

- No verbatim copying of Wang Tingzhi or other copyrighted books; original wording
  only for method-inspired notes.
- No expert-review, accuracy/hit-rate or complete Zhongzhou-school quality claim.
- No public release/deployment.
