# Proposal — Deepen classical rule refinement

## Why

The first refinement layer (663 rules) extracted basic stars/branches/palaces/
brightness/sihua, but still treated combo markers uniformly as same-palace conditions,
missed shorthand star pairs, did not capture stacked four transformations, and did not
use palace/star section context. The owner asked to begin refining beyond broad rules.

## What changes

- Extend `scripts/kb/compile_quanshu_refined_rules.py`:
  - distinguish same-palace (`同宮/同度/同位`), opposite (`對沖/相沖`) and
    sanfang (`會照/會/照/三合`) relation conditions using `relation_stars` fact paths;
  - expand classical shorthand star pairs/groups (紫府、日月、昌曲、左右、羊陀、火鈴、
    殺破狼 etc.) into full star sets with `refined_star_shorthand` tag;
  - detect stacked four transformations (科權祿/權祿 etc.) and require all mentioned
    `visible_sihua` predicates (`refined_sihua_stack`);
  - map palace aliases (官祿→事業宮, 奴僕→交友宮, 妻宮→夫妻宮 etc.) and use safe
    section context (palace chapters V2-060..070; star/sihua section fallback when
    sentence has no explicit star) to increase specific star+palace coverage.
- Ruleset version to 0.5.0; regenerate refined rules (expected 1,216 draft rules);
  rebuild index; tests/docs/report updated. All rules remain deterministic draft
  extraction, not human/sub-agent expert review.

## Out of scope

- No expert review, accuracy/fixed-destiny claim, copied Wang Tingzhi text or public
  deployment.
