# Proposal — Narrow structure-rule count and coverage gap

## Why

Phase 2 raised clean-room rules from 27 to 186, but the older private project still
had 2,259 curated rules. Most existing clean-room assertions (palace-star combinations,
sihua hints, baseline/study notes, playbooks, QUANSHU star/palace assertions) were not
compiled into searchable rules, leaving a large structured-rule count and coverage gap.

## What changes

- Extend the deterministic clean-room rule compiler to compile all non-demo,
  non-METHOD assertions from the clean-room assertions manifest into
  `docs/kb/rules/inference/assertion_rules.yaml`, expanding `{palace}` placeholders
  into concrete palace rules with source anchors and assertion/entry/claim backlinks.
- Align PLAYBOOK assertion layer scopes with their conditions (`big_limit`, `annual`,
  `monthly`, `daily` + `hourly`, `pan_variant`) so temporal/pan coverage is visible in
  assertions and rules.
- Register clean-room source works (BASELINE, STUDYNOTES, PLAYBOOK, COMBOS,
  SIHUA_HINTS, QUANSHU) in `rules/inference/sources.yaml`; keep exact source line/quote
  validation for generated rules.
- Rebuild index, update `agent_tools validate` coverage counts, tests, docs/reports and
  archive the change. All rules remain draft; no copyrighted source restoration or
  expert/accuracy claim.

## Out of scope

- No copying of Wang Tingzhi or other copyrighted texts/derived corpora.
- No reviewed/expert claim, accuracy/hit-rate metric or complete Zhongzhou-school parity.
- No public release/deployment.
