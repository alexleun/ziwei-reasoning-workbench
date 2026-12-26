# Design — Maximize clean-room rule coverage

- `compile_quanshu_claim_rules.py` reads `quanshu_claims.jsonl`, section tree and
  `QUANSHU.txt`; maps structural sections to context conditions:
  - main/auxiliary star Q&A -> `palace.{palace}.main_stars/stars contains <star>`
    (multi-star uses `any`); four transformations -> `direct_sihua` not_empty;
  - 12 palace chapters -> concrete `palace.<palace>.stars not_empty`;
  - temporal chapters V3-081..089 -> `context.layer in [...]` plus palace predicate;
  - verse/geju/method sections -> natal layer plus palace stars predicate.
  - Filters short/heading lines, dedupes exact section text, emits stable
    `QUANSHU-CLAIM-RULE-<claim suffix>` IDs, exact source anchors incl. claim_id/
    source URL/revision/polarity tags, draft conclusion caveat (not quote copy).
  - CLI `--write`/`--check`; added to `scripts.check full`.
- `docs/kb/method_import.json` expanded from 25 to 73 original notes across
  8 sections by adding `METHOD-MONTHLY`, `METHOD-DAILY`, `METHOD-HOURLY` and
  `METHOD-PAN-PALACE` (12 canonical palaces each); re-imported via BYO importer with
  `overwrite: true`; `method_rules.yaml` regenerated to 73 procedure rules.
- Ruleset manifest includes `quanshu_claim_rules.yaml`; version bumped to 0.3.0
  across all rule documents; index rebuilt; validation/tests updated.
