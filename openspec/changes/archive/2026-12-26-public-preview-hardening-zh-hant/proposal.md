# Proposal — Public preview hardening, Traditional Chinese project language and original Zhongzhou-inspired rules

## Why

The clean-room public version has deterministic tools, 3,983 draft rules, clause/refined
layers and public-domain QUANSHU content, but before public use it needs the high-priority
hardening items identified in the sub-agent test and project review:

1. port Project 2.3 semantic hard-gate / review-provenance / final-analysis audit flow;
2. finish public-preview checklist/onboarding and clear public quickstart;
3. make project-facing language Traditional Chinese and reposition as **Agent Skill + clean-room KB platform**;
4. add original own-words rules inspired by Zhongzhou/Wang Tingzhi methods without copying copyrighted text;
5. keep draft/clean-room boundaries and close out the OpenSpec change.

## What changes

- Port semantic review provenance (`review_mode`), hard gate for matched premises missing
  semantic review, and hard rejection of rejected premises in inference/supporting evidence.
- Port final-analysis validation-before-final + `validated_output_ref`/re-verification
  audit fields in `session.record` / `session.verify` / `practice.review` / transcript
  validation, plus external-tool-call declaration support.
- Add original project-authored `METHOD-ZHONGZHOU` rules (25 notes) in our own Traditional
  Chinese wording for Zhongzhou-inspired star combos/method principles; regenerate
  `method_rules.yaml`.
- Rewrite public-facing docs/skill/purpose in Traditional Chinese: README as
  **Agent Skill + clean-room KB platform**, quickstart, onboarding, safety/privacy,
  preview checklist completed with documented caveats; keep code/tool identifiers English.
- Rebuild index/tests; verify full checks and system smoke; sync/archive and push private.

## Out of scope

- No public visibility change/deployment in this change; no copied Wang Tingzhi text or
  third-party copyrighted corpus.
- No claim of human/expert review, accuracy/hit-rate or fixed destiny.
