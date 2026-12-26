# Proposal — Broad-rule gating, rule audit and daily/hourly time-window validation

## Why

The previous change exposed ambiguity metadata and high-resolution temporal rules, but:

1. High-ambiguity broad QUANSHU rules are still only flagged; nothing prevents them
   from being cited as the sole supporting evidence for an inference/hypothesis.
2. There is no deterministic overlap / modality-tension audit across the 4,066 rules,
   so generic breadth rules and refined alternatives are not systematically surfaced.
3. Daily/hourly layers have high-resolution rules but do not yet expose deterministic
   solar-day / shichen time ranges or enforce daily/hourly timing-window schemas in
   `evidence.validate` (only monthly `solar_date_range` is gated).

## What changes

- Extend `disambiguation` with `inference_eligibility` and `background_only`; high
  ambiguity broad rules become `background_only`.
- Add a hard `evidence.validate` broad-rule guardrail:
  - citing high-ambiguity broad rules requires recorded `semantic_review` plus
    `broad_rule_acknowledgement` / `acknowledges_broad_ambiguity=true`;
  - a premise citing only background-only broad rules cannot be an inference premise
    or hypothesis supporting evidence without a non-background/specific citation;
  - result includes `broad_rule_guardrail`; validation errors include schema hints.
- Add `scripts/kb/rule_audit.py` deterministic audit report (`docs/kb/rules/inference/audit_report.json`):
  duplicate condition-signature groups, modality-tension groups, same-claim broad→refined
  overlap, background-only counts; wire into `validate` (`rule_audit`) and `scripts.check`.
- Add deterministic `lunar_day_solar_date_range` and hourly `time_range` metadata to
  daily/hourly layers/state, and extend `evidence.validate` timing windows:
  daily requires `solar_date_range` with `basis="lunar_day"`; hourly requires both a
  daily `solar_date_range` (`basis="lunar_day"`) and `time_range` (`start`/`end` HH:MM).
- Update docs/skill/LLM prompt/report/tests; rebuild index; keep all draft; no human
  expert gate and no accuracy claims.

## Out of scope

- No human-expert review; no accuracy/hit-rate/fixed-destiny claims.
- No new third-party source or public visibility change.
