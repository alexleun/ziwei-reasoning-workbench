# Proposal — Expand clean-room public-domain rules and method coverage

## Why

The public clean-room workbench has deterministic tools, public-domain 《紫微斗數全書》
source text and a draft clause layer, but structured inference remains thin: only 27
draft rules, all natal-focused, with no temporal/pan rule coverage and no dedicated
clean-room method notes. The private Zhongzhou/Wang Tingzhi-derived project has a much
larger curated rule base, but its copyrighted corpus cannot be copied into the public
version. The public version can narrow the structured-inference gap lawfully by turning
public-domain clauses into draft rules, adding temporal/pan layer rules and authoring
original clean-room method notes.

## What changes

- Enrich QUANSHU clauses with more defensible executable `condition_expr` values
  (star/palace/layer contexts), preserving exact quotes and anchors.
- Add a deterministic clause→rule compiler producing draft rules in
  `docs/kb/rules/inference/classical_rules.yaml`, with source anchors, line ranges,
  clause IDs and layer scopes; no fixed predictions or expert/accuracy claims.
- Add an original project-authored `METHOD` work (`docs/kb/method_import.json`) with
  Zhongzhou-method-inspired clean-room notes covering 立極, whole-chart observation,
  三方四正, 空宮借星, 星系, 廟旺, 四化, 輔佐煞曜, 大限/流年/流月/流日/流時, 天地人盤 and
  reasoning boundaries; generate draft method rules in `method_rules.yaml`.
- Add temporal, daily, hourly and pan-variant layer coverage to the draft rule set and
  `agent_tools validate` coverage visibility.
- Update tests, KB counts/docs, coverage/review packet and completion report; keep all
  new content draft/needs_review and preserve public-domain attribution.

## Out of scope

- No copying or derived verbatim extraction from Wang Tingzhi or other copyrighted
  books; no restoration of old private corpus.
- No claim of expert review, accuracy/hit-rate, fixed destiny or complete Zhongzhou
  school parity.
- No public release/deployment.
