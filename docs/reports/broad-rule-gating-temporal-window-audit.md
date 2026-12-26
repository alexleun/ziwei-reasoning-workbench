# Completion Report — broad-rule-gating-temporal-window-audit

- 日期：2026-12-26
- Change：`broad-rule-gating-temporal-window-audit`
- 狀態：**Private clean-room review — 已完成；實際 public visibility 變更仍由 owner 另行執行**
- 語言：**繁體中文**（tool 名／schema 欄位名保留英文）

## 1. Broad-rule background-only gating

- `rule_ambiguity.py` 新增：
  - `inference_eligibility`：`structured_candidate`／`structured_broad_candidate`／`requires_explicit_review`／`background_only`
  - `background_only`: boolean（只限 high ambiguity broad rules）
- 1,768 條 broad QUANSHU rules 重新編譯，全部帶新 metadata：
  - high：1,628（`background_only=true`）
  - medium：120（`requires_explicit_review`）
  - low：20（`structured_broad_candidate`）
- `evidence.validate` 新增 hard guardrail：
  - 引用 high-ambiguity／background-only broad rule 的 source premise 必須有 recorded `semantic_review`，並加 `broad_rule_acknowledgement` 文字或 `acknowledges_broad_ambiguity=true`（top-level `broad_rule_acknowledgement` 亦可）
  - 如果 premise 只引用 background-only broad rule(s)、冇任何 specific／non-background citation，不可用作 inference premise 或 hypothesis supporting evidence
  - 成功／失敗結果都帶 `broad_rule_guardrail` summary；failure 加 deterministic schema hint
  - 測試覆蓋：no acknowledgement、acknowledged but sole supporting premise、acknowledged + specific citation、acknowledged background-only not used as supporting evidence

## 2. Deterministic rule audit

- 新增 `scripts/kb/rule_audit.py`，輸出 `docs/kb/rules/inference/audit_report.json`。
- Audit summary：
  - rules total：4,066
  - condition groups：1,609
  - duplicate condition groups：321（涉及 2,778 rules；最大 group 727 rules）
  - modality tension groups（同 condition signature 同時有 `主`／`多主` 與 `未必`／`恐`／`防`）：21 groups（1,536 rules）
  - same-claim broad→refined overlap：971 claims；971 broad rules 有 refined alternative
  - background-only broad rules：1,628
- `agent_tools validate` 新增 `rule_audit` summary；`scripts.check` 新增 `scripts.kb.rule_audit --check`。
- Audit 只係 structural／deterministic（condition signature、modality、claim overlap），唔係語意／專家審核。

## 3. Daily / hourly time metadata and windows

- `zwds/calendar.py` 新增 `lunar_day_solar_date_range(year, month, day, leap=False)`：
  - 回傳 `{start, end, day_count: 1, lunar_month, lunar_day, leap, basis: "lunar_day"}`
  - 日期不存在時回 `None`，不猜測。
- `zwds/chart.py`：
  - daily layer 加 `solar_date_range`（query 有整數 year 時）
  - hourly layer 加 `time_range`（由 `time.shichen` table 產生：`start`／`end` HH:MM、`branch`、`name`、`day_part`、`basis="shichen_table"`、`resolved`）
  - branch-only 子時（早子／夜子）會回 `resolved=false`、`ambiguous_day_part=true` 及 `candidate_ranges`，不猜測。
- `zwds/state.py` `layer_metadata` 保留 `solar_date_range`／`time_range`，compact state 一樣保留。
- `evidence.validate` timing_windows schema 按最高解析度檢查：
  - monthly：`solar_date_range` basis `lunar_month`（原有）
  - daily：`solar_date_range` basis `lunar_day`、`start == end`、`day_count == 1`、`lunar_month`／`lunar_day`／`leap`
  - hourly：同時要求 lunar-day `solar_date_range` 及 `time_range`（`start`/`end` HH:MM、start < end，可選 `branch`／`day_part`／`basis`）
  - 非 hourly 用 null／omit `time_range`；非 monthly/daily/hourly 用 null／omit `solar_date_range`
- 測試覆蓋：daily/hourly layer metadata、compact state、branch-only 子時候選、daily／hourly timing window valid／invalid schema。

## 4. 目前 KB 總計

- Entries：**929**
- Claims：**2,555**
- Assertions：**449**
- Rules：**4,066**
  - 27 seed
  - 134 classical clause
  - 156 METHOD
  - 765 assertion-derived
  - 1,768 broad QUANSHU claim-level（新 metadata：eligibility／background_only）
  - 1,216 refined QUANSHU sentence-level
- Clauses：**190**
- 全部內容仍 `draft`；0 human-expert reviewed records。

## 5. 驗證

- `python3 -m scripts.check full` — PASS（33 tests，約 8m37s）
- `openspec validate --specs --strict` — PASS（12 specs expected after sync）
- 系統 smoke checks — PASS
- 實際 public visibility 未改變；repo 保持 private。

## 6. 限制

- Background-only gating 同 rule audit 係 deterministic structural gate／audit，不是 semantic entailment 驗證，也不是 human-expert review。
- `dependency`：rule audit 的 modality tension 係以同 condition signature 的 modality 差異作結構提示，唔代表真正邏輯矛盾；需看原文解讀。
- Daily/hourly window 只提升日期／時間解析度與可審計性，不代表更高精確度或 accuracy。
- 所有規則、METHOD、clauses 仍 draft；冇 expert parity／hit-rate／fixed destiny 宣稱。
