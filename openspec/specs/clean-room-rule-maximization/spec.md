# clean-room-rule-maximization Specification

## Purpose

Defines the final breadth expansion of clean-room draft rules from public-domain QUANSHU claims and original method notes, increasing rule count and temporal/pan layer coverage while keeping exact source anchors, draft status and copyright boundaries.

## Requirements

### Requirement: Claim-level public-domain draft rules

Structurally mapped QUANSHU claims SHALL compile deterministically into broad draft rules with stable IDs, section-context conditions, exact quote/line/claim anchors, source metadata and draft conclusion caveats.

#### Scenario: Claim rules generated and searchable

- **WHEN** the claim-rule compiler runs over QUANSHU claims
- **THEN** claim-level draft rules are generated with valid conditions/source anchors and searchable by work/layer/query

### Requirement: Expanded original method matrix coverage

Original METHOD notes SHALL cover monthly/daily/hourly and pan-variant palace matrices in project-authored wording, with matching assertions and procedure rules; no third-party text is copied.

#### Scenario: Temporal/pan method coverage

- **WHEN** a caller filters METHOD rules by monthly/daily/hourly/pan_variant
- **THEN** palace-specific draft method rules are returned and validate reports expanded layer coverage

### Requirement: Deterministic check, draft status and rights boundaries

`--check` SHALL verify claim/classical/method/assertion generated rule files and source anchors are current; all rules remain draft, clean-room and free of fixed-prediction/accuracy or public-release claims.

#### Scenario: Generated files stale or invalid

- **WHEN** generated rule files differ from compiler output or source anchors mismatch
- **THEN** checks fail; validation stays private/draft-only
