> 本文件是 clean-room 工作台的技術規格參考；主要欄位名／tool 名保留英文，中文使用說明、快速開始及 Agent Skill 見 `README.md`、`docs/QUICKSTART.md`、`.opencode/skills/ziwei-reasoning-workbench/SKILL.md`。

# Zi Wei Dou Shu Reasoning Workbench — Project 2.0 Specification

| Field | Value |
|---|---|
| Specification version | 2.0.0-draft |
| Date | 2026-12-25 |
| Status | Active development specification |
| Supersedes | All earlier Project 2.0 gate-era planning documents for active development |
| Related | `README.md`, `audit/RED_TEAM_PLAYBOOK.md` |

## 1. Overview

Project 2.0 is an independent project: a **local, deterministic tool environment and reasoning workbench for an AI Agent** working with Zi Wei Dou Shu (紫微斗數推理工作台) source material and case studies.

The AI Agent is a tool-using analyst / apprentice / reasoning orchestrator. The project owner / human master sets questions, reviews results, and carries responsibility for use. The system supplies computation, source retrieval, case reference and structured evidence; the Agent uses them iteratively to examine a chart's structure and changes, form competing hypotheses, look for counter-evidence, and produce **directions, possible changes, conditions and timing windows**.

Zi Wei Dou Shu is grounded in Chinese Yi-change / qi-li / five-element thought and is treated as a symbolic-algebraic, typological model with stars as patterns (`以星象為型而上`), not as high-precision science, natural science or fatalism. See `docs/FOUNDATIONS.md`. There is no human-expert review gate in this project; all KB content stays `draft`/`machine-checked` and no expert-validation or accuracy claim is made. Zi Wei Dou Shu is not treated as an exact-prediction or hit-rate system. Its purpose is to describe structural tendencies, directions and possible transformations, not to predict a fixed outcome or replace human judgement. Project 2.0 therefore does not define prediction accuracy as a goal and does not train or apply neural weights.

Project 2.0 starts fresh from this specification. Project 1.0 research artefacts are retained as assets or historical records only where they serve the scope below; event-ledger/calibration/weight-learning work is outside this project.

## 2. Goals and success criteria

### 2.1 Goals

1. Provide a reliable deterministic chart engine supporting 天盤 / 地盤 / 人盤 and natal and temporal layers.
2. Make the curated source corpus searchable at entry/claim/assertion/rule/passage/clause level with provenance.
3. Expose a stable, agent-callable tool interface for repeated querying during one reasoning session.
4. Make the case corpus available as **practice and analogy material** for reasoning, not as a prediction-label training set.
5. Define a traditional whole-chart reasoning skill: whole-chart observation, 立極, layer/pan change analysis, competing hypotheses, falsifiers and conditional direction conclusions.
6. Provide a local workbench console for inspecting chart output, reasoning traces, source citations and practice sessions.
7. Record reasoning sessions so that tool calls, evidence, revisions and conclusions are inspectable and reproducible.

### 2.2 Success criteria

Project 2.0 is successful when an agent can, using the tool environment, repeatedly:

- cast and inspect a chart in the requested pan and temporal layer without silent fallback;
- inspect state, transformations and changes across natal / big-limit / annual / monthly / daily layers;
- retrieve relevant source passages and independent assertions/rules with clear provenance;
- retrieve similar/matching cases for contrast and practice without confusing cases with ground truth;
- produce multiple conditional **directions / possible change paths / conditions / counter-examples** instead of a single deterministic verdict;
- show what evidence supports a direction, what would falsify it, and what remains unknown;
- complete the loop within practical local response-time and context budgets;
- reload or replay a session and verify the same evidence and conclusions;
- improve the skill and retrieval via case practice, not by fitting prediction weights.

## 3. Scope and non-goals

### 3.1 In scope

- deterministic chart casting, state, transformation, layer/pan analysis and SVG rendering;
- curated knowledge corpus and search/query/index;
- ordinary and biography case corpus as qualitative practice/reference material;
- Agent tool interface (CLI JSON first; other transports optional later);
- reasoning skill and structured output contract;
- local debug/workbench interface;
- session/evidence recording, provenance and replay;
- qualitative practice-based evaluation and skill improvement.

