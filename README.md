# 紫微斗數推理工作台 / Zi Wei Dou Shu Reasoning Workbench

A **clean-room, local-first, deterministic reasoning workbench** for Zi Wei Dou Shu.

**Status: private clean-room review — NOT public yet.** Public release requires the gates in [`docs/PUBLIC_PREVIEW_CHECKLIST.md`](docs/PUBLIC_PREVIEW_CHECKLIST.md).

> **No full corpus is bundled.** If you clone this project, you must provide your own
> public-domain, self-authored or properly licensed source material. Your own AI Agent
> should run the onboarding workflow in [`docs/AGENT_ONBOARDING.md`](docs/AGENT_ONBOARDING.md)
> and use `scripts.kb.import_source` to import it. The bundled baseline/demo KB is
> generic draft material only — not the old private Project 2.2 corpus and not
> expert-reviewed.

> 研究、學習與自我反思用途；非專業建議，不是命理專家系統，不聲稱預測準確率或固定宿命。

## What this repository is

This is a new clean-room project scaffold. It keeps the deterministic chart engine,
agent tool contract, session/audit layer, reasoning skill, practice diagnostics and
synthetic tests, while **excluding all third-party copyrighted source texts and
verbatim/derived knowledge corpora** from the previous private research project.

It is **not** the old private corpus. The old repository's Wang Tingzhi book
PDFs/DOCX/text, page transcriptions, verbatim claims/passages and derived KB
entries/assertions/rules are **not** included here. Cloning this repo does **not**
give you the old Project 2.2 knowledge base. A small project-authored draft baseline
and synthetic demo corpus are included only to keep the schema and tests runnable;
real use requires BYO source import by you/your Agent.

## Current scaffold

- `zwds/` — deterministic chart engine: calendar/time correction, star placement,
  state snapshots, transformations, temporal/pan diff, SVG rendering, clean-room
  traditional calculation ruleset.
- `scripts/kb/agent_tools.py` — CLI JSON agent tools: chart cast/state/transform/diff/
  render, knowledge search/get (entry/claim/passage/assertion/rule/clause), case
  search/get/reveal, session transcript, evidence validation, practice
  rubric/exercise/review, validate/benchmark.
- `scripts/kb/clauses.py` — classical clause schema/validator/coverage/review packet
  over exact public-domain source quotes (`knowledge.search kind="clause"`).
- `scripts/kb/compile_classical_rules.py` — deterministic compiler for draft
  `classical_rules.yaml` (QUANSHU clauses), `method_rules.yaml` (METHOD notes) and
  `assertion_rules.yaml` (clean-room assertion expansion).
- `scripts/kb/compile_quanshu_claim_rules.py` — deterministic broad claim-level rule
  compiler for public-domain QUANSHU claims (`quanshu_claim_rules.yaml`).
- `scripts/kb/compile_quanshu_refined_rules.py` — deterministic sentence-level refined
  semantic rule compiler for QUANSHU (`quanshu_refined_rules.yaml`: relation-aware
  same-palace/opposite/sanfang combos, shorthand stars, brightness/sihua stacks, palace
  aliases and safe section context).
- `scripts/kb/practice.py` — qualitative practice rubric and friction diagnostics
  (no accuracy/hit-rate/learned weights).
- `scripts/inference/` — deterministic inference schema/facts/engine/traces.
- `.opencode/skills/ziwei-reasoning-workbench/SKILL.md` — reasoning skill contract.
- `scripts/kb/llm_consult.py` — LLM prompt mirroring the skill contract.
- `docs/SPEC.md`, `docs/TOOL_CONTRACT.md` — clean-room specification and contract.
- `docs/kb/` — clean schema + **project-authored draft baseline and expansions** + imported public-domain 《紫微斗數全書》 (89 sections / 2,085 claims / 459 chunked entries / 27 assertions from Wikisource; mixed-script source, public-domain notice preserved) + **classical clause decomposition layer** (190 draft clauses, 134 with executable conditions, exact quote/line anchors, condition/outcome/caveats and hash-bound review packet; all draft/needs_review) + original **METHOD** notes (73 draft entries/assertions) + **3,983 draft rules** (27 seed + 134 classical clause-derived + 73 method procedure + 765 assertion-derived palace-expanded + 1,768 QUANSHU claim-level + 1,216 refined semantic QUANSHU sentence rules; includes temporal/pan layer coverage) + synthetic demo cases; **BYO source import** (`python3 -m scripts.kb.import_source --input-file docs/kb/import.example.json`) for your own public-domain, own-authored or properly licensed material.
- `docs/SAFETY.md`, `docs/PRIVACY.md`, `docs/PUBLIC_PREVIEW_CHECKLIST.md` — private review readiness docs (not a public deployment).
- `docs/AGENT_ONBOARDING.md` — public-user/Agent workflow for BYO corpus import when no full corpus is bundled.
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
- The imported public-domain 《紫微斗數全書》 text and its 190 draft clause decompositions preserve Wikisource attribution/revision/licence metadata; all clauses remain draft/needs_review until owner/human review, and archaic/fatalistic source wording is historical material, not advice or fixed prediction.
- Derived `classical_rules.yaml`/`method_rules.yaml` and `METHOD` notes are original draft clean-room content (no Wang Tingzhi or other copyrighted text); temporal/pan rules are thin draft coverage, not expert-reviewed Zhongzhou-school parity.
- The traditional calculation ruleset is a structured functional ruleset with
  generic descriptions and no third-party source text.
- Cloning does not include a complete corpus. To use your own source material, follow
  `docs/AGENT_ONBOARDING.md`, run the BYO importer with a source you have the right to
  use (`python3 -m scripts.kb.import_source --input-file ...`) and rebuild the index.
  Do not commit copyrighted books or verbatim excerpts without permission. See
  `docs/kb/README.md`.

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
