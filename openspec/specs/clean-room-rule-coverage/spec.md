# clean-room-rule-coverage Specification

## Purpose

Defines deterministic expansion of existing clean-room draft assertions into searchable draft rules with expanded palace coverage, source anchors and temporal/pan layer visibility, narrowing the structured-rule count and coverage gap without copying copyrighted sources.

## Requirements

### Requirement: Clean-room assertions compile into concrete draft rules

Non-demo/non-METHOD clean-room assertions SHALL compile deterministically into draft rules in `assertion_rules.yaml`; `{palace}` placeholders expand across canonical palaces with stable palace-code IDs and concrete fact paths, preserving assertion and source provenance.

#### Scenario: Assertion rule expansion

- **WHEN** the rule compiler runs over COMBOS/SIHUA_HINTS/BASELINE/STUDYNOTES/PLAYBOOK/QUANSHU assertions
- **THEN** concrete and 12-palace-expanded rules are generated with valid conditions, draft status, source anchors and assertion/entry/claim knowledge refs

### Requirement: Temporal and pan layer visibility

PLAYBOOK assertions and derived rules SHALL carry layer scopes matching their condition layers, including `big_limit`, `annual`, `monthly`, `daily`/`hourly` and `pan_variant`, and validation SHALL report non-zero coverage for these layers.

#### Scenario: Layer-filtered rule search

- **WHEN** a caller searches rules with a temporal or pan layer filter
- **THEN** matching draft rules are returned and validate reports non-zero layer counts

### Requirement: Deterministic checks and draft/rights boundaries

`--check` SHALL verify generated rule files and source anchors are current; all generated rules remain draft with no copied copyrighted source text, expert-review claim or public deployment.

#### Scenario: Generated files stale or invalid

- **WHEN** generated rule files differ from deterministic compiler output or source anchors mismatch
- **THEN** `--check` fails and the user is told to regenerate; validation remains private and draft-only
