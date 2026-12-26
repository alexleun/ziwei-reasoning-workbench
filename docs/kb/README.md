# 知識庫（KB）— Clean Schema 與 BYO 來源匯入

本目錄是 **紫微斗數 Agent Skill + Clean-room KB 平台** 的知識庫層，包含 clean schema、project-authored draft baseline、公有領域《紫微斗數全書》匯入、原創 `METHOD` 筆記、clause／rules、synthetic demo cases 及 BYO source import 流程。

**本 repo 唔會 bundle 完整 corpus。** Clone 本 repo 不包含舊 private Project 2.2 或王亭之版權 corpus；用戶需依法提供自己擁有權利的來源，並用 `scripts.kb.import_source` 匯入（見 `docs/AGENT_ONBOARDING.md`）。本 repo 不含第三方版權 source texts、verbatim／derived passages。

## 目錄結構

- `section_tree.yaml` — works 及 section nodes。
- `claims/` — line-based source claims（demo、baseline、studynotes、combos、sihua、playbook、quanshu、method）。
- `knowledge/` — curated entries（`manifest.yaml`、`entries/*.yaml`）及 assertions（`assertions/manifest.yaml`、`assertions/entries/*.yaml`）及 generated summaries。
- `clauses/` — classical clause layer（`manifest.yaml`、`quanshu.yaml`、`coverage.json`、`README.md`）：exact quote + claim／line anchors + subject／condition／outcome／caveats／review fields；全部 draft／needs_review（190 clauses；134 條有 executable `condition_expr`）。
- `rules/anshing/` — 傳統安星計算參數（clean-room structured parameters）。
- `rules/inference/` — clean-room draft 規則集：
  - 27 seed rules（`rules.yaml`）
  - 134 classical clause-derived rules（`classical_rules.yaml`）
  - 156 METHOD procedure rules（`method_rules.yaml`；含 18 條易理五行底層原則、40 條高解析度時層規則及 25 條原創中州派方法啟發規則）
  - 765 assertion-derived concrete／palace-expanded rules（`assertion_rules.yaml`）
  - 1,768 QUANSHU broad claim-level rules（`quanshu_claim_rules.yaml`；每條附 `conclusion.disambiguation` ambiguity metadata、`inference_eligibility` 及 `background_only`）
  - 1,216 QUANSHU refined semantic sentence rules（`quanshu_refined_rules.yaml`）
  - source metadata（`sources.yaml`）
  - `audit_report.json` — `scripts.kb.rule_audit` 產生的 deterministic overlap／modality tension／broad→refined coverage audit；`validate` 亦回報 `rule_audit` summary
- `reviews/` — review records（目前 clause review packet 全部 pending；冇 human expert reviewed records）。
- `cases/ordinary/` — synthetic demo cases；不含真人／scraped personal data。
- `index/` — generated SQLite index 及 `summary.json`（用 `scripts.kb.index` 重建）。
- `sources/` — project-authored、公有領域或 properly licensed source files 及 metadata。

## BYO 來源匯入

```bash
python3 -m scripts.kb.import_source --input-file docs/kb/import.example.json
```

Importer 要求 `rights_confirmed: true` 及非空 `license`；會寫入 source lines、metadata、claims、section tree、entries 及 optional assertions，然後重建 index（`--no-build` 可略過）。Request shape 見 `docs/kb/import.example.json`。

手動新增內容要沿用同一 schema：source 放 `docs/kb/sources/`、claims 放 `docs/kb/claims/`、entries 放 `docs/kb/knowledge/entries/`、assertions 放 `docs/kb/knowledge/assertions/entries/`；只有真正完成 review 後才可加入 `docs/kb/reviews/records/`。

不可在未經許可下 commit 版權書籍、全文轉錄、verbatim passages 或 derived corpora；不可移除第三方來源的版權聲明／attribution；review status 要誠實（`draft` vs human-reviewed）。

## 目前已包含的 clean-room KB

