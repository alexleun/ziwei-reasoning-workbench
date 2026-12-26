# yi-foundations-temporal-disambiguation Specification

## Purpose

Defines the Yi/五行 foundation record, high-resolution temporal rule layer and broad-rule ambiguity handling for the clean-room Skill + KB platform.

## Requirements

### Requirement: Yi and five-element foundational principles

The project SHALL record as a first-class normative foundation that Zi Wei Dou Shu is a Chinese Yi-change / qi-li / five-element symbolic-algebraic and typological model with stars as patterns (`以星象為型而上`), not high-precision science, not natural science and not fatalism; there SHALL be no human-expert review gate, and all development SHALL anchor on these principles while keeping draft status and limitation disclosures.

#### Scenario: Foundational principle discoverable

- **WHEN** a reader or Agent opens README, AGENTS, FOUNDATIONS, skill or searches METHOD foundation notes
- **THEN** the Yi-change / qi-li / five-element / algebraic-statistical / non-fatalism / no-human-expert principles are stated explicitly and the notes are draft with provenance

### Requirement: High-resolution temporal rule coverage

The KB SHALL include original draft METHOD rules with concrete layer-specific conditions for `big_limit`, `annual`, `monthly`, `daily` and `hourly` using temporal facts such as visible/direct sihua, visible main stars and opposite-relation sihua; monthly/daily/hourly coverage SHALL materially exceed the generic palace-only baseline and be visible in `validate`/search layer filters.

#### Scenario: Temporal search returns concrete rules

- **WHEN** a caller searches `kind=rule work=METHOD layer=monthly` (or daily/hourly) with a chart and layer
- **THEN** concrete layer-specific rules with executable conditions are returned as draft and `knowledge_layer_scope_coverage` reports increased per-layer counts

### Requirement: Broad-rule ambiguity metadata, filter and ranking

Every broad QUANSHU claim-level rule SHALL carry deterministic `disambiguation` metadata (ambiguity level, specificity, reasons, review/usage note); `knowledge.search` SHALL expose these fields, support an `ambiguity` filter for rules and prefer matched specific rules over matched high-ambiguity broad rules; `validate` SHALL report broad-rule ambiguity counts.

#### Scenario: High-ambiguity broad rules are distinguishable

- **WHEN** a caller searches or gets a `QUANSHU-CLAIM-RULE-*` rule or passes `ambiguity=high`
- **THEN** the rule includes disambiguation metadata and the filter returns only matching levels while condition-match ranking is specificity-aware

### Requirement: Docs, skill and counts aligned

Public docs, skill, LLM prompt, tests and obtained KB counts SHALL be updated to describe the foundations, temporal layer and ambiguity handling, and all new content SHALL remain draft with no expert/accuracy/fixed-destiny claims.

#### Scenario: Validation and documentation aligned

- **WHEN** the full check suite and `openspec validate --specs --strict` run
- **THEN** counts match the committed KB and the documented foundation/temporal/ambiguity guidance is present without claiming expert review or accuracy
