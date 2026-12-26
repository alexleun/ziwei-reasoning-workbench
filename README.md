# 紫微斗數推理工作台 / Zi Wei Dou Shu Reasoning Workbench

**Agent Skill + Clean-room KB 平台**：以公開、可審計、deterministic 的工具，協助 AI Agent 依紫微斗數來源做條件性推理、整理命盤結構、保留反證與未知，而不是提供固定宿命或預測答案。

本專案以**繁體中文**作為主要使用者語言；工具、schema 與 code identifiers 保留英文，方便 Agent 及程式介面使用。

> **研究、學習與自我反思用途**；非專業建議，不是命理專家系統，不聲稱預測準確率、命中率或固定宿命。醫療、法律、財務、感情等重大決定請諮詢合資格專業人士。

> **目前狀態：private clean-room review，尚未公開發佈。** 公開發佈前仍需完成 [`docs/PUBLIC_PREVIEW_CHECKLIST.md`](docs/PUBLIC_PREVIEW_CHECKLIST.md) 的確認及 owner 指示；本 repo 不會自動改變 GitHub visibility。

## 底層原則：中國易、氣理、五行、星象為型而上

本專案一切開發都以 [`docs/FOUNDATIONS.md`](docs/FOUNDATIONS.md) 為底層原則：

- **易變為體**：時間、位置、氣勢、條件互相推移；本命為體，大限／流年／流月／流日／流時為用，沒有固定命運。
- **氣理為用**：星曜是氣勢與關係的符號，宮位是位置與場域，廟旺平陷是相對權重，四化是氣機轉換。
- **五行生剋制化**：以木火土金水的生剋制化描述約束、承載、轉化與失衡，只作模型語言，不作現代科學元素論。
- **代數統計與星象為型而上**：多星、多宮、多層、多化的符號代數與條件統計，以星象為型組織經驗；不是高精度科學、不是自然科學，也不是宿命論。
- **無人類專家審核**：本專案不設 human-expert review 關卡；所有內容維持 `draft`／`machine-checked`，不聲稱 expert validation、accuracy、hit-rate、learned weights 或固定宿命。

## 這個 repo 係乜

這是一個 clean-room 的 **紫微斗數 Agent Skill + Knowledge Base 平台**：

- **Skill**：`.opencode/skills/ziwei-reasoning-workbench/SKILL.md` 定義 Agent 的推理流程、工具合約、證據層、反證與安全邊界。
- **KB**：公有領域《紫微斗數全書》、原創 `METHOD` 筆記、project-authored baseline／study notes／combos／sihua hints／playbooks，加上 clause、refined rule、assertion rule 層。
- **Tool platform**：deterministic 排盤、state、transform、diff、render、knowledge search/get、case practice、session transcript、evidence validation。
- **BYO import**：用戶可依法匯入自己擁有權利的公有領域／原創／授權來源；repo 本身唔會 bundle 舊 private Project 2.2／王亭之版權 corpus。

> **No full corpus is bundled.** Clone 之後，repo 內有 project-authored draft baseline、公有領域《紫微斗數全書》匯入及原創方法筆記，但唔等於完整或 expert-reviewed 命理知識庫。若要擴充來源，請先閱讀 [`docs/AGENT_ONBOARDING.md`](docs/AGENT_ONBOARDING.md)，用 `python3 -m scripts.kb.import_source` 匯入你有權使用的資料。

## 目前 KB 規模（全部 draft）

- Entries：**929**
- Claims：**2,555**
- Assertions：**449**
- Rules：**4,066**
  - 27 seed rules
  - 134 classical clause-derived rules
  - 156 METHOD procedure rules（含 18 條底層原則、40 條流月／流日／流時與大限流年高解析度規則、25 條原創中州派方法啟發規則）
  - 765 assertion-derived palace-expanded rules
  - 1,768 QUANSHU broad claim-level rules（附 `disambiguation` ambiguity metadata）
  - 1,216 QUANSHU refined sentence rules
- Clauses：**190**（134 條有 executable `condition_expr`）
- Public-domain source：公有領域《紫微斗數全書》89 sections／2,085 claims（Wikisource attribution、revision、license metadata 保留）
- Original method：`METHOD` **156 entries／assertions**，覆蓋底層易理五行原則、全盤觀察、時間層、高解析度流月／流日／流時規則、盤別、方法邊界及中州派方法啟發規則
- 全部新內容仍為 `review_status: draft`；0 human-expert reviewed records；冇 expert／accuracy 宣稱
- Broad rule ambiguity／gating：`knowledge.search kind=rule ambiguity=high|medium|low|none` 可篩選；matched 時 refined／assertion／METHOD 規則優先於 high-ambiguity broad rule；high-ambiguity broad rules 為 `background_only`，`evidence.validate` 要求 acknowledgement 及 specific citation 才可作推論支持；`validate` 回報 `broad_rule_ambiguity` 同 `rule_audit`
- Rule audit：`docs/kb/rules/inference/audit_report.json` 記錄 duplicate condition groups（321 groups／2,778 rules）、modality tension（21 groups）、same-claim broad→refined overlap（971 claims）及 background-only counts
- Temporal windows：daily layer 有 lunar-day `solar_date_range`；hourly layer 有 `time_range`（早子／夜子 branch-only 會標示 ambiguous candidates）；`evidence.validate` 對 daily／hourly timing windows 做 deterministic schema validation

## 主要目錄

