# 快速開始

本專案是一個結合 Agent Skill 與知識庫的紫微斗數推理平台，使用 Python 3 與本機確定性工具運作。以下步驟適用於已取得本專案的使用者。

## 安裝與驗證

```bash
pip install -r requirements.txt
python3 -m scripts.kb.index build
python3 -m scripts.kb.agent_tools validate
```

`requirements.txt` 需要 `lunar_python` 與 `PyYAML`。驗證指令會顯示目前知識庫數量、時間層覆蓋情形、規則歧義摘要與規則稽核摘要。非互動環境可使用 `python3 -m scripts.kb.agent_tools validate --input-json '{}'` 或 `--no-stdin`；`validate`／`benchmark` 不會因未關閉的管線 stdin 而阻塞。

## 建立命盤

```bash
python3 -m scripts.kb.agent_tools chart.cast --input-json '{
  "birth": {"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"洛陽"},
  "query": {"year": 2027, "month": 6}
}'
```

可指定 `correction_mode` 控制時間校正：

- `trad_luoyang`（預設）：沿用 `time.city_offsets` 的傳統洛陽基準城市時差，不是現代時區資料。
- `clock`：採用當地民用時鐘時間，只按 `dst` 調整夏令時間。
- `true_solar_time`：以城市經度、標準時區與 NOAA/Spencer 均時差近似式換算現代真太陽時，並在 `chart_metadata` 標示 `equation_of_time_applied`；可用 `longitude` 與 `timezone_offset_minutes` 覆寫城市資料。

```bash
python3 -m scripts.kb.agent_tools chart.cast --input-json '{
  "birth": {"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"香港","correction_mode":"true_solar_time"},
  "compact": true
}'
```

之後可使用 `chart.state`、`chart.transform`、`chart.diff` 檢查指定時間層與盤別差異；使用 `chart.render`（SVG 或 `format: "html"`）或 `chart.render_html` 產生本機互動 HTML 檢視器；多年度流年或十二個月流月摘要使用 `chart.timeline`；出生時間接近時辰、日期或 DST 邊界時使用 `chart.check_boundary` 掃描 ±分鐘及校正模式敏感度。`chart.cast` 加上 `compact: true` 會附帶 `chart_metadata`、校正摘要與各時間層的 `layer_summaries`。

```bash
python3 -m scripts.kb.agent_tools chart.timeline --input-json '{
  "birth": {"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"洛陽"},
  "mode": "monthly", "year": 2027
}'

python3 -m scripts.kb.agent_tools chart.check_boundary --input-json '{
  "birth": {"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"香港"},
  "window_minutes": 60, "step_minutes": 15
}'
```

推理前可用確定性預檢檢查時間基準、年齡換算、必要時間層與星曜／四化／宮位聲稱：

```bash
python3 -m scripts.kb.reasoning_preflight \
  --birth-json '{"calendar":"solar","date":"1990-01-01","time":"12:00","gender":"male","location":"香港"}' \
  --source-time-branch 午 --time-scope timing --age 38 --age-basis nominal
```

`--time-scope` 接受 `natal`、`current`、`recent`、`timing`、`decision`、`event`、`historical`、`life_review`、`big_limit`、`annual`、`monthly`（別名如 `whole-life`、`history`）；`historical`／`life_review` 第一階段不預設強制時間層，若要下時間結論請加 `--required-layer` 或先排算對應時間層。`--claims-file` 可傳入 `{"claim_id":"...","star":"...","palace":"...","layer":"annual","sihua_type":"化忌"}` 列表作事實核對。

時間層資料：

- 流月層提供 `solar_date_range`，以農曆月為基礎，`basis` 為 `lunar_month`。
- 流日層提供農曆日對應的 `solar_date_range`，`start` 與 `end` 相同、`day_count` 為 1、`basis` 為 `lunar_day`。
- 流時層提供 `time_range`，包含 `start`、`end`（HH:MM）、`branch` 與 `basis="shichen_table"`。若僅提供 `hour_branch=子`，會列出自早子與夜子候選時段，不會自行猜測。
- 出生時間欄位可使用 `time` 或 `time_branch`；若兩者同時提供，系統會要求擇一。出生時間不確定時，請在分析輸出保留 `chart_scenarios` 與 `event_use_policy`。

## 查詢知識庫