### 3.2 Out of scope

- prediction accuracy, hit-rate, probability calibration, learned weights or model fine-tuning;
- neural distillation or statistical training on the case corpus;
- event-ledger / event-hypothesis / calibration-split machinery removed in the 1.0 cleanup;
- public SaaS/web deployment, accounts, external database services or multi-user cloud hosting;
- bulk web scraping or uncontrolled case collection;
- automated remedies, professional advice or decision-making on behalf of a user;
- claiming that the system is an externally validated master or that its outputs are fixed destiny.

The system is currently built and run locally for the project owner's research and practice. Any later use beyond that setting is a separate product decision and is not a requirement of this specification.

## 4. Roles and reasoning workflow

| Role | Responsibility |
|---|---|
| Human owner / master | Defines questions, selects case practice, reviews and interprets results, decides how to use them |
| AI Agent | Calls tools iteratively, observes chart/source/case evidence, forms/revises hypotheses and writes structured analysis |
| Deterministic engine | Computes chart/state/transform/diff/SVG and returns reproducible facts |
| Knowledge layer | Supplies source passages, claims, clause decompositions, assertions and rules with provenance/status |
| Case layer | Supplies reference/practice cases with metadata and limitations |
| Workbench | Gives the owner a visual/debug view of the same deterministic outputs |

### 4.1 Standard reasoning loop

```text
Question / topic
  → cast chart for requested pan/layer/age/year
  → inspect whole-chart structure and key palaces
  → inspect state → transformations → layer/pan changes
  → query relevant source knowledge and rules
  → formulate competing hypotheses / possible directions
  → look up similar cases for analogy or contrast (optional)
  → identify support, counter-evidence, falsifiers and missing layers/facts
  → revise hypotheses and possibly query more evidence
  → produce structured conditional analysis
```

The loop may call tools many times. A single call must not be required to retrieve all knowledge or predict the answer. The Agent decides which tool to call next based on what remains unclear or unverified.

## 5. System architecture

```text
┌──────────────────────────────────────────────────────────────┐
│ Human owner / master: prompts, review, interpretation        │
└───────────────────────────┬──────────────────────────────────┘
                            │
┌───────────────────────────▼──────────────────────────────────┐
│ AI Agent / reasoning skill                                   │
│ - tool-using analyst/apprentice                              │
│ - whole-chart → transformations → hypotheses → revision      │
└───────────────────────────┬──────────────────────────────────┘
                            │ stable tool calls (v0: CLI JSON)
┌───────────────────────────▼──────────────────────────────────┐
│ Tool layer                                                   │
│ chart tools │ knowledge tools │ case tools │ session/evidence │
└───────┬───────────────────────┬───────────────────────┬──────┘
        │                       │                       │
┌───────▼────────┐      ┌───────▼────────┐      ┌───────▼───────┐
│ zwds engine    │      │ Knowledge index│      │ Case corpus   │
│ chart/state/   │      │ entries/claims/│      │ ordinary +    │
│ transform/render│     │ assertions/rules│     │ biography     │
└────────────────┘      └────────────────┘      └───────────────┘
```

### 5.1 Components

1. **Engine (`zwds/`)**: chart casting (`zwds.chart`), state snapshots (`zwds.state`), transformation operators (`zwds.transform`), SVG rendering (`zwds.render`).
2. **Knowledge layer (`docs/kb/`, `scripts.kb.*`)**: curated source entries, claims, assertions, rules, an additive classical clause decomposition layer (`docs/kb/clauses/`, `scripts.kb.clauses`), SQLite derived index and retrieval/consultation modules.
3. **Case layer (`docs/kb/cases/`)**: ordinary case corpus and biography case corpus, with source/provenance/quality metadata.
4. **Tool layer**: Agent-callable JSON/CLI interfaces for chart, knowledge, case practice and session evidence.
5. **Skill layer (`.opencode/skills/` and prompts)**: reasoning protocol and output contract for the Agent.
6. **Workbench (`scripts.kb.workbench`)**: local browser console for chart/trace/retrieval inspection.
7. **Session/evidence store**: local per-session record of tool calls, evidence IDs, hypotheses, revisions and conclusions.

