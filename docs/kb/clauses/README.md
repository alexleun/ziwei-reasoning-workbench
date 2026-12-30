# 古籍條文分解層

本目錄是建立於來源 claim 之上的草稿條文層，不會取代 `sources/`、`claims/`、`entries/`、`assertions/` 或 `rules/`。

條文將公開領域古籍的句子或短段落拆分為結構化欄位，同時保留原文引文、claim 識別碼與行號範圍。原文是主要證據；條文的條件、結果、注意事項等欄位屬於草稿分析，未完成審核前不得視為專家結論。

## 檔案配置

- `manifest.yaml`：條文檔案清單（目前為 `quanshu.yaml`）。
- `quanshu.yaml`：239 條草稿條文，來自公開領域《紫微斗數全書》（Wikisource 卷一至卷三），覆蓋全部 89 章；全部為 `review_status: draft` 與 `semantic_review.status: needs_review`。
- `coverage.json`：覆蓋統計，包含各章節 claim 與條文數量、條件表達式、連結、孤立連結與未覆蓋章節。
- `docs/kb/reviews/clause-packet.json` 與 `clause-summary.json`：審核工具輸出，可使用 `python3 -m scripts.kb.clauses packet` 產生。
- `scripts/kb/clauses.py`：載入、驗證、輸出、覆蓋統計與審核包命令列工具。
- 索引：SQLite 包含 `clauses`、`clause_claims`、`clause_assertions` 與 `clause_rules` 資料表。

## 條文欄位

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
condition_text: 原文條件語句（保留原文；非條件句標明為原文泛論）
condition_expr: # 可選的可執行條件樹
  all:
    - fact: palace.{palace}.main_stars
      op: contains
      value: 紫微
outcome_text: 原文結論或範圍；不可將轉述當作引文
outcome_tags: [classical_quanshu, batch1_star_qa, conditional, mixed]
modality: 原則
polarity: mixed
caveats:
  - 公開領域古籍原文轉錄；混合繁簡、異體字及版本差異，須核對版本與上下文。
  - 原文含古代說法、性別刻板或宿命式用語，僅作歷史文本研究與條件檢索，不視為現代事實或固定斷語。
notes: 專案草稿抽取；原文引文精確；語意審核待完成。
review_status: draft
semantic_review:
  status: needs_review
  note: 專案草稿；語意審核待完成。
  reviewer_type: agent
assertion_ids: []
rule_ids: []
review_record_id: null
```

## 設計規則

1. **原文精確性**：`quote` 必須是對應 claim 的原文子字串（忽略空白差異）；行號範圍必須與 claim 相符。虛構內容或行號不符會被拒絕且不進入索引。
2. **來源可追溯**：`source_url` 必須是有效的 http(s) 網址，且存在於來源中繼資料的頁面與修訂版本中；《紫微斗數全書》各卷修訂版本會比對對應卷別。
3. **受控詞彙**：星曜、宮位、四化與時間層使用既定詞彙；`condition_expr` 可選，若提供則必須通過條件驗證與已知欄位前綴檢查。
4. **原文與分析分離**：`quote` 是來源文字；`condition_text`、`outcome_text`、`notes` 與 `caveats` 是草稿分析，除非與引文相同，不得稱為原文。
5. **預設草稿**：新條文以 `draft` 與 `needs_review` 開始。
6. **拒絕條文**：`rejected` 條文不得在 `assertion_ids` 或 `rule_ids` 中作為正面支持連結。
7. **禁止欄位與聲明**：`accuracy`、`hit_rate`、`destiny`、`fixed_destiny`、`exact_prediction`、`prediction_accuracy`、`learned_weights` 及相關聲明會被拒絕。
8. **公開領域來源標示**：《紫微斗數全書》保留 Wikisource 網址、修訂版本、授權資訊與注意事項；不匯入現代註解或翻譯版本。
9. **缺口關閉與品質**：條文覆蓋以章節缺口為驅動，不盲目把全部 claim 轉成條文；每個有來源 claim 的公開領域章節至少有一條錨定條文，並保留原文、主體、注意事項與草稿狀態。新增或擴充條文不得虛構引文、行號、條件或規則連結。
10. **保守條件編寫**：只有原文條件清楚且符合既有 fact schema 時才建立 `condition_expr`；語意模糊、韻文、類比或依賴未追蹤語境者保持 `condition_expr: null`，以 `condition_text` 與 caveats 記錄。條文可連結既有 assertion／rule ID，但不得為降低未連結數量而捏造或錯連；新連結須通過 orphan 檢查。

## 驗證指令

```bash
python3 -m scripts.kb.clauses validate
python3 -m scripts.kb.clauses coverage
python3 -m scripts.kb.clauses coverage --write --output docs/kb/clauses/coverage.json
python3 -m scripts.kb.clauses packet
python3 -m scripts.kb.index build
```

## 審核流程

1. 抽取或提出條文，保留精確原文，維持 `draft` 與 `needs_review`。
2. 執行 `clauses validate`，修正引文、行號、欄位、條件與連結錯誤。
3. 重建索引後，條文會以草稿狀態進入檢索。
4. 完成審核後，於 `docs/kb/reviews/records/` 記錄符合內容雜湊的審核紀錄：

```yaml
schema_version: 1
review_id: REV-CL-0001
reviewer: "審核者"
reviewer_type: owner
reviewed_at: "2026-12-26"
decision: approved
targets:
  - kind: clause
    id: CL-QUANSHU-V1-010-01
    content_hash: "<clause_core 的 sha256>"
