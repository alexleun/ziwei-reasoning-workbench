---
name: personal-ziwei-studio
description: 本機個人與家族紫微筆記本 Skill。用於整理個人／家族命盤情境、對話式問事紀錄、修訂鏈、觀察回饋、全盤主動提問與本機備份；所有資料只存於 gitignored 的 var/studio/，命盤計算仍由 scripts.kb.agent_tools 的確定性工具提供。
---

# 本機個人與家族紫微筆記本

## 用途與界線

這個 Skill 協助使用者在本機整理個人或家族命盤筆記、對話提問、修訂與觀察紀錄。命盤事實必須來自 `scripts.kb.agent_tools` 或本筆記本 CLI 的確定性工具；不得靠模型記憶補出星曜、宮位或出生資料。所有推理維持條件性方向、可能變化、條件、反證、可證偽條件與未知，不宣稱固定宿命、預測準確率、醫療診斷或專業建議。

個人／家族出生資料、人生事件、觀察與匯出筆記均屬敏感資料，預設只寫入本機 `var/studio/`；不得提交至版本控制或貼入公開文件。資料夾已由 `.gitignore` 排除。

## 工具與儲存

- 本機筆記本 CLI：`python3 -m scripts.kb.studio [--studio-dir DIR] <group> <command> ...`
- 本機 Companion UI：`python3 -m scripts.kb.studio_ui --host 0.0.0.0 --port 8790`（可用 `--token` 設定存取 PIN；僅建議區網／VPN 使用，不對外公開）
- 命盤與知識庫：`python3 -m scripts.kb.agent_tools` 的 `chart.cast`、`chart.state`、`chart.transform`、`chart.diff`、`chart.timeline`、`chart.check_boundary`、`knowledge.search`、`knowledge.get`
- 全盤主動評估：`python3 -m scripts.kb.whole_chart_assessment --chart-file CHART [--subject-type human|entity] [--focus-domain ...]`
- 本機個案統計：`python3 -m scripts.kb.case_statistics ...`（預設 `var/statistics/ziwei_cases.sqlite`；探索性列聯統計，不是準確率證明）
- 儲存目錄：`var/studio/`，可用 `--studio-dir` 或 `ZWDS_STUDIO_DIR` 覆蓋；包含 `people/`、`threads/`、`charts/`、`notes/`、`exports/`、`backups/` 與 `config.yaml`。

## 資料模型

- **人物 Person**：`display_name`、`relationship`、`birth_data`（含 `calendar`、`date`、`time` 或 `time_branch`、`gender`、`location`，可選 `leap`、`dst`、`year_ganzhi`、`correction_mode`、`longitude`、`timezone_offset_minutes`）、`birth_uncertainty`、`chart_scenarios[]`、`tags`、`notes`、`life_events[]`、`physiognomy_notes`、`health_notes`。
- **盤別情境 Scenario**：`scenario_id`、`label`、`status`（如 `candidate`、`following`）、`birth_input`、`notes`；預設建立 `primary`。
- **問事 Thread**：`thread_id`、`person_id`、`topic`、`title`、`original_question`、`status`（`open`、`following`、`closed`）、`readings[]`、`observations[]`、`notes[]`。
- **解讀 Reading**：`reading_id`、`question`、`answer_summary`、`revision_of`、`chart_scenario_id`、`chart_hash`、`chart_evidence_id`、`layers[]`、`pans[]`、`birth_input`、`time_correction`、`questions_for_owner`、`source_notes`，以及可選條件性欄位（`directions`、`conditions`、`counter_evidence`、`falsifiers`、`timing_windows`、`unknowns`、`citations`）。
- **觀察 Observation**：`observation_id`、`date`、`text`、`linked_reading_ids[]`（未指定時自動連結最新 reading 並標示 `auto_linked=true`）、`source`、`tags`。
- **備註 Note**：`text`、`tags`，可選 `source_id`、`citation`、`source_title`。

個人模式（預設 `mode: personal`）接受自由文字與部分欄位；若需要嚴格驗證，可設 `mode: strict` 或在 `reading add/revise --strict-mode` 提供 `payload.structured_output`，交由 `evidence.validate` 產生驗證收據。兩種模式都不會把草稿內容升級為專家審核或固定預測。

## 對話式流程

1. **先載入人物與上下文**：
   - `python3 -m scripts.kb.studio people list`／`search --query ...` 尋找既有資料。
   - 新人物：`people create --name ... --relationship ... --calendar solar --date YYYY-MM-DD --time HH:MM --gender male|female --location ...`（可加 `--time-branch`）。
   - 新問題：`thread create --person-id ... --topic ... --question ...`。
   - 回答前先執行 `context --person-id ... --thread-id ...`，查看 `revision_chains`、`last_reading`、`last_reading_diff`、`recent_observations`、`open_unknowns` 與 `falsifiers`。
2. **取得確定性盤面**：
   - `chart cast PERSON_ID [--scenario ID] [--pan heaven|earth|human] [--query-year YYYY --query-month M --query-day D --query-hour HH:MM]`；或直接使用 `scripts.kb.agent_tools chart.cast`。
   - 檢查 `time_correction`（有效日期、有效時間、時辰、`correction_mode`、DST／城市時差、是否使用均時差）。時間接近邊界時使用 `chart.check_boundary`，不可默默選定單一情境。
   - 多年度或十二個月摘要使用 `chart.timeline`；需要完整狀態時再查 `chart.state`、`chart.transform`、`chart.diff`。
