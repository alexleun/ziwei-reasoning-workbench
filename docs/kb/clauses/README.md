# Classical Clause Decomposition Layer（古籍條文分解層）

本目錄是 additive **draft clause layer**，建基於既有 source claims 之上；不會取代 `sources/`、`claims/`、`entries/`、`assertions/` 或 `rules/`。

Clause 是將公有領域古籍的一句／短段落拆成 structured fields，同時保留 exact source quote、claim ID 及 line anchors。原文是主要證據；clause fields 是 derived draft analysis，未經 review 前不可當成 expert truth。

## Layout

- `manifest.yaml` — clause files registry（目前 `quanshu.yaml`）。
- `quanshu.yaml` — 190 project-agent draft clauses，來自公有領域《紫微斗數全書》（Wikisource 卷一至卷三）；全部 `review_status: draft`、`semantic_review.status: needs_review`。
- `coverage.json` — generated coverage summary（claims／section、clause draft／reviewed counts、condition_expr、links、orphan diagnostics、uncovered sections）。
- `docs/kb/reviews/clause-packet.json` + `clause-summary.json` — owner／human review packet（`python3 -m scripts.kb.clauses packet` 產生）。
- `scripts/kb/clauses.py` — loader／validator／serializer／coverage／packet CLI。
- Index：SQLite 新增 `clauses`、`clause_claims`、`clause_assertions`、`clause_rules`（index schema v3）。

## Clause schema（v1）

必填欄位（YAML 欄位名保留英文）：

```yaml
clause_id: CL-QUANSHU-V1-010-01
work: QUANSHU
section_id: V1-010
claim_id: QUANSHU-V1-010-0008
quote: |-
  如落疾厄、兄弟、奴僕、相貌、四陷宮，主人勞碌作事無成，雖得助亦不為福。
line_start: 183
line_end: 183
source_url: https://zh.wikisource.org/wiki/紫微斗數全書/卷一
source_revision: "13706661"
subject:
  stars: [紫微]
  palaces: [交友宮, 疾厄宮, 兄弟宮]
  sihua: []
  layer_scope: [natal]
condition_text: 原文條件語句（保留原文；非條件句要標明「原文泛論」）
condition_expr: # optional executable tree，沿用 inference fact schema
  all:
    - fact: palace.{palace}.main_stars
      op: contains
      value: 紫微
outcome_text: 原文結論／範圍；不可把 paraphrase 當 quote
outcome_tags: [classical_quanshu, batch1_star_qa, conditional, mixed]
modality: 原則
polarity: mixed # positive|negative|neutral|caveat|mixed
caveats:
  - 公有領域古籍原文轉錄；混合繁簡、異體字及版本差異，須核對版本與上下文。
  - 原文含古說、性別刻板或宿命式用語；只作歷史文本研究與條件檢索，不當現代事實或固定斷語。
notes: Project-agent draft extraction；quote exact；semantic review pending。
review_status: draft # draft|needs_review|reviewed|rejected
semantic_review:
  status: needs_review # accepted|rejected|needs_review
  note: Project-agent draft；human/owner semantic review pending。
  reviewer_type: agent # agent|human|owner
assertion_ids: []
rule_ids: []
review_record_id: null
```

## 設計規則

1. **Exact quote fidelity**：`quote` 必須是 referenced claim `raw_text` 的 exact substring（whitespace-normalized）；line anchors 必須等於 claim line range。虛構／anchor 不符會被拒絕及不 index。
2. **No fabricated provenance**：`source_url` 必須是有效 http(s) URL，且在 source metadata pages／revisions 內；QUANSHU volume revision mapping（V1→卷一、V2→卷二、V3→卷三）會檢查。
3. **Subjects controlled**：stars／palaces／sihua／layer values 用既有 canonical vocabulary；`condition_expr` optional，但如有就必須通過 `validate_condition` 及 known fact prefixes。
4. **Quote vs analysis 分離**：`quote` 是 source text；`condition_text`、`outcome_text`、`notes`、`caveats` 是 derived draft analysis；除非等於 quote，不可講成原文。
5. **Draft by default**：新 clause 由 `draft`／`needs_review` 開始。
6. **Rejected clauses** 不可在 `assertion_ids`／`rule_ids` 作 positive support link。
7. **禁止 fields／claims**：`accuracy`、`hit_rate`、`destiny`、`fixed_destiny`、`exact_prediction`、`prediction_accuracy`、`learned_weights` 及 accuracy／fixed-destiny claim terms 會被拒絕。
8. **Public-domain attribution**：QUANSHU 保留 Wikisource URLs、revision IDs、license metadata 及 caveat；不匯入現代 annotated／translated editions；混合繁簡及古說／性別刻板／宿命字句只作歷史文本。