```bash
python3 -m scripts.kb.agent_tools knowledge.search --input-json '{
  "kind": "clause", "work": "QUANSHU", "star": "紫微", "limit": 5
}'

python3 -m scripts.kb.agent_tools knowledge.search --input-json '{
  "kind": "rule", "work": "METHOD", "query": "紫府", "limit": 5
}'

python3 -m scripts.kb.agent_tools knowledge.get --input-json '{
  "kind": "clause", "id": "CL-QUANSHU-V1-010-01"
}'
```

規則檢索可使用 `ambiguity` 篩選（`none`、`low`、`medium`、`high`）。高歧義的傳統條文規則標記為 `background_only`，引用時須先核對原文，並依工具驗證要求提供語意檢視與具體來源。`knowledge.search` 支援 `compact: true` 與 `fields` 欄位投影；assertion 的長 `quote` 在搜尋卡片中為預覽，完整原文以 `knowledge.get` 取得。格名查詢（如 `石中隱玉`）會提供 `pattern_alias` 展開與建議查詢種類；條文的 `star` 篩選以 `subject.stars` 為主，避免因父 claim 其他句子誤配。

## 讓 Agent 使用本專案

1. 先閱讀 `.opencode/skills/ziwei-reasoning-workbench/SKILL.md`。
2. 所有盤面事實均透過 `scripts.kb.agent_tools` 的確定性工具取得。
3. 來源前提須引用知識庫中存在的條目、來源主張、規則或條文識別碼，並保留審核狀態。
4. 推理須提出至少兩個可區分的競爭假設，列明支持、反證、可證偽條件、未知與下一步查證方向。
5. 最後以 `evidence.validate` 檢查結構化輸出；使用工作階段時，先以 `session.call` 執行 `evidence.validate`，再以 `validated_output_ref` 記錄 `final_analysis`，並可用 `session.verify` 與 `session.replay` 檢查完整性與重現性。
6. 輸出可依情境採「問事短答」或「研究／稽核」模式（見 Skill）；前者精簡呈現焦點、方向、時間窗口與反證，後者保留完整結構化層與稽核紀錄。可複製的 JSON 請求速查表見 `.opencode/skills/ziwei-reasoning-workbench/SKILL.md` 的「JSON 速查表」。
7. 需要獨立審核時，可另以 `reasoning-critic` Skill 作單次對抗式審核（即時／回顧模式分離、最多 5 項發現、不改寫、不預測）；主要 Agent 裁決一次後停止。流程與測試方法見 [`REASONING_PROTOCOL.md`](REASONING_PROTOCOL.md)。

## 本機個人／家族筆記本與全盤評估

本專案另提供本機個人／家族筆記本、全盤主動評估與本機個案統計。所有個人資料只寫入 gitignored 的 `var/studio/` 與 `var/statistics/`：

```bash
python3 -m scripts.kb.studio people list
python3 -m scripts.kb.studio people create --name "本人" --date 1990-01-01 --time 12:00 --gender male --location 香港
python3 -m scripts.kb.studio thread create --person-id <person_id> --topic career --question "2027 事業方向？"
python3 -m scripts.kb.studio_ui --host 127.0.0.1 --port 8790
python3 -m scripts.kb.whole_chart_assessment --chart-file /tmp/chart.json --focus-domain career --time-scope historical
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite init
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite analyze --sample-limit 20
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite quality
python3 -m scripts.kb.case_statistics --db var/statistics/ziwei_cases.sqlite calibration --as-of-year 2026
```

完整說明見 [`STUDIO.md`](STUDIO.md) 與 [`personal-ziwei-studio` Skill](../.opencode/skills/personal-ziwei-studio/SKILL.md)；系統化推理預檢、提問者迴圈與 critic 流程見 [`REASONING_PROTOCOL.md`](REASONING_PROTOCOL.md)。

## 匯入自有合法來源

本專案未包含完整命理知識庫。若您擁有公開領域、原創或已獲合法授權的資料，請依 [`AGENT_ONBOARDING.md`](AGENT_ONBOARDING.md) 準備 JSON，再執行：

```bash
python3 -m scripts.kb.import_source --input-file your_source.json
python3 -m scripts.kb.index build
python3 -m scripts.kb.agent_tools validate
```

匯入時必須提供 `rights_confirmed: true` 與非空 `license`，並保留來源標示與授權資訊。

## 使用注意

- 所有內容均為草稿，機器驗證只檢查結構、引用、來源與一致性，不驗證語意推論是否正確。
- 出生資料、個人事件、健康資料與工作階段記錄屬敏感資料，請避免提交至版本控制，分享前應移除可識別資料。
- 本專案僅供研究、學習與自我反思，不構成醫療、法律、財務、感情或其他專業建議。
