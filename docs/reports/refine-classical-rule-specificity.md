# Completion Report — refine-classical-rule-specificity

- Date: 2026-12-26
- Change: `refine-classical-rule-specificity`
- Status: **Private clean-room draft — NOT human/expert-reviewed and NOT public release**
- Repository: `/home/alex/opencode-project/ziwei-reasoning-workbench`
- OpenSpec: synced to `openspec/specs/refined-classical-rules/spec.md`; archived as `openspec/changes/archive/2026-12-26-refine-classical-rule-specificity/`.

## Scope delivered

- Added deterministic sentence-level `scripts/kb/compile_quanshu_refined_rules.py` and
  generated `docs/kb/rules/inference/quanshu_refined_rules.yaml`: **663 refined
  semantic draft rules** from exact QUANSHU sentences:
  - `refined_star_branch`: 289 (star presence + branch-in condition)
  - `refined_star_brightness`: 277 (star presence + brightness.star in controlled values)
  - `refined_star_combo`: 151 (2–3 stars + co-location/combo marker -> all-star condition)
  - `refined_sihua`: 49 (direct_sihua presence)
  - `refined_star_sihua`: 28 (star presence + direct_sihua)
  - `refined_star_palace`: 17 (star + concrete palace condition)
- Every refined rule has at least 2 condition predicates, at least one non-layer
  specific chart fact predicate, exact sentence quote/line/claim/source anchors and
  `review_status: draft`; conclusions are generic draft caveats (not quote copies).
- Ruleset version bumped to **0.4.0**; manifest includes `quanshu_refined_rules.yaml`;
  `--check` added to `scripts.check full`; 663 rules added on top of the broad layer.
- Final clean-room KB totals:
  - **846 entries / 2,472 claims / 366 assertions / 3,430 rules / 190 clauses**
  - Rule breakdown: 27 seed + 134 classical clause + 73 METHOD + 765 assertion-derived
    + 1,768 broad QUANSHU claim + **663 refined QUANSHU sentence**.
  - Rules by layer: natal 3,217; big_limit 143; annual 141; monthly 17; daily 14;
    hourly 14; pan_variant 16.
  - All rules/assertions/clauses remain `draft`; 0 human/expert-reviewed records;
    no human or sub-agent expert review used.
- Broad claim rules remain as source-indexed fallback; refined rules are additive and
  searchable by tags (`refined_semantic_rule`, `refined_star_branch`,
  `refined_star_brightness`, `refined_star_combo`, `refined_sihua`,
  `refined_star_sihua`, `refined_star_palace`).

## Verification

- `python3 -m scripts.check full` — PASS (validators + 20 unittest tests).
- `python3 -m scripts.kb.compile_quanshu_refined_rules --check` — PASS.
- `python3 -m scripts.kb.compile_quanshu_claim_rules --check` — PASS.
- `python3 -m scripts.kb.compile_classical_rules --check` — PASS.
- `python3 -m scripts.kb.index validate` — PASS.
- `python3 -m scripts.kb.clauses validate` — PASS.
- `openspec validate --specs --strict` — PASS (8 specs).
- System smoke tests after commit/archive.

## Limits / open items

- Refinement is deterministic regex/feature extraction from source text; it is more
  specific than broad claim rules but still not human/expert semantic curation and
  may still contain archaic/ambiguous classical readings; every rule remains draft
  with caveats.
- Daily/hourly/pan coverage remains thin relative to natal; public release still
  blocked on final licence/attribution/clean-room checklist and owner sign-off.
