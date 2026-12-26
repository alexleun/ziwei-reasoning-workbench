# deepened-classical-rules Specification

## Purpose

Defines deeper deterministic refinement of public-domain QUANSHU sentence rules with relation semantics, classical shorthand star expansion, stacked four transformations, palace aliases and safe section context, preserving exact anchors and draft boundaries.

## Requirements

### Requirement: Relation-aware star combination conditions

Refined rules SHALL distinguish same-palace, opposite and sanfang combination markers using concrete chart relation fact paths rather than treating all combinations as same-palace conditions, while preserving source anchors and draft status.

#### Scenario: Sanfang combination condition

- **WHEN** a sentence places a primary star in a palace and says another star meets via sanfang wording
- **THEN** the rule condition uses concrete palace star presence plus `relation_stars.sanfang_sizheng` containment and is tagged `refined_combo_sanfang`

### Requirement: Shorthand stars, stacked sihua and section context

Refined extraction SHALL expand classical star shorthand, detect stacked four transformations into all-mentioned visible-sihua predicates, map palace aliases and use safe palace/star section context without cross-sentence misattribution; every rule remains draft.

#### Scenario: Shorthand and stacked sihua

- **WHEN** a sentence uses a shorthand star pair or stacked transformation term
- **THEN** expanded star/sihua predicates and specificity tags are emitted with exact quote/line/claim anchors

### Requirement: Deterministic validation and clean-room limits

The refined compiler `--check` SHALL verify deterministic output and source anchors; all rules remain draft machine extraction with no expert/accuracy claim or copied third-party text.

#### Scenario: Stale or invalid refined file

- **WHEN** generated refined rules or source anchors do not match deterministic output
- **THEN** `--check` fails and versions remain private/draft-only
