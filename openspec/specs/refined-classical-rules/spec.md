# refined-classical-rules Specification

## Purpose

Defines deterministic sentence-level refinement of broad public-domain QUANSHU claim rules into draft semantic conditions using explicit stars, branches, palaces, brightness, transformations and combination markers, while preserving exact anchors and clean-room draft boundaries.

## Requirements

### Requirement: Deterministic refined classical rules

The system SHALL compile exact QUANSHU sentence quotes with explicit structural features into draft refined rules with stable IDs, at least two condition predicates including a specific non-layer predicate, specificity tags and exact line/quote/claim/source anchors.

#### Scenario: Refined rule generation

- **WHEN** a sentence contains a star and branch or brightness/palace/sihua/combo feature
- **THEN** a refined draft rule is generated with a concrete chart-fact condition and source anchor

### Requirement: Additive specificity layer and deterministic checks

Refined rules SHALL be additive over broad claim rules and searchable by their specificity tags; `--check` SHALL verify generated refined rules match deterministic output and source anchors; all rules remain draft.

#### Scenario: Stale or malformed refined file

- **WHEN** refined rules are manually changed or a source anchor mismatches
- **THEN** `--check` fails and asks for regeneration; draft/clean-room status remains enforced

### Requirement: No expert/accuracy or copyright overreach

Refinement SHALL be deterministic machine extraction from public-domain QUANSHU text, with no copied Wang Tingzhi text, expert-review claim, accuracy metric or fixed-destiny claim.

#### Scenario: Public-domain provenance and draft limits

- **WHEN** a refined rule is inspected
- **THEN** its source work/line/claim/quote and draft caveat are visible and no expert/accuracy claim is present
