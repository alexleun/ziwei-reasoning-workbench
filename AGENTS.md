# Development notes — clean-room workbench

Repository for a deterministic Zi Wei Dou Shu reasoning workbench scaffold (Agent Skill + clean-room KB platform).

## Verification

```bash
# During iteration
python3 -m unittest tests.test_clean_workbench -q

# Fast check (validators + optional focused tests)
python3 -m scripts.check fast tests.test_clean_workbench

# Full check
python3 -m scripts.check full
```

Useful rebuild command after changing the clean demo KB:

```bash
python3 -m scripts.kb.index build
```

## Foundational principles (all development)

All development is grounded in Chinese Yi-change / qi-li / five-element thought as
recorded in `docs/FOUNDATIONS.md`:

- Zi Wei Dou Shu is a cultural Yi-change / qi-li / five-element symbolic-algebraic and
  typological model with stars as patterns (`以星象為型而上`), not high-precision science,
  not natural science and not fatalism.
- Model outputs are conditional directions, possible changes, conditions, timing windows,
  counter-evidence, falsifiers and unknowns; higher temporal resolution never implies
  higher precision or accuracy.
- There is no human-expert review gate in this project. Keep all content `draft`/
  `machine-checked`, do not claim expert validation, accuracy, hit-rate, learned weights
  or fixed destiny, and state limitations explicitly.
- Prefer rule layers in this order when citing: refined/assertion/classical/METHOD
  structured rules before broad QUANSHU breadth clues; inspect `disambiguation` metadata
  and exact source quotes before using broad rules.
- Keep `docs/FOUNDATIONS.md`, `README.md`, the skill, `docs/SPEC.md` and the LLM prompt
  aligned when behavior or counts change.

## Clean-room rules

- Do not add third-party copyrighted books, full-text transcriptions, verbatim source
  passages or derived corpora without permission.
- Keep demo/test content synthetic and project-authored.
- Do not strip copyright notices or attribution from any imported material.
- Preserve `LICENSE` and `NOTICE.md` notices when redistributing.
- No prediction accuracy, hit-rate, learned weights or fixed-destiny claims.
- Birth data and personal events are sensitive; keep local sessions out of git.
