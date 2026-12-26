# Completion Report — expand-clean-room-public-domain-rules

- Date: 2026-12-26
- Change: `expand-clean-room-public-domain-rules`
- Status: **Private clean-room draft — NOT expert-reviewed and NOT public release**
- Repository: `/home/alex/opencode-project/ziwei-reasoning-workbench`
- OpenSpec: synced to `openspec/specs/clean-room-rule-expansion/spec.md`; archived as `openspec/changes/archive/2026-12-26-expand-clean-room-public-domain-rules/`.

## Scope delivered

- **QUANSHU clause condition enrichment:** 190 draft clauses remain source-quote
  anchored; executable `condition_expr` coverage expanded from 38 to **134** clauses
  (14 main-star Q&A, single auxiliary-star contexts, 12 palace chapters and temporal
  chapter layer contexts). Exact quotes, claim IDs, line anchors, source URLs and
  Wikisource revisions remain validated; qualitative verse clauses stay text-only.
- **Deterministic clause→rule compiler:** `scripts/kb/compile_classical_rules.py`
  builds and checks:
  - `docs/kb/rules/inference/classical_rules.yaml` — **134 draft classical rules**
    from eligible QUANSHU clauses, each with exact source quote/line range/
    `clause_id`, draft conclusion caveat (not a quote copy), schema-validated
    condition and layer scope. No fixed-prediction/accuracy claim.
  - `docs/kb/rules/inference/method_rules.yaml` — **25 draft METHOD procedure rules**
    linked to METHOD assertions/entries/claims.
  - Ruleset version bumped to **0.2.0**; `sources.yaml` registers QUANSHU (public
    domain, attribution/revision preserved) and METHOD (project-authored original);
    `--check` is part of `scripts.check full`.
- **Original `METHOD` clean-room work:** `docs/kb/method_import.json` imported into
  `docs/kb/` via the BYO importer with explicit rights/license metadata:
  - 4 sections / **25 entries / 25 assertions / 25 claims**;
  - original Traditional-Chinese notes covering 全盤觀察/立極, 三方四正/對宮, 空宮借星,
    星系/廟旺/四化/輔佐煞曜/空亡, 命身福德, 大限/流年/流月/流日/流時, 四化疊加, 應期,
    天地人盤, 反證/來源/公開邊界;
  - all draft; no Wang Tingzhi or other third-party text copied.
- **Temporal and pan coverage:** after rebuild, `agent_tools validate` reports:
  - rules by layer: `natal` 149, `big_limit` 28, `annual` 25, `monthly` 4,
    `daily` 1, `hourly` 1, `pan_variant` 3;
  - assertions by layer: `natal` 309, `big_limit` 5, `annual` 5, `monthly` 4,
    `daily` 1, `hourly` 1, `pan_variant` 3;
  - total active KB: **798 entries / 2,424 claims / 318 assertions / 186 rules /
    190 clauses**; all new content remains `draft`.
- **Search/get/tests:** rules are searchable via `knowledge.search kind=rule`
  (`work=QUANSHU`/`METHOD`, `layer`, `condition_field`, query, chart structural
  `condition_match`); `knowledge.get kind=rule` exposes classical `source[].clause_id`
  and METHOD `knowledge_refs`. Added `tests/test_rule_expansion.py` and updated
  `scripts/check.py` to check deterministic generated rules.
- **Coverage/review packet:** regenerated `docs/kb/clauses/coverage.json`,
  `docs/kb/reviews/clause-packet.json` and `clause-summary.json`; still 190 draft
  clause targets pending, 0 reviewed/rejected.

## Verification

- `python3 -m scripts.check full` — PASS (rules/index/clauses/derived rules/agent tools/
  practice validators + full unittest 18 tests).
- `python3 -m scripts.kb.compile_classical_rules --check`.
- `python3 -m scripts.kb.clauses validate`.
- `python3 -m scripts.kb.index validate`.
- `openspec validate --strict`.
- Fresh clone smoke test after commit.

## Limits / open items

- This narrows structured inference coverage lawfully but does **not** match the old
  private Zhongzhou/Wang Tingzhi project: no copyrighted Wang Tingzhi text or derived
  corpus is copied, and 186 mostly template/classical draft rules are far below the
  old 2,259 curated rules. Daily/hourly/pan coverage is intentionally thin.
- All rules, clauses and METHOD notes remain draft; no expert-review, accuracy/hit-rate,
  fixed-destiny or complete Zhongzhou-school parity claim is made.
- Public release remains blocked on final licence/attribution/clean-room checklist and
  owner sign-off; repo remains private.
