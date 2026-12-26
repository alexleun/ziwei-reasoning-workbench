# 私隱與出生資料政策

出生日期／時間／地點、性別、人生事件及 session transcripts 屬敏感個人資料。本 scaffold 以 **local-first** 為預設，不會主動連網、發送 telemetry 或上傳資料。所有推理只作條件性研究方向與自我反思，不作宿命或專業判斷（見 `docs/FOUNDATIONS.md`）。

## 本機優先預設

- Sessions 儲存在本地、已加入 gitignore 的 `var/sessions/`。
- 不可 commit 真實出生資料、個人事件或 session logs。
- 分享機器或 repo 前，先檢查及刪除本地 sessions。
- 任何含真實資料的本地儲存都應有備份及存取控制。

## 如日後考慮 hosted／public deployment

Hosted service 不屬於本 scaffold，亦不可在未經獨立私隱／安全審查下部署。最少需覆蓋：

- 明確同意及合法基礎；
- 資料最小化、保留期限及刪除；
- 傳輸中及靜態加密；
- 存取控制、日誌／遮蔽及事故應變；
- 第三方處理者／地區條款；
- 用戶匯出及帳戶刪除；
- 未成年／脆弱使用者保障及濫用處理。

## 分享前檢查

分享報告或 session 前，除非當事人明確同意，否則移除姓名、精確出生資料、地點、健康、關係、財務及其他可識別人生事實。