- `BASELINE`（`docs/kb/baseline_import.json`）：12 宮 overview、14 主星、6 個推理概念、26 assertions + 26 rules；全部 project-authored draft。
- `STUDYNOTES`（`docs/kb/study_notes_import.json`）：57 entries（12 宮細節、14 主星、14 輔佐煞曜、4 四化、7 layer／pan、6 method）+ 18 assertions。
- `COMBOS`（`docs/kb/combos_import.json`）：168 palace × main-star combo entries + assertions，generic conditional wording。
- `SIHUA_HINTS`（`docs/kb/sihua_hints_import.json`）：48 transformation × palace hints + assertions。
- `PLAYBOOK`（`docs/kb/playbook_import.json`）：8 practical checklists + 5 assertions；layer_scope 已對齊 condition layers。
- `QUANSHU`（`docs/kb/quanshu_import.json`）：公有領域《紫微斗數全書》卷一至卷三（zh.wikisource.org）— 89 sections／2,085 lines／459 chunked entries／27 star-palace assertions；mixed traditional／simplified source；全部 draft；source URLs／revisions／license 保留在 `docs/kb/sources/QUANSHU.meta.yaml`。
- `clauses`（`docs/kb/clauses/quanshu.yaml`）：190 project-agent draft clauses across 66 sections；134 executable `condition_expr`；27 條 linked to draft QUANSHU assertions；全部 `draft` + `semantic_review: needs_review`；review packet 在 `docs/kb/reviews/clause-packet.json`。
- `METHOD`（`docs/kb/method_import.json`）：156 project-authored 原創 method notes／entries／assertions，覆蓋 **18 條易變／氣理／五行／代數統計／星象為型而上底層原則**、**40 條流月／流日／流時高解析度規則及大限／流年觸發**、全盤觀察、時間層、12 宮 matrices、盤別、推理邊界及 **25 條中州派方法啟發的原創星曜組合／方法規則（自己文字，非複製）**；全部 draft；no third-party text。
- derived rules：`classical_rules.yaml`（134）、`method_rules.yaml`（156）、`assertion_rules.yaml`（765）、`quanshu_claim_rules.yaml`（1,768 broad claim-level，附 ambiguity metadata）、`quanshu_refined_rules.yaml`（1,216 refined relation-aware sentence rules）；合共 **4,066 draft rules**。
- 另加 5 個 synthetic demo cases 及 demo `KN-DEMO-001`／`DEMO-AS-001`／`DEMO-RULE-001`。

## 目前 counts 與限制

目前 clean-room 總計：**929 entries／2,555 claims／449 assertions／4,066 rules／190 clauses**。

所有 baseline／study／method entries、assertions、clauses 及 rules 都是 `review_status: draft`，**未經 human-expert reviewed（本專案不設 human-expert review）**；project-authored 內容是 generic structural summary；`QUANSHU` 保留公有領域古籍及 Wikisource attribution／revisions，仍未做人手 semantic curation。`QUANSHU` broad rules 的 high-ambiguity 級別為 `background_only`，需在 `evidence.validate` 加 explicit acknowledgement；`audit_report.json` 記錄 duplicate condition groups、modality tension 及 broad→refined overlap，只作 structural audit，不是 semantic review。Clause decomposition 是 additive draft layer：exact quotes 是 source text，condition／outcome／caveats 是 derived draft fields；`reviewed` clauses 需要 approved hash-bound human/owner review record，不能由 `reviewer_type: agent` 自批。

所有古籍古說／性別刻板／宿命式字句只作歷史文本研究，不是現代事實、專業建議或固定預測；公開發佈前仍需確認版本、司法管轄區及 license／attribution；不可匯入現代 annotated／translated editions 或王亭之原文而無合法權利。

## Demo corpus

`KN-DEMO-001`、`DEMO-CLAIM-001`、`DEMO-AS-001`、`DEMO-RULE-001`、`ORD-WEB-001` 是 synthetic project-authored examples，只作 tests／schema illustration；不是真人、不是 verified truth、不是 prediction labels，也不是 expert-reviewed source curation。
