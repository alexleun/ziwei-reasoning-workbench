# Completion Report — add-classical-clause-decomposition-index

- Date: 2026-12-26
- Change: `add-classical-clause-decomposition-index`
- Status: **Private clean-room review — NOT public yet**
- Repository: `/home/alex/opencode-project/ziwei-reasoning-workbench`
- Scope: additive classical clause decomposition layer over public-domain 《紫微斗數全書》 source claims; no change to old repo.

## Scope delivered

- **Clause schema + deterministic validator** (`scripts/kb/clauses.py`, `docs/kb/clauses/README.md`):
  - exact quote must be a substring of the referenced claim (whitespace-normalized);
  - claim/section/work/source URL/revision anchors validated (QUANSHU volume revision mapping);
  - controlled subject vocabularies (stars/palaces/sihua/layer_scope), existing modality
    vocabulary, polarity, caveats/outcome tags and optional executable `condition_expr`
    (validated by existing inference condition schema);
  - duplicate ID, orphan assertion/rule link, rejected-link-as-support, forbidden
    fixed-prediction/expert-claim field/term and semantic/review status consistency checks;
  - `review_status=reviewed` requires an approved hash-bound review record with matching
    `content_hash`, `reviewer_type` human/owner and matching `review_record_id`;
    `reviewer_type=agent` cannot self-approve.
  - deterministic loader/serializer, coverage builder and review packet builder; CLI:
    `python3 -m scripts.kb.clauses validate|coverage|packet`.
- **Additive SQLite index (schema v3, index 2.1.0)**:
  - new tables `clauses`, `clause_claims`, `clause_assertions`, `clause_rules`;
  - clause files included in source hashing/staleness detection;
  - existing claim/entry/assertion/rule/review tables and outputs unchanged.
- **Knowledge tools**:
  - `knowledge.search kind="clause"` with filters `work`, `section_id`, `star`,
    `palace`, `sihua`, `layer`/`layer_scope`, `modality`, `polarity`,
    `review_status`, `claim_id`, `assertion_id`, `rule_id`, `clause_id`, text query,
    deterministic ranking, pagination/cursor/max_bytes and optional chart
    `condition_match` (`matched`/`unmatched`/`unknown`/`requires_palace`/
    `out_of_layer_scope`/`not_evaluable`; structural only, never semantic);
  - `knowledge.get kind="clause"` returns full clause, exact source claim passage,
    source anchor, provenance, linked assertion/rule IDs, semantic review state and
    `[clause_id]` citation; `evidence.validate` accepts existing clause citations only.
  - `agent_tools validate` reports `counts.clauses_active`/`clauses_total` and
    `clause_coverage` (review/semantic-review breakdown, per-work/section coverage,
    condition_expr/link counts, orphan diagnostics, uncovered section count).
- **Review workflow**:
  - hash-bound clause review packet generated at
    `docs/kb/reviews/clause-packet.json` + `clause-summary.json`;
  - review records use `kind: clause` and `reviewer_type` (`agent`/`human`/`owner`);
    only human/owner approved records with matching hash can mark a clause reviewed;
  - review packet currently shows 190 pending targets, 0 approved, 0 rejected,
    0 reviewed — all clauses remain draft.
- **Extraction batches from public-domain 《紫微斗數全書》** (`docs/kb/clauses/quanshu.yaml`):

| Batch | Scope | Clauses | Target |
|---|---|---:|---:|
| 1 | 諸星問答論 / 四化 / 輔佐煞曜 | 57 | 40–80 |
| 2 | 十二宮 (命宮 + 兄弟至父母) | 56 | 30–60 |
| 3 | 大限 / 二限 / 流年 / 太歲 chapters | 27 | 25–50 |
| 4 | 星垣論 / 斗數準繩 / 發微論 / 賦文 | 50 | 30–60 |
| **Total** | **66/89 sections** | **190** | — |

- All 190 clauses are `review_status: draft` and
  `semantic_review.status: needs_review`; `reviewer_type: agent`.
- 38 clauses have executable `condition_expr`; 27 link to existing draft QUANSHU
  assertions; 0 orphan links; 36 sections currently have no clause (recorded as gaps
  in `docs/kb/clauses/coverage.json`, not as absence of classical relevance).
- Every clause preserves Wikisource `source_url`, `source_revision`, exact quote and
  line/claim anchor; caveats flag mixed-script/archaic wording and draft status.
- **Documentation / prompt**:
  - updated `README.md`, `docs/kb/README.md`, `docs/kb/clauses/README.md`,
    `docs/TOOL_CONTRACT.md`, `docs/SPEC.md`, `docs/AGENT_ONBOARDING.md`,
    `docs/PUBLIC_PREVIEW_CHECKLIST.md`,
    `.opencode/skills/ziwei-reasoning-workbench/SKILL.md` and `scripts/kb/llm_consult.py`
    (plus optional clause citation recognition in `scripts/kb/citecheck.py`).
- **Tests**: `tests/test_classical_clauses.py` covers dataset/batches/draft status,
  fabricated-quote rejection, bad claim/section/line/condition/link rejection,
  duplicate IDs, reviewed-without-record/agent-reviewer rejection, rejected-link rule,
  hash-bound human/owner review acceptance, filters/pagination/get/citations/condition
  hints, index rebuild determinism, coverage/review packet and orphan diagnostics.

## Verification

| Command | Result |
|---|---|
| `python3 -m scripts.check full` | PASS — rules/index/clauses/agent tools/practice validators + full unittest (14 tests, ~24s) |
| `python3 -m scripts.kb.clauses validate` | PASS (`classical clauses valid`) |
| `python3 -m scripts.kb.index validate` | PASS (`knowledge index valid`) |
| `openspec validate add-classical-clause-decomposition-index --strict` | PASS |

## Clean-room / rights boundary

- Source remains the public-domain 《紫微斗數全書》 transcription from
  `zh.wikisource.org` (Wikisource attribution/revision IDs preserved; verify
  edition/jurisdiction/licence before public release; no modern annotated/translated
  editions imported).
- No third-party copyrighted books, modern commentary, real personal case data or
  session logs added. No public release/deployment.
- All clauses are project-agent draft analysis, not human/expert reviewed, not
  verified truth and not prediction; no fixed-destiny/accuracy/learned-weight claims.
- Do not bulk-convert claims into rules; rule compilation from reviewed clauses is
  deferred.

## Owner review checklist (open)

1. Review `docs/kb/clauses/README.md` schema and review workflow.
2. Sample-check quote fidelity/line anchors across batches (especially mixed
   traditional/simplified V2/V3 text and sentence splitting).
3. Review `condition_expr` on the 38 structured clauses and caveats/archaic wording.
4. Decide whether to approve sample clauses via hash-bound review records
   (`docs/kb/reviews/clause-packet.json`) and whether coverage gaps (36 sections)
   should be expanded.
5. Review public-domain licence/edition attribution before any public preview.
6. Decide follow-ups: compiled rules from reviewed clauses, temporal rule base,
   human/expert semantic audit, other public-domain texts (after licence/edition
   verification), hosted/public deployment.