## 6. Functional requirements

### FR-1 Chart casting and rendering

- Accept solar/lunar birth data, gender, location, optional DST/leap/time-branch inputs, pan type (`heaven` / `earth` / `human`) and optional temporal query (`year`, `age`, `month`, `day`, `hour`).
- Return deterministic chart JSON with schema/version metadata, birth normalization, year/month/day/hour pillars, 命宮/身宮, 五行局, 命主/身主, 四化, twelve palaces, stars with brightness/category/sihua, relations, big limits, and requested temporal layers.
- Reject malformed inputs with non-zero exit and a clear error; do not silently guess missing required data.
- Render standalone SVG from chart JSON for visual inspection.
- Include a chart/input provenance identifier hash in outputs.

### FR-2 State, transformation and change analysis

- Build layer/pan state snapshots showing palace, branch, stem, stars, brightness, sihua, borrowed stars, relations and interactions.
- Apply deterministic transformation operators (立極, 四化, 流曜, 借星, relations, pairs, interactions).
- Support comparison/diff across layers (natal → big limit → annual → monthly → daily → hourly) and pan types, returning which palaces/stars/sihua/relations changed and how.
- Missing layer/pan data must be reported explicitly; never silently fall back to natal.
- Daily/hourly layers expose deterministic time metadata where derivable: daily lunar-day
  `solar_date_range` (`basis="lunar_day"`) and hourly `time_range` from the shichen table
  (branch-only 子 flags ambiguous early/late zi candidates instead of guessing).
- Outputs must expose before/after evidence and operator provenance.

### FR-3 Knowledge corpus and retrieval

- Preserve the curated clean-room corpus with source anchors and provenance: current
  committed state has 929 entries, 2,555 claims, 449 assertions and 4,066 rules (all
  project-authored/imported draft unless explicitly reviewed), plus 5 synthetic demo
  cases. `METHOD` adds 156 original clean-room method notes/entries/assertions covering
  Yi/五行 foundational principles (18), temporal high-resolution monthly/daily/hourly
  and big-limit/annual triggers (40), whole-chart method, temporal/pan layers, reasoning
  boundaries and 25 own-words Zhongzhou-inspired rules; `quanshu_claim_rules.yaml`
  adds 1,768 broad claim-level public-domain draft rules with deterministic
  `disambiguation` metadata (`ambiguity_level` none/low/medium/high, specificity,
  reasons, usage note); `quanshu_refined_rules.yaml` adds 1,216 sentence-level refined
  semantic draft rules with relation-aware combos, shorthand star expansion, stacked
  sihua and aliases/section context. The public-domain 《紫微斗數全書》 (Wikisource 卷一至卷三) originally imported
  has 89 sections / 2,085 claims / 459 chunked entries / 27 draft assertions with
  source URLs, revision IDs and licence metadata preserved. Do not claim expert
  validation or prediction accuracy.
