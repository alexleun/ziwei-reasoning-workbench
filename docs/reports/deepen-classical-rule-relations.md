# Completion Report — deepen-classical-rule-relations

- Date: 2026-12-26
- Change: `deepen-classical-rule-relations`
- Status: **Private clean-room draft — NOT human/expert-reviewed and NOT public release**
- Repository: `/home/alex/opencode-project/ziwei-reasoning-workbench`
- OpenSpec: synced to `openspec/specs/deepened-classical-rules/spec.md`; archived as `openspec/changes/archive/2026-12-26-deepen-classical-rule-relations/`.

## Scope delivered

- Deepened `scripts/kb/compile_quanshu_refined_rules.py`:
  - relation-aware star combinations:
    - same-palace markers (`同宮/同度/同垣/同位/並守/並`) -> all stars in palace;
    - opposite markers (`對沖/相沖/對宮/沖/衝`) -> `relation_stars.opposite`;
    - sanfang markers (`會照/合照/三合/三方/會/照/拱`) -> primary star in palace plus
      `relation_stars.sanfang_sizheng` containment (or same palace);
  - classical shorthand star pair/group expansion (`紫府/日月/昌曲/左右/羊陀/火鈴/
    殺破狼` etc.) with `refined_star_shorthand` tags;
  - stacked four-transformation detection (`科權祿/權祿/科權/祿忌` etc.) requiring all
    mentioned `visible_sihua` predicates (`refined_sihua_stack`);
  - palace aliases (`官祿→事業宮`, `奴僕→交友宮`, `妻宮→夫妻宮`, etc.);
  - safe section context: palace chapters V2-060..070 add canonical palace; star/sihua
    sections fill missing subject only when sentence has no explicit star.
- Regenerated `docs/kb/rules/inference/quanshu_refined_rules.yaml`: **1,216 refined
  draft rules** (from 663):
  - star branch 394, star palace 445, star brightness 369, star combo 192,
    star shorthand 511, star sihua 103, sihua stack 94, sihua 76,
    combo sanfang 41, combo same-palace 26, combo opposite 2.
- Ruleset version **0.5.0**; index rebuilt; checks include refined-rule `--check`.
- Final clean-room KB totals:
  - **846 entries / 2,472 claims / 366 assertions / 3,983 rules / 190 clauses**
  - Breakdown: 27 seed + 134 classical clause + 73 METHOD + 765 assertion-derived
    + 1,768 broad claim + **1,216 refined sentence rules**
  - Rules by layer: natal 3,760; big_limit 146; annual 151; monthly 17; daily 14;
    hourly 14; pan_variant 16.
  - All content remains `draft`; 0 human/expert review records; no human or sub-agent
    expert review used.

## Verification

- `python3 -m scripts.check full` — PASS (validators + 20 unittest tests).
- `python3 -m scripts.kb.compile_quanshu_refined_rules --check` — PASS.
- `python3 -m scripts.kb.compile_quanshu_claim_rules --check` — PASS.
- `python3 -m scripts.kb.compile_classical_rules --check` — PASS.
- `python3 -m scripts.kb.index validate` — PASS.
- `python3 -m scripts.kb.clauses validate` — PASS.
- `openspec validate --specs --strict` — PASS (9 specs).
- System smoke tests after commit/archive.

## Limits / open items

- Relation/shorthand/sihua extraction is deterministic heuristic text parsing; it is
  more specific than broad claim rules but still draft and may misparse ambiguous
  classical phrasing or shorthand variants. No expert semantic certification exists.
- Daily/hourly/pan coverage remains thin relative to natal; public release remains
  blocked on final licence/attribution/clean-room checklist and owner sign-off.
