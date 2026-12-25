# Development notes — clean-room workbench

Repository for a deterministic Zi Wei Dou Shu reasoning workbench scaffold.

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

## Clean-room rules

- Do not add third-party copyrighted books, full-text transcriptions, verbatim source
  passages or derived corpora without permission.
- Keep demo/test content synthetic and project-authored.
- Do not strip copyright notices or attribution from any imported material.
- Preserve `LICENSE` and `NOTICE.md` notices when redistributing.
- No prediction accuracy, hit-rate, learned weights or fixed-destiny claims.
- Birth data and personal events are sensitive; keep local sessions out of git.
