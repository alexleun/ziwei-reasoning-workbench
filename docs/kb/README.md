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
- `clauses/` — classical clause decomposition layer (`manifest.yaml`, `quanshu.yaml`,
  `coverage.json`, `README.md`): exact quote + claim/line anchors + subject/condition/
  outcome/caveats/review fields; all current clauses are draft/needs_review (190
  clauses; 134 have executable `condition_expr`).
- `rules/inference/classical_rules.yaml` / `method_rules.yaml` — deterministic draft
  rule compilations from QUANSHU clauses and original METHOD notes.
- `rules/anshing/` — structured traditional calculation parameters (clean-room).
- `rules/inference/` — clean-room draft ruleset: 27 seed rules (`rules.yaml`),
  134 classical clause-derived rules (`classical_rules.yaml`), 73 METHOD procedure
  rules (`method_rules.yaml`), 765 assertion-derived concrete/palace-expanded rules
  (`assertion_rules.yaml`), 1,768 QUANSHU claim-level broad rules
  (`quanshu_claim_rules.yaml`), 1,216 refined semantic QUANSHU sentence rules
  (`quanshu_refined_rules.yaml`), and source metadata (`sources.yaml`).
- `reviews/` — human/model review records (none in scaffold; add only after review).
- `cases/ordinary/` — synthetic demo case; no real person or scraped personal data.
- `index/` — generated SQLite index and `summary.json` (rebuild with `scripts.kb.index`);
  additive clause tables `clauses`, `clause_claims`, `clause_assertions`, `clause_rules`.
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
- `QUANSHU` (`docs/kb/quanshu_import.json`): public-domain 《紫微斗數全書》卷一至卷三 imported from zh.wikisource.org — 89 sections / 2,085 lines / 459 chunked entries / 27 star-palace assertions; mixed traditional/simplified source, all draft; source URLs/revisions/license preserved in `docs/kb/sources/QUANSHU.meta.yaml`;
- `clauses` (`docs/kb/clauses/quanshu.yaml`): additive classical clause layer — 190 project-agent draft clauses across 66 sections (57 star-Q&A/四化/輔佐煞曜, 56 十二宮, 27 大限/流年/太歲, 50 星垣/賦文/方法); 134 executable `condition_expr`, 27 linked to draft QUANSHU assertions, all `draft` + `semantic_review: needs_review`; exact quotes and line/claim anchors validated; review packet in `docs/kb/reviews/clause-packet.json`;
- `METHOD` (`docs/kb/method_import.json`): 73 project-authored original clean-room method notes/entries/assertions covering whole-chart method, temporal layers (`big_limit`/`annual`/`monthly`/`daily`/`hourly`), 12-palace matrices, `pan_variant` and reasoning boundaries; all draft; no third-party text;
- derived rules: `classical_rules.yaml` (134 draft rules from QUANSHU clauses with executable conditions, source quotes/line ranges/clause IDs), `method_rules.yaml` (73 draft procedure rules linked to METHOD assertions), `assertion_rules.yaml` (765 draft rules compiled from existing COMBOS/SIHUA_HINTS/BASELINE/STUDYNOTES/PLAYBOOK/QUANSHU assertions; `{palace}` placeholders expand across 12 canonical palaces with concrete fact paths) and `quanshu_claim_rules.yaml` (1,768 broad draft rules from structurally mapped public-domain QUANSHU claims with exact line/quote/claim anchors) and `quanshu_refined_rules.yaml` (1,216 refined draft rules with sentence-level relation-aware combo, shorthand-star, palace/branch/brightness/sihua-stack conditions); total rules **3,983** with 27 seed rules, all draft;
- plus 5 synthetic demo cases and demo `KN-DEMO-001` / `DEMO-AS-001` / `DEMO-RULE-001`.

Current clean-room totals: 846 entries, 2,472 claims, 366 assertions, 3,983 rules, 190
clauses. All baseline/study-note/method entries, assertions, clauses and rules are
`review_status: draft` and are **not** human-expert reviewed. Project-authored material is original generic
structural summary; the `QUANSHU` work preserves a public-domain classical source text
from Wikisource with attribution/revisions and remains draft pending human semantic
curation. Clause decomposition is an additive draft analysis layer: exact quotes are
source text, while condition/outcome/caveats are derived draft fields; reviewed
clauses require an approved hash-bound human/owner review record and cannot be
self-approved by `reviewer_type: agent`. The material is intentionally conditional; it is a starting point, not a
complete or expert-verified system. Verify edition/jurisdiction/license before public
release; do not import modern annotated editions or translations without permission.

## Demo corpus

`KN-DEMO-001`, `DEMO-CLAIM-001`, `DEMO-AS-001`, `DEMO-RULE-001` and `ORD-WEB-001` are
synthetic project-authored examples used for tests and schema illustration only. They
are not real people, not verified truth, not prediction labels and not a substitute
for expert-reviewed source curation.
