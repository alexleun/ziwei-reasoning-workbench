# Agent Onboarding — No Bundled Full Corpus

**This repository does NOT ship a complete Zi Wei Dou Shu knowledge corpus.**

It includes only:

- deterministic chart engine/tools/session/evidence validation;
- a small project-authored **draft baseline** (12 palaces, 14 main stars, 6 concepts);
- synthetic demo fixtures and a synthetic demo case;
- a clean knowledge-base schema and BYO importer.

If you clone this project, **you must provide your own source material** that you have
the right to use (public-domain, self-authored or properly licensed). Your own AI
Agent should handle the onboarding/import workflow below and tell the user what is
missing. Do not pretend the bundled baseline is a complete expert corpus.

## What the user's Agent should do

1. **Check corpus coverage first**
   - Run `python3 -m scripts.kb.agent_tools validate` and inspect counts/coverage.
   - Run a few `knowledge.search` queries for the user's topic.
   - If only `BASELINE` / `DEMO` entries are returned, tell the user: **no full
     corpus is bundled; baseline/demo is generic and draft-only**.
2. **Ask the user for lawful sources**
   - Ask for their own notes, public-domain texts, or sources they have permission to
     use, with license/attribution details.
   - Do not scrape or import copyrighted books/transcriptions without permission.
   - Do not remove copyright notices or attribution.
3. **Convert and import with the BYO importer**
   - Prepare a JSON request following `docs/kb/import.example.json`.
   - Required: `rights_confirmed: true`, non-empty `license`, `work_id`, sections,
     entries, valid spans; optional assertions.
   - Run:
     ```bash
     python3 -m scripts.kb.import_source --input-file your_source.json
     ```
   - Rebuild/verify: `python3 -m scripts.kb.index build` and
     `python3 -m scripts.kb.agent_tools validate`.
4. **Keep provenance honest**
   - New entries default to `review_status: draft`.
   - Do not mark `reviewed` without a real review record/human review.
   - Keep imported source files/metadata under `docs/kb/sources/`.
5. **State limits in every reading**
   - Cite only imported/baseline IDs that exist in the index.
   - If coverage is sparse (especially temporal layers), say it is a source coverage
     gap, not evidence that the layer has no effect.
   - Output conditional directions, conditions, timing windows, counter-evidence and
     unknowns only; no fixed destiny, accuracy claim or professional advice.

## Suggested prompt for the user's Agent

> Read `docs/AGENT_ONBOARDING.md` and `docs/kb/README.md`. Check whether the local KB
> has a real corpus beyond baseline/demo. If not, tell me what is missing and ask me
> for lawful source material I can provide. Use `scripts.kb.import_source` with
> `rights_confirmed` and `license` after I confirm rights, rebuild the index, verify
> counts, and only then answer using cited KB entries. Keep all outputs conditional,
> state coverage gaps, and never fabricate citations or copy copyrighted text.

## What NOT to do

- Do not claim the repo contains the old private Project 2.2 corpus; it does not.
- Do not invent knowledge entries from model memory and mark them reviewed.
- Do not upload/commit real birth data or personal events.
- Do not present baseline/demo content as expert-validated.

## Optional classical clause decomposition

After importing a lawful source, you may add an additive draft clause layer under
`docs/kb/clauses/` (see `docs/kb/clauses/README.md`) with exact quotes and claim/line
anchors. Validate with `python3 -m scripts.kb.clauses validate`, rebuild with
`python3 -m scripts.kb.index build`, and keep clauses `draft`/`needs_review` unless a
hash-bound human/owner review record approves them. Never bulk-convert a source into
rules or claim expert review/accuracy.
