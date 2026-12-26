# Design — Narrow structure-rule count and coverage gap

- Extend `scripts/kb/compile_classical_rules.py` with `build_assertion_rules()`:
  - loads clean-room entries/assertions/claims from manifests + claims JSONL;
  - skips DEMO/METHOD (METHOD has its own `method_rules.yaml`; DEMO has seed rule);
  - expands `{palace}` assertions into 12 concrete palace rules with
    `ASSERT-RULE-<assertion_id>-<palace_code>` IDs;
  - emits `ASSERT-RULE-<assertion_id>` for concrete assertions;
  - each rule includes exact source anchors (`BASELINE`/`STUDYNOTES`/`PLAYBOOK`/
    `COMBOS`/`SIHUA_HINTS`/`QUANSHU`), `knowledge_refs` to assertion/entry/claims,
    draft conclusion summary from the assertion outcome, `rule_kind=procedure` for
    vacuous context-only conditions, and `review_status=draft`.
- Add clean-room works to `rules/inference/sources.yaml` and `assertion_rules.yaml` to
  the ruleset manifest.
- Extend generated-rule validation in `--check` to validate all source anchors and
  generated documents; keep existing generated `classical_rules.yaml` (134) and
  `method_rules.yaml` (25) intact.
- Fix PLAYBOOK assertion `layer_scope` values to match their condition layers in both
  `playbook_import.json` and `imported_playbook.yaml`.
- Rebuild index; update tests/docs/reports; keep all content draft.