- `zwds/` — deterministic 排盤引擎：曆法／時間修正、安星、state、transform、temporal/pan diff、SVG render。
- `scripts/kb/agent_tools.py` — CLI JSON Agent tools：`chart.cast`／`chart.state`／`chart.transform`／`chart.diff`／`chart.render`、`knowledge.search`／`knowledge.get`、`case.*`、`session.*`、`evidence.validate`、`practice.*`、`validate`／`benchmark`。
- `scripts/kb/clauses.py` — classical clause schema／validator／coverage／review packet。
- `scripts/kb/compile_classical_rules.py` — 編譯 classical clause、METHOD、assertion 規則。
- `scripts/kb/compile_quanshu_claim_rules.py` — 編譯 QUANSHU broad claim-level 規則，嵌入 deterministic `disambiguation` metadata。
- `scripts/kb/rule_ambiguity.py` — broad-rule ambiguity 分類（`none`／`low`／`medium`／`high`）、`inference_eligibility`／`background_only` metadata 及 summary。
- `scripts/kb/rule_audit.py` — deterministic rule overlap／modality tension audit，輸出 `docs/kb/rules/inference/audit_report.json`。
- `scripts/kb/compile_quanshu_refined_rules.py` — 編譯 refined semantic sentence 規則（關係、簡寫星、亮度、四化疊加、宮位 context）。
- `scripts/kb/practice.py` — qualitative practice rubric／friction diagnostics（不計 accuracy／hit-rate／learned weights）。
- `.opencode/skills/ziwei-reasoning-workbench/SKILL.md` — 繁體中文 Agent Skill 合約。
- `docs/FOUNDATIONS.md` — 底層原則：易變、氣理、五行、代數統計、星象為型而上、非科學非宿命、無人類專家。
- `docs/QUICKSTART.md` — 公眾 clone 後快速開始。
- `docs/AGENT_ONBOARDING.md` — 無完整 corpus 時的 Agent BYO onboarding。
- `docs/SAFETY.md`／`docs/PRIVACY.md`／`docs/PUBLIC_PREVIEW_CHECKLIST.md` — 安全、私隱與公開發佈前檢查。
- `docs/kb/` — clean KB schema、公有領域古籍、clause、METHOD、rules、index、cases。
- `tests/` — synthetic／clean-room 回歸測試（不包含第三方版權 corpus）。

## 快速開始

更完整步驟見 [`docs/QUICKSTART.md`](docs/QUICKSTART.md)。

```bash
pip install -r requirements.txt
python3 -m scripts.kb.index build
python3 -m scripts.kb.agent_tools validate
python3 -m scripts.kb.clauses validate
python3 -m scripts.kb.compile_classical_rules --check
python3 -m scripts.kb.compile_quanshu_claim_rules --check
python3 -m scripts.kb.compile_quanshu_refined_rules --check
python3 -m unittest discover -s tests -q
```

建立命盤例子：

```bash
python3 -m scripts.kb.agent_tools chart.cast --input-json '{
  "birth": {"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"洛陽"},
  "query": {"year": 2027, "month": 6}
}'
```

Agent 使用流程：

1. 先讀 `.opencode/skills/ziwei-reasoning-workbench/SKILL.md` 及 `docs/TOOL_CONTRACT.md`。
2. 每次推斷先用 `chart.cast`／`chart.state`／`chart.transform`／`chart.diff` 取得事實，再用 `knowledge.search`／`knowledge.get` 查來源。
3. 用 `evidence.validate` 檢查 structured output；如用 session，先 `session.call evidence.validate`，再以 `validated_output_ref` 記錄 `final_analysis`。
4. 引用規則時留意 `disambiguation`；high-ambiguity broad rule 要先看 exact quote，並優先用 refined／assertion／METHOD 規則；如果引用 high-ambiguity broad rule，要加 `semantic_review` 加 `broad_rule_acknowledgement`（或 `acknowledges_broad_ambiguity=true`），而且唔可以只靠 background-only premise 支持 inference／hypothesis。
5. 所有 outputs 保持條件性、列反證／falsifier／unknowns；不可用模型記憶、其他流派或網上資料補位；更高時間解析度不代表更高精確度。

## Clean-room 與來源政策

- 不包含第三方版權書籍 PDF／DOCX／文字、現代註解、轉錄或衍生 verbatim corpus。
- 公開版本以公有領域《紫微斗數全書》及 project-authored 原創內容為主；`METHOD` 的中州派方法啟發規則以我們自己的繁體中文重新建立，不複製王亭之原文。
- 保留 Wikisource 來源、revision、license／attribution metadata；公開發佈前仍需確認版本、司法管轄區及 attribution 要求。
- 所有 baseline／study／method／clause／rule／assertion 仍為 draft；不可當成 human-expert reviewed 或 accuracy 證明。
- 用戶自行 BYO import 的資料，由匯入者確認權利與 license；不可移除來源版權／署名；不可將敏感個人資料 commit 到 repo。
- 詳細見 [`NOTICE.md`](NOTICE.md)、[`docs/kb/README.md`](docs/kb/README.md)。

## 安全與範圍

- 只輸出條件性方向、可能變化、條件、時間窗口、反證與未知；不可固定宿命或精確預測。
- 不提供 prediction accuracy、hit-rate、learned weights、neural distillation 或 fine-tuning。
- 出生資料、個人事件、健康資料及 session transcripts 屬敏感資料：本機優先處理，避免 commit 個人資料及 session 到 git；分享前先移除可識別資料。
- 不提供醫療、法律、財務、感情或其他專業建議；高風險決定請諮詢合資格專業人士。
- 出生時辰 branch-only／早子晚子／DST 不確定時，保留 `chart_scenarios` 及 `event_use_policy`；歷史事件只可作事後說明及 falsifier 問題，不可用於選盤或證明準確率。

## License

本 clean-room scaffold 的 code 以 MIT License 發佈（見 [`LICENSE`](LICENSE)）。你需自行確保匯入的來源材料屬公有領域、自己原創或已獲合法授權；詳見 [`NOTICE.md`](NOTICE.md)。
