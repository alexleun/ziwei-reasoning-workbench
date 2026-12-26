# Design — Public preview hardening and Traditional Chinese project positioning

- **Audit hardening** in `scripts/kb/agent_tools.py` / `scripts/kb/practice.py`:
  - semantic_review accepts `review_mode` (`self|independent_agent|owner|human_expert|unspecified`); human_expert requires review provenance; legacy reviews labelled unspecified;
  - matched `condition_match` requires recorded semantic review; rejected premise cited in inference/hypothesis supporting evidence is a hard validation error;
  - `session.call evidence.validate` records a `validation_receipt` (evidence_id/validation_hash/output_hash);
  - `session.record final_analysis` requires prior successful validation + matching `validated_output_ref` (or full validated output);
  - `session.verify` reports validated output audit; transcript validates final analysis ordering/refs; optional `note.external_tool_calls` declaration is surfaced for audit.
- **Method rules**: append 25 original Traditional-Chinese notes under `METHOD-ZHONGZHOU` in
  `docs/kb/method_import.json` (star-pair/combo patterns and reasoning principles written in
  project wording, no copied text); re-import METHOD with overwrite, rebuild method rules.
- **Traditional Chinese docs / positioning**: rewrite README, skill, docs/README,
  docs/AGENT_ONBOARDING, docs/SAFETY, docs/PRIVACY, docs/PUBLIC_PREVIEW_CHECKLIST,
  docs/kb/README and a new docs/QUICKSTART in Traditional Chinese; project purpose is
  **紫微斗數推理工作台：Agent Skill + Clean-room KB 平台**. Tool/function identifiers stay English.
- **Checklist closure**: document Wikisource attribution/revision/licence review, clean-room
  scan, tests/BYO/local session privacy, local-first public preview decision; no public remote
  visibility change.
