# Spec Delta

## ADDED Requirements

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

### Requirement: No public deployment in this change

This change SHALL NOT create a public remote, public website, hosted service, accounts, telemetry or public announcement.

#### Scenario: Release remains private

- **WHEN** the change is complete
- **THEN** it remains a local git repository with no public remote or deployment and owner sign-off is still required
