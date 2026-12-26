# knowledge-byo-import Specification

## Purpose

Defines clean-room bring-your-own-source import: explicit rights/licence confirmation, clean source/claim/entry/assertion output, dynamic work registration and schema-integrity safeguards.

## Requirements

### Requirement: BYO source import requires rights confirmation

The importer SHALL require `rights_confirmed: true` and a non-empty `license` string before writing any source or knowledge files.

#### Scenario: Missing rights confirmation rejected

- **WHEN** an import request omits `rights_confirmed: true` or has an empty license
- **THEN** validation fails with a clear error and no files are written

#### Scenario: Valid licensed source accepted

- **WHEN** a request has rights confirmation, a license, valid sections/entries and valid spans
- **THEN** the importer writes source, metadata, claims, section-tree, entry and optional assertion files

### Requirement: Imported works are searchable clean-room works

Imported works SHALL be registered in `section_tree.yaml`, indexed from their claims file, and available to knowledge search/get and work filters without hardcoding only the demo work.

#### Scenario: Imported entry searchable after rebuild

- **WHEN** a licensed source is imported and the index is rebuilt
- **THEN** its entry can be retrieved by `knowledge.search`/`knowledge.get` and cited by ID

### Requirement: Import validation protects schema integrity

The importer SHALL reject duplicate work IDs unless `overwrite` is true, unknown fields, invalid domains/modalities/reasoning moves, missing section references, out-of-range line spans and invalid assertion references.

#### Scenario: Invalid import request rejected

- **WHEN** an entry references a missing section or a span exceeds section line count
- **THEN** validation reports the error and writes nothing