- Provide an additive **classical clause decomposition layer** over exact source
  claims (`docs/kb/clauses/`; `scripts.kb.clauses`):
  - each clause carries `clause_id`, `work`, `section_id`, `claim_id`, exact `quote`
    substring of the claim, line anchors, `source_url`/`source_revision`, `subject`
    (stars/palaces/sihua/layer_scope), `condition_text`, optional executable
    `condition_expr`, `outcome_text`, `outcome_tags`, `modality`, `polarity`,
    `caveats`, `notes`, draft/reviewed/rejected status, `semantic_review` and
    optional assertion/rule links;
  - validation rejects fabricated/misanchored quotes, bad claim/section/source
    metadata, invalid conditions, duplicate IDs, orphan links, rejected clauses
    linked as support and forbidden fixed-prediction/accuracy fields; `reviewed`
    requires an approved hash-bound human/owner review record (agent reviewer type
    alone cannot mark reviewed); raw source/claims/entries/assertions/rules are never
    overwritten;
  - current QUANSHU batch: 190 draft clauses across 66 sections (57 star Q&A/四化/
    輔佐煞曜, 56 十二宮, 27 大限/流年/太歲, 50 星垣/賦文/方法), 134 with executable
    `condition_expr`; all `draft` + `needs_review`, review packet generated, gaps
    visible in `docs/kb/clauses/coverage.json`; do not bulk-convert every claim into a
    rule;
  - deterministic clause→rule compilation adds 134 draft classical rules
    (`classical_rules.yaml`, exact QUANSHU source/line/clause_id anchors) and 156
    draft METHOD procedure rules (`method_rules.yaml`, linked to METHOD assertions);
    assertion→rule compilation adds 765 draft rules (`assertion_rules.yaml`) from
    existing clean-room assertions (COMBOS/SIHUA_HINTS/BASELINE/STUDYNOTES/PLAYBOOK/
    QUANSHU), expanding `{palace}` placeholders to 12 concrete palace rules with
    source anchors and assertion/entry/claim refs; broad claim-rule compilation adds
    1,768 draft rules (`quanshu_claim_rules.yaml`) from structurally mapped public-domain
    claims with exact quote/line/claim anchors and section-context conditions;
    deterministic sentence-level refinement adds 1,216 draft rules
    (`quanshu_refined_rules.yaml`) with star+branch, star+palace, brightness, sihua
    stack, shorthand stars, same-palace/opposite/sanfang combo conditions and section
    context. Total **4,066** draft rules with `big_limit`/`annual`/`monthly`/`daily`/
    `hourly`/`pan_variant` coverage; monthly/daily/hourly include concrete high-resolution
    METHOD rules using visible/direct sihua, visible stars and opposite-relation sihua.
    Broad rules carry `conclusion.disambiguation` metadata (`ambiguity_level`,
    `inference_eligibility`, `background_only`, `specificity`, `reasons`, usage note);
    high-ambiguity broad rules are `background_only` and gated in `evidence.validate`
    (acknowledgement required; background-only-only premises cannot be inference or
    hypothesis supporting evidence without a specific citation); `knowledge.search
    kind=rule` supports `ambiguity=low|medium|high` filtering and specificity-aware
    matched ranking. `validate` reports `broad_rule_ambiguity`, `rule_audit` and temporal
    per-layer `rules_with_specific_condition` counts; `scripts.kb.rule_audit` writes and
    checks `docs/kb/rules/inference/audit_report.json` (duplicate condition groups,
    modality tension, same-claim broad→refined overlap, background-only counts).
    Broad/refined rules remain draft machine extraction, not human/expert-reviewed
    Zhongzhou-school precision.
- Provide search over:
  - entries/claims/passages by text, palace, star, sihua, relation, domain, work, section_id, entry_id, claim_id;
  - assertions and rules independently by ID, condition fields, palace/star, or text (not only as a side-effect of selected entries);
  - clauses by `work`, `section_id`, `star`, `palace`, `sihua`, `layer`/
    `layer_scope`, `modality`, `polarity`, `review_status`, `claim_id`/`assertion_id`/
    `rule_id`/`clause_id`, text query and optional chart `condition_match`
    (`not_evaluable` when no `condition_expr`; structural-only, never semantic).
- Distinguish entry/clause draft, reviewed assertion/rule/clause, rejected clause and
  quarantined status in output metadata; quarantined entries and linked
  assertions/rules must be excluded by default.
- Paginate results with explicit cursor, limits, `truncated` state and total/remaining metadata.
- Preserve source citations (`[entry_id/claim_id]`, `[rule_id]`, `[clause_id]`) for
  every returned evidence item; clause quotes stay separate from derived draft
  analysis and public-domain attribution/revision metadata remains visible.
- Expose a `knowledge.get`-style lookup for complete passages/records/clauses
  (including source passage, source anchor, provenance and linked IDs).

