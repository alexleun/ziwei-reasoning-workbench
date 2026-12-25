# 紫微斗數推理工作台 / Zi Wei Dou Shu Reasoning Workbench

A **clean-room, local-first, deterministic reasoning workbench** for Zi Wei Dou Shu.

**Status: private clean-room review — NOT public yet.** Public release requires the gates in [`docs/PUBLIC_PREVIEW_CHECKLIST.md`](docs/PUBLIC_PREVIEW_CHECKLIST.md).

> 研究、學習與自我反思用途；非專業建議，不是命理專家系統，不聲稱預測準確率或固定宿命。

## What this repository is

This is a new clean-room project scaffold. It keeps the deterministic chart engine,
agent tool contract, session/audit layer, reasoning skill, practice diagnostics and
synthetic tests, while **excluding all third-party copyrighted source texts and
verbatim/derived knowledge corpora** from the previous private research project.

It is **not** the old private corpus. The old repository's Wang Tingzhi book
PDFs/DOCX/text, page transcriptions, verbatim claims/passages and derived KB
entries/assertions/rules are **not** included here. A small, project-authored
synthetic demo corpus is included only to keep the schema and tests runnable.

## Current scaffold

- `zwds/` — deterministic chart engine: calendar/time correction, star placement,
  state snapshots, transformations, temporal/pan diff, SVG rendering, clean-room
  traditional calculation ruleset.
- `scripts/kb/agent_tools.py` — CLI JSON agent tools: chart cast/state/transform/diff/
  render, knowledge search/get, case search/get/reveal, session transcript,
  evidence validation, practice rubric/exercise/review, validate/benchmark.
- `scripts/kb/practice.py` — qualitative practice rubric and friction diagnostics
  (no accuracy/hit-rate/learned weights).
- `scripts/inference/` — deterministic inference schema/facts/engine/traces.
- `.opencode/skills/ziwei-reasoning-workbench/SKILL.md` — reasoning skill contract.
- `scripts/kb/llm_consult.py` — LLM prompt mirroring the skill contract.
- `docs/SPEC.md`, `docs/TOOL_CONTRACT.md` — clean-room specification and contract.
- `docs/kb/` — clean schema + **project-authored draft baseline** (32 entries/26 assertions/26 rules: 12 palaces, 14 main stars, 6 concepts) + synthetic demo data; **BYO source import** (`python3 -m scripts.kb.import_source --input-file docs/kb/import.example.json`) for your own public-domain, own-authored or properly licensed material.
- `docs/SAFETY.md`, `docs/PRIVACY.md`, `docs/PUBLIC_PREVIEW_CHECKLIST.md` — private review readiness docs (not a public deployment).
- `tests/test_clean_workbench.py` — synthetic regression tests (no third-party corpus).

## Quick start

```bash
python3 -m scripts.kb.index build
python3 -m zwds.rules validate
python3 -m scripts.kb.agent_tools validate
python3 -m scripts.kb.practice validate
python3 -m unittest discover -s tests -q
```

Example chart cast:

```bash
python3 -m scripts.kb.agent_tools chart.cast --input-json '{
  "birth": {"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"洛陽"},
  "query": {"year": 2027, "month": 6}
}'
```

## Clean-room and source policy

- No third-party book PDFs/DOCX/text are included.
- No verbatim source passages, claims, entries, assertions or compiled rules derived
  from third-party copyrighted works are included.
- The included baseline and demo entries/assertions/rules are project-authored draft content and are not human-expert reviewed.
- The traditional calculation ruleset is a structured functional ruleset with
  generic descriptions and no third-party source text.
- To use your own source material, run the BYO importer with a source you have the
  right to use (`python3 -m scripts.kb.import_source --input-file ...`) and rebuild
  the index. Do not commit copyrighted books or verbatim excerpts without permission.
  See `docs/kb/README.md`.

## Safety and scope

- Outputs are conditional directions, possible changes, conditions, timing windows,
  counter-evidence and unknowns — never fixed destiny or exact predictions.
- No prediction accuracy, hit-rate, learned weights or neural distillation.
- Birth data and personal events are sensitive; run locally, avoid committing real
  personal data, and review session logs before sharing.
- This is a research/learning tool, not medical, legal, financial, relationship or
  other professional advice.

## License

Code in this clean-room scaffold is released under the MIT License (see `LICENSE`).
You are responsible for ensuring that any source material you import is
public-domain, self-authored or properly licensed; see `NOTICE.md`.
