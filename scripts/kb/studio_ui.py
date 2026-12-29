"""本機個人與家族紫微筆記本 UI 伺服器（適合平板／LAN 使用）。

獨立於只綁定 127.0.0.1 的 workbench.py；此 UI 預設綁定 0.0.0.0:8790（可用設定、
環境變數或 CLI 覆蓋），支援響應式平板瀏覽器，不使用外部 CDN 或網絡請求，並與
對話式 Agent 工作流共用本機 studio 儲存。
"""
from __future__ import annotations

import argparse
import errno
import json
import os
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from scripts.kb import studio
from scripts.kb.studio import StudioError
from zwds.render import render_chart_svg

DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 8790
DEFAULT_TOKEN_ENV = "ZWDS_STUDIO_UI_TOKEN"
DEFAULT_HOST_ENV = "ZWDS_STUDIO_UI_HOST"
DEFAULT_PORT_ENV = "ZWDS_STUDIO_UI_PORT"


class StudioUIError(RuntimeError):
    """Raised for Studio UI binding/config errors."""


def resolve_ui_binding(
    studio_dir: Path | str | None = None,
    *,
    host: str | None = None,
    port: int | None = None,
    token: str | None = None,
) -> dict[str, Any]:
    cfg = studio.get_config(studio_dir)
    ui_cfg = cfg.get("ui") if isinstance(cfg.get("ui"), dict) else {}
    resolved_host = (
        host
        or os.environ.get(DEFAULT_HOST_ENV)
        or ui_cfg.get("host")
        or DEFAULT_HOST
    )
    raw_port: Any = (
        port if port is not None else
        os.environ.get(DEFAULT_PORT_ENV, ui_cfg.get("port", DEFAULT_PORT))
    )
    try:
        resolved_port = int(raw_port)
    except (TypeError, ValueError) as exc:
        raise StudioUIError(f"invalid Studio UI port: {raw_port!r}") from exc
    if isinstance(raw_port, bool) or resolved_port < 1 or resolved_port > 65535:
        raise StudioUIError("Studio UI port must be an integer 1..65535")
    resolved_token = token if token is not None else os.environ.get(DEFAULT_TOKEN_ENV, ui_cfg.get("access_token"))
    if isinstance(resolved_token, str) and not resolved_token.strip():
        resolved_token = None
    return {
        "host": str(resolved_host).strip() or DEFAULT_HOST,
        "port": resolved_port,
        "access_token": resolved_token,
        "studio_dir": str(studio._studio_dir(studio_dir)),
    }


