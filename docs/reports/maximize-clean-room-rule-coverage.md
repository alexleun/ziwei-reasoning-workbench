# Completion Report — maximize-clean-room-rule-coverage

- Date: 2026-12-26
- Change: `maximize-clean-room-rule-coverage`
- Status: **Private clean-room draft — NOT expert-reviewed and NOT public release**
- Repository: `/home/alex/opencode-project/ziwei-reasoning-workbench`
- OpenSpec: synced to `openspec/specs/clean-room-rule-maximization/spec.md`; archived as `openspec/changes/archive/2026-12-26-maximize-clean-room-rule-coverage/`.

## Scope delivered

- Added `scripts/kb/compile_quanshu_claim_rules.py` and generated
  `docs/kb/rules/inference/quanshu_claim_rules.yaml`: **1,768 broad draft rules**
  from structurally mapped public-domain 《紫微斗數全書》 claims (star Q&A, palace
  chapters, temporal chapters, verse/geju/method sections; headings/short lines
  filtered; exact quote/line/claim/source anchors; section-context conditions; all
  draft; no quote copy as conclusion).
- Expanded original `METHOD` work from 25 to **73 entries/assertions/rules**, adding
  project-authored 12-palace matrices for monthly, daily, hourly and pan-variant
  coverage (own wording, no third-party text). Re-imported via BYO importer with
  explicit project-authored license; `method_rules.yaml` now has 73 procedure rules.
- Ruleset version bumped to **0.3.0**; `quanshu_claim_rules.yaml` added to manifest;
  `--check` in `scripts.check full` covers classical/method/assertion/claim rule files.
- Final clean-room KB totals:
  - **846 entries / 2,472 claims / 366 assertions**
  - **2,767 draft rules** = 27 seed + 134 classical clause + 73 METHOD + 765 assertion-derived + 1,768 QUANSHU claim-level
  - **190 draft clauses** (134 executable conditions)
  - All rules/assertions/clauses remain `draft`; 0 reviewed records.
- Rule layer coverage:
  - natal 2,579; big_limit 120; annual 122; monthly 17; daily 14; hourly 14;
    pan_variant 16 (rules may belong to multiple layers).
- Rule count now **exceeds the old private project's 2,259-rule count**, but remains
  clean-room draft structural/classical coverage, not equivalent Wang Tingzhi-derived
  expert curation.

## Verification

- `python3 -m scripts.check full` — PASS (validators + 19 unittest tests).
- `python3 -m scripts.kb.compile_quanshu_claim_rules --check` — PASS.
- `python3 -m scripts.kb.compile_classical_rules --check` — PASS.
- `python3 -m scripts.kb.index validate` — PASS.
- `python3 -m scripts.kb.clauses validate` — PASS.
- `openspec validate --specs --strict` — PASS (7 specs).
- System smoke tests after commit/archive.

## Limits / open items

- Broad claim rules use section-context conditions (e.g. palace non-empty / star
  presence / layer context); they maximize source-indexed coverage but are not
  fine-grained semantic inferences. Further quality work should refine conditions
  into specific multi-factor clauses/patterns rather than adding more broad rules.
- Daily/hourly/pan coverage improved but remains thin relative to natal.
- Public release still blocked on final licence/attribution/clean-room checklist and
  owner sign-off; repo remains private.
