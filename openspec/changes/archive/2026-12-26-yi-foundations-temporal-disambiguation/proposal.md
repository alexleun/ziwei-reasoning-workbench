# Proposal — Yi/五行 foundational principles, temporal high-resolution rules and broad-rule ambiguity

## Why

The clean-room workbench now has deterministic tools, public-domain QUANSHU clauses and
draft rules, but three foundational gaps remain before it can be described honestly as a
Chinese Yi/五行 reasoning platform:

1. The underlying model is not yet stated as a first-class project principle: Zi Wei Dou
   Shu is a cultural Yi-change / qi-li / five-element generative-overcoming symbolic
   algebra and typology (`以星象為型而上`), not high-precision science, not natural science
   and not fatalism. There will be no human expert gate in this project.
2. Temporal coverage is shallow: monthly/daily/hourly slices are mostly generic palace
   notes (~14–18 rules) and do not use concrete layer-specific sihua / visible-star /
   opposite-relation facts.
3. The 1,768 broad QUANSHU claim-level rules include many section-context-only or generic
   `palace.{palace}.stars not_empty` conditions; they are not distinguished from specific
   conditions, and search/ranking/docs do not surface their ambiguity.

## What changes

- Add `docs/FOUNDATIONS.md` recording the Yi-change / qi-li / five-element / algebraic-
  statistical typology model, non-science / non-fatalism / no-human-expert posture, and
  development rules derived from it; align `AGENTS.md`, README, skill, SPEC, onboarding,
  safety, privacy and LLM prompt.
- Add `METHOD-FOUNDATION` original notes/entries/assertions/rules (18 notes) and
  `METHOD-TEMPORAL-RES` high-resolution temporal notes/rules (monthly/daily/hourly plus
  big-limit/annual cross-layer triggers) using concrete layer-specific facts.
- Add deterministic broad-rule disambiguation metadata in
  `compile_quanshu_claim_rules.py` (ambiguity level, reasons, specificity, usage policy),
  expose it in `knowledge.search`/`knowledge.get`, add an `ambiguity` search filter and
  specificity-aware condition-match ranking, and report broad-rule ambiguity counts in
  `validate`/`knowledge_layer_scope_coverage`.
- Rebuild METHOD source/claims/entries/assertions/rules and index; update obtained
  counts, tests and docs; keep all new content `draft` with no expert/accuracy claims.

## Out of scope

- No human expert review gate (owner has explicitly stated there will be no human expert
  in this project); no accuracy, hit-rate, learned weights or fixed-destiny claims.
- No public visibility change/deployment and no third-party copyrighted corpus.
- No new chart engine algorithm beyond existing deterministic cast/state/transform/diff.