3. **任何盤面解讀前先做全盤主動評估**：
   - `python3 -m scripts.kb.whole_chart_assessment --chart-file CHART [--focus-domain career|wealth|relationship|family|social|migration|inner|education|safety|health|self]`
   - 評估會掃描十二宮、主星、借星、四化、煞曜與跨流派宮干透鏡，產生十一個生活領域的條件性訊號、提問與 `top_questions`。
   - 解讀前先以簡短語氣整理 3–6 行焦點，再提出 3–5 個具體可回答問題（Question-first two-phase response：先簡短訊號與提問，取得回覆後再深入）；避免先輸出長篇預測再把問題藏在未知欄位。使用者明確要求先給初判時，標明假設並在開頭列出待確認問題。
   - 使用者回答後，記錄為 `observation`／人生事件，並以 `reading revise` 追加修訂；修訂聚焦「更新後的差異與結論」，不要每次重複未變動的完整年度時間線。
4. **記錄與追蹤**：
   - 新增解讀：`reading add --thread-id ... --payload-json '{"question":"...","answer_summary":"...","questions_for_owner":[...],"chart_scenario_id":"...","chart_hash":"...","layers":["natal","annual"],"pans":["heaven"],"unknowns":[...],"falsifiers":[...],"citations":[...]}'`
   - 修訂：`reading revise --thread-id ... --reading-id ... --payload-json '{...}'`（只追加新版本，保留 `revision_of` 連結，不覆寫先前版本）。
   - 觀察：`observation add --thread-id ... --text ... --date YYYY-MM-DD [--linked-readings RID]`；人生事件：`person event-add --person-id ... --description ... --date ... --age ... --theme ... --source ...`；`person event-list`。
   - 盤別／時間情境：`person scenario-add --person-id ... --scenario-id ... --label ... --time HH:MM --status candidate` 或 `person scenario-update`；解讀中保存 `chart_scenario_id`、`chart_hash`、`time_correction`。
   - 來源備註：`note add --text ... --person-id ... --source-id ... --citation "[entry/claim]" --source-title ...`。
5. **比較、搜尋與回饋**：
   - `compare --kind reading --from-id ... --to-id ...`（或 `--kind thread`）呈現欄位差異。
   - `search --query ... [--person-id ...]` 搜尋人物、事件、Thread、解讀、觀察與備註。
   - `context` 的 `revision_chains`、`observations_by_reading`、`linked_observations` 用於把後續事實接回對應解讀。
6. **匯出、備份與設定**：
   - `export note --thread-id ... [--reading-id ...] --format markdown|json|html`（包含修訂、情境、來源備註、人生事件與觀察）。
   - `backup create [--name ...]`；`backup restore PATH`（寫入前會先驗證備份結構）。
   - `config get`；`config set --mode personal|strict --ui-host 0.0.0.0 --ui-port 8790 [--access-token PIN]`。
7. **非人類／實體盤**：
   - 若對象是產品、專案、組織或系統，使用 `--subject-type entity`。此時十二宮改以功能角色解讀（命宮＝核心實體／品牌、父母＝治理／金主／監管、事業＝能力／產品運營、財帛＝資金／估值、田宅＝基建／資料、子女＝衍生產品／用戶、交友＝生態夥伴、遷移＝外部市場／監管、福德＝願景／信任、疾厄＝系統健康／運作風險），並明確說明此為功能映射而非人類命盤隱喻；不問人類牙科、婚姻或子女問題。
   - 若盤面時間校正偏移較大，於筆記中標明時間基準（傳統洛陽換算、民用時鐘或真太陽時）與情境假設。
8. **跨流派宮干四化透鏡**：
   - 全盤評估的 `chart_overview.cross_school_features` 提供宮干自化與飛星四化邊、原始方向（self／opposite／other）、對宮往來邊，以及本命年干四化與宮干自化／對宮四化的結構連結。
   - 使用時明確標示透鏡；不同流派對向心／離心命名未必一致，應依原始方向欄位與盤面事實核對，不宣稱完整流派規則引擎。
9. **個案統計（可選）**：
   - 使用 `python3 -m scripts.kb.case_statistics` 的 `init`、`add-case`、`import`、`summary`、`query`、`temporal`、`export`、`validate`。僅使用已同意或公開來源的個案，不自動匯入個人筆記本資料。
   - 統計查詢僅計 `outcome_status='occurred'`；對照組與缺席事件分開記錄。小型樣本與選擇偏差會使比率／lift 不穩定，結果只作探索性核對，不構成準確率、因果或命中率證明。

## 對話對應

- 「幫我開一個人／家人」→ `people create`，記錄稱謂、關係、出生資料與不確定性。
- 「問 2029 流年事業方向」→ `context` → `chart cast`（必要時 `chart.timeline`／`check_boundary`）→ `whole_chart_assessment --focus-domain career` → 先提問，再依回覆修訂。
- 「記低觀察：實際轉換部門」→ `observation add`，自動或明確連結對應 reading。
- 「改為更保守，補回田宅宮」→ `reading revise`，保留先前版本與 `revision_of`。
- 「比較今次與上次」→ `compare --kind reading` 或查看 `context.last_reading_diff`。
- 「用校正時辰／人盤再看」→ `person scenario-add` 後重新 `chart cast`，在 reading 記錄情境、盤別與 `time_correction`。
- 「找回先前問過的搬遷」→ `search --query 搬遷`。
- 「備份／匯出」→ `backup create`／`export note`。

## 安全與誠實界線

- 不可虛構出生資料、星曜位置、事件或引用；所有盤面事實來自確定性工具，來源陳述來自知識庫。
- 不可宣稱固定宿命、精確事件年份、預測準確率、命中率、學習權重或專家審核。
- 健康、財務、法律、感情等重大決定只作條件性整理與提問；醫療內容不構成診斷或治療建議，如有不適或風險請諮詢合資格專業人士。
- 匯出或分享前提醒使用者移除可識別個人資料；本機備份與 `var/` 不應提交至版本控制。
