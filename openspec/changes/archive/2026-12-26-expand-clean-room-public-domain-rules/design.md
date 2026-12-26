# Design — Expand clean-room public-domain rules and method coverage

## Approach

1. **Clause enrichment (QUANSHU)**
   - Extend existing draft clauses with additional structural `condition_expr` where
     the source context supports them:
     - 14 main-star Q&A clauses: `palace.{palace}.main_stars contains <star>`;
     - single auxiliary-star clauses: `palace.{palace}.stars contains <star>`;
     - 12-palace chapter clauses: `palace.<palace>.stars not_empty`;
     - temporal chapter clauses: `context.layer in [big_limit/annual]` plus
       `palace.{palace}.stars not_empty`.
   - Preserve exact quote/claim/line/source metadata; qualitative verse clauses keep
     no executable condition.

2. **Clause→rule compiler (`scripts/kb/compile_classical_rules.py`)**
   - Deterministic builder reads `docs/kb/clauses/quanshu.yaml` and METHOD spec.
   - Emits `classical_rules.yaml` for clauses with `condition_expr` and
     `method_rules.yaml` for original method assertions.
   - Each rule: stable `rule_id`, description, `topic` (`core_inference` or
     `pan_variant`), `rule_kind` (`inference` for classical, `procedure` for method
     workflow notes), `layer_scope`, `reasoning_moves`, `modality`, `condition`,
     `conclusion` (generic draft caveat, not quote copy), exact `source` anchor
     including `clause_id` where applicable, `review_status: draft`.
   - Rule source anchors validate against `QUANSHU.txt` / `METHOD.txt` lines and
     clause quotes; `rules/inference/sources.yaml` registers both works.

3. **METHOD clean-room work (`docs/kb/method_import.json`)**
   - 24 project-authored original Traditional-Chinese notes across:
     `METHOD-CORE` (10), `METHOD-TEMPORAL` (8), `METHOD-PAN` (3), `METHOD-BOUNDARY` (3).
   - Imported via `scripts.kb.import_source` with `rights_confirmed: true` and explicit
     project-authored license; entries/assertions all `draft`.
   - Assertions cover all temporal/pan layer scopes; rules generated from them are
     `procedure`-style draft method reminders, not expert truth.

4. **Index / tools / tests**
   - Rebuild SQLite index; rules are searchable via `knowledge.search kind=rule`
     (including `work`, `layer`, `condition_field`, query and chart condition_match)
     and `knowledge.get kind=rule`.
   - `agent_tools validate` reports temporal/pan coverage in existing
     `knowledge_layer_scope_coverage`.
   - Update tests for new counts, rule layer coverage, METHOD search/get, clause
     condition_expr count and deterministic rule compilation.
   - Regenerate clause coverage and review packets; update docs/reports. All content
     stays draft; archive/OpenSpec validation remains clean.
