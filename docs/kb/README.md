# 知識庫結構與內容

本目錄是紫微斗數推理平台的知識庫層，包含資料結構、原創基礎資料、公開領域《紫微斗數全書》匯入內容、原創方法筆記、條文分解、規則層、示例案例與來源匯入流程。

本專案未包含完整命理知識庫，也不包含第三方版權原文、逐字摘錄或衍生資料集。使用者可依 [`../AGENT_ONBOARDING.md`](../AGENT_ONBOARDING.md) 匯入自己擁有權利的公開領域、原創或已授權資料。

## 目錄結構

- `section_tree.yaml`：作品與章節樹。
- `claims/`：逐行來源 claim，包含示例、基礎資料、學習筆記、組合、四化、流程清單、公開領域古籍與方法筆記。
- `knowledge/`：整理後的條目與 assertion，含 manifest、條目檔與 assertion 檔。
- `clauses/`：古籍條文分解層，包含 manifest、條文資料、覆蓋統計與說明文件。所有條文均為草稿，保留原文引文、claim 與行號範圍。
- `rules/anshing/`：傳統安星計算所需的結構化參數。
- `rules/inference/`：推論規則集：
  - 27 條基礎規則（`rules.yaml`）
  - 134 條條文規則（`classical_rules.yaml`）
  - 156 條方法規則（`method_rules.yaml`，包含 18 條易理五行原則、40 條高解析度時間層規則、15 條具具體條件之盤別規則與 25 條原創星曜組合方法；其中紫破、武相、武殺、廉府、同梁等組合摘要含具體張力與反證檢查提示）
  - 765 條 assertion 延伸規則（`assertion_rules.yaml`）
  - 1,768 條《紫微斗數全書》broad claim-level 規則（`quanshu_claim_rules.yaml`，含 `disambiguation`、`inference_eligibility` 與 `background_only` 中繼資料）
  - 1,216 條《紫微斗數全書》精煉句規則（`quanshu_refined_rules.yaml`）
  - 來源資訊（`sources.yaml`）
  - 規則稽核報告（`audit_report.json`），由 `scripts.kb.rule_audit` 產生
- `reviews/`：條文審核工具輸出（目前均為待審核狀態，尚無人類專家審核紀錄）。
- `cases/ordinary/`：示例案例，不含真實個人資料。
- `index/`：產生的 SQLite 索引與 `summary.json`，可使用 `python3 -m scripts.kb.index build` 重建。
- `sources/`：原創、公開領域或合法授權的來源檔案與中繼資料。

## 匯入自有來源

```bash
python3 -m scripts.kb.import_source --input-file docs/kb/import.example.json
```

匯入工具要求 `rights_confirmed: true` 與非空 `license`，會寫入來源文字、中繼資料、claim、章節樹、條目與可選 assertion，並重建索引。可使用 `--no-build` 略過索引重建。請求格式請參考 `docs/kb/import.example.json`。

公有領域來源可另外聲明 `public_domain: true` 並提供 `source_url`（或 `source_reference`）、`source_edition` 或 `source_revision`、`attribution`、`retrieved_at` 與 `public_domain_basis`；缺少 public-domain basis、版本/revision 或來源參考會在寫入任何檔案前被拒絕。這些欄位會保存在 `docs/kb/sources/<WORK>.meta.yaml`，方便逐部作品保留版本、來源與標示。

匯入請求亦可加入可選 `clauses` 清單，逐條提供 `clause_id`、`section_id`、`quote`、`line_start`/`line_end`（相對於該章節來源行號，必須是單行）、subject 與 condition/outcome 等欄位；引用文字與行號會先對新匯入 claim 驗證，通過後寫入獨立的 `docs/kb/clauses/<work>.yaml` 並登記到 `docs/kb/clauses/manifest.yaml`。匯入條文只允許 `draft`／`needs_review`，不可藉匯入繞過審核紀錄；任何條文錯誤都會使整份匯入在寫入前失敗。

手動新增內容時，請沿用相同結構：來源放置於 `docs/kb/sources/`、claim 放置於 `docs/kb/claims/`、條目放置於 `docs/kb/knowledge/entries/`、assertion 放置於 `docs/kb/knowledge/assertions/entries/`。只有完成實際審核後，才可加入 `docs/kb/reviews/records/`。

不得在未經許可的情況下提交版權書籍、全文轉錄、逐字摘錄或衍生資料集，也不得移除第三方來源的版權聲明與來源標示。審核狀態必須如實標示。

## 目前收錄內容

