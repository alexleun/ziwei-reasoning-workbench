# Tasks

- [x] 1.1 Extend `rule_ambiguity.py` with `inference_eligibility` / `background_only`; regenerate broad rules and index.
- [x] 1.2 Add `evidence.validate` broad-rule gating (`broad_rule_guardrail`, acknowledgement gate, no sole background-only inference/supporting premise) + schema hints/tests.
- [x] 1.3 Add `scripts/kb/rule_audit.py` audit report (duplicate conditions, modality tension, broad/refined overlap), wire into `validate` and `scripts.check`.
- [x] 1.4 Add deterministic daily `solar_date_range` and hourly `time_range` metadata to chart/state; extend `evidence.validate` daily/hourly timing-window validation + tests.
- [x] 1.5 Update docs/skill/LLM prompt/report; rebuild index; run full check + smoke; sync/archive and commit/push private repo.
