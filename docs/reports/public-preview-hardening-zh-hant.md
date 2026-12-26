# Completion Report — public-preview-hardening-zh-hant

- 日期：2026-12-26
- Change：`public-preview-hardening-zh-hant`
- 狀態：**Private clean-room review — 公眾使用前高優先項目已完成；實際 public visibility 變更仍需 owner 另行執行**
- 專案定位：**紫微斗數推理工作台：Agent Skill + Clean-room KB 平台**
- 主要語言：**繁體中文**（tool 名／schema 欄位名保留英文）

## 已完成高優先項目

1. **Project 2.3 風格 audit hardening**
   - `semantic_review` 支援 `review_mode`（self／independent_agent／owner／human_expert／unspecified）；`human_expert` 必須有 `review_provenance`／`reviewer`；legacy 缺 mode 標為 `unspecified`，永不升級為 human_expert。
   - `evidence.validate` 硬 gate：任何 `condition_match=matched` 但冇 recorded semantic review 會 validation failure；`semantic_review=rejected` 的 premise 不可用於 inference 或 hypothesis `supporting_evidence`。
   - `session.call evidence.validate` 記錄 `validation_receipt`（evidence_id／validation_hash／output_hash）；`session.record final_analysis` 必須有先前成功 validation 及 matching `validated_output_ref`（或完整 validated output）；`session.verify` 報告 final audit；`session.replay` 重播一致；`note.external_tool_calls` 可申報 session 外 discovery calls。
2. **原創中州派方法啟發規則（自己文字改良）**
   - `docs/kb/method_import.json` 新增 `METHOD-ZHONGZHOU` section：20 條星曜組合／星系規則 + 5 條推理方法原則，共 25 條原創繁體中文 notes／entries／assertions／procedure rules。
   - 內容以 project 自己文字重建中州派方法概念（紫府、紫相、紫破、武府、廉殺、日月、借星、四化層級、反證等），冇複製王亭之原文或任何第三方版權文字。
   - METHOD 總數由 73 → 98；method_rules 同步 98。
3. **繁體中文 project 語言與 Skill + KB 定位**
   - 重寫 `README.md`、`.opencode/skills/ziwei-reasoning-workbench/SKILL.md`、`docs/README.md`、`docs/AGENT_ONBOARDING.md`、`docs/SAFETY.md`、`docs/PRIVACY.md`、`docs/PUBLIC_PREVIEW_CHECKLIST.md`、`docs/kb/README.md`、`docs/kb/clauses/README.md` 為繁體中文主導。
   - 新增 `docs/QUICKSTART.md` 公眾 clone 快速開始。
   - 專案目的改寫為 **Agent Skill + Clean-room KB 平台**：Skill 提供 Agent 推理流程，KB 提供公有領域古籍、原創方法筆記、clause／refined／assertion／broad rules。
4. **Public preview checklist 完成**
   - Wikisource 公有領域《紫微斗數全書》 attribution／revision／license metadata 保留；clean-room scan／tests／BYO synthetic test／session gitignore／local-first 部署決定全部記錄；owner 已指示不作 human-expert review 並以 deterministic validation／system tests 取代；實際 public visibility 變更仍待 owner 執行。
5. **新增測試**
   - `tests/test_public_preview_hardening.py`：semantic review hard gate、rejected premise、review_mode human_expert provenance、final analysis validation-before-final、session verify/replay、METHOD-ZHONGZHOU rules、繁體中文 docs／checklist 檢查。

## 目前 KB 總計

- Entries：**871**
- Claims：**2,497**
- Assertions：**391**
- Rules：**4,008**
  - 27 seed
  - 134 classical clause
  - 98 METHOD（含 25 條中州派方法啟發原創規則）
  - 765 assertion-derived
  - 1,768 broad QUANSHU claim-level
  - 1,216 refined QUANSHU sentence-level
- Clauses：**190**
- 全部新內容仍 `draft`；0 human-expert reviewed records。

## 驗證

- `python3 -m scripts.check full` — PASS（25 tests）
- `openspec validate --specs --strict` — PASS（10 specs）
- `scripts.kb.compile_classical_rules --check`／`compile_quanshu_claim_rules --check`／`compile_quanshu_refined_rules --check` — PASS
- 系統 smoke checks — PASS
- 實際 public visibility 未改變；repo 保持 private。

## 限制

- 所有 rules／clauses／METHOD 仍為 draft machine extraction／project-authored 內容，不是 human expert reviewed。
- 中州派方法啟發規則以我們自己的文字重建，並非王亭之原文或完整中州派課程；不可當成 expert parity。
- Machine validation 只檢查結構／provenance／citation，不驗證 semantic entailment。
- 公開發佈前仍須 owner 執行 visibility 變更及最後確認；hosted service／website／telemetry 不在本次範圍。
