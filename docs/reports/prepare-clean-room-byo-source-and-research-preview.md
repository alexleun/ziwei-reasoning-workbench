# Completion Report — prepare-clean-room-byo-source-and-research-preview

- Date: 2026-12-25
- Change: `prepare-clean-room-byo-source-and-research-preview`
- Status: **Private clean-room review — NOT public yet**
- Repository: `/home/alex/opencode-project/ziwei-reasoning-workbench`

## Scope delivered

- **BYO source import:** `scripts/kb/import_source.py` imports user-owned/licensed source
  lines into clean `docs/kb/` files, requiring explicit `rights_confirmed: true` and a
  non-empty `license`; writes source/metadata/claims/section tree/entries/optional
  assertions, updates manifests and rebuilds the index unless `--no-build`.
- **Dynamic clean-room works:** `entries.allowed_works()` derives works from
  `section_tree.yaml` (with `DEMO` fallback); claims load from
  `<work.lower()>_claims.jsonl`; index hashing and agent tool work filters support
  imported works.
- **Public onboarding clarity:** `docs/AGENT_ONBOARDING.md` and prominent README/KB
  notices state that no full corpus is bundled, cloning does not include old Project
  2.2 KB, and the user's own Agent should guide lawful BYO import; skill/prompt/workbench
  updated to surface this when only baseline/demo exists.
- **Private preview readiness docs:** `docs/SAFETY.md`, `docs/PRIVACY.md`,
  `docs/PUBLIC_PREVIEW_CHECKLIST.md`, `docs/kb/import.example.json`, updated README
  status and workbench/skill/prompt disclaimers.
- **OpenSpec change artifacts:** proposal, design, tasks, and delta specs for
  `knowledge-byo-import` and `research-preview-readiness`.
- **Clean-room baseline KB (follow-up A):** `docs/kb/baseline_import.json` imports a
  project-authored draft baseline: 12 palace entries, 14 main-star entries, 6 concept
  entries, 26 assertions and 26 baseline rules, all `draft` and not human-expert
  reviewed; no third-party source text.
- **Study-note expansion batch:** `docs/kb/study_notes_import.json` imports
  `STUDYNOTES` (57 project-authored draft entries + 18 assertions): detailed palace,
  main-star, auxiliary/affliction, transformation, layer/pan and method notes.
- **Public-domain classical source batch:** `QUANSHU` imports 《紫微斗數全書》卷一至卷三
  from zh.wikisource.org (public-domain notice preserved): 89 sections / 2,085 lines /
  459 chunked entries / 27 draft star-palace assertions; source URLs/revisions/license recorded in
  `docs/kb/sources/QUANSHU.meta.yaml`; mixed-script original remains draft and
  uncurated semantically.
- **Practical expansion batch:** `COMBOS` (168 palace × main-star combos + 168
  assertions), `SIHUA_HINTS` (48 transformation × palace hints + 48 assertions),
  `PLAYBOOK` (8 checklists + 5 assertions), 4 additional synthetic cases, and
  simplified-Chinese/alias query canonicalization for knowledge search.
- **Tests:** synthetic BYO import tests (rights rejection, file generation), baseline/
  study-note KB population/draft assertions, plus the existing clean-room chart/tool/
  session/practice tests.

## Verification

| Command | Result |
|---|---|
| `python3 -m scripts.check full` | PASS (all validators + 6 tests, 2.3s) |
| `openspec validate prepare-clean-room-byo-source-and-research-preview --strict` | PASS |
| `openspec validate --specs --changes` | PASS (1 item) |
| Temp-clone BYO import + index rebuild + search | PASS (imported `KN-MYSRC-001` searchable) |

## Clean-room boundary

No third-party copyrighted books, PDFs/DOCX, page transcriptions, verbatim claims,
derived corpora, real case data or session logs are included. Demo content is
synthetic. No public remote/deployment/telemetry/announcement was created.

## Open items / review focus

- Owner review of the private clean-room preview and `docs/PUBLIC_PREVIEW_CHECKLIST.md`.
- No public release until rights/licensing review, safety/privacy review, human sample
  review and explicit owner sign-off.
- BYO importer is schema-simple and relies on caller's `rights_confirmed` declaration;
  it does not verify copyright ownership.
- Hosted deployment, accounts, telemetry, expert validation or accuracy claims are out
  of scope for this change.
