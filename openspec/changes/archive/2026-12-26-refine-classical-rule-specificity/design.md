# Design — Refine broad classical claim rules

- `compile_quanshu_refined_rules.py` reuses QUANSHU claim/section mappings and exact
  source line/quote anchors. Each claim is split on Chinese/ASCII sentence punctuation
  into self-contained sentence quotes (source quote is exact substring of the claim).
- Feature extraction on traditionalized sentence text:
  - stars (main/fu/zuo/sha + classical shensha set);
  - canonical palaces, branches, four transformations;
  - brightness terms mapped to controlled values 廟/旺/平/陷;
  - co-location/combo markers.
- Specificity tags:
  - `refined_star_branch`: star presence + branch-in condition (when both detected);
  - `refined_star_palace`: star + concrete palace condition (fallback when no branch);
  - `refined_star_brightness`: star presence + `palace.{palace}.brightness.<star> in [...]`;
  - `refined_star_sihua` / `refined_sihua`: direct_sihua presence plus star presence where applicable;
  - `refined_star_combo`: 2–3 stars with combo marker -> all star presence predicates.
- Rule IDs `QUANSHU-REFINED-RULE-<claim suffix>-S<NN>`; descriptions/tags include
  specificity tags; conclusions are generic draft caveats (not quote copies).
- Validation requires >=2 predicates, at least one non-layer predicate, valid condition
  schema, exact source quote in QUANSHU lines, exact claim_id and draft status.
- Broad claim rules remain as source-indexed fallback; refined rules are an additive
  high-specificity layer searchable by `refined_semantic_rule` / specificity tags.
