# 本機個人與家族紫微筆記本

本專案提供本機優先的個人／家族紫微筆記本，適合以對話方式整理命盤情境、問事紀錄、修訂與後續觀察。所有個人資料只寫入 gitignored 的 `var/studio/`；命盤計算仍由 `scripts.kb.agent_tools` 的確定性工具提供，知識庫檢索仍保留來源與草稿狀態。

## 主要功能

- **本機儲存**：人物與家族成員、出生資料與不確定性、盤別情境（`chart_scenarios`）、問事 Thread、解讀 Reading、修訂鏈（`revision_of`）、觀察 Observation、來源備註 Note、人生事件與筆記。
- **對話式推理工作流**：先載入 `context`、界定問題框架與 `time_scope`，再排盤、執行確定性預檢與全盤主動評估、提出可區分假設與可回答問題、記錄觀察／提問回覆並追加一次差異修訂；不覆寫先前版本解讀。
- **盤別與時間情境**：支援 `trad_luoyang`、`clock`、`true_solar_time` 校正模式，並在解讀記錄 `chart_scenario_id`、`chart_hash`、`chart_evidence_id`、`layer_hashes`、`chart_query`、`layers`、`pans`、`birth_input` 與 `time_correction`。
- **推理預檢與可選 critic**：`scripts.kb.reasoning_preflight` 檢查來源時辰與 DST／時差／換日衝突、虛歲／實歲換算、必要時間層與星曜／四化／宮位聲稱；`reasoning-critic` Skill 提供單次獨立審核（即時／回顧模式分離、最多 5 項發現、不改寫）。
- **全盤主動評估**：`scripts.kb.whole_chart_assessment` 掃描十二宮、主星、借星、四化與煞曜，產生十一個生活領域訊號、優先提問與跨流派宮干四化透鏡；支援人類與非人類／實體盤（`subject_type="entity"`）、焦點領域排序、完整 probes、時間層證據與 `--time-scope historical|life_review` 措辭調整。
- **本機個案統計**：`scripts.kb.case_statistics` 以 SQLite 儲存具合法來源與明確同意的個案、事件與預測，提供探索性列聯查詢、大限／流年／流月時間層核對、預測回溯、品質報告、校準摘要、匿名 Studio 匯入與匯出驗證；不作準確率、因果或機率校準證明。
- **Companion UI**：`scripts.kb.studio_ui` 提供無外部 CDN 的響應式本機網頁介面，適合平板或區網使用。

## 快速開始

```bash
# 建立人物與問事 Thread
python3 -m scripts.kb.studio people create \
  --name "本人" --relationship self --calendar solar \
  --date 1990-01-01 --time 12:00 --gender male --location 香港 \
  --correction-mode true_solar_time

python3 -m scripts.kb.studio thread create \
  --person-id <person_id> --topic career --question "2027 流年事業方向？"

# 讀取上下文與排盤（含情境）
python3 -m scripts.kb.studio context --person-id <person_id> --thread-id <thread_id>
python3 -m scripts.kb.studio chart cast <person_id> --scenario primary \
  --pan heaven --query-year 2027 --query-month 6

# 由盤面執行全盤主動評估（可指定單一或多個焦點領域）
python3 -m scripts.kb.agent_tools chart.cast --input-json '{
  "birth": {"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"洛陽"},
  "query": {"year": 2027}
}' > /tmp/chart_envelope.json
python3 -m scripts.kb.reasoning_preflight \
  --chart-file /tmp/chart_envelope.json --time-scope annual \
  --source-time-branch 午 --claims-file claims.json
python3 -m scripts.kb.whole_chart_assessment \
  --chart-file /tmp/chart_envelope.json --focus-domain career --focus-domain wealth

# 記錄第一階段解讀（先列問題與未知）與後續修訂
python3 -m scripts.kb.studio reading add --thread-id <thread_id> --payload-json '{
  "question":"2027 流年事業方向？",
  "answer_summary":"初步訊號與待確認問題...",
  "time_scope":"annual","subject_type":"human","age_basis":"nominal",
  "hypotheses":[{"id":"H1","claim":"...","falsifier":"..."}],
  "falsifiers":["..."],
  "questions_for_owner":["目前職責是否包含跨部門決策？"]
}'
python3 -m scripts.kb.studio observation add --thread-id <thread_id> \
  --text "今年轉換部門，尚未升職" --date 2026-12-29
python3 -m scripts.kb.studio reading revise --thread-id <thread_id> \
  --reading-id <reading_id> --payload-json '{"answer_summary":"修訂後的方向與差異..."}'

# 匯出、備份與還原
python3 -m scripts.kb.studio export note --thread-id <thread_id> --format markdown
python3 -m scripts.kb.studio backup create --name backup-local
python3 -m scripts.kb.studio backup restore var/studio/backups/backup-local
```

## Companion UI

