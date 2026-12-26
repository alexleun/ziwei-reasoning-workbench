# 底層原則：易變、氣理、五行與代數統計（Project Foundations）

本文件係 **紫微斗數推理工作台（Agent Skill + Clean-room KB 平台）** 的底層原則紀錄。所有 schema、規則、工具、文件、推理流程及未來開發，都應以這裡的中國易／五行思想作為基礎，不可以背離以下邊界。

## 1. 一句話定位

紫微斗數在中國文化脈絡中，係一套以 **易之變易** 為體、以 **氣理與五行生剋制化** 為關係語言、以 **星象為型而上**、以 **多因素符號代數與條件統計** 組織經驗的象數模型；它不是高精度科學，不是自然科學，也不是宿命論。

本專案只做 **研究、學習與自我反思輔助**：提供 deterministic 排盤／state／transform／diff、來源 KB、規則檢索、條件性推理流程、反證與可重播 audit；不提供固定宿命、精確事件預測、命中率、accuracy、learned weights 或專業決策建議。

## 2. 核心原則

### 2.1 易變為體

- 易的核心係 **變易**：時間、位置、氣勢、關係與條件互相推移，無一個盤面可以固定一個人一生。
- 本命盤只係長期結構模型；大限、流年、流月、流日、流時係不同解析度的「用」，必須逐層立極、疊化、比對。
- 任何 output 都應以條件性方向、可能變化、條件、時間窗口、反證（counter-evidence）、falsifier 及 unknowns 表達，不可寫成不可改變的斷語。
- 時間解析度越高（流月→流日→流時），只代表條件窗口更細，**不代表更高精確度或更高命中率**。

### 2.2 氣理為用

- 星曜取象以氣類相從：主星、輔佐、煞曜、雜曜係不同層次的氣勢符號，不是物理天體的直接因果。
- 宮位係位置、場域與情境；十二宮不是機械式人生區塊，同一星象要配合宮位、對宮、三方四正、亮度、四化與時間層閱讀。
- 廟旺平陷表示相對氣勢強弱與條件權重，不是單星固定吉凶。
- 四化（化祿、化權、化科、化忌）係氣機轉換符號：資源、推動、顯化與張力／阻滯；要分層列示，不要把化忌直接等同災禍。
- 空宮借星係場域映射與條件性參考；保留「借星非正坐」與不確定性。

### 2.3 五行生剋制化

- 以木、火、土、金、水的生、剋、制、化描述約束、承載、轉化與失衡；五行係關係模型與權重語言，不是現代科學元素論或體質診斷。
- 五行局、宮干、星曜分類只作排盤與條件參數；不可以把局數當命運等級、健康診斷或人格標籤。
- 五行生剋要配合時位、旺衰、宮位與四化，不可抽離 context 作單一決定論。

### 2.4 代數統計隱喻

- 本專案把多星、多宮、多層、多化視為 **多因素組合的符號代數與條件統計**：每個條件只係其中一個因素，不是單因果證明。
- 「代數統計」係模型隱喻與組織方式：用來表達加權、交互、條件、或然性語言與反證；不是統計校準、預測準確率、probability calibration 或神經網絡訓練。
- 不訓練 learned weights、不做 neural distillation／fine-tuning、不用 historical event ledger 做 prediction label。

### 2.5 星象為型而上

- 星象係「型」與象徵分類，用來組織經驗、理解傾向、反思處境與溝通；「為型而上」表示由具體星象抽取類型／模式，再放回整體條件脈絡。
- 星象不是天體決定論，不是高精度科學，也不是宿命論；不可用現代科學語氣包裝成精密預測。
- 古籍原文、流派用語與古說只作歷史文本與條件檢索材料；不可直接當成現代事實、性別刻板結論或固定預測。

### 2.6 非科學、非宿命、非專家系統

- 紫微斗數本身不是高精度科學，甚至不是自然科學；本專案不會假裝佢係科學，也不會以 accuracy／hit-rate 作賣點。
- 本專案 **不設人類專家審核關卡**：不會有人類專家在這個專案中認證內容；所有筆記、entry、assertion、clause、rule 維持 `draft`／`machine-checked`，直到有真正 owner／review record 為止（目前冇 human-expert reviewed records）。
- 不聲稱 expert validation、master／expert 身份、完整中州派 parity、fixed destiny 或 prediction accuracy。
- Machine validation 只檢查結構、citation identity、provenance、schema 與 deterministic 一致性，**不驗證 semantic entailment**；語意支持與使用責任屬使用者／owner。

