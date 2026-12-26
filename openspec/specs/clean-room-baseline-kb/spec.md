# clean-room-baseline-kb Specification

## Purpose

Defines the project-authored draft clean-room baseline knowledge base, its conditional assertions/rules, searchable provenance and copyright/expert-claim boundaries.

## Requirements

### Requirement: Project-authored baseline KB seed

The clean-room repository SHALL include a project-authored baseline work covering 12 palace overview entries, 14 main-star entries and reasoning-concept entries, all marked draft and not human-expert reviewed.

#### Scenario: Baseline entries searchable

- **WHEN** the index is built and a user searches for a palace or main-star term
- **THEN** matching baseline entries are returned with citations and `review_status: draft`

### Requirement: Baseline assertions and rules are conditional drafts

Baseline assertions/rules SHALL use generic structural conditions and conditional outcomes, with source anchors to the project-authored baseline lines and no third-party quotes.

#### Scenario: Baseline assertion and rule retrieval

- **WHEN** a user searches assertions or rules for a baseline term
- **THEN** matching baseline assertions/rules are returned and marked draft

### Requirement: No copyright or expert-claim overreach

Baseline content SHALL be original project-authored summaries, contain no third-party copyrighted text and make no expert-validation or accuracy claim.

#### Scenario: Baseline source provenance

- **WHEN** a baseline item is inspected
- **THEN** its provenance points to `BASELINE` project-authored notes with draft status and generic conditional caveats
