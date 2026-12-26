# Proposal — Prepare clean-room BYO source import and private research-preview readiness

## Why

The clean-room scaffold has a deterministic engine, tools, skill, synthetic demo KB and
tests, but no supported way to import a user's own licensed/public-domain sources, and
no explicit private-review gates before any public release. This change prepares the
next version without publishing anything.

## What changes

- Add a BYO source importer (`scripts.kb.import_source`) that requires
  `rights_confirmed: true` and a non-empty `license`, writes clean source/claims/
  section/entry/assertion files, and rebuilds the deterministic index.
- Generalize clean-room KB work lookup from the hardcoded `DEMO` work to works declared
  in `section_tree.yaml`, so imported works can be searched and cited.
- Add private research-preview readiness docs: `docs/SAFETY.md`, `docs/PRIVACY.md`,
  `docs/PUBLIC_PREVIEW_CHECKLIST.md`, example import request, and README status
  ("private clean-room review — NOT public yet").
- Add synthetic tests for BYO import rights checks and file generation, and keep the
  full clean-room test/validator suite passing.

## Out of scope

- No public deployment, public remote, telemetry, accounts or hosted service.
- No third-party copyrighted source texts, verbatim corpora or real personal data.
- No expert/accuracy claim and no human-expert validation claim.