## 3. 推理與開發規則

1. **先立極，後取象**：每個盤、每個時間層都要重新以該層命宮立極；不可以 silent fallback 或把本命宮位直接套用到流年／流月。
2. **由全盤到主題**：先全盤／背景，再主題宮位；合看對宮、三方四正、星系、亮度、四化、借星與流曜，不要單星單句直斷。
3. **條件先於結論**：每個 hypothesis 要有可區分條件、支持、反證、falsifier、競爭可能、下一步證據查詢及合理 status。
4. **事件只作事後說明**：歷史事件只可作 consistency check 與 falsifier 問題，不可用來選盤、證明盤、作 prediction label 或 accuracy 證據。
5. **出生時間不確定要保留 scenarios**：branch-only、早子晚子、時辰邊界、DST-sensitive 時，保留 `chart_scenarios` 及 `event_use_policy`，要求確認出生記錄。
6. **來源分層要誠實**：公有領域古籍、原創方法、clause、refined rule、assertion rule、broad claim rule 要分層標示 provenance 與 `review_status`；broad 規則語義寬泛時要先看原文、ambiguity metadata 與 refined rule，不可以當成確定結論。
7. **Clean-room 與 original wording**：不加入第三方版權書籍、現代註解、全文轉錄、verbatim passages 或衍生 corpus；中州派方法啟發內容要以本專案自己文字重建，不複製王亭之原文。
8. **所有新內容保持 draft**：不移除來源 attribution／license；不加入固定宿命、accuracy、hit-rate、learned weights 或專業決策建議。

## 4. 對應 KB 與工具

- `METHOD-FOUNDATION`（18 條 draft 筆記）：把以上原則寫入 KB，可經 `knowledge.search kind=entry/assertion/rule work=METHOD` 查詢。
- `METHOD-TEMPORAL-RES`：流月、流日、流時高解析度 draft 規則，以及大限／流年 cross-layer 觸發；條件直接用 `visible_sihua`、`direct_sihua`、`visible_stars`、`relation_visible_sihua.opposite` 等 layer facts。
- `disambiguation` metadata（broad QUANSHU claim rules）：以 `none`／`low`／`medium`／`high` 標示條件具體程度，並以 `inference_eligibility`／`background_only` 標示可用方式；high ambiguity broad rules 為 `background_only`。`knowledge.search kind=rule ambiguity=...` 可篩選，matched 時 specific rule 會排先於 high-ambiguity broad rule。
- **Background-only gating**：引用 high-ambiguity broad rule 的 source premise 必須有 recorded `semantic_review` 加 `broad_rule_acknowledgement`（或 `acknowledges_broad_ambiguity=true`）；只引用 background-only broad rule(s) 的 premise 不可作 inference premise 或 hypothesis supporting evidence，除非另有 specific citation。`evidence.validate` 回 `broad_rule_guardrail`。
- **Rule audit**：`scripts/kb/rule_audit.py` 產生 `docs/kb/rules/inference/audit_report.json`，記錄 duplicate condition groups、modality tension groups、same-claim broad→refined overlap 及 background-only counts；`validate` 回 `rule_audit`。呢啲只係 structural audit，不是 semantic review。
- **Daily/hourly windows**：daily layer 提供 lunar-day `solar_date_range`（`basis="lunar_day"`），hourly layer 提供 `time_range`（出處：`time.shichen` 表；branch-only 子時列早子／夜子 candidates，不猜測）；`evidence.validate` 要求 daily/hourly timing windows 按解析度提供日期／時間範圍。
- `docs/SPEC.md`、`docs/TOOL_CONTRACT.md`、`.opencode/skills/ziwei-reasoning-workbench/SKILL.md`、`scripts/kb/llm_consult.py` 的 Agent prompt 及 `AGENTS.md` 全部以本文件為底層原則。

## 5. 目前狀態

- 所有公有領域古籍、METHOD 筆記、clauses、assertions、rules 仍然係 `draft`；0 human-expert reviewed records。
- 本專案保持 private clean-room review，實際 public visibility／發佈由 owner 決定。
- 本文件本身係 project-authored 原創原則紀錄，不是第三方版權文字或專家認證文件。