## 驗證指令

```bash
python3 -m scripts.kb.clauses validate
python3 -m scripts.kb.clauses coverage
python3 -m scripts.kb.clauses coverage --write --output docs/kb/clauses/coverage.json
python3 -m scripts.kb.clauses packet
python3 -m scripts.kb.index build
```

`python3 -m scripts.check full` 包含 clause validation、index validation 及 focused clause tests。

## Review workflow（hash-bound）

1. 抽取／propose clauses，保留 exact quotes；保持 `draft` + `needs_review`。
2. 跑 `clauses validate` 修正 quote／anchor／schema／condition／link errors。
3. 重建 index；clauses 立即以 draft 身份可搜尋。
4. owner／human 審核後在 `docs/kb/reviews/records/` 記錄 hash-bound review record：

```yaml
schema_version: 1
review_id: REV-CL-0001
reviewer: "Owner name"
reviewer_type: owner # agent|human|owner；clause reviewed 需要 human/owner
reviewed_at: "2026-12-26"
decision: approved # approved|rejected
targets:
  - kind: clause
    id: CL-QUANSHU-V1-010-01
    content_hash: "<sha256 of clause_core, see clauses.py clause_content_hash>"
notes: "Quote、anchors、conditions、caveats 已檢查。"
checks:
  - quote exact substring verified
  - line anchors verified
  - subject/condition reviewed
```

5. 只有 approved matching-hash review record 才可將 clause 改為 `review_status: reviewed`、`semantic_review.status: accepted` 及 matching `review_record_id`。`reviewer_type: agent` 的可作 review note，但**不可**標 clause reviewed。
6. rejected record／rejected clause 保持 `review_status: rejected`，不可作 positive support。
7. 任何 clause core content 改動會令舊 hash 失效，需重新 review。

## 目前 extraction batches（QUANSHU，全部 draft）

- Batch 1 諸星問答論／四化／輔佐煞曜：**57** clauses（target 40–80）。
- Batch 2 十二宮：**56** clauses（target 30–60）。
- Batch 3 大限／二限／流年／太歲：**27** clauses（target 25–50）。
- Batch 4 星垣論／斗數準繩／發微論／賦文：**50** clauses（target 30–60）。
- Total：**190** clauses across **66/89** sections；**134** 有 executable `condition_expr`（主／輔星、宮位、temporal layer context）；**27** 條 link 到現有 draft QUANSHU assertions；全部仍 `draft`／`needs_review`。134 條 executable clauses 會編譯成 `docs/kb/rules/inference/classical_rules.yaml`；連同 `assertion_rules.yaml`、`method_rules.yaml`（156）、`quanshu_claim_rules.yaml`（1,768，附 ambiguity metadata）及 `quanshu_refined_rules.yaml`（1,216），ruleset 合共 **4,066 draft rules**。Coverage gaps 見 `coverage.json`；未覆蓋 sections 是 curation gaps，不是古典內容無關。

## Search／get 用法

```bash
python3 -m scripts.kb.agent_tools knowledge.search --input-json '{
  "kind": "clause", "work": "QUANSHU", "star": "紫微", "palace": "命宮",
  "layer": "natal", "modality": "主", "polarity": "positive", "limit": 5
}'
python3 -m scripts.kb.agent_tools knowledge.get --input-json '{
  "kind": "clause", "id": "CL-QUANSHU-V1-010-01"
}'
```

Clause filters 包括 `work`、`section_id`、`star`、`palace`、`sihua`、`layer`／`layer_scope`、`modality`、`polarity`、`review_status`、`claim_id`、`assertion_id`、`rule_id`、`clause_id`、text query 及 optional `chart`／`chart_file` 的 structural `condition_match` hints（`matched`／`unmatched`／`unknown`／`requires_palace`／`out_of_layer_scope`／`not_evaluable`）；`matched` 只係 structural，不是 semantic support。Clause citations 用 `[clause_id]`（只接受現存 clause ID）；`knowledge.get kind="clause"` 回傳 full record、exact source claim passage、source anchor、provenance、linked assertion／rule IDs 及 semantic-review status。

## 限制

- 不會批量將全部 2,085 claims／rules 轉成 clause；只分解選定高價值條文。全部 clauses 是 project-agent draft，不是 human／expert reviewed，也不是 verified truth。
- 原文可能含古說、性別刻板或宿命式語言；caveats 已保留，不可作 fixed predictions 或現代專業建議。
- 公有領域狀態依 Wikisource 頁面標示；公開發佈前仍需確認版本／司法管轄區／attribution；modern annotated／translated／commentary editions 未經許可不可匯入。
