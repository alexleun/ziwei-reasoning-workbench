# Design — Deepen classical rule refinement

- Feature extraction upgrades:
  - `PALACE_ALIASES` maps classical palace wording to canonical palaces.
  - `SHORTHAND_STARS` expands common two/three-character star-pair tokens to full star
    sets; `SIHUA_SHORTHAND` expands stacked transformation tokens.
  - Relation markers classify `same_palace` / `opposite` / `sanfang` modes.
  - Section context fills missing subject only when sentence has no explicit star;
    palace chapters V2-060..070 add their canonical palace; four-transformation
    sections include their base transformation.
- Condition construction:
  - star+branch -> star presence + `palace.{palace}.branch in [...]`;
  - combo markers -> same-palace all-star condition or opposite `relation_stars.opposite`
    / sanfang `relation_stars.sanfang_sizheng` conditions against primary star;
  - brightness -> star presence + `palace.{palace}.brightness.<star> in [...]`;
  - sihua single -> `direct_sihua`; sihua stack (>=2) -> all
    `palace.{palace}.visible_sihua.<kind> not_empty`;
  - tags record specificity (`refined_star_shorthand`, `refined_sihua_stack`,
    `refined_combo_same_palace`, `refined_combo_sanfang`, `refined_combo_opposite` etc).
- Existing validation requires >=2 predicates, >=1 non-layer predicate, valid condition
  tree, exact source quote/line/claim anchor, draft status; `--check` verifies generated
  output is deterministic.