### FR-4 Case corpus and practice retrieval

- Retain ordinary self-reported cases and biography cases as separate corpora with provenance, source kind, birth-time confidence, location assumption and known bias.
- Case search accepts chart/focus/topic/layer features and returns ranked cases with explicit similarity reasons (matched/missing features), not an opaque score.
- Similarity uses chart-structural and birth-quality features; it must not collapse into source popularity, platform or ungrounded topic shortcuts.
- Default search results show case handles, provenance/quality flags and similarity reasons; detailed life facts/source text are requested explicitly and recorded as a reveal.
- Cases are reference/analogy/practice material: their reported facts may be used for comparison and error analysis, but are not a ground-truth prediction label and must not be counted as accuracy ground truth.
- Mark relative/uncertain timing clearly; avoid using post date as an exact event year.

### FR-5 Agent tool interface and session evidence

- Provide a stable JSON CLI contract for chart, state/transform/diff, knowledge, case and session tools with:
  - explicit input/output schemas and version fields;
  - structured error codes, exit codes and non-zero failure on invalid inputs;
  - deterministic ordering and tie-breaks;
  - pagination/cursor and byte/context budgets;
  - provenance/version metadata sufficient to reproduce a result.
- Record each session as a local, inspectable transcript: tool calls, query parameters, result hashes, evidence IDs, Agent hypotheses, revisions, uncertainties and final conditional analysis.
- Support session verification/replay at the same code, index, ruleset and knowledge versions.
- Evidence records distinguish chart facts, source passages, assertions/rules, case references, gaps/unknowns and Agent inferences.
- A replay mismatch or missing evidence must be reported explicitly, not silently repaired.

### FR-6 Reasoning skill and output contract

- The Agent skill must guide a traditional whole-chart whole-chart method: 立極, whole-chart observation order, palace/star combinations, brightness, 四化, 空宮借星, 三方四正, 對宮/鄰宮互涉, 大限/流年/月日 layers, 天地人盤 differences.
- Reasoning must form multiple distinguishable hypotheses / possible directions, not stop at one signal or one passage.
- Every hypothesis should carry supporting evidence, possible counter-evidence/falsifiers, competing possibilities and next evidence queries.
- Status values such as `conditional`, `contested`, `weakened`, `insufficient` must be justified by evidence, not merely formatted.
- Final outputs must separate:
  1. chart/source observations with provenance (source premises include review status and premise/quote/caveat text);
  2. Agent inferences and reasoning;
  3. competing hypotheses / directions and possible changes;
  4. timing windows with layers, conditions, counter-examples, falsifiers, status and resolution-appropriate date/time schema (monthly lunar-month range, daily lunar-day range, hourly daily range + HH:MM time range);
  5. counter-evidence, unknowns and limitations;
  6. suggested next evidence/verification.
- Outputs describe directions, possible changes and conditions, never fixed destiny or exact-prediction claims.
- Source citations are required for source-grounded premises; citation validation verifies presence/identity/provenance, while semantic support remains subject to human reasoning. Structurally matched premises carry an explicit `semantic_review` outcome/note; rejected matches are never cited as supporting/inference evidence.
- When birth time is uncertain, alternative chart scenarios remain explicit in structured `chart_scenarios` plus an `event_use_policy`; retrospective life events are illustrative/falsifier prompts only, never chart-selection proof or accuracy labels. Missing structured scenario/policy fields are surfaced as deterministic warnings for human review.

### FR-7 Workbench / debug console

- Provide a local browser console (`127.0.0.1`) that renders chart SVG, summary fields, Yishu trace, source entries/citations and gaps from the deterministic engine.
- It is a development/research inspection console, not a public-facing service.
- It may be extended for case practice views and session inspection later; it does not replace the Agent tool interface.

### FR-8 Practice-based improvement loop

