# Design — Background-only gating, audit and temporal windows

## Broad-rule gating

`scripts/kb/rule_ambiguity.py` classifies broad rules and adds:

- `inference_eligibility`:
  - `none` → `structured_candidate`
  - `low` → `structured_broad_candidate`
  - `medium` → `requires_explicit_review`
  - `high` → `background_only`
- `background_only` boolean (`True` only for high ambiguity broad rules).

`evidence.validate` parses source-premise citations, resolves cited rule IDs through
the index, and checks:
- high/background-only citations require a recorded semantic review node plus
  `semantic_review.broad_rule_acknowledgement` (non-empty string) or
  `semantic_review.acknowledges_broad_ambiguity: true` (or top-level
  `broad_rule_acknowledgement`);
- if a premise cites only background-only rule(s) (no entry/claim/clause/assertion or
  non-background rule citation), it cannot be used in `inferences[*].premise_ids` or
  hypothesis `supporting_evidence`; use it as background/counter-evidence or add a
  specific citation;
- returns `broad_rule_guardrail` summary and deterministic schema hints.

## Rule audit

`scripts/kb/rule_audit.py` loads the ruleset, computes:
- condition-signature groups and largest groups;
- groups with assertive (`主`/`多主`) and cautious (`未必`/`恐`/`防`) modalities;
- same-claim broad/refined overlap by `source[].claim_id`;
- background-only / eligibility counts.
Writes `docs/kb/rules/inference/audit_report.json`; `--check` compares regenerated report.
`agent_tools validate` includes `rule_audit` summary.

## Daily/hourly time windows

`zwds/calendar.py` adds `lunar_day_solar_date_range(year, month, day, leap=False)`
returning `{start, end, day_count:1, lunar_month, lunar_day, leap, basis:"lunar_day"}`
or `None` when not derivable.

`zwds/chart.py` daily layer carries `solar_date_range`; hourly layer carries
`time_range` resolved from `time.shichen` rule rows. If only `hour_branch` is given for
a duplicated branch (子: 早子/夜子), metadata reports `ambiguous_day_part: true` plus
candidate ranges instead of guessing. `zwds/state.py` preserves `time_range` in
`layer_metadata`.

`evidence.validate` timing windows choose the highest resolution in `layers`:
- `hourly`: require daily `solar_date_range` (basis `lunar_day`) and `time_range`
  object with valid `start`/`end` HH:MM (optionally branch/day_part/basis);
- else `daily`: require `solar_date_range` basis `lunar_day` (start == end,
  day_count == 1, lunar_day, leap);
- else `monthly`: existing lunar_month range rules;
- otherwise `solar_date_range` and `time_range` must be null/omitted.

## Documentation/tests

Update `docs/TOOL_CONTRACT.md`, `docs/SPEC.md`, `docs/FOUNDATIONS.md`, README,
QUICKSTART, skill, `llm_consult.SYSTEM_PROMPT`, `docs/reports/`, and add tests for
gating, audit, daily/hourly metadata and timing-window validation. All new content
remains draft; no human-expert review.