- `BASELINE`（`docs/kb/baseline_import.json`）：十二宮概述、十四主星、六項推理概念、26 條 assertion 與 26 條規則，均為原創草稿。
- `STUDYNOTES`（`docs/kb/study_notes_import.json`）：57 筆條目（十二宮細節、十四主星、十四輔佐煞曜、四化、七項時間層與盤別、六項方法）與 18 條 assertion。
- `COMBOS`（`docs/kb/combos_import.json`）：168 筆宮位與主星組合條目及 assertion，使用一般化條件措辭。
- `SIHUA_HINTS`（`docs/kb/sihua_hints_import.json`）：48 筆四化落宮提示與 assertion。
- `PLAYBOOK`（`docs/kb/playbook_import.json`）：8 份實用檢查清單與 5 條 assertion。
- `QUANSHU`（`docs/kb/quanshu_import.json`）：公開領域《紫微斗數全書》卷一至卷三（zh.wikisource.org），包含 89 個章節、2,085 行、459 筆分段條目與 27 條星曜宮位 assertion；來源網址、修訂版本與授權資料保留於 `docs/kb/sources/QUANSHU.meta.yaml`。
- `clauses`（`docs/kb/clauses/quanshu.yaml`）：239 條草稿條文，覆蓋全部 89 個章節；134 條具可執行 `condition_expr`；27 條連結至草稿 assertion、149 條連結至 refined rule（153 條至少有一項有效連結）；全部為草稿並標示待語意審核。
- `METHOD`（`docs/kb/method_import.json`）：156 筆原創方法筆記、條目與 assertion，包含 18 條易變、氣理、五行、代數統計與星象為型原則，40 條流月、流日、流時高解析度規則與大限流年觸發，以及 25 條原創星曜組合方法。盤別對照 assertion 具備具體 `pan.type`、`pan.changed_palace`／`pan.target_branch` 條件，會被 `validate` 計入 `pan_variant.rules_with_specific_condition`。
- 規則檔：`classical_rules.yaml`（134）、`method_rules.yaml`（156）、`assertion_rules.yaml`（765）、`quanshu_claim_rules.yaml`（1,768）與 `quanshu_refined_rules.yaml`（1,216），合計 4,066 條草稿規則。

## 維護者審核佇列

知識庫內容全部維持草稿；維護者可使用確定性審核工作流，依內容雜湊建立可追溯的審核佇列與 append-only 審核記錄：

```bash
python3 -m scripts.kb.review_workflow queue --kind entry --limit 20
python3 -m scripts.kb.review_workflow queue --kind assertion --limit 20
python3 -m scripts.kb.review_workflow decide \
  --kind entry --target-id KN-DEMO-001 --content-hash <sha256> \
  --decision approved --reviewer maintainer --notes "已核對內容" --checks "已核對雜湊"
python3 -m scripts.kb.review_workflow coverage
python3 -m scripts.kb.review validate
```

- 佇列支援 `assertion`、`rule`、`entry`、`clause`、`session_premise` 與 `temporal_gap`，具固定排序、分頁游標與篩選。
- `decide` 只寫入 `review_mode=owner` 的 append-only 雜湊綁定紀錄，不會改寫原始 claim、條目、條文、規則或工作階段紀錄；`temporal_gap` 為唯讀缺口票據，不可用來虛構規則。
- 審核紀錄不升級為 `human_expert`，不構成專家驗證或準確率證明；所有內容仍依實際審核狀態與草稿標示使用。
- `coverage` 回報未完成佇列、條目／條文審核覆蓋與時間層缺口；不提供不透明排名或品質分數。

## 數量與限制

目前總計：929 筆條目、2,555 筆 claim、449 筆 assertion、4,066 條規則與 239 條 clause。

所有內容均為草稿，未經人類專家審核。`QUANSHU` 保留公開領域原文與 Wikisource 來源資訊，尚未完成人工語意整理。高歧義的 `QUANSHU` broad 規則標記為 `background_only`，引用時須依 `evidence.validate` 的要求提供語意檢視與具體來源。`audit_report.json` 記錄重複條件群組、語氣張力與 broad 至 refined 的重疊情形，僅供結構稽核。

古籍原文與古代說法僅作歷史文本與條件檢索材料，不代表現代事實、專業建議或固定預測。匯入資料前應確認版本、授權與來源標示；不得匯入現代註解、翻譯或未授權資料。

## 示例資料

`KN-DEMO-001`、`DEMO-CLAIM-001`、`DEMO-AS-001`、`DEMO-RULE-001` 與 `ORD-WEB-001` 為原創示例，僅供結構展示與測試使用，不代表真實人物、已驗證事實、預測標籤或專家審核內容。
