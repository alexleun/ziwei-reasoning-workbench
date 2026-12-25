# Design — BYO source import and private research-preview readiness

## BYO import contract

`scripts.kb.import_source` accepts a JSON request with:

- `rights_confirmed: true` and non-empty `license` (hard precondition);
- `work_id`, `title`, `author`;
- `sections[]` with `section_id`, `title`, single-line `lines[]`;
- `entries[]` referencing imported sections with valid domain/modality/reasoning moves,
  chart_facts, line_spans and optional quote;
- optional `assertions[]` referencing imported entries and generated claim IDs.

It writes `docs/kb/sources/<work>.txt` + `.meta.yaml`, `docs/kb/claims/<work>_claims.jsonl`,
updates `section_tree.yaml`, writes `knowledge/entries/imported_<work>.yaml` (and
optional assertion file), updates manifests, and rebuilds the index unless `--no-build`.
It rejects missing rights confirmation, empty license, duplicate work IDs unless
`overwrite: true`, invalid references and out-of-range spans.

## Dynamic clean-room works

`entries.allowed_works()` derives works from `section_tree.yaml` with a `DEMO` fallback;
claims files follow `<work>.lower()_claims.jsonl`; index source hashing and work filters
use dynamic works. Demo data remains synthetic and project-authored.

## Private preview readiness

Docs define safety scope, birth-data privacy, and a release checklist with current
status "PRIVATE CLEAN-ROOM REVIEW — NOT PUBLIC YET". No deployment or public remote is
created. Workbench strings identify it as a local read-only research preview and
include a non-professional-advice disclaimer.

## Risks / tradeoffs

- Importer is intentionally schema-simple and does not verify copyright ownership; it
  relies on explicit `rights_confirmed` + `license` and documentation.
- `overwrite: true` can replace an imported work; callers must manage backups.
- No independent human expert review or public deployment; these remain owner gates.
