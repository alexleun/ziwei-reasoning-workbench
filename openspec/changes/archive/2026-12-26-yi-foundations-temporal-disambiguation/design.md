# Design — Foundations, temporal resolution and ambiguity handling

## Foundational principles

`docs/FOUNDATIONS.md` is the normative project note; `AGENTS.md`, README, skill and
`llm_consult.SYSTEM_PROMPT` require every future schema/rule/agent change to remain
compatible with:

- 易變為體：time/position/qi tendency change; natal is body, temporal layers are use.
- 氣理為用：stars are qi-pattern symbols, palaces are positions/fields, brightness is
  relative weight, sihua are qi transformation markers.
- 五行生剋制化：generation/overcoming/transformation/balance as relational model terms.
- 代數統計與星象為型而上：multi-factor symbolic algebra/conditional statistics and
  typological modelling, not physical causality, precision science or fatalism.
- 無人類專家：no expert-review blocker; draft labels, deterministic validation, original
  wording and explicit limitations remain mandatory.

The same principles are recorded as `METHOD-FOUNDATION` draft notes/entries/assertions/
rules in `docs/kb/method_import.json`, and linked in `docs/kb/reasoning/methods.yaml`.

## Temporal high-resolution rules

Add `METHOD-TEMPORAL-RES` in `docs/kb/method_import.json` with concrete executable
conditions using layer facts available in `scripts/inference/facts.py`:
`context.layer` equal to `big_limit`/`annual`/`monthly`/`daily`/`hourly`,
`palace.{palace}.visible_stars`, `.visible_main_stars`, `.direct_sihua.*`,
`.visible_sihua.*`, `.relation_visible_sihua.opposite.*`, `.relation_visible_main_stars.*`.
Monthly/daily/hourly receive multiple high-resolution rules for 命宮/財帛/事業/夫妻/
疾厄/遷移/福德/田宅/父母; big_limit/annual receive cross-layer sihua/visibility triggers;
finite resolution notes cover leap-month/solar-date-range and "higher resolution is not
higher certainty". All stay `draft` METHOD procedure rules.

`validate` and `knowledge_layer_scope_coverage` report per-layer coverage; new
`knowledge.search` results continue to carry structural-only `condition_match` hints.

## Broad-rule ambiguity

Create `scripts/kb/rule_ambiguity.py` with deterministic `classify_rule(rule)`:

- `ambiguity_level`: `none` (non-broad), `low`, `medium`, `high`.
- broad QUANSHU rules are classified from predicates:
  - high: only generic context/palace-stars-not-empty predicates, verse/method/geju
    generalities, or no explicit star/sihua/palace fact;
  - medium: one explicit section-derived star/sihua/palace fact, no multi-fact
    relation/branch/brightness/sihua stack;
  - low: multiple specific facts / concrete palace+branch/brightness/relation shape.
- `reasons` list (e.g. `section_context_only`, `palace_stars_not_empty_only`,
  `classical_assertive_modality`, `single_section_subject_fact`), `specificity`,
  `requires_explicit_source_review`, `prefer_refined_rule_ids` or hint, `usage_note`.

`compile_quanshu_claim_rules.py` embeds the classification in
`conclusion.disambiguation` and `broad_ambiguity_<level>` tags for every broad rule,
validates its presence, and keeps `review_status: draft`. `agent_tools`:
- exposes `disambiguation` on rule cards and accepts `ambiguity` filter
  (`none|low|medium|high`) for `knowledge.search kind=rule`;
- adds ambiguity metadata to `condition_match` hints and ranks matched specific rules
  above matched high-ambiguity broad rules;
- adds `broad_rule_ambiguity` summary (total, levels, high/medium/low counts, ratio) to
  `validate`.
Docs/skill instruct agents to prefer refined/assertion/METHOD rules and read the exact
source quote before using high-ambiguity broad rules.