- Use the case corpus to create reasoning exercises: cast the case chart, ask neutral direction/possibility questions, let the Agent produce structured analysis, then compare with source principles and case facts for error analysis.
- Error taxonomy should cover missed palaces, wrong layer/pan handling, single-signal judgement, citation/source mismatch, overclaim, ignored counter-evidence, insufficient hypotheses, semantic-review/birth-time guardrail gaps and duplicate/validation diagnostics.
- Practice diagnostics distinguish structural friction from semantic/qualitative review; they never become accuracy, hit-rate or quality scores.
- Knowledge layer-scope/temporal and clause coverage gaps are reported explicitly (`agent_tools validate` `knowledge_layer_scope_coverage`/`clause_coverage`, clause `coverage.json` and search `layer_filter_coverage`); absence of curated records/clauses is a source gap, not evidence that a layer has no effect or that a classical statement is irrelevant.
- Improvements feed back into skill instructions, retrieval/ranking configuration, case metadata and tool usability.
- No neural weight training/fine-tuning is part of this process.

## 7. Data, provenance and status model

| Component | Source/status | Treatment |
|---|---|---|
| Knowledge entries | Project-authored or clean-room imported source; currently `draft` | Source premise with citations; not "verified truth" |
| Public-domain source (QUANSHU) | Wikisource Qing-dynasty text; attribution/revision/licence metadata preserved | Raw source/claims/entries; mixed-script draft; verify edition/jurisdiction before public release |
| Classical clauses | Project-agent decomposition over exact source quotes; currently `draft`/`needs_review` | Exact quote + draft analytical fields; reviewed requires hash-bound human/owner record; no expert/accuracy claim |
| Assertions | Project-authored/imported; currently `draft` | Computational reference with provenance |
| Computational rules | Project-authored; currently `draft` | Rule evidence / reference; not prediction |
| Quarantined entries | Excluded | Not searchable/citable; linked assertions/rules excluded |
| Ordinary cases | Public self-reported cases | Practice/analogy only; provenance/limitations recorded |
| Biography cases | Non-astrology historical sources | Separate provenance partition; small reference set |
| Chart outputs | Deterministic engine | Reproducible facts with hash/version |
| Agent inferences/hypotheses | Session-generated | Clearly labelled; not equated with source |

- Every evidence item must carry an identifier, provenance, source anchor and version context sufficient for audit.
- Status labels (`draft`, `reviewed`, `quarantined`) must not be inflated. Verification of semantic support requires human/Agent review, not merely ID checking.
- The derived SQLite index is rebuildable from curated YAML/source files; curated files remain source of truth.

## 8. Non-functional requirements

| Area | Requirement |
|---|---|
| Determinism | Same inputs + same versions produce identical chart/tool outputs and hashes |
| Local/offline | Default operation requires no network |
| Performance | Tool calls should complete within interactive local budgets; default responses capped with pagination; detailed benchmark recorded during implementation |
| Context budget | Agent sessions have configurable byte/call budgets; truncation is explicit and never treated as absence |
| Extensibility | Tools/knowledge/case layers are modular; new reasoning operations can be added without breaking existing outputs |
| Tests | Unit/contract tests for engine, knowledge retrieval, pagination, provenance, errors, session replay and skill outputs |
| No weight training | No learned weights/probability/accuracy claim; no neural distillation/fine-tuning |
| Observed methods | Source-attested/anchored methods and project heuristics are labelled distinctly |

## 9. Evaluation and quality model

Evaluation is qualitative and case-practiced; it is not prediction accuracy or hit-rate.

Rubric dimensions:

1. chart fact correctness and provenance;
2. whole-chart observation coverage and method order;
3. temporal layer / pan handling (natal → big limit → annual → monthly → daily; 天地人盤);
4. direction and possibility-space articulation (multiple possible changes, structural basis, conditions, timing windows);
5. competing hypotheses and falsifiability;
6. counter-evidence, limitations and calibrated uncertainty/abstention;
7. source premise support (not citation-stacking);
8. case comparison usefulness without copying case outcomes as ground truth;
9. anti-overclaim, anti-fatalism and non-stigmatising language;
10. tool efficiency, auditability and replayability.

