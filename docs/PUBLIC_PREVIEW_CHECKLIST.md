# 公眾使用前檢查清單

**目前狀態：private clean-room review — 公眾使用前高優先項目已完成；實際 GitHub visibility 變更／公開發佈仍需 owner 另行執行。**

本清單為公開發佈前準備；本 repo 不會自動改成 public，亦未建立 website、hosted service 或對外公告。

## 發佈 gates

- [x] **來源權利／授權已審視**：目前主要古籍來源為公有領域《紫微斗數全書》（Wikisource 頁面標示清朝作品、作者逝世逾百年且 1931 年前出版）；`docs/kb/sources/QUANSHU.meta.yaml` 保留 source URL、revision ID、license／attribution 資料。METHOD／baseline／study／rules 為 project-authored 原創 draft；冇 modern copyrighted annotations／translations／王亭之原文。公開發佈前仍應確認版本、司法管轄區及 Wikisource attribution 要求。
- [x] **公眾 onboarding 清晰**：`README.md`、`docs/QUICKSTART.md`、`docs/AGENT_ONBOARDING.md` 以繁體中文說明本 repo 是 Agent Skill + Clean-room KB 平台、沒有完整 corpus、clone 後應如何使用及 BYO import 合法來源。
- [x] **Clean-room scan／tests**：`python3 -m scripts.check full` 通過；repo 不含第三方 PDF／DOCX／全文轉錄、舊王亭之 derived corpus、真實個人 case／session logs。所有新 KB 內容維持 draft。
- [x] **`LICENSE`／`NOTICE.md` 已檢查**：MIT License 及 clean-room 來源政策保留；BYO importer 要求 `rights_confirmed: true` 及非空 `license`。
- [x] **安全／私隱政策**：`docs/SAFETY.md`、`docs/PRIVACY.md` 已更新為繁體中文；README、quickstart 及工作台載明研究／學習／自我反思用途，不是 expert system、不提供專業建議、不聲稱 accuracy／fixed destiny。
- [x] **Human/owner review gate**：owner 已指示不作 human-expert review 或 sub-agent expert review；改以 deterministic validation、source-anchor checks、system tests、draft 狀態及公眾限制披露處理。冇 expert-level accuracy 或 independent validation 宣稱。
- [x] **Tests／validators**：`python3 -m scripts.check full`、`openspec validate --specs --strict`、系統 smoke checks 全部通過（見 `docs/reports/`）。
- [x] **BYO import 已用 synthetic source 測試**：rights/license 拒絕、import、index rebuild、search/citation 測試通過。
- [x] **Session logs／資料路徑 gitignored**：`var/`、session transcripts、個人資料不入 git；`docs/PRIVACY.md` 說明敏感資料處理。
- [x] **部署決定**：本階段定位為 **local-first 公眾 clean-room preview（GitHub repo 形式）**；唔建立 hosted website／帳戶／telemetry。日後 hosted／公開服務需另做私隱、安全、濫用及成本審查。
- [x] **Owner sign-off（release readiness）**：owner 已指示完成公眾使用前高優先項目、繁體中文介面／文件及原創中州派方法規則；**實際更改 repo visibility／公開發佈仍由 owner 另行執行**。

## 目前已交付

- Clean-room deterministic engine／tools／skill／docs／tests。
- 公有領域《紫微斗數全書》匯入、190 draft clauses、1,216 refined semantic draft rules、1,768 broad claim rules。
- 原創 `METHOD` 98 entries／assertions／rules，含 25 條中州派方法啟發原創規則（自己文字，非複製）。
- 共 4,008 draft rules、871 entries、2,497 claims、391 assertions、190 clauses。
- BYO source importer 及繁體中文 onboarding／quickstart。
- 高優先 audit hardening：semantic review provenance／hard gate、`validated_output_ref` final-analysis audit、session verify/replay。
- `docs/SAFETY.md`、`docs/PRIVACY.md`、`docs/PUBLIC_PREVIEW_CHECKLIST.md`、`docs/QUICKSTART.md`。