notes: "引文、行號、條件與注意事項已檢查。"
checks:
  - 已驗證原文子字串
  - 已驗證行號範圍
  - 已檢查主體與條件
```

5. 只有符合內容雜湊的核准審核紀錄，才可將條文設為 `review_status: reviewed`、`semantic_review.status: accepted` 並填寫對應 `review_record_id`。`reviewer_type: agent` 的紀錄僅供備註，不可將條文標記為已審核。維護者亦可使用 `python3 -m scripts.kb.review_workflow queue --kind clause` 檢視待審條文，並以 `decide` 建立 append-only 審核紀錄。
6. 拒絕的審核紀錄或條文維持拒絕狀態，不得作為正面支持。
7. 條文核心內容變更後，舊雜湊即失效，須重新審核。

## 目前覆蓋範圍

- 第一批（諸星問答論、四化、輔佐煞曜）：57 條。
- 第二批（十二宮）：56 條。
- 第三批（大限、二限、流年、太歲）：27 條。
- 第四批（星垣論、斗數準繩、發微論、賦文）：50 條。
- 第五批（補齊未覆蓋章節：序文、富貴貧賤格局、十二宮得地失陷、安星法、談星要論、小兒、限運與諸星同垣等）：49 條。
- 合計：239 條，覆蓋全部 89 個章節（`uncovered_section_count=0`、`section_coverage_ratio=1.0`）；134 條具可執行條件表達式；27 條連結至草稿 assertion、149 條連結至 refined rule（合計 153 條至少有一項有效連結）；全部維持草稿與待審狀態。

134 條可執行條文會編譯為 `docs/kb/rules/inference/classical_rules.yaml`；連同 `assertion_rules.yaml`、`method_rules.yaml`（156）、`quanshu_claim_rules.yaml`（1,768）與 `quanshu_refined_rules.yaml`（1,216），規則集合計 4,066 條草稿規則。`coverage.json` 另提供 `by_work`／`by_section`、`uncovered_section_count`、`section_coverage_ratio`、condition／link 計數與 orphan 診斷；未覆蓋章節屬於整理缺口，不代表該章節無關。

### 覆蓋缺口檢查流程

1. 執行 `python3 -m scripts.kb.clauses coverage` 查看 `sections_without_clauses` 與各 work 的 `uncovered_sections`。
2. 只從有來源 claim 的公開領域章節抽取條文；保留精確原文與行號，維持 `draft`／`needs_review`。
3. 原文條件清楚時才考慮 `condition_expr`；否則以 `condition_text` 與 caveats 保留語意與限制。
4. 只在同一來源句與語意相符時連結既有 assertion／rule ID；執行 `python3 -m scripts.kb.clauses validate` 確認無 orphan。
5. 更新 `coverage.json` 與 review packet，重建索引，並執行 `python3 -m scripts.check fast`（或公開版等效檢查）。

## 檢索與取得

```bash
python3 -m scripts.kb.agent_tools knowledge.search --input-json '{
  "kind": "clause", "work": "QUANSHU", "star": "紫微", "palace": "命宮",
  "layer": "natal", "modality": "主", "polarity": "positive", "limit": 5
}'

python3 -m scripts.kb.agent_tools knowledge.get --input-json '{
  "kind": "clause", "id": "CL-QUANSHU-V1-010-01"
}'
```

條文檢索支援 `work`、`section_id`、`star`、`palace`、`sihua`、`layer`、`layer_scope`、`modality`、`polarity`、`review_status`、`claim_id`、`assertion_id`、`rule_id`、`clause_id`、文字查詢，以及可選的 `chart` 或 `chart_file` 條件提示。`star` 篩選以條文 `subject.stars` 為主，避免整段父 claim 提及他星時誤配；查詢格名（如 `石中隱玉`）會提供 `pattern_alias` 展開提示與建議查詢種類。`matched` 僅代表結構條件成立，不代表語意支持。條文引用使用 `[clause_id]`。

## 限制

- 不會將全部 2,085 條 claim 大量轉為條文，僅分解選定的高價值條文。所有條文均為草稿，不是已驗證事實或專家審核內容。
- 原文可能包含古代說法、性別刻板或宿命式語言，注意事項已保留；不得作為固定預測或現代專業建議。
- 公開領域狀態依 Wikisource 頁面標示；匯入前仍應確認版本、司法管轄區與來源標示要求。
