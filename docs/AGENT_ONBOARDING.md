# Agent 使用與來源匯入指引

本專案未包含完整命理知識庫。已提供的內容包括：

- 確定性排盤工具、Agent 工具、工作階段記錄與輸出驗證；
- 原創且標示為草稿的基礎資料（十二宮、十四主星與推理概念）；
- 公開領域《紫微斗數全書》匯入內容（89 個章節、2,085 條來源主張、239 條草稿條文）；
- 原創方法筆記（156 筆條目與斷言，包含 18 條易理五行底層原則、40 條高解析度時間層規則與 25 條原創星曜組合方法）；
- 多層草稿規則（條文、精煉、斷言與廣泛規則）；
- 示例案例、知識庫結構與來源匯入工具。

取得本專案後，您必須提供自己有權使用的來源資料（公開領域、自行原創或已取得合法授權）。Agent 應先完成下列檢查與匯入流程，並如實告知使用者目前缺少的內容。

## Agent 應執行的流程

### 1. 檢查知識庫覆蓋

- 執行 `python3 -m scripts.kb.agent_tools validate`，查看數量、覆蓋情形與審核狀態。
- 使用 `knowledge.search` 查詢數個與使用者問題相關的主題。
- 若只有少量基礎資料或示例資料，應明確告知使用者目前知識庫不足；不得將草稿資料描述為完整或經專家審核的內容。

### 2. 要求使用者提供合法來源

- 請使用者提供有權使用的筆記、公開領域文字或已授權資料，並附上授權與來源資訊。
- 不得在未經許可的情況下擷取或匯入版權書籍或轉錄內容。
- 不得移除來源的版權聲明或來源標示。

### 3. 使用來源匯入工具

- 依 `docs/kb/import.example.json` 準備 JSON 請求。
- 必須包含 `rights_confirmed: true`、非空 `license`、`work_id`、章節、條目與有效行號範圍；可選 assertions 與 clauses。
- 若匯入公有領域作品，請加上 `public_domain: true`、`public_domain_basis`、`source_url`（或 `source_reference`）、`source_edition`（或 `source_revision`）、`attribution` 與 `retrieved_at`；匯入工具會在寫入前驗證完整 provenance。
- 可選 `clauses` 條目須使用章節相對的單行 `line_start`/`line_end`、精確 `quote` 與合法 subject/condition 欄位；匯入後維持 `draft`／`needs_review`，不可藉匯入取得審核狀態。
- 執行：

```bash
python3 -m scripts.kb.import_source --input-file your_source.json
python3 -m scripts.kb.index build
python3 -m scripts.kb.agent_tools validate
```

### 4. 保持來源標示誠實

- 新條目預設為 `review_status: draft`。
- 在完成真正審核前，不得標記為 `reviewed`。
- 來源檔案與中繼資料應放置於 `docs/kb/sources/`。

### 5. 每次推理都交代限制

- 僅引用索引中存在的條目、來源主張、規則與條文識別碼。
- 若時間層或主題覆蓋不足，應明確說明這是來源缺口，不代表該層或該主題無效。
- 僅輸出條件性方向、條件、時間窗口、反證與未知；不得提供固定宿命、準確率或專業建議。
- 本專案以中國易變、氣理、五行與「星象為型而上」為底層原則（見 `docs/FOUNDATIONS.md`），不是科學、不是宿命論，也不設人類專家審核。
- 引用 broad rule 前應先查看 `disambiguation`；高歧義規則屬 `background_only`，須核對原文並優先採用 refined、assertion 或 METHOD 規則。

### 6. 完整記錄與驗證

- 建議透過 `session.call` 執行探索工具。
- 使用工作階段時，先執行 `evidence.validate`，再以 `validated_output_ref` 記錄 `final_analysis`，並以 `session.verify` 與 `session.replay` 檢查完整性與重現性。
- 如在 session 外直接呼叫探索工具，應於 `session.record` 的 `event_type="note"` 中，以 `external_tool_calls` 如實申報。

## 建議提供給 Agent 的提示

> 請閱讀 `docs/AGENT_ONBOARDING.md` 與 `docs/kb/README.md`，檢查本地知識庫是否只有基礎或示例資料。若內容不足，請明確告訴我缺少什麼，並要求我提供有權使用的來源。我確認權利後，使用 `scripts.kb.import_source` 匯入，重建索引並驗證數量，再以具備引用來源的知識庫內容回答。所有輸出均須保持條件性、列明覆蓋缺口，不得捏造引用或複製版權文字。

## 不得執行的事項

- 宣稱本專案包含完整或經專家審核的命理知識庫。
- 使用模型記憶發明知識條目並標記為已審核。
- 上傳或提交真實出生資料、個人事件或工作階段記錄。
- 將基礎資料、示例資料或草稿規則描述為專家驗證內容。

## 條文分解層

匯入合法來源後，可依 `docs/kb/clauses/README.md` 在 `docs/kb/clauses/` 加入草稿條文層，保留原文引文、claim 與行號範圍。使用 `python3 -m scripts.kb.clauses validate` 驗證，並以 `python3 -m scripts.kb.index build` 重建索引；除非有符合內容雜湊的審核紀錄，否則維持 `draft` 與 `needs_review`。不得將來源大量轉為規則，也不得宣稱專家審核或準確率。
