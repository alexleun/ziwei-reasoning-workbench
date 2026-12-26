# research-preview-readiness Specification

## Purpose

Defines private research-preview readiness: non-public status and release gates, scope disclaimers, no-bundled-corpus onboarding and a prohibition on public deployment in this change.

## Requirements

### Requirement: Private clean-room preview status and safety docs

The repository SHALL state that it is a private clean-room review and NOT public yet, and SHALL provide safety, privacy and public-preview checklist documents.

#### Scenario: Reader sees non-public status and gates

- **WHEN** a reader opens the README or docs index
- **THEN** they see the private-review status and links to safety, privacy and release-gate documents

### Requirement: Research-preview scope disclaimers

Workbench and reasoning guidance SHALL identify the tool as research/learning/self-reflection use, not an expert system or professional advice, with no accuracy or fixed-destiny claim.

#### Scenario: Workbench or skill loaded

- **WHEN** the local workbench page or reasoning skill is loaded
- **THEN** it includes the research-preview/non-professional-advice scope language

### Requirement: Public onboarding states no bundled full corpus

The README and onboarding docs SHALL state that no full corpus is bundled, cloning does not include the old private Project 2.2 KB, and users/their Agents must supply lawful sources and use the BYO importer.

#### Scenario: Cloner reads onboarding

- **WHEN** a reader opens README or `docs/AGENT_ONBOARDING.md`
- **THEN** they see that only baseline/demo is included and that their Agent should guide BYO import of their own licensed/public-domain sources

### Requirement: No public deployment in this change

This change SHALL NOT create a public remote, public website, hosted service, accounts, telemetry or public announcement.

#### Scenario: Release remains private

- **WHEN** the change is complete
- **THEN** it remains a local git repository with no public remote or deployment and owner sign-off is still required