Case practice reports failure modes and revisions; changes to the skill/prompt/retrieval are judged by whether they make reasoning more complete, transparent and useful to the owner/master. The case base is not a statistical training/validation set.

## 10. Delivery roadmap

| Milestone | Deliverable |
|---|---|
| M1 — Core tool contract | chart.cast / chart.state, knowledge.search / knowledge.get, session evidence, CLI JSON schemas, tests and benchmark |
| M2 — Change analysis | chart.transform / chart.diff, multi-layer and pan comparison, temporal diff output |
| M3 — Case practice | case search with chart-feature ranking, reveal/practice view, comparison workflow |
| M4 — Skill loop | updated Agent skill, structured output contract, case practice rubric and feedback loop |
| M5 — Workbench | local debug console views for chart/trace/knowledge/session/practice |

Milestones are development checkpoints for management and testing, not external validation gates. Red-team review is a separate backstage function (see `audit/RED_TEAM_PLAYBOOK.md`) and is not embedded in this specification.

## 11. Open design items for implementation

- Exact CLI JSON schemas, cursor format and response byte budgets.
- Canonical provenance hash inputs/version tuple format.
- Knowledge search tokenization/ranking details and pagination boundaries.
- Case similarity feature weights, blind/reveal field policy and provenance flags.
- Session transcript schema and replay verification procedure.
- Workbench view layouts and case-practice interface.
- Benchmark hardware/query set and latency targets.

## 12. Session Handoff and Completion Report

Implementation of Project 2.0 may be executed in independent sessions. Every implementation session / OpenSpec change MUST produce a committed completion report and hand it back to the owner/review session for review against this specification before being treated as done.

### 12.1 Required handoff deliverables

1. **Working deliverables** in the repository: code, tests, docs, tool/skill files or other artefacts delivered by the session.
2. **Completion report** at `docs/reports/<change-id>-completion.md` (template: `docs/reports/TEMPLATE.md`), committed to the repository.
3. **Updated OpenSpec tasks**: completed items checked; unfinished or deferred items left unchecked and explained in the report.
4. **Verification evidence**: exact commands run and their outcomes, plus benchmark metrics where applicable.
5. **Handoff summary** in the session's final response: report path, commit hash(es), what was delivered, what was not delivered, and what the review session should examine.

### 12.2 Required contents of the completion report

The report MUST contain:

- **Change / milestone ID and scope** — which OpenSpec change or SPEC milestone was addressed.
- **SPEC conformance matrix** — for each relevant FR and roadmap milestone: `implemented` / `partial` / `not in scope` / `not done`, with file paths and evidence.
- **Deliverables** — paths, entry points, CLI commands or APIs added/changed, and how to invoke them.
- **Verification** — exact test/validation commands, pass/fail results, pagination/error/provenance/replay/determinism checks, and performance measurements where relevant.
- **Deviations from SPEC** — any implementation choice that differs from `SPEC.md` or open design items, with rationale; these require review.
- **Unresolved items / open questions** — known gaps, limitations, failure modes or design decisions needing owner/review input.
- **No hidden completion** — completed vs incomplete tasks stated plainly; no claim that an unchecked task is done.
- **Review focus** — specific files, behaviours or questions the review session should inspect.
- **Commit(s) and push status** — commit hash(es), branch, whether pushed/accessible.

Claims about prediction accuracy, learned weights or neural distillation must not be made.

### 12.3 Handoff and review protocol

1. The implementation session finishes its scoped work, runs relevant tests, updates task checkboxes truthfully, and writes the completion report.
2. The report is committed and pushed with the work; if push is unavailable, the report path and commit hash must still be reported.
3. The session ends with a handoff summary pointing to the report path and commit hash; it does not self-declare final acceptance.
4. The owner/review session reads the report, inspects the repository diff, checks SPEC alignment, and records the outcome as `accepted`, `accepted with follow-ups`, or `changes required` in its own review note or in the report.
5. Follow-up work should be a new scoped task/change; it must not be silently folded into a completed session's report.