```bash
# 預設綁定 0.0.0.0:8790；如只在本機使用可改 --host 127.0.0.1
python3 -m scripts.kb.studio_ui --host 127.0.0.1 --port 8790
# 區網使用可加 --token PIN 或環境變數 ZWDS_STUDIO_UI_TOKEN
python3 -m scripts.kb.studio_ui --host 0.0.0.0 --port 8790 --token 123456
```

開啟 `http://127.0.0.1:8790`（或區網 IP:8790）。UI 與 CLI 共用 `var/studio/`，不載入任何外部 CDN 或網絡資源。若部署於區網，請加上存取 token、限制防火牆來源，不要直接暴露至公開互聯網。

## 個人模式與嚴格模式

- **個人模式（預設 `mode: personal`）**：接受自由文字與部分欄位，適合本機筆記；命盤事實仍以確定性工具為準。
- **嚴格模式（`mode: strict` 或 `reading add/revise --strict-mode`）**：要求 `payload.structured_output` 並交由 `evidence.validate` 檢查，保存驗證收據。嚴格模式不會把草稿內容升級為專家審核或刪除原有的不確定性。

## 全盤主動評估

`scripts.kb.whole_chart_assessment` 讀取 `chart.cast` 輸出或原始命盤 JSON，回傳：

- `chart_overview`：十二宮摘要、四化位置（`sihua_locations`／`sihua_map`）、空宮、煞曜宮位、可用時間層、`temporal_layers`（已排算大限／流年／流月的宮位與四化位置摘要）、時間校正摘要與跨流派透鏡（`cross_school_features`）。
- `domain_assessments`：`self`、`career`、`wealth`、`relationship`、`family`、`social`、`migration`、`inner`、`education`、`safety`、`health` 十一個領域的優先級、校準後 `focused_check`、訊號、完整 `follow_up_probes`、相關 `temporal_evidence` 與具體提問。
- `top_questions`、`focus_question` 與 `agent_protocol`：指定 `--focus-domain`（可重複或逗號分隔）時，焦點領域依序優先，非焦點填充最多 2 項，健康提問不劫持非健康焦點；未指定焦點時，只有健康訊號夠強才優先帶出健康提問。
- `--time-scope`：接受 `natal`、`current`、`recent`、`timing`、`decision`、`event`、`historical`、`life_review`、`big_limit`、`annual`、`monthly`（別名如 `history`、`whole-life`）；`historical`／`life_review` 會把目前／近年措辭改成相關時期或一生，仍須自行檢查提問是否貼合。

跨流派透鏡以標準十干四化表計算宮干自化、宮干飛星邊、對宮往來與本命年干四化的結構連結；不同流派對方向命名未必一致，使用時應明確標示透鏡，並以原始方向欄位與盤面事實核對。`health` 領域只提供一般作息、壓力與檢查討論方向，不構成醫療診斷或治療建議。

## 推理預檢、提問迴圈與 Studio metadata

```bash
python3 -m scripts.kb.reasoning_preflight \
  --birth-json '{"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"香港"}' \
  --source-time-branch 午 --time-scope timing --age 38 --age-basis nominal
# 或 --chart-file CHART --required-layer annual --claims-file claims.json
```

- **確定性預檢**：檢查問題框架與 `time_scope`、來源時辰與引擎 `time_correction`（DST／城市時差／換日）是否衝突、虛歲與實歲換算（實歲附可能年份範圍）、必要時間層是否已排算，以及結構化星曜／四化／宮位／時間層聲稱驗證（`verify_claim`／`verify_claims`）。`historical`／`life_review` 第一階段不預設強制時間層；若要下時間結論，須自行傳入 `--required-layer` 或先排算大限／流年／月層。高嚴重度問題須先解決或以情境列出，不得默默選定。
- **提問優先兩階段**：先以 3–6 行簡短焦點與最多 3–5 個高區辨問題收集事實（允許 unknown／否認），記錄為觀察後再作一次差異修訂（`reading revise` + `revision_of`）；未解項目留在 `unknowns`／`questions_for_owner`，不無限循環。
- **Studio 輕量 metadata**：Reading 可選 `time_scope`、`subject_type`、`age_basis`、`hypotheses`、`evidence_checks`、`questioner_answers`、`critic_audit`、`chart_query`、`layer_hashes`；`studio chart cast` 會回傳已排算時間層的 `layer_hashes`（`sha256:chart-layer-*`）。使用時間層時，記錄對應時間查詢排盤的 `chart_hash`／`evidence_id` 或 `layer_hashes`；`context`、搜尋與 Markdown／JSON／HTML 匯出會保留這些欄位。
- **觀察連結順序**：先建立新解讀，再新增觀察並以 `--linked-readings` 指定；省略連結只會自動連到最新既有解讀。必要時明確傳入空清單。
- **可選獨立 critic**：`reasoning-critic` 只在需要時作一次獨立審核；即時模式不得傳入已知結果，回顧模式須明確標示。Critic 最多回傳 5 項分級發現、證據連繫與更銳利提問，不改寫、不預測、不呼叫工具或再開子代理；主要 Agent 裁決一次（接受／附理由拒絕／交由 owner）並記錄 `critic_audit` 後停止。每次解讀最多一次（高風險僅在明確授權下第二次）。詳見 [`REASONING_PROTOCOL.md`](REASONING_PROTOCOL.md)。

