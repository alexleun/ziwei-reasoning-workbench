# Knowledge Base — Clean Schema and BYO Source Import

This folder contains the **clean-room knowledge-base schema**, a small project-authored
draft baseline and synthetic demo corpus. **No full corpus is bundled.** Cloning this
repo does not include the old private Project 2.2 KB; users must bring their own
lawful sources and import them with `scripts.kb.import_source` (see
`docs/AGENT_ONBOARDING.md`). No third-party copyrighted source texts or verbatim/
derived passages are included.

## Layout

- `section_tree.yaml` — works and section nodes.
- `claims/demo_claims.jsonl` — line-based source claims (demo only).
- `knowledge/` — curated entries (`manifest.yaml`, `entries/*.yaml`) and assertions
  (`assertions/manifest.yaml`, `assertions/entries/*.yaml`), plus generated summaries.
- `rules/anshing/` — structured traditional calculation parameters (clean-room).
- `rules/inference/` — minimal clean-room inference ruleset and sources.
- `reviews/` — human/model review records (none in scaffold; add only after review).
- `cases/ordinary/` — synthetic demo case; no real person or scraped personal data.
- `index/` — generated SQLite index and `summary.json` (rebuild with `scripts.kb.index`).
- `sources/` — place project-authored or properly licensed source files here.

## BYO source import

Bring your own public-domain, self-authored or properly licensed material with the
BYO importer:

```bash
python3 -m scripts.kb.import_source --input-file docs/kb/import.example.json
```

The importer requires `rights_confirmed: true` and a non-empty `license` string. It
writes the source lines, metadata, claims, section tree, entries and optional
assertions, then rebuilds the index (use `--no-build` to skip). See
`docs/kb/import.example.json` for the request shape.

Manual additions should follow the same schema: source files under `docs/kb/sources/`,
claims under `docs/kb/claims/`, entries under `docs/kb/knowledge/entries/`, assertions
under `docs/kb/knowledge/assertions/entries/`, and review records under
`docs/kb/reviews/records/` only after review.

Do not commit copyrighted books, full-text transcriptions, verbatim passages or
derived corpora without permission. Do not remove copyright notices/attribution from
third-party works. Keep source status honest (`draft` vs human-reviewed).

## Included clean-room baseline and study-note corpus

The scaffold includes project-authored **draft** study material:

- `BASELINE` (`docs/kb/baseline_import.json`): 12 palace overview entries,
  14 main-star entries, 6 reasoning-concept entries, 26 assertions + 26 baseline rules;
- `STUDYNOTES` (`docs/kb/study_notes_import.json`): practical original study notes —
  12 detailed palace notes, 14 detailed main-star notes, 14 auxiliary/affliction star
  notes, 4 transformation notes, 7 layer/pan notes and 6 method/scope notes
  (57 entries + 18 auxiliary/transformation assertions);
- `COMBOS` (`docs/kb/combos_import.json`): 168 palace × main-star combination entries
  and assertions with generic conditional wording;
- `SIHUA_HINTS` (`docs/kb/sihua_hints_import.json`): 48 transformation × palace landing
  hints and assertions;
- `PLAYBOOK` (`docs/kb/playbook_import.json`): 8 practical checklists (layer/pan/
  birth-time/semantic-review) + 5 assertions;
- plus 5 synthetic demo cases and demo `KN-DEMO-001` / `DEMO-AS-001` / `DEMO-RULE-001`.

All baseline/study-note entries, assertions and rules are `review_status: draft` and
are **not** human-expert reviewed. All text is original project-authored structural
summary, not copied from third-party books. The material is intentionally generic and
conditional; it is a starting seed, not a complete or expert-verified system.

## Demo corpus

`KN-DEMO-001`, `DEMO-CLAIM-001`, `DEMO-AS-001`, `DEMO-RULE-001` and `ORD-WEB-001` are
synthetic project-authored examples used for tests and schema illustration only. They
are not real people, not verified truth, not prediction labels and not a substitute
for expert-reviewed source curation.
