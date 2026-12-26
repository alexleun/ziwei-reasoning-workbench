# Tasks

## 1. Clause enrichment and clause→rule compiler

- [x] 1.1 Extend `docs/kb/clauses/quanshu.yaml` with additional defensible `condition_expr` values for main-star, auxiliary-star, palace-chapter and temporal clauses; keep quotes/anchors/review status unchanged.
- [x] 1.2 Add `scripts/kb/compile_classical_rules.py` deterministic compiler for `classical_rules.yaml` and `method_rules.yaml`; validate source anchors/clause links; CLI `--check`/`--write`.
- [x] 1.3 Add `QUANSHU` and `METHOD` source metadata to `docs/kb/rules/inference/sources.yaml`; update ruleset manifest/version; keep seed rules and review packet compatible.
- [x] 1.4 Add focused tests for clause condition enrichment and deterministic classical/method rule compilation.

## 2. Original METHOD work and temporal/pan coverage

- [x] 2.1 Create `docs/kb/method_import.json` with 24 original clean-room method notes, entries and assertions covering core method and all temporal/pan layer scopes.
- [x] 2.2 Import `METHOD` via `scripts.kb.import_source` with explicit rights/license metadata; keep all records draft.
- [x] 2.3 Generate `classical_rules.yaml` and `method_rules.yaml` draft rules; rebuild index and ensure temporal/pan layer coverage visible in `agent_tools validate`.
- [x] 2.4 Add search/get tests for METHOD entries/assertions/rules, classical rule search/filters, and temporal/pan layer coverage.

## 3. Docs, reports and verification

- [x] 3.1 Regenerate clause coverage/review packet; update KB counts/docs, README, tool contract/spec/skill/report with new draft counts and limits.
- [x] 3.2 Run `python3 -m scripts.check full`, clause/index/rule checks, `openspec validate --strict`, fresh-clone system smoke; commit/push private repo.
- [x] 3.3 Keep public release blocked; all new content draft, no copyright/expert/accuracy claims, no public deployment.
