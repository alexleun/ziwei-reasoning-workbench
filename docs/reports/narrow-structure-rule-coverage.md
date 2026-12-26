# Completion Report — narrow-structure-rule-coverage

- Date: 2026-12-26
- Change: `narrow-structure-rule-coverage`
- Status: **Private clean-room draft — NOT expert-reviewed and NOT public release**
- Repository: `/home/alex/opencode-project/ziwei-reasoning-workbench`
- OpenSpec: synced to `openspec/specs/clean-room-rule-coverage/spec.md`; archived as `openspec/changes/archive/2026-12-26-narrow-structure-rule-coverage/`.

## Scope delivered

- Extended `scripts/kb/compile_classical_rules.py` to compile clean-room assertions
  deterministically into `docs/kb/rules/inference/assertion_rules.yaml`:
  - 765 rules from COMBOS (168), SIHUA_HINTS (48), BASELINE (180), STUDYNOTES (172),
    PLAYBOOK (5), QUANSHU (192);
  - `{palace}` conditions expand across 12 canonical palaces with stable palace-code
    IDs and concrete fact paths;
  - source anchors preserved (work, line range, quote) and `knowledge_refs` link back
    to assertion/entry/claim IDs;
  - `rule_kind=procedure` for context-only playbook conditions; all `review_status: draft`.
- Registered clean-room works (`BASELINE`, `STUDYNOTES`, `PLAYBOOK`, `COMBOS`,
  `SIHUA_HINTS`, `QUANSHU`) in `docs/kb/rules/inference/sources.yaml`; added
  `assertion_rules.yaml` to the ruleset manifest.
- Aligned PLAYBOOK assertion `layer_scope` with condition layers in
  `playbook_import.json` and `imported_playbook.yaml`:
  `big_limit`, `annual`, `monthly`, `daily`+`hourly`, `pan_variant`.
- Rebuilt index and updated coverage/tests/docs. Total rules increased
  **186 → 951** (27 seed + 134 classical clause + 25 METHOD + 765 assertion-derived),
  approximately **42% of the old private project's 2,259-rule scale**, though still all
  draft and largely template/structural rather than expert-curated Zhongzhou rules.
- Layer coverage after expansion:
  - rules: natal 909, big_limit 29, annual 26, monthly 5, daily 2, hourly 2,
    pan_variant 4;
  - assertions: natal 304, big_limit 6, annual 6, monthly 5, daily 2, hourly 2,
    pan_variant 4.
- Updated `tests/test_rule_expansion.py` and `scripts/check.py`; deterministic
  `--check` now covers all three generated rule files (`classical_rules.yaml`,
  `method_rules.yaml`, `assertion_rules.yaml`).

## Verification

- `python3 -m scripts.check full` — PASS (validators + 19 unittest tests).
- `python3 -m scripts.kb.compile_classical_rules --check` — PASS.
- `python3 -m scripts.kb.index validate` — PASS.
- `python3 -m scripts.kb.clauses validate` — PASS.
- `openspec validate --specs --strict` — PASS (6 specs).
- System smoke tests after commit/archive.

## Limits / open items

- Rules count is much closer to the old private project, but old 2,259 rules included
  large reviewed/compiled Wang Tingzhi-derived content; public clean-room rules remain
  draft structural/classical templates and cannot claim Zhongzhou-school parity.
- Daily/hourly/pan coverage is still thin; public release remains blocked on final
  licence/attribution/clean-room checklist and owner sign-off.
