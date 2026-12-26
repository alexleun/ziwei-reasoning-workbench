# classical-clause-index Specification

## Purpose

Defines the additive draft classical clause decomposition layer over exact public-domain source claims, including schema/anchor validation, retrieval, review status and provenance limits.

## Requirements

### Requirement: Classical clause schema with exact source anchors

Each classical clause SHALL carry a unique `clause_id`, `work`, `section_id`, `claim_id`, exact `quote` substring of the claim text, line anchors, subject fields, condition/outcome text, modality/polarity/caveats, and draft/review status. Clauses MUST NOT replace raw source text, claims or entries.

#### Scenario: Valid clause anchored to claim

- **WHEN** a clause references an existing claim and its quote is an exact substring with matching line range
- **THEN** validation accepts it and preserves source provenance

#### Scenario: Fabricated or misanchored quote rejected

- **WHEN** `quote` is not present in the referenced claim or line anchors do not match
- **THEN** validation fails with a deterministic error and does not index the clause

### Requirement: Executable clause conditions use existing fact schema

When `condition_expr` is provided it SHALL pass the existing inference condition validator and allowed fact paths; qualitative clauses may keep `condition_text` with `condition_expr` null.

#### Scenario: Invalid condition rejected

- **WHEN** `condition_expr` uses an unknown fact domain, invalid operator or malformed condition tree
- **THEN** validation rejects the clause while allowing valid text-only clauses

### Requirement: Additive clause index and retrieval

The KB index SHALL add clause records and claim links without breaking existing claim/entry/assertion/rule tables; `knowledge.search` and `knowledge.get` SHALL support `kind="clause"` with deterministic filters, pagination, citations and linked assertion/rule IDs.

#### Scenario: Clause search and get

- **WHEN** a caller searches clauses with a text or subject/layer filter and retrieves one by ID
- **THEN** results are deterministically ranked/paginated with claim anchors, review status and linked IDs; existing kinds keep their behavior

### Requirement: Clause review status and hash-bound records

Clauses SHALL default to draft; marking a clause `reviewed` SHALL require an approved hash-bound review record with reviewer type/identity, while rejected clauses MUST NOT be silently linked as positive support.

#### Scenario: Reviewed status requires record

- **WHEN** a clause has `review_status=reviewed` without an approved matching review record
- **THEN** validation fails; adding a valid record enables reviewed status

### Requirement: No copyright overreach or expert/accuracy claim

Clause extraction SHALL use public-domain or properly licensed source text only, preserve attribution/revision metadata, keep paraphrase separate from exact quote, and MUST NOT claim expert validation, fixed destiny, learned weights or prediction accuracy.

#### Scenario: Source provenance preserved

- **WHEN** clauses are created from public-domain classical text
- **THEN** source URL/revision/license metadata and draft/review caveats remain visible