## 非人類／實體盤

以 `--subject-type entity`（或 API `subject_type="entity"`）使用功能宮位映射：命宮＝核心實體／品牌、父母＝治理／金主／監管、事業＝能力／產品運營、財帛＝資金／估值、田宅＝基建／資料、子女＝衍生產品／用戶、交友＝生態夥伴、遷移＝外部市場／監管、福德＝願景／信任、疾厄＝系統健康／運作風險。此為約定俗成的功能隱喻，不是人類命盤等價；使用時應在筆記標明映射與時間基準假設。

## 本機個案統計

```bash
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite init
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite add-case --input-file case.json
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite import --input-file cases.json
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite summary
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite \
  query --feature-key "palace.疾厄宮.main_stars" --feature-value "太陽|巨門" --domain health
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite temporal
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite analyze --sample-limit 20
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite quality
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite validate

# 預測紀錄、回溯與描述性摘要（非準確率證明）
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite add-prediction --input-file prediction.json
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite predictions --status open
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite backtest --as-of-year 2026
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite calibration --as-of-year 2026

# 僅在明確同意下匿名匯入本機 Studio 人物／解讀時間窗口
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite import-studio \
  --person-id <person_id> --consent --consent-note "owner approved anonymized import"
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite sync-reading \
  --thread-id <thread_id> --consent [--reading-id <reading_id>] [--domain career] [--overwrite]

python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite export --output-file var/statistics/export.jsonl
```

僅使用具有合法來源與同意狀態的個案：`source_type` 可為 `public_case`（須附 `source_url` 且 `consent_status=public_published`）、`owner_consented`（`owner_consent`）、`anonymized_research` 或 `synthetic_test`（`synthetic`）。`query` 僅把 `outcome_status='occurred'` 計入結果，缺席與對照事件分開記錄。

- **時間層核對與月層**：`temporal` 為有日期／年份／可換算年齡的事件產生大限與流年層事實摘要（`domain_sihua_hits`、宮位／四化位置）；只有具精確 ISO `event_date` 的事件才以確定性農曆轉換與引擎流月查詢加入流月事實。流月規則覆蓋仍低，流月資料只作結構訊號；年齡換算按 nominal／actual 標示近似。
- **對照組分類與品質報告**：`summary` 與 `quality` 分開統計 `verified_public_negative_control`、`placeholder_no_event_control`、`synthetic_control` 與不一致對照證據。已驗證公開陰性對照須為 `case_role=control`、`source_type=public_case`、有 `source_url`，只含缺席事件且事件具 `verified_public_record`／`third_party_case_report` 及時間錨點；佔位無事件對照不可有事件；合成對照須為 `synthetic_test`。`validate` 會失敗於不一致對照證據。`quality` 回傳時間精度、出生品質、覆蓋缺口旗標與描述性限制。
- **預測與回溯**：`add-prediction`／`predictions` 儲存帶領域、方向、年份或年齡窗口、條件、反證、falsifier 與來源的條件性預測；`backtest --as-of-year YYYY` 只按日期／年齡窗口比對已記錄的 occurred 事件並寫入 `matched`／`not_matched`／`pending`／`unclear`，屬結構性比對，不是準確率證明。`calibration` 彙整狀態計數與按信心／領域的描述性摘要，並明示樣本小、配對偏差與非機率校準。
- **探索性摘要**：`analyze` 回傳角色／流派／事件覆蓋、各領域描述性 base rate 與特徵分布；不作顯著性、母體代表性或因果宣稱。
- **Studio 同意匯入**：`import-studio` 必須明確傳 `--consent`，讀取本機 Studio 人物 YAML，建立確定性的 `OWNER-ANON-*` 匿名個案（`source_type=owner_consented`、`consent_status=owner_consent`），把 `life_events` 映射為 `self_report` 事件並以關鍵詞推斷領域；不儲存 `display_name`／`person_id`，未同意時不寫入資料庫。`sync-reading` 同樣需要 `--consent`，把解讀 `timing_windows` 映射為條件性預測（`PRED-<reading_id>-NN`，從自由文字解析四位年份，可能需覆核）；無時間窗口時建立單一無窗口預測，不捏造日期；重複同步預設冪等，`--overwrite` 才覆寫。

小樣本、選擇偏差、出生時間精度、流派差異、對照組品質與多變數比較皆可能影響結果，所有統計、回溯與校準只作探索性核對，不構成準確率、命中率、因果或專業建議。

## 隱私與資料位置

- `var/studio/`：人物、Thread、解讀、觀察、備註、匯出與備份，已列入 `.gitignore`。
- `var/statistics/`：本機個案統計 SQLite，已列入 `.gitignore`。
- `var/sessions/`：Agent 工具工作階段紀錄，已列入 `.gitignore`。
- 請勿提交個人出生資料、健康資料、人生事件或工作階段紀錄；分享前請移除可識別資料。
