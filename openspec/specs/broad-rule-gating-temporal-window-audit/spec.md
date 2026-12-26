# broad-rule-gating-temporal-window-audit Specification

## Purpose

Defines background-only gating for high-ambiguity broad rules, deterministic rule audit reporting, and validated daily/hourly time windows.

## Requirements

### Requirement: Background-only broad rule gating

High-ambiguity broad rules SHALL be marked `inference_eligibility=background_only` and `background_only=true`. `evidence.validate` SHALL require recorded semantic review plus explicit broad-rule acknowledgement for any high-ambiguity broad-rule citation, and SHALL reject using a premise whose citations are only background-only broad rules as an inference premise or hypothesis supporting evidence unless a specific/non-background citation is present.

#### Scenario: High-ambiguity broad citation is gated

- **WHEN** a source premise cites a high-ambiguity broad rule without acknowledgement, or cites only that rule and is used as inference/supporting evidence
- **THEN** validation fails deterministically with schema hints, and valid output includes `broad_rule_guardrail`

### Requirement: Rule overlap and contradiction audit

A deterministic audit report SHALL record duplicate condition groups, modality-tension groups, same-claim broad/refined overlap, and background-only counts; `validate` SHALL surface the audit summary and the check suite SHALL verify the report is current.

#### Scenario: Audit report current

- **WHEN** `scripts.kb.rule_audit --check` runs or `validate` is called
- **THEN** the committed audit report matches regenerated data and `rule_audit` is shown

### Requirement: Daily and hourly time-window validation

Daily layers SHALL expose deterministic `solar_date_range` (`basis=lunar_day`) when derivable; hourly layers SHALL expose deterministic `time_range` (with ambiguous 子 day-part flagged rather than guessed). `evidence.validate` SHALL require daily windows to carry a valid lunar-day `solar_date_range` and hourly windows to carry both lunar-day `solar_date_range` and valid `time_range`.

#### Scenario: Invalid daily/hourly window rejected

- **WHEN** a daily window has no valid lunar-day range, or an hourly window lacks a valid time range
- **THEN** validation fails with timing-window schema hints
