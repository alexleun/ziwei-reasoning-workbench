# Public Research Preview Checklist

**Current status: PRIVATE CLEAN-ROOM REVIEW — NOT PUBLIC YET.**

This checklist is preparation only. Do not publish a repository, website or service
until the owner explicitly approves the release.

## Release gates

- [ ] Source rights/licensing reviewed: every imported source is public-domain,
      self-authored or properly licensed; no copyrighted books or verbatim excerpts
      are committed; attribution/license notices are preserved.
- [x] Public onboarding clarity: README/`docs/AGENT_ONBOARDING.md` state that no full corpus is bundled, cloning does not include old Project 2.2 KB, and users/Agents must BYO-import lawful sources.
- [ ] Clean-room scan passes: no third-party PDFs/DOCX/full-text transcriptions,
      no derived verbatim corpora, no real case/personal data in git.
- [ ] `LICENSE` and `NOTICE.md` reviewed for the intended public distribution.
- [ ] Safety policy (`docs/SAFETY.md`) and privacy policy (`docs/PRIVACY.md`) reviewed;
      public disclaimer visible in README/UI ("research/learning/self-reflection,
      not professional advice, not expert system, no accuracy claim").
- [ ] Human/owner qualitative review of a small representative sample (including classical clause quotes/fields and source attribution); no claim of
      expert-level accuracy or independent validation.
- [ ] Tests/validators pass: `python3 -m scripts.check full`.
- [ ] BYO import tested with a synthetic source and rights/license checks.
- [ ] Session logs/data paths remain gitignored; no secrets or PII in git history.
- [ ] Deployment decision recorded: local-first/open-source preview vs hosted beta;
      hosted requires separate privacy/security/abuse/cost review.
- [ ] Owner sign-off recorded before any public release.

## Current non-public deliverables

- Clean-room engine/tools/skill/docs/tests.
- Synthetic demo KB and case.
- Public-domain 《紫微斗數全書》 import (Wikisource attribution/revisions/licence metadata) plus 190 draft classical clauses and coverage/review packet; all clauses remain draft/needs_review pending human/owner review.
- BYO source importer requiring `rights_confirmed: true` and non-empty `license`.
- Safety/privacy/public-preview docs.
- No public remote, deployment, telemetry or public announcement.