def _candidate_lan_ips() -> list[str]:
    ips: list[str] = []
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        for info in infos:
            ip = info[4][0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except Exception:  # noqa: BLE001
        pass
    return sorted(ips)


def describe_urls(host: str, port: int) -> list[str]:
    if host in {"0.0.0.0", "::"}:
        ips = _candidate_lan_ips()
        return [f"http://{ip}:{port}" for ip in ips] or [f"http://<raspberry-pi-lan-ip>:{port}"]
    displayed = "127.0.0.1" if host in {"127.0.0.1", "localhost"} else host
    return [f"http://{displayed}:{port}"]


def _index_html() -> str:
    return r'''<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="theme-color" content="#0f172a">
<title>紫微斗數個人與家族筆記本 · Studio</title>
<style>
:root{--bg:#0b1220;--panel:#111c33;--panel2:#16233f;--line:#2c3d63;--text:#e8eefc;--muted:#9db0d4;--accent:#6ea8fe;--good:#4ade80;--warn:#fbbf24;--bad:#f87171}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{margin:0;padding:0;background:linear-gradient(180deg,#0b1222,#0f172a 45%,#0b1222);color:var(--text);font-family:"Noto Sans TC","PingFang TC","Microsoft JhengHei",system-ui,sans-serif;line-height:1.5;font-size:16px}
body{padding-bottom:env(safe-area-inset-bottom)}
.wrap{max-width:1400px;margin:0 auto;padding:16px 14px 64px}
h1{font-size:22px;margin:0 0 4px;letter-spacing:.3px}.sub{color:var(--muted);font-size:13px}
.top{display:flex;flex-direction:column;gap:10px;margin-bottom:12px}
.tabs{display:flex;gap:8px;overflow-x:auto;padding:2px 0 6px;-webkit-overflow-scrolling:touch;scrollbar-width:none}
.tabs::-webkit-scrollbar{display:none}
.tab{flex:0 0 auto;min-height:44px;padding:10px 14px;border-radius:999px;border:1px solid var(--line);background:var(--panel);color:var(--text);font:inherit;font-size:15px;font-weight:700}
.tab.active{background:linear-gradient(135deg,#2563eb,#0ea5e9);border-color:transparent;color:#fff}
.panel{display:none}.panel.active{display:block}
.layout{display:grid;grid-template-columns:minmax(280px,380px) minmax(0,1fr);gap:14px;align-items:start}
@media(max-width:900px){.layout{grid-template-columns:1fr}.wrap{padding:12px 10px 56px}h1{font-size:20px}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:14px;box-shadow:0 10px 28px rgba(0,0,0,.18);margin-bottom:14px}
.card h2{font-size:16px;margin:0 0 10px;color:#dbeafe}
label{display:block;font-size:13px;color:var(--muted);margin:10px 0 4px}
input,select,textarea{width:100%;background:var(--panel2);color:var(--text);border:1px solid var(--line);border-radius:10px;padding:12px;font:inherit;font-size:16px;min-height:46px}
textarea{min-height:96px;resize:vertical}
input:focus,select:focus,textarea:focus{outline:2px solid #3b82f6;border-color:transparent}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:10px}
@media(max-width:520px){.grid2{grid-template-columns:1fr}}
.btn{min-height:44px;border:0;border-radius:10px;padding:10px 14px;font:inherit;font-size:15px;font-weight:700;cursor:pointer;touch-action:manipulation}
.btn.primary{background:linear-gradient(135deg,#2563eb,#0ea5e9);color:#fff}
.btn.ghost{background:#1e293b;color:var(--text);border:1px solid var(--line)}
.actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
.list-item{border:1px solid var(--line);background:var(--panel2);border-radius:12px;padding:12px;margin-top:8px;display:flex;gap:8px;align-items:center;justify-content:space-between;flex-wrap:wrap}
.list-item button{min-height:40px;padding:8px 12px}
.muted{color:var(--muted);font-size:13px}.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;white-space:pre-wrap;word-break:break-word}
pre.out{background:#0b1326;border:1px solid var(--line);border-radius:12px;padding:12px;white-space:pre-wrap;word-break:break-word;font-size:13px;max-height:560px;overflow:auto}
.svg-box{background:#fff;border-radius:12px;padding:6px;overflow:auto;-webkit-overflow-scrolling:touch}
.svg-box svg{width:100%;height:auto;min-width:680px;max-width:100%;display:block;touch-action:pan-x pan-y}
.error{background:#3b1219;border:1px solid #7f1d1d;color:#fecaca;border-radius:12px;padding:10px 12px;margin-bottom:12px;white-space:pre-wrap}
.pill{display:inline-block;padding:3px 9px;border-radius:999px;background:#1e293b;border:1px solid var(--line);font-size:12px;color:#c7d2fe;margin-right:6px}
.timeline{border-left:2px solid var(--line);margin-left:6px;padding-left:12px}
.reading{border:1px solid var(--line);border-radius:12px;padding:10px;margin:8px 0;background:var(--panel2)}
.hidden{display:none!important}.foot{color:var(--muted);font-size:12px;margin-top:16px}
</style>
</head>
<body>
<div class="wrap">
<header class="top">
  <div><h1>紫微斗數個人與家族筆記本</h1><div class="sub">對話式本機筆記本 · 資料只存本機 · 對應 <span id="studioPath">var/studio</span></div></div>
  <nav class="tabs" aria-label="Studio sections">
    <button class="tab active" data-tab="people">People/Family</button>
    <button class="tab" data-tab="chart">Chart</button>
    <button class="tab" data-tab="thread">Thread/Journal</button>
    <button class="tab" data-tab="compare">Compare</button>
    <button class="tab" data-tab="sources">Sources/Notes</button>
    <button class="tab" data-tab="export">Export/Backup</button>
  </nav>
</header>
<div id="error" class="error hidden"></div>

<section id="panel-people" class="panel active">
  <div class="layout">
    <div class="card">
      <h2>新增人物 / 家人</h2>
      <label>名稱</label><input id="pName" placeholder="例如：本人 / 母親">
      <div class="grid2">
        <div><label>關係</label><input id="pRel" placeholder="self / mother / father..."></div>
        <div><label>性別</label><select id="pGender"><option value="male">male</option><option value="female">female</option></select></div>
      </div>
      <div class="grid2">
        <div><label>曆法</label><select id="pCal"><option value="solar">solar</option><option value="lunar">lunar</option></select></div>
        <div><label>日期</label><input id="pDate" type="date"></div>
      </div>
      <div class="grid2">
        <div><label>時間 HH:MM</label><input id="pTime" placeholder="12:00"></div>
        <div><label>時辰（可選）</label><input id="pBranch" placeholder="子/丑/寅..."></div>
      </div>
      <label>地點</label><input id="pLoc" value="洛陽">
      <label>時間校正模式</label><select id="pCorr"><option value="trad_luoyang">trad_luoyang（傳統洛陽基準）</option><option value="clock">clock（民用時鐘）</option><option value="true_solar_time">true_solar_time（真太陽時＋均時差）</option></select>
      <label>出生不確定性 / 備註</label><input id="pUnc" placeholder="例如：時辰未確定 / 父母告知...">
      <div class="actions"><button class="btn primary" id="pCreateBtn">建立人物</button><button class="btn ghost" id="pRefreshBtn">重新載入</button></div>
    </div>
    <div class="card"><h2>人物 / 家族</h2><div id="peopleList" class="muted">載入中...</div><div id="personDetail" class="mono" style="margin-top:12px"></div></div>
  </div>
</section>

<section id="panel-chart" class="panel">
  <div class="card">
    <h2>命盤</h2>
    <div class="grid2">
      <div><label>人物 ID</label><input id="cPerson" placeholder="person-..."></div>
      <div><label>Chart Scenario</label><select id="cScenario"><option value="">default</option></select></div>
    </div>
    <div class="grid2">
      <div><label>盤別</label><select id="cPan"><option value="heaven">heaven</option><option value="earth">earth</option><option value="human">human</option></select></div>
      <div></div>
    </div>
    <div class="grid2">
      <div><label>年份（流年/流月）</label><input id="cYear" type="number" inputmode="numeric" placeholder="2029"></div>
      <div><label>月份（流月）</label><input id="cMonth" type="number" inputmode="numeric" placeholder="6"></div>
    </div>
    <div class="actions"><button class="btn primary" id="cLoadBtn">排盤 / 載入</button></div>
    <div id="cMeta" class="mono" style="margin-top:10px"></div>
    <div id="cSvg" class="svg-box" style="margin-top:10px"></div>
  </div>
  <div class="card">
    <h2>由對話建立問事 Thread</h2>
    <div class="grid2">
      <div><label>人物 ID</label><input id="tPerson" placeholder="person-..."></div>
      <div><label>主題</label><input id="tTopic" placeholder="career / family / health..."></div>
    </div>
    <label>問題 / 題目</label><textarea id="tQuestion" placeholder="例如：2029 流年事業方向？"></textarea>
    <div class="actions"><button class="btn primary" id="tCreateBtn">建立 Thread</button></div>
  </div>
</section>

<section id="panel-thread" class="panel">
  <div class="layout">
    <div class="card">
      <h2>Threads</h2>
      <div class="actions"><button class="btn ghost" id="tRefreshBtn">重新載入</button></div>
      <div id="threadList" class="muted" style="margin-top:8px">載入中...</div>
    </div>
    <div class="card">
      <h2>Thread / Journal</h2>
      <div id="threadTitle" class="muted">未選擇 thread</div>
      <div id="threadBody" class="timeline" style="margin-top:10px"></div>
      <div class="card" style="margin-top:14px">
        <h2>新增 Reading（自由文字）</h2>
        <label>問題</label><input id="rQuestion" placeholder="今次問事問題">
        <label>內容 / 解讀摘要</label><textarea id="rAnswer" placeholder="自由文字；個人模式不強制公開審核格式"></textarea>
        <div class="grid2">
          <div><label>年份</label><input id="rYear" type="number" inputmode="numeric"></div>
          <div><label>月份</label><input id="rMonth" type="number" inputmode="numeric"></div>
        </div>
        <div class="grid2">
          <div><label>修訂自 Reading ID（可選）</label><input id="rReviseOf" placeholder="revision_of reading_id"></div>
          <div><label>Chart Scenario ID（可選）</label><input id="rScenario" placeholder="primary / corrected"></div>
        </div>
        <div class="grid2">
          <div><label>Layers（逗號分隔）</label><input id="rLayers" placeholder="natal,annual,monthly"></div>
          <div><label>Pans（逗號分隔）</label><input id="rPans" placeholder="heaven,human"></div>
        </div>
        <label>結構欄位（可選 JSON，例如 unknowns/falsifiers/citations/source_notes）</label><textarea id="rExtra" placeholder='{"unknowns":["..."],"citations":["[entry/claim]"]}'></textarea>
        <div class="actions"><button class="btn primary" id="rAddBtn">記錄 Reading</button></div>
      </div>
      <div class="card" style="margin-top:14px">
        <h2>新增 Follow-up Observation</h2>
        <label>觀察 / 事後變化</label><textarea id="oText" placeholder="例如：轉換部門，尚未升職..."></textarea>
        <label>Linked Reading ID（可選；留空自動 link 最新 reading）</label><input id="oLinked" placeholder="reading-...">
        <div class="actions"><button class="btn primary" id="oAddBtn">記錄 Observation</button></div>
      </div>
    </div>
  </div>
</section>

<section id="panel-compare" class="panel">
  <div class="card">
    <h2>Compare Readings / Threads</h2>
    <div class="grid2">
      <div><label>Kind</label><select id="cmpKind"><option value="reading">reading</option><option value="thread">thread</option></select></div>
      <div><label>From ID</label><input id="cmpFrom" placeholder="reading-... 或 thread-..."></div>
    </div>
    <label>To ID</label><input id="cmpTo">
    <div class="actions"><button class="btn primary" id="cmpBtn">Compare</button></div>
    <pre id="cmpOut" class="out" style="margin-top:12px"></pre>
  </div>
</section>

<section id="panel-sources" class="panel">
  <div class="card">
    <h2>Studio Search / Notes</h2>
    <label>搜尋人物、thread、reading、observation、note</label>
    <div class="grid2">
      <div><input id="sQuery" placeholder="關鍵字"></div>
      <div><button class="btn primary" id="sBtn">搜尋</button></div>
    </div>
    <pre id="sOut" class="out" style="margin-top:12px"></pre>
    <label>新增 Note（需要 person_id 或 thread_id）</label>
    <div class="grid2"><input id="nPerson" placeholder="person_id（可選）"><input id="nThread" placeholder="thread_id（可選）"></div>
    <div class="grid2"><input id="nSourceId" placeholder="source_id（可選）"><input id="nCitation" placeholder="citation（可選）"></div>
    <textarea id="nText" placeholder="私人備註 / 原文 bookmark / 對某 hypothesis 的想法"></textarea>
    <div class="actions"><button class="btn primary" id="nAddBtn">記錄 Note</button></div>
  </div>
</section>

<section id="panel-export" class="panel">
  <div class="card">
    <h2>Export Reading Note</h2>
    <div class="grid2">
      <div><label>Thread ID</label><input id="eThread" placeholder="thread-..."></div>
      <div><label>Reading ID（可選）</label><input id="eReading" placeholder="reading-..."></div>
    </div>
    <label>格式</label><select id="eFormat"><option value="markdown">markdown</option><option value="json">json</option><option value="html">html</option></select>
    <div class="actions"><button class="btn primary" id="eBtn">匯出</button></div>
    <pre id="eOut" class="out" style="margin-top:12px"></pre>
  </div>
  <div class="card">
    <h2>Backup / Restore</h2>
    <div class="grid2">
      <div><label>Backup name（可選）</label><input id="bName" placeholder="backup-..."></div>
      <div><button class="btn primary" id="bBtn">建立本地備份</button></div>
    </div>
    <label>Restore backup path（本地 backups/...）</label><div class="grid2"><input id="bPath" placeholder="/path/to/backup"><button class="btn ghost" id="brBtn">Restore</button></div>
    <pre id="bOut" class="out" style="margin-top:12px"></pre>
  </div>
</section>
<footer class="foot">Personal Studio UI · local/iPad LAN only · no external CDN/network · data stays in local var/studio/</footer>
</div>
<script>
const $=id=>document.getElementById(id);
let currentThread=null;
function showError(msg){const e=$("error"); if(!msg){e.classList.add("hidden");e.textContent="";return;} e.textContent=msg; e.classList.remove("hidden");}
async function api(path,opts){const res=await fetch(path,opts); const data=await res.json().catch(()=>({ok:false,error:"invalid response"})); if(!res.ok||data.ok===false) throw new Error(data.error||("HTTP "+res.status)); return data;}
function jsonPost(path,payload){return api(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});}
function esc(v){return String(v??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));}
document.querySelectorAll(".tab").forEach(btn=>btn.addEventListener("click",()=>{
  document.querySelectorAll(".tab").forEach(b=>b.classList.toggle("active",b===btn));
  document.querySelectorAll(".panel").forEach(p=>p.classList.toggle("active",p.id==="panel-"+btn.dataset.tab));
  if(btn.dataset.tab==="thread") loadThreads();
  if(btn.dataset.tab==="people") loadPeople();
}));
async function loadPeople(){
  try{const d=await api("/api/studio/people"); $("studioPath").textContent=d.studio_dir||"var/studio";
    $("peopleList").innerHTML=d.people.length?d.people.map(p=>`<div class="list-item"><div><b>${esc(p.display_name)}</b><br><span class="muted">${esc(p.person_id)} · ${esc(p.relationship||"")}</span></div><button class="btn ghost" data-pid="${esc(p.person_id)}">詳情</button></div>`).join(""):"未有資料";
    $("peopleList").querySelectorAll("button[data-pid]").forEach(b=>b.addEventListener("click",async()=>{const p=await api("/api/studio/person?id="+encodeURIComponent(b.dataset.pid)); $("personDetail").textContent=JSON.stringify(p.person,null,2); $("cPerson").value=b.dataset.pid; $("tPerson").value=b.dataset.pid; await loadScenarios(b.dataset.pid);}));
  }catch(e){showError(e.message);}
}
$("pRefreshBtn").onclick=loadPeople;
$("pCreateBtn").onclick=async()=>{showError(""); try{
  const birth_data={calendar:$("pCal").value,date:$("pDate").value,gender:$("pGender").value,location:$("pLoc").value.trim()||"洛陽",correction_mode:$("pCorr").value};
  if($("pTime").value.trim()) birth_data.time=$("pTime").value.trim();
  if($("pBranch").value.trim()) birth_data.time_branch=$("pBranch").value.trim();
  const payload={display_name:$("pName").value.trim(),relationship:$("pRel").value.trim()||null,birth_data,birth_uncertainty:$("pUnc").value.trim()||null};
  const d=await jsonPost("/api/studio/person",{action:"create",payload}); showError(""); await loadPeople(); $("personDetail").textContent=JSON.stringify(d.person,null,2);
 }catch(e){showError(e.message);}};
async function loadScenarios(pid){try{ if(!pid){$("cScenario").innerHTML='<option value="">default</option>';return;} const p=await api("/api/studio/person?id="+encodeURIComponent(pid)); const rows=(p.person&&p.person.chart_scenarios)||[]; $("cScenario").innerHTML=rows.length?rows.map(s=>`<option value="${esc(s.scenario_id)}">${esc(s.scenario_id+" — "+(s.label||""))}</option>`).join(""):'<option value="">default</option>'; }catch(e){/* ignore scenario list errors until chart */}}
$("cPerson").addEventListener("change",()=>loadScenarios($("cPerson").value.trim()));
$("cLoadBtn").onclick=async()=>{showError(""); try{
  const pid=$("cPerson").value.trim(); if(!pid) throw new Error("請輸入人物 ID");
  const qs=new URLSearchParams({person_id:pid,pan:$("cPan").value}); if($("cScenario").value) qs.set("scenario_id",$("cScenario").value); if($("cYear").value) qs.set("query_year",$("cYear").value); if($("cMonth").value) qs.set("query_month",$("cMonth").value);
  const d=await api("/api/studio/chart?"+qs.toString()); const tc=d.time_correction||{}; $("cMeta").textContent=`scenario: ${d.scenario_id||""}\nchart_hash: ${d.chart_hash}\nevidence_id: ${d.evidence_id}\neffective: ${tc.effective_date||""} ${tc.effective_time||""} ${tc.hour_branch||""}\nlayers: ${(d.available_layers||[]).join(", ")}`; $("cSvg").innerHTML=d.svg||"<div class='muted'>no svg</div>";
 }catch(e){showError(e.message);}};
$("tCreateBtn").onclick=async()=>{showError(""); try{
  const payload={person_id:$("tPerson").value.trim(),topic:$("tTopic").value.trim(),title:$("tQuestion").value.trim().slice(0,40),original_question:$("tQuestion").value.trim()};
  if(!payload.person_id) throw new Error("請輸入人物 ID"); const d=await jsonPost("/api/studio/thread",{action:"create",payload}); currentThread=d.thread.thread_id; await loadThreads(); document.querySelector('.tab[data-tab="thread"]').click(); await loadThread(currentThread);
 }catch(e){showError(e.message);}};
async function loadThreads(){try{const d=await api("/api/studio/threads"); $("threadList").innerHTML=d.threads.length?d.threads.map(t=>`<div class="list-item"><div><b>${esc(t.title||t.thread_id)}</b><br><span class="muted">${esc(t.thread_id)} · ${esc(t.person_id)} · ${esc(t.status)}</span></div><button class="btn ghost" data-tid="${esc(t.thread_id)}">開啟</button></div>`).join(""):"未有 thread"; $("threadList").querySelectorAll("button[data-tid]").forEach(b=>b.addEventListener("click",()=>loadThread(b.dataset.tid)));}catch(e){showError(e.message);}}
$("tRefreshBtn").onclick=loadThreads;
async function loadThread(tid){showError(""); currentThread=tid; try{const d=await api("/api/studio/thread?id="+encodeURIComponent(tid)); const t=d.thread; $("threadTitle").innerHTML=`<span class="pill">${esc(t.thread_id)}</span><span class="pill">${esc(t.status)}</span> ${esc(t.title||"")}`;
  const rs=t.readings||[];
  const readings=rs.map(r=>{const meta=[esc(r.reading_id),esc(r.created_at||""),r.revision_of?("revises "+esc(r.revision_of)):"",r.chart_scenario_id?("scenario "+esc(r.chart_scenario_id)):"",r.chart_hash?("chart "+esc(r.chart_hash)):"",(r.layers&&r.layers.length)?("layers "+esc((r.layers||[]).join(","))):"",(r.pans&&r.pans.length)?("pans "+esc((r.pans||[]).join(","))):""].filter(Boolean).join(" · ");
    const sn=(r.source_notes?`<div class="muted">source_notes: ${esc(JSON.stringify(r.source_notes))}</div>`:"");
    return `<div class="reading"><div class="muted">${meta}</div><div><b>${esc(r.question||t.original_question||"")}</b></div><div style="white-space:pre-wrap">${esc(r.answer_summary||"")}</div>${sn}</div>`;}).join("");
  const obs=(t.observations||[]).map(o=>`<div class="reading"><div class="muted">obs ${esc(o.date)} · ${esc(o.observation_id)}${(o.linked_reading_ids&&o.linked_reading_ids.length)?(" · linked "+esc((o.linked_reading_ids||[]).join(","))):""}${o.auto_linked?" · auto":""}</div><div style="white-space:pre-wrap">${esc(o.text)}</div></div>`).join("");
  const notes=(t.notes||[]).map(n=>`<div class="reading"><div class="muted">note ${esc(n.created_at||"")}${n.citation?(" · "+esc(n.citation)):""}</div><div>${esc(n.text)}</div></div>`).join("");
  let diffHtml="";
  const latestRev=[...rs].reverse().find(r=>r.revision_of);
  if(latestRev){try{const cmp=await api("/api/studio/compare?kind=reading&from_id="+encodeURIComponent(latestRev.revision_of)+"&to_id="+encodeURIComponent(latestRev.reading_id)); diffHtml=`<div class="reading"><div class="muted">latest revision diff · ${esc(latestRev.revision_of)} → ${esc(latestRev.reading_id)}</div><div class="mono">${esc((cmp.changed_field_names||[]).join(", ")||"no field changes")}</div></div>`;}catch(e){}}
  $("threadBody").innerHTML=diffHtml+readings+obs+notes||"<span class='muted'>未有 readings/observations</span>"; $("eThread").value=tid;
 }catch(e){showError(e.message);}}
$("rAddBtn").onclick=async()=>{showError(""); try{if(!currentThread) throw new Error("先選 thread"); let extra={}; if($("rExtra").value.trim()) extra=JSON.parse($("rExtra").value); const payload={...extra,question:$("rQuestion").value.trim(),answer_summary:$("rAnswer").value.trim()}; if($("rYear").value) payload.query={year:Number($("rYear").value),...( $("rMonth").value?{month:Number($("rMonth").value)}:{})}; if($("rReviseOf").value.trim()) payload.revision_of=$("rReviseOf").value.trim(); if($("rScenario").value.trim()) payload.chart_scenario_id=$("rScenario").value.trim(); if($("rLayers").value.trim()) payload.layers=$("rLayers").value.split(",").map(x=>x.trim()).filter(Boolean); if($("rPans").value.trim()) payload.pans=$("rPans").value.split(",").map(x=>x.trim()).filter(Boolean); await jsonPost("/api/studio/reading",{thread_id:currentThread,payload}); await loadThread(currentThread); }catch(e){showError(e.message);}};
$("oAddBtn").onclick=async()=>{showError(""); try{if(!currentThread) throw new Error("先選 thread"); const payload={thread_id:currentThread,text:$("oText").value.trim()}; if($("oLinked").value.trim()) payload.linked_reading_ids=$("oLinked").value.split(",").map(x=>x.trim()).filter(Boolean); await jsonPost("/api/studio/observation",payload); await loadThread(currentThread); }catch(e){showError(e.message);}};
$("cmpBtn").onclick=async()=>{showError(""); try{const qs=new URLSearchParams({kind:$("cmpKind").value,from_id:$("cmpFrom").value.trim(),to_id:$("cmpTo").value.trim()}); const d=await api("/api/studio/compare?"+qs.toString()); $("cmpOut").textContent=JSON.stringify(d,null,2);}catch(e){showError(e.message);}};
$("sBtn").onclick=async()=>{showError(""); try{const d=await api("/api/studio/search?query="+encodeURIComponent($("sQuery").value.trim())); $("sOut").textContent=JSON.stringify(d,null,2);}catch(e){showError(e.message);}};
$("nAddBtn").onclick=async()=>{showError(""); try{const payload={text:$("nText").value.trim(),person_id:$("nPerson").value.trim()||null,thread_id:$("nThread").value.trim()||null}; if($("nSourceId").value.trim()) payload.source_id=$("nSourceId").value.trim(); if($("nCitation").value.trim()) payload.citation=$("nCitation").value.trim(); await jsonPost("/api/studio/note",payload); $("nText").value=""; $("sOut").textContent="note saved";}catch(e){showError(e.message);}};
$("eBtn").onclick=async()=>{showError(""); try{const d=await jsonPost("/api/studio/export",{thread_id:$("eThread").value.trim()||null,reading_id:$("eReading").value.trim()||null,format:$("eFormat").value}); $("eOut").textContent=`path: ${d.path}\n\n${d.content}`;}catch(e){showError(e.message);}};
$("bBtn").onclick=async()=>{showError(""); try{const d=await jsonPost("/api/studio/backup",{action:"create",name:$("bName").value.trim()||null}); $("bOut").textContent=JSON.stringify(d,null,2);}catch(e){showError(e.message);}};
$("brBtn").onclick=async()=>{showError(""); try{const d=await jsonPost("/api/studio/backup",{action:"restore",backup_path:$("bPath").value.trim()}); $("bOut").textContent=JSON.stringify(d,null,2);}catch(e){showError(e.message);}};
(async()=>{await loadPeople(); const init=new URLSearchParams(location.search); const pid=init.get("person"); const tid=init.get("thread"); if(pid){$("cPerson").value=pid; $("tPerson").value=pid; await loadScenarios(pid); document.querySelector('.tab[data-tab="chart"]').click();} if(tid){document.querySelector('.tab[data-tab="thread"]').click(); await loadThread(tid);} })();
</script>
</body>
</html>
'''


class StudioUIHandler(BaseHTTPRequestHandler):
    server_version = "ZiweiStudio/1.0"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return

    def _send(self, status: int, body: bytes, content_type: str, extra_headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, data: dict[str, Any], extra_headers: dict[str, str] | None = None) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", extra_headers)

    def _config_dir(self) -> Path | str | None:
        return getattr(self.server, "studio_dir", None)

    def _expected_token(self) -> str | None:
        override = getattr(self.server, "access_token", None)
        if override:
            return str(override)
        try:
            cfg = studio.get_config(self._config_dir())
            tok = (cfg.get("ui") or {}).get("access_token")
            return str(tok) if tok else None
        except Exception:  # noqa: BLE001
            return None

    def _authorized(self, parsed) -> tuple[bool, str | None]:
        expected = self._expected_token()
        if not expected:
            return True, None
        query = parse_qs(parsed.query)
        token = (query.get("token") or [None])[0]
        if token is None:
            token = self.headers.get("X-Studio-Token")
        if token is None:
            cookie = self.headers.get("Cookie") or ""
            for part in cookie.split(";"):
                if part.strip().startswith("studio_token="):
                    token = part.strip().split("=", 1)[1]
                    break
        if token != expected:
            return False, None
        headers = {"Set-Cookie": f"studio_token={expected}; Path=/; SameSite=Lax"}
        return True, headers.get("Set-Cookie")

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0 or length > 2_000_000:
            raise StudioUIError("request body size invalid")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise StudioUIError("request body must be a JSON object")
        return data

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        ok, cookie = self._authorized(parsed)
        if not ok:
            self._send_json(401, {"ok": False, "error": "access token required"})
            return
        extra = {"Set-Cookie": cookie} if cookie else None
        try:
            if path in {"/", "/index.html"}:
                self._send(200, _index_html().encode("utf-8"), "text/html; charset=utf-8", extra)
                return
            if path == "/api/studio/health":
                cfg = studio.get_config(self._config_dir())
                self._send_json(200, {
                    "ok": True,
                    "service": "ziwei-studio-ui",
                    "project": "ziwei-reasoning-workbench",
                    "surface": "personal-family-studio",
                    "studio_dir": str(studio._studio_dir(self._config_dir())),
                    "mode": cfg.get("mode"),
                    "ui_config": {"host": cfg["ui"].get("host"), "port": cfg["ui"].get("port")},
                    "token_required": bool(self._expected_token()),
                }, extra)
                return
            if path == "/api/studio/people":
                self._send_json(200, studio.people_list(self._config_dir()), extra)
                return
            if path == "/api/studio/person":
                pid = (query.get("id") or query.get("person_id") or [""])[0]
                self._send_json(200, studio.person_get(self._config_dir(), pid), extra)
                return
            if path == "/api/studio/chart":
                pid = (query.get("person_id") or [""])[0]
                if not pid:
                    raise StudioUIError("person_id query parameter required")
                scenario = (query.get("scenario_id") or [None])[0]
                pan = (query.get("pan") or query.get("pan_type") or ["heaven"])[0]
                query_doc: dict[str, Any] = {}
                for key in ("year", "month", "day"):
                    val = (query.get(f"query_{key}") or [None])[0]
                    if val not in (None, ""):
                        query_doc[key] = int(val)
                hour = (query.get("query_hour") or [None])[0]
                if hour:
                    query_doc["hour"] = hour
                res = studio.chart_cast(self._config_dir(), pid, scenario_id=scenario or None, pan_type=pan, query=query_doc or None)
                chart = res.get("chart")
                res["svg"] = render_chart_svg(chart, include_shensha=False) if isinstance(chart, dict) else ""
                self._send_json(200, res, extra)
                return
            if path == "/api/studio/scenarios":
                pid = (query.get("person_id") or [""])[0]
                pan = (query.get("pan") or ["heaven"])[0]
                self._send_json(200, studio.chart_scenarios(self._config_dir(), pid, pan_type=pan), extra)
                return
            if path == "/api/studio/threads":
                pid = (query.get("person_id") or [None])[0]
                status = (query.get("status") or [None])[0]
                topic = (query.get("topic") or [None])[0]
                self._send_json(200, studio.thread_list(self._config_dir(), person_id=pid, status=status, topic=topic), extra)
                return
            if path == "/api/studio/thread":
                tid = (query.get("id") or query.get("thread_id") or [""])[0]
                self._send_json(200, studio.thread_get(self._config_dir(), tid), extra)
                return
            if path == "/api/studio/compare":
                kind = (query.get("kind") or ["reading"])[0]
                from_id = (query.get("from_id") or [""])[0]
                to_id = (query.get("to_id") or [""])[0]
                self._send_json(200, studio.compare(self._config_dir(), kind=kind, from_id=from_id, to_id=to_id), extra)
                return
            if path == "/api/studio/search":
                q = (query.get("query") or [""])[0]
                pid = (query.get("person_id") or [None])[0]
                limit = int((query.get("limit") or ["50"])[0])
                self._send_json(200, studio.search(self._config_dir(), query=q, person_id=pid, limit=limit), extra)
                return
            if path == "/api/studio/config":
                self._send_json(200, {"ok": True, "config": studio.get_config(self._config_dir())}, extra)
                return
            self._send_json(404, {"ok": False, "error": "not found"}, extra)
        except (StudioError, StudioUIError, ValueError, json.JSONDecodeError) as exc:
            self._send_json(400, {"ok": False, "error": str(exc)}, extra)
        except Exception as exc:  # noqa: BLE001
            self._send_json(500, {"ok": False, "error": f"Internal error: {exc}"}, extra)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        ok, cookie = self._authorized(parsed)
        if not ok:
            self._send_json(401, {"ok": False, "error": "access token required"})
            return
        extra = {"Set-Cookie": cookie} if cookie else None
        try:
            data = self._read_json_body()
            if path == "/api/studio/person":
                action = data.get("action") or "create"
                payload = data.get("payload") if isinstance(data.get("payload"), dict) else data
                payload = dict(payload)
                if action in {"create", "update"} and not isinstance(payload.get("birth_data"), dict):
                    flat_birth = {}
                    for key in (
                        "calendar", "date", "time", "time_branch", "gender", "location",
                        "leap", "dst", "year_ganzhi", "correction_mode",
                        "longitude", "timezone_offset_minutes",
                    ):
                        if payload.get(key) not in (None, ""):
                            flat_birth[key] = payload.pop(key)
                    if flat_birth:
                        payload["birth_data"] = flat_birth
                if action == "create":
                    if not isinstance(payload.get("birth_data"), dict):
                        raise StudioUIError("person create requires birth_data (or flat birth fields)")
                    out = studio.person_create(self._config_dir(), **{k: v for k, v in payload.items() if k in {
                        "display_name", "birth_data", "relationship", "birth_uncertainty",
                        "chart_scenarios", "tags", "notes", "life_events",
                        "physiognomy_notes", "health_notes", "person_id",
                    }})
                elif action == "update":
                    pid = str(payload.get("person_id") or "")
                    if not pid:
                        raise StudioUIError("person update requires person_id")
                    out = studio.person_update(self._config_dir(), pid, **{k: v for k, v in payload.items() if k in {
                        "display_name", "relationship", "birth_data", "birth_uncertainty",
                        "chart_scenarios", "tags", "notes", "life_events",
                        "physiognomy_notes", "health_notes",
                    }})
                elif action == "scenario_add":
                    pid = str(payload.get("person_id") or "")
                    if not pid:
                        raise StudioUIError("scenario_add requires person_id")
                    overrides = {k: payload.get(k) for k in ("calendar", "date", "time", "time_branch", "gender", "location") if payload.get(k) not in (None, "")}
                    out = studio.scenario_add(
                        self._config_dir(), pid, label=payload.get("label"),
                        scenario_id=payload.get("scenario_id"),
                        birth_input=payload.get("birth_input") if isinstance(payload.get("birth_input"), dict) else None,
                        overrides=overrides, status=str(payload.get("status") or "candidate"),
                        notes=str(payload.get("notes") or ""),
                    )
                elif action == "scenario_update":
                    pid = str(payload.get("person_id") or "")
                    sid = str(payload.get("scenario_id") or "")
                    if not pid or not sid:
                        raise StudioUIError("scenario_update requires person_id and scenario_id")
                    overrides = {k: payload.get(k) for k in ("calendar", "date", "time", "time_branch", "gender", "location") if payload.get(k) not in (None, "")}
                    out = studio.scenario_update(
                        self._config_dir(), pid, sid, label=payload.get("label"),
                        birth_input=payload.get("birth_input") if isinstance(payload.get("birth_input"), dict) else None,
                        overrides=overrides, status=payload.get("status"),
                        notes=payload.get("notes"),
                    )
                elif action == "event_add":
                    pid = str(payload.get("person_id") or "")
                    if not pid:
                        raise StudioUIError("event_add requires person_id")
                    out = studio.life_event_add(
                        self._config_dir(), pid, description=str(payload.get("description") or ""),
                        date=payload.get("date"), age=payload.get("age"),
                        theme=payload.get("theme"), source=payload.get("source"),
                        tags=payload.get("tags"), event_id=payload.get("event_id"),
                    )
                else:
                    raise StudioUIError("unknown person action")
            elif path == "/api/studio/thread":
                action = data.get("action") or "create"
                payload = data.get("payload") if isinstance(data.get("payload"), dict) else data
                if action == "create":
                    out = studio.thread_create(self._config_dir(), **{k: v for k, v in payload.items() if k in {
                        "person_id", "topic", "title", "original_question", "tags", "thread_id",
                    }})
                elif action == "update":
                    tid = str(payload.get("thread_id") or "")
                    out = studio.thread_update(self._config_dir(), tid, **{k: v for k, v in payload.items() if k in {
                        "title", "topic", "status", "tags",
                    }})
                else:
                    raise StudioUIError("unknown thread action")
            elif path == "/api/studio/reading":
                tid = str(data.get("thread_id") or "")
                payload = data.get("payload") if isinstance(data.get("payload"), dict) else data
                if data.get("reading_id"):
                    out = studio.reading_revise(self._config_dir(), thread_id=tid, reading_id=str(data["reading_id"]), payload=payload)
                else:
                    out = studio.reading_add(self._config_dir(), thread_id=tid, payload=payload)
            elif path == "/api/studio/observation":
                out = studio.observation_add(
                    self._config_dir(), thread_id=str(data.get("thread_id") or ""),
                    text=str(data.get("text") or ""), date=data.get("date"),
                    linked_reading_ids=data.get("linked_reading_ids"), tags=data.get("tags"),
                    source=data.get("source"),
                )
            elif path == "/api/studio/note":
                out = studio.note_add(
                    self._config_dir(), text=str(data.get("text") or ""),
                    person_id=data.get("person_id"), thread_id=data.get("thread_id"),
                    source_id=data.get("source_id"), citation=data.get("citation"),
                    source_title=data.get("source_title"), tags=data.get("tags"),
                )
            elif path == "/api/studio/export":
                out = studio.export_note(
                    self._config_dir(), thread_id=data.get("thread_id"),
                    reading_id=data.get("reading_id"), fmt=str(data.get("format") or "markdown"),
                    output=data.get("output"),
                )
            elif path == "/api/studio/backup":
                action = data.get("action") or "create"
                if action == "create":
                    out = studio.backup_create(self._config_dir(), name=data.get("name"))
                elif action == "restore":
                    out = studio.backup_restore(self._config_dir(), backup_path=str(data.get("backup_path") or ""))
                else:
                    raise StudioUIError("unknown backup action")
            elif path == "/api/studio/config":
                out = {"ok": True, "config": studio.update_config(
                    self._config_dir(), mode=data.get("mode"), ui_host=data.get("ui_host"),
                    ui_port=data.get("ui_port"), access_token=data.get("access_token"),
                    clear_token=bool(data.get("clear_token")),
                )}
            else:
                self._send_json(404, {"ok": False, "error": "not found"}, extra)
                return
            self._send_json(200, out, extra)
        except (StudioError, StudioUIError, ValueError, json.JSONDecodeError) as exc:
            self._send_json(400, {"ok": False, "error": str(exc)}, extra)
        except Exception as exc:  # noqa: BLE001
            self._send_json(500, {"ok": False, "error": f"Internal error: {exc}"}, extra)


def make_studio_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    *,
    studio_dir: Path | str | None = None,
    access_token: str | None = None,
) -> ThreadingHTTPServer:
    try:
        server = ThreadingHTTPServer((host, int(port)), StudioUIHandler)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            raise StudioUIError(
                f"Studio UI port {port} is already in use on {host}; choose another port via "
                f"--port or config ui.port (e.g. 8787/8791/8848; check `ss -ltn`)"
            ) from exc
        raise StudioUIError(f"cannot bind Studio UI on {host}:{port}: {exc}") from exc
    server.studio_dir = str(studio._studio_dir(studio_dir)) if studio_dir is not None else None
    server.access_token = access_token
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="本機個人與家族紫微筆記本 UI (tablet/LAN friendly)")
    parser.add_argument("--studio-dir", default=None)
    parser.add_argument("--host", default=None, help="bind host; default config 0.0.0.0 for iPad LAN")
    parser.add_argument("--port", type=int, default=None, help="bind port; default config 8790")
    parser.add_argument("--token", default=None, help="optional access token/PIN for shared LAN")
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args(argv)
    try:
        binding = resolve_ui_binding(args.studio_dir, host=args.host, port=args.port, token=args.token)
        server = make_studio_server(
            binding["host"], binding["port"],
            studio_dir=args.studio_dir, access_token=binding["access_token"],
        )
    except StudioUIError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    port = server.server_address[1]
    urls = describe_urls(binding["host"], port)
    print("Zi Wei Studio UI ready:", ", ".join(urls), flush=True)
    print(f"bind: {binding['host']}:{port} · studio: {binding['studio_dir']} · token_required={bool(binding['access_token'])}", flush=True)
    print("Press Ctrl+C to stop.", flush=True)
    if args.open and urls:
        import webbrowser
        webbrowser.open(urls[0])
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
