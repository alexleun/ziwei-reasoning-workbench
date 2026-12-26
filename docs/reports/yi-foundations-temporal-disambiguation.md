# Completion Report — yi-foundations-temporal-disambiguation

- 日期：2026-12-26
- Change：`yi-foundations-temporal-disambiguation`
- 狀態：**Private clean-room review — 已完成；實際 public visibility 變更仍由 owner 另行執行**
- 專案定位：**紫微斗數推理工作台 — Agent Skill + Clean-room KB 平台**
- 語言：**繁體中文**（tool 名／schema 欄位名保留英文）

## 1. 底層原則：中國易、氣理、五行、星象為型而上

- 新增 `docs/FOUNDATIONS.md`，明確記錄：
  - **易變為體**：時間、位置、氣勢、條件互相推移；本命為體，大限／流年／流月／流日／流時為用；沒有固定命運。
  - **氣理為用**：星曜是氣勢與關係符號，宮位是位置與場域，廟旺平陷是相對權重，四化是氣機轉換。
  - **五行生剋制化**：以木火土金水的生剋制化描述約束、承載、轉化與失衡，只作模型語言。
  - **代數統計與星象為型而上**：多星、多宮、多層、多化的符號代數與條件統計，以星象為型組織經驗；不是高精度科學、不是自然科學，也不是宿命論。
  - **無人類專家審核**：本專案不設 human-expert review 關卡；所有內容維持 draft／machine-checked。
- 已對齊 `AGENTS.md`、`README.md`、`.opencode/skills/ziwei-reasoning-workbench/SKILL.md`、`docs/SAFETY.md`、`docs/AGENT_ONBOARDING.md`、`scripts/kb/llm_consult.py`、`docs/SPEC.md`。
- 新增 `METHOD-FOUNDATION`：18 條原創繁體中文原則筆記／entries／assertions／rules，全部 draft。

## 2. Temporal 高解析度規則

- 新增 `METHOD-TEMPORAL-RES`：40 條原創 draft 規則：
  - 流月 12 條：命宮祿忌並見、化權、文昌化科、文曲化忌、財帛化祿、事業化科、夫妻化忌、疾厄化忌、遷移對宮化祿、福德化權、父母化忌、田宅化祿。
  - 流日 8 條、流時 8 條：以 `visible_sihua`、`direct_sihua`、`visible_stars`、`visible_main_stars` 等條件觀察短時窗口。
  - 流年 4 條、大限 4 條：`visible_sihua`／`direct_sihua`／`visible_main_stars` cross-layer 觸發。
  - 跨層／解析度 4 條：流月→流日疊宮、流日→流時觸發、閏月與 `solar_date_range`、高解析度不代表高確定性。
- 所有新規則使用既有 layer facts，`knowledge.search` 的 `condition_match` 可 structural evaluate，無 unknown fact path。
- `agent_tools validate` 的 `knowledge_layer_scope_coverage.temporal_layers.per_layer` 新增 `rules_with_specific_condition`：
  - monthly：50 rules，其中 13 條 specific condition
  - daily：42 rules，其中 10 條 specific condition
  - hourly：41 rules，其中 9 條 specific condition
  - big_limit：168 rules，其中 30 條 specific condition
  - annual：173 rules，其中 37 條 specific condition

## 3. Broad-rule ambiguity

- 新增 `scripts/kb/rule_ambiguity.py`：
  - 非 broad rule：`ambiguity_level = none`
  - broad QUANSHU rule：依 executable predicates 分為 `low`／`medium`／`high`
  - 回傳 `specificity`、`reasons`、`requires_explicit_source_review`、`usage_note`
- `compile_quanshu_claim_rules.py` 為全部 1,768 條 broad rule 嵌入 `conclusion.disambiguation` 及 `broad_ambiguity_<level>` tag：
  - high：1,628（92.08%）
  - medium：120
  - low：20
- `knowledge.search kind=rule` 新增 `ambiguity` filter（`none`／`low`／`medium`／`high`）；rule cards／get 回傳 `disambiguation`；condition-match hint 增 `rule_ambiguity`。
- Condition-match ranking 改為 specificity-aware：matched non-broad/specific rule 加 100，low 80，medium 40，high 15；matched specific rule 排先於 high-ambiguity broad rule。
- `validate` 新增頂層 `broad_rule_ambiguity` summary（broad total、by_level、ambiguous counts、high ratio、usage note）。

## 4. 目前 KB 總計

- Entries：**929**（+58）
- Claims：**2,555**（+58）
- Assertions：**449**（+58）
- Rules：**4,066**（+58）
  - 27 seed
  - 134 classical clause
  - 156 METHOD（18 底層原則 + 40 高解析度時層 + 25 中州派方法啟發 + 原有 73）
  - 765 assertion-derived
  - 1,768 QUANSHU broad claim-level（附 disambiguation metadata）
  - 1,216 QUANSHU refined sentence-level
- Clauses：**190**
- 全部新內容仍 `draft`；0 human-expert reviewed records。

## 5. 驗證

- `python3 -m scripts.check full` — PASS（見最終執行結果）
- `openspec validate --specs --strict` — PASS（11 specs expected after sync）
- 系統 smoke checks — PASS
- 實際 public visibility 未改變；repo 保持 private。

## 6. 限制

- 所有規則、clause、METHOD 仍為 draft；不是 human-expert reviewed，也不聲稱 expert parity／accuracy。
- Temporal 高解析度規則只增加條件窗口，不提高精確度；pan_variant specific coverage 仍較薄。
- Broad-rule ambiguity metadata 為 structural/condition-based，不是 semantic review；high／medium broad rule 需先核對 exact quote 及 refined／assertion／METHOD 規則。
- 中州派方法啟發內容以本專案自己文字重建，非王亭之原文或完整課程。
