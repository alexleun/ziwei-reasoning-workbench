# clean-room-rule-expansion Specification

## Purpose

Defines lawful expansion of the clean-room public workbench's structured inference coverage from public-domain classical clauses and original project-authored method notes, while preserving draft status, exact source anchors and copyright boundaries.

## Requirements

### Requirement: Public-domain clause condition enrichment

QUANSHU draft clauses SHALL support additional executable `condition_expr` values for clear star, palace and layer contexts while preserving exact quote, claim and line anchors and keeping qualitative clauses text-only.

#### Scenario: Enriched clause conditions remain source-anchored

- **WHEN** a clause receives a structural `condition_expr` for a star, palace or temporal layer
- **THEN** clause validation still requires its exact quote/claim/line/source metadata and accepts only valid chart fact conditions

### Requirement: Deterministic clause-to-rule compilation

The system SHALL deterministically generate draft classical rules from eligible clauses, linking each rule to the source quote/line range and clause ID when available, without copying quote text as the rule conclusion or making fixed-prediction/accuracy claims.

#### Scenario: Classical rule compilation

- **WHEN** the rule compiler runs against enriched QUANSHU clauses
- **THEN** generated rules have stable IDs, valid conditions, draft review status and exact QUANSHU source anchors

### Requirement: Original clean-room method coverage and temporal/pan layers

The clean-room KB SHALL include original project-authored `METHOD` notes and draft rules covering whole-chart method, temporal layers (`big_limit`, `annual`, `monthly`, `daily`, `hourly`) and `pan_variant`, without importing third-party copyrighted text.

#### Scenario: METHOD work and temporal rules searchable

- **WHEN** a user searches entries, assertions or rules for METHOD or a temporal/pan layer
- **THEN** draft results with provenance are returned and validate reports non-zero layer coverage for the covered scopes

### Requirement: Rights, review and public-preview boundaries preserved

All new rules, clauses and METHOD content SHALL remain `draft` (no reviewed/expert claim), preserve public-domain Wikisource attribution for QUANSHU, and contain no copied Wang Tingzhi or other copyrighted source text.

#### Scenario: New content remains draft and clean

- **WHEN** the expanded rule set and method work are validated
- **THEN** all new records remain draft and the repository still passes clean-room checks without public deployment
