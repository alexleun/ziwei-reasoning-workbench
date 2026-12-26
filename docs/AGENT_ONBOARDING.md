# Agent Onboarding — 本 repo 唔會 bundle 完整 corpus

**本 repo 並唔包含完整紫微斗數知識庫。**

目前已包含：

- deterministic 排盤引擎、Agent tools、session transcript 及 evidence validation；
- project-authored **draft baseline**（12 宮、14 主星、推理概念）；
- 公有領域《紫微斗數全書》匯入（89 sections／2,085 claims／190 draft clauses）；
- 原創 `METHOD` 筆記（156 entries／assertions，含 18 條易理五行底層原則、40 條高解析度時層規則及 25 條中州派方法啟發規則）；
- 多層 draft rules（clause、refined、assertion、broad claim，broad rules 附 `disambiguation` ambiguity metadata）；
- synthetic demo cases 及 clean KB schema；
- BYO source importer。

Clone 之後，**你必須提供自己有權使用的來源資料**（公有領域、自己原創或已獲合法授權）。你的 AI Agent 應先完成以下 onboarding／import 流程，並如實告知用戶缺少甚麼；不可假裝 bundled baseline 係完整 expert corpus。

## 用戶的 Agent 應怎樣做

1. **先檢查 corpus 覆蓋**
   - 執行 `python3 -m scripts.kb.agent_tools validate`，查看 counts、coverage 及 review status。
   - 用 `knowledge.search` 查數個用戶主題的 queries。
   - 如果只有 `BASELINE`／`DEMO` 等少量資料，清楚告知用戶：**沒有完整 corpus，baseline／demo 只係 generic draft**。
2. **要求用戶提供合法來源**
   - 要求用戶提供自己有權使用的筆記、公有領域文字或授權資料，並附 license／attribution 資料。
   - 不可在未經許可下 scrape 或匯入版權書籍／轉錄本。
   - 不可移除來源版權聲明或 attribution。
3. **用 BYO importer 轉換及匯入**
   - 按 `docs/kb/import.example.json` 準備 JSON request。
   - 必須有 `rights_confirmed: true`、非空 `license`、`work_id`、sections、entries 及有效 spans；可選 assertions。
   - 執行：
     ```bash
     python3 -m scripts.kb.import_source --input-file your_source.json
     ```
   - 重建／驗證：
     ```bash
     python3 -m scripts.kb.index build
     python3 -m scripts.kb.agent_tools validate
     ```
4. **保持 provenance 誠實**
   - 新 entries 預設 `review_status: draft`。
   - 沒有真正 review record／人類 review 前，不可標 `reviewed`。
   - 匯入來源檔及 metadata 放於 `docs/kb/sources/`。
5. **每次推斷都交代限制**
   - 只引用 index 內存在的 imported／baseline IDs。
   - 如 coverage 稀疏（尤其 temporal layers），明講係來源覆蓋缺口，不是該層無效。
   - 只輸出條件性方向、條件、時間窗口、反證與 unknowns；不可固定宿命、聲稱 accuracy 或提供專業建議。
   - 本專案底層原則係中國易變、氣理、五行、星象為型而上與代數統計模型（見 `docs/FOUNDATIONS.md`）；不是科學、不是宿命論，也不設人類專家審核。引用 broad rule 前先看 `disambiguation`；高 ambiguity 要有原文與 refined／assertion／METHOD 規則支持。
6. **全流程 audit**
   - 透過 `session.call` 執行 discovery tools；如用 session，先 `evidence.validate`，再以 `validated_output_ref` 記錄 `final_analysis`；用 `session.verify`／`session.replay` 檢查。
   - 如必須在 session 外直接呼叫 discovery tools，於 `session.record` `event_type="note"` 的 `external_tool_calls` 誠實申報。

## 建議給用戶 Agent 的提示

> 閱讀 `docs/AGENT_ONBOARDING.md` 及 `docs/kb/README.md`。檢查本地 KB 是否有 baseline/demo 以外的真實 corpus。如冇，明確告訴我缺少甚麼，要求我提供有權使用的來源。我確認權利後，用 `scripts.kb.import_source`（`rights_confirmed` + `license`）匯入，重建 index、驗證 counts，然後才用有 citation 的 KB 內容回答。所有 outputs 保持條件性，列 coverage gaps，不可捏造 citation 或複製版權文字。

## 不可做的事

- 宣稱 repo 包含舊 private Project 2.2 corpus；本 repo 沒有。
- 用模型記憶發明 knowledge entries 並標成 reviewed。
- 上傳／commit 真實出生資料或個人事件。
- 將 baseline／demo 或 draft rules 講成 expert-validated。

## 可選 classical clause decomposition

匯入合法來源後，可按 `docs/kb/clauses/README.md` 在 `docs/kb/clauses/` 加入 additive draft clause layer，保留 exact quote 及 claim／line anchors。用 `python3 -m scripts.kb.clauses validate` 驗證、`python3 -m scripts.kb.index build` 重建；除非有 hash-bound human/owner review record，否則保持 `draft`／`needs_review`。不可將來源批量轉成 rules，或宣稱 expert review／accuracy。
