# Knowledge Base — Clean Schema and BYO Source Import

This folder contains the **clean-room knowledge-base schema** and a small synthetic
demo corpus. No third-party copyrighted source texts or verbatim/derived passages are
included.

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

Bring your own public-domain, self-authored or properly licensed material:

1. Add source files under `docs/kb/sources/` (keep license/attribution with them).
2. Add a work/section node in `section_tree.yaml`.
3. Add a `docs/kb/claims/<work>_claims.jsonl` file with `claim_id`, `work`,
   `section_id`, `line_start`, `line_end`, `raw_text`, `source_lines`, `status` fields.
4. Add curated entries/assertions in `knowledge/entries/` and
   `knowledge/assertions/entries/` following the demo files.
5. Add rules under `rules/inference/` (or use the demo rule) and review records under
   `reviews/records/` only when a reviewer has checked the content.
6. Rebuild: `python3 -m scripts.kb.index build`.

Do not commit copyrighted books, full-text transcriptions, verbatim passages or
derived corpora without permission. Do not remove copyright notices/attribution from
third-party works. Keep source status honest (`draft` vs human-reviewed).

## Demo corpus

`KN-DEMO-001`, `DEMO-CLAIM-001`, `DEMO-AS-001`, `DEMO-RULE-001` and `ORD-WEB-001` are
synthetic project-authored examples used for tests and schema illustration only. They
are not real people, not verified truth, not prediction labels and not a substitute
for expert-reviewed source curation.
