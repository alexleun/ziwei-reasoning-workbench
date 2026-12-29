# 本機個人與家族紫微筆記本

本專案提供本機優先的個人／家族紫微筆記本，適合以對話方式整理命盤情境、問事紀錄、修訂與後續觀察。所有個人資料只寫入 gitignored 的 `var/studio/`；命盤計算仍由 `scripts.kb.agent_tools` 的確定性工具提供，知識庫檢索仍保留來源與草稿狀態。

## 主要功能

- **本機儲存**：人物與家族成員、出生資料與不確定性、盤別情境（`chart_scenarios`）、問事 Thread、解讀 Reading、修訂鏈（`revision_of`）、觀察 Observation、來源備註 Note、人生事件與筆記。
- **對話式工作流**：先載入 `context`，再排盤、執行全盤主動評估、提出可回答問題、記錄觀察與追加修訂；不覆寫先前版本解讀。
- **盤別與時間情境**：支援 `trad_luoyang`、`clock`、`true_solar_time` 校正模式，並在解讀記錄 `chart_scenario_id`、`chart_hash`、`chart_evidence_id`、`layers`、`pans`、`birth_input` 與 `time_correction`。
- **全盤主動評估**：`scripts.kb.whole_chart_assessment` 掃描十二宮、主星、借星、四化與煞曜，產生十一個生活領域訊號、優先提問與跨流派宮干四化透鏡；支援人類與非人類／實體盤（`subject_type="entity"`）。
- **本機個案統計**：`scripts.kb.case_statistics` 以 SQLite 儲存自願提供或已授權的個案與事件，提供探索性列聯查詢、時間層核對、匯出與驗證；不作準確率、因果或命中率證明。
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
  "birth": {"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"洛陽"}
}' > /tmp/chart_envelope.json
python3 -m scripts.kb.whole_chart_assessment \
  --chart-file /tmp/chart_envelope.json --focus-domain career --focus-domain wealth

# 記錄第一階段解讀（先列問題與未知）與後續修訂
python3 -m scripts.kb.studio reading add --thread-id <thread_id> --payload-json '{
  "question":"2027 流年事業方向？",
  "answer_summary":"初步訊號與待確認問題...",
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

- `chart_overview`：十二宮摘要、四化位置、空宮、煞曜宮位、可用時間層、時間校正摘要與跨流派透鏡（`cross_school_features`）。
- `domain_assessments`：`self`、`career`、`wealth`、`relationship`、`family`、`social`、`migration`、`inner`、`education`、`safety`、`health` 十一個領域的優先級、訊號與具體提問。
- `top_questions`、`focus_question` 與 `agent_protocol`：先以簡短焦點與問題收集事實，再依回覆更新。

跨流派透鏡以標準十干四化表計算宮干自化、宮干飛星邊、對宮往來與本命年干四化的結構連結；不同流派對方向命名未必一致，使用時應明確標示透鏡，並以原始方向欄位與盤面事實核對。`health` 領域只提供一般作息、壓力與檢查討論方向，不構成醫療診斷或治療建議。

## 非人類／實體盤

以 `--subject-type entity`（或 API `subject_type="entity"`）使用功能宮位映射：命宮＝核心實體／品牌、父母＝治理／金主／監管、事業＝能力／產品運營、財帛＝資金／估值、田宅＝基建／資料、子女＝衍生產品／用戶、交友＝生態夥伴、遷移＝外部市場／監管、福德＝願景／信任、疾厄＝系統健康／運作風險。此為約定俗成的功能隱喻，不是人類命盤等價；使用時應在筆記標明映射與時間基準假設。

## 本機個案統計

```bash
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite init
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite add-case --input-file case.json
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite summary
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite \
  query --feature-key "palace.疾厄宮.main_stars" --feature-value "太陽|巨門" --domain health
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite temporal
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite validate
```

僅使用具有合法來源與同意狀態的個案：`source_type` 可為 `public_case`（須附 `source_url` 且 `consent_status=public_published`）、`owner_consented`（`owner_consent`）、`anonymized_research` 或 `synthetic_test`（`synthetic`）。`query` 僅把 `outcome_status='occurred'` 計入結果，缺席與對照事件分開記錄；`temporal` 產生大限與流年層的事實摘要。小樣本、選擇偏差、出生時間精度與流派差異皆可能影響結果，所有統計只作探索性核對。

## 隱私與資料位置

- `var/studio/`：人物、Thread、解讀、觀察、備註、匯出與備份，已列入 `.gitignore`。
- `var/statistics/`：本機個案統計 SQLite，已列入 `.gitignore`。
- `var/sessions/`：Agent 工具工作階段紀錄，已列入 `.gitignore`。
- 請勿提交個人出生資料、健康資料、人生事件或工作階段紀錄；分享前請移除可識別資料。
