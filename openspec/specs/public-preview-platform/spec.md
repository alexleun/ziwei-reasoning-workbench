# public-preview-platform Specification

## Purpose

Defines public-preview hardening for the clean-room Zi Wei Dou Shu Skill + KB platform: auditable evidence/session gates, original own-words Zhongzhou-inspired rule notes, Traditional Chinese project language/positioning and completed public-preview checklist.

## Requirements

### Requirement: Semantic review provenance and hard gates

`evidence.validate` SHALL support semantic_review `review_mode` with human_expert provenance, reject structurally matched premises lacking recorded semantic review, and reject rejected premises cited as inference or hypothesis support.

#### Scenario: Matched premise needs review

- **WHEN** a source premise has `condition_match.status=matched` without recorded semantic review
- **THEN** validation fails with a semantic-review schema hint

### Requirement: Final-analysis validation-before-final audit

`session.call evidence.validate` SHALL record a validation receipt; `session.record final_analysis` SHALL require a prior successful validation and matching `validated_output_ref` (or full output), and `session.verify`/`session.replay` SHALL preserve and report auditable final-analysis refs.

#### Scenario: Premature final analysis rejected

- **WHEN** final_analysis is recorded without valid prior validation reference
- **THEN** session record fails deterministically and verify reports audit metadata

### Requirement: Original Zhongzhou-inspired own-words rules

The clean-room KB SHALL include original project-authored Traditional Chinese method notes/rules inspired by Zhongzhou reasoning concepts, with no third-party copied text and draft status.

#### Scenario: Original rules searchable

- **WHEN** a caller searches METHOD entries/assertions/rules for Zhongzhou-inspired patterns
- **THEN** draft own-words rules with provenance are returned and compiled rules stay deterministic

### Requirement: Traditional Chinese project language and Skill + KB purpose

Public project documentation, skill and onboarding SHALL use Traditional Chinese as the primary language, describe the project as an Agent Skill + clean-room KB platform, include a public quickstart and complete the public-preview checklist with documented caveats.

#### Scenario: Public reader onboarding

- **WHEN** a public reader opens README/quickstart/skill
- **THEN** they see Traditional Chinese purpose, bundled/not-bundled expectations, quickstart commands, safety/privacy/licence notes and release gates
