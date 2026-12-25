"""Local, dependency-free workbench for deterministic Zi Wei chart consultation.

Run:
    python3 -m scripts.kb.workbench
Then open http://127.0.0.1:8765 in a browser.

This is a thin local UI over the existing deterministic engine:
zwds.chart -> SVG renderer -> script.kb.consult -> script.kb.yishu reason.
It does not call the network, does not use learned weights, and does not
produce free-form divination text.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from scripts.kb import agent_tools as agent_tools_mod
from scripts.kb.consult import ConsultationError, build_consultation_packet
from scripts.kb.interpret import PALACE_ORDER, TOPIC_PALACES
from scripts.kb.provenance import ToolError, version_metadata
from scripts.kb.yishu import YishuReasoningError, build_reasoning_trace, render_reasoning_markdown
from zwds.chart import build_chart
from zwds.render import render_chart_svg
from zwds.rules import load_ruleset
from scripts.kb.common import ROOT

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
ALLOWED_LAYERS = {"natal", "annual", "big_limit", "monthly", "daily", "hourly"}
ALLOWED_CALENDARS = {"solar", "lunar"}
ALLOWED_GENDERS = {"male", "female"}
ALLOWED_PANS = {"heaven", "earth", "human"}
LOCAL_ONLY_HOSTS = {"127.0.0.1", "localhost"}


class WorkbenchError(RuntimeError):
    """Raised for invalid web-workbench input or deterministic engine errors."""


@lru_cache(maxsize=1)
def _ruleset() -> Any:
    return load_ruleset()


def _optional_int(value: Any, name: str) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise WorkbenchError(f"{name} 必須是整數")
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise WorkbenchError(f"{name} 必須是整數") from exc


def analyze_query(payload: dict[str, Any]) -> dict[str, Any]:
    """Run chart + SVG + Yishu trace + consultation packet for one form submission."""
    if not isinstance(payload, dict):
        raise WorkbenchError("輸入必須是 JSON object")
    calendar = str(payload.get("calendar") or "solar").strip().lower()
    if calendar not in ALLOWED_CALENDARS:
        raise WorkbenchError("曆法只支援 solar（西曆）或 lunar（農曆）")
    date = str(payload.get("date") or "").strip()
    if not date:
        raise WorkbenchError("請輸入出生日期 YYYY-MM-DD")
    time_value = str(payload.get("time") or "").strip()
    time_branch = str(payload.get("time_branch") or "").strip()
    if not time_value and not time_branch:
        raise WorkbenchError("請輸入出生時間 HH:MM 或選擇時辰")
    gender = str(payload.get("gender") or "male").strip().lower()
    if gender not in ALLOWED_GENDERS:
        raise WorkbenchError("性別只支援 male 或 female")
    location = str(payload.get("location") or "洛陽").strip() or "洛陽"
    pan = str(payload.get("pan_type") or "heaven").strip().lower()
    if pan not in ALLOWED_PANS:
        raise WorkbenchError("盤別只支援 heaven／earth／human")
    layer = str(payload.get("layer") or "natal").strip().lower()
    if layer not in ALLOWED_LAYERS:
        raise WorkbenchError("層級只支援 natal／annual／big_limit")

    query_year = _optional_int(payload.get("query_year"), "查詢年份")
    query_age = _optional_int(payload.get("query_age"), "查詢年齡")
    query_month = _optional_int(payload.get("query_month"), "查詢月份")
    query_day = _optional_int(payload.get("query_day"), "查詢日")
    query_hour = str(payload.get("query_hour") or "").strip() or None
    if layer == "annual" and query_year is None:
        raise WorkbenchError("流年層 annual 需要填查詢年份（query_year）")
    if layer == "big_limit" and query_age is None and query_year is None:
        raise WorkbenchError("大限層 big_limit 需要填查詢年齡（query_age）或查詢年份（query_year）")
    if layer in {"monthly", "daily", "hourly"} and query_year is None:
        raise WorkbenchError(f"層級 {layer} 需要填查詢年份（query_year）")
    if layer in {"monthly", "daily", "hourly"} and query_month is None:
        raise WorkbenchError(f"層級 {layer} 需要填查詢月份（query_month）")
    if layer in {"daily", "hourly"} and query_day is None:
        raise WorkbenchError(f"層級 {layer} 需要填查詢日（query_day）")
    if layer == "hourly" and query_hour is None:
        raise WorkbenchError("層級 hourly 需要填查詢時間（query_hour HH:MM）")
    query: dict[str, Any] = {}
    if query_year is not None:
        query["year"] = query_year
    if query_age is not None:
        query["age"] = query_age
    if query_month is not None:
        query["month"] = query_month
    if query_day is not None:
        query["day"] = query_day
    if query_hour is not None:
        query["hour"] = query_hour

    birth_data: dict[str, Any] = {
        "calendar": calendar,
        "date": date,
        "gender": gender,
        "location": location,
    }
    if time_value:
        birth_data["time"] = time_value
    if time_branch:
        birth_data["time_branch"] = time_branch
    if payload.get("leap") is True:
        birth_data["leap"] = True
    dst = str(payload.get("dst") or "auto").strip().lower()
    if dst in {"auto", "yes", "no"}:
        birth_data["dst"] = dst

    try:
        chart = build_chart(birth_data, ruleset=_ruleset(), pan_type=pan, query=query or None)
    except Exception as exc:  # noqa: BLE001
        raise WorkbenchError(f"排盤失敗：{exc}") from exc

    palace = str(payload.get("palace") or "").strip() or None
    star = str(payload.get("star") or "").strip() or None
    topic = str(payload.get("topic") or "").strip() or None
    if topic in {"不指定", "none", "None"}:
        topic = None
    question = str(payload.get("question") or "").strip() or None
    if palace is not None and palace not in PALACE_ORDER:
        raise WorkbenchError(f"宮位無效：{palace}")
    if topic is not None and topic not in TOPIC_PALACES:
        raise WorkbenchError(f"主題無效：{topic}；可用：{sorted(TOPIC_PALACES)}")
    if topic is not None and palace is not None and palace not in TOPIC_PALACES[topic]:
        # A specific topic takes precedence over an unrelated palace default.
        palace = None
    if not any(x is not None for x in (palace, star, topic)):
        palace = "命宮"

    try:
        packet = build_consultation_packet(
            chart,
            palace=palace,
            star=star,
            topic=topic,
            layer=layer,
            max_entries=8,
            max_passages=3,
            max_citations=80,
        )
    except ConsultationError as exc:
        raise WorkbenchError(f"consultation packet 失敗：{exc}") from exc

    try:
        trace = build_reasoning_trace(
            chart,
            layer=layer,
            palace=palace,
            topic=topic,
            question=question,
            max_references=12,
        )
        trace_markdown = render_reasoning_markdown(trace)
    except YishuReasoningError as exc:
        raise WorkbenchError(f"易象推理失敗：{exc}") from exc

    try:
        svg = render_chart_svg(chart, include_shensha=False)
    except Exception as exc:  # noqa: BLE001
        raise WorkbenchError(f"星盤 SVG 繪製失敗：{exc}") from exc

    birth = chart.get("birth") or {}
    summary = {
        "pan_type": chart.get("pan_type"),
        "ming_branch": chart.get("ming_branch"),
        "shen_branch": chart.get("shen_branch"),
        "wuxing_ju": chart.get("wuxing_ju"),
        "life_master": chart.get("life_master"),
        "body_master": chart.get("body_master"),
        "year_ganzhi": birth.get("year_ganzhi"),
        "hour_branch": birth.get("hour_branch"),
        "sihua": chart.get("sihua") or {},
        "layer": layer,
        "layer_available": layer == "natal" or layer in (chart.get("layers") or {}),
    }
    return {
        "ok": True,
        "summary": summary,
        "svg": svg,
        "trace_markdown": trace_markdown,
        "packet": packet,
        "chart": chart,
        "limitations": [
            "此工作台只執行 deterministic 排盤、原文檢索及易象推理 trace；不輸出模型自由生成文字。",
            "所有 original entries／assertions 仍為 curated draft；不是經獨立核實的命理證明或宿命式預測。",
            "紫微斗數推理工作台 — 本地唯讀 deterministic research/debug console；只綁定 127.0.0.1，不作對外服務、不取代 Agent tool interface；研究/學習用途，非專業建議。",
            "No neural weights / no accuracy or hit-rate claims / no fixed destiny; cases are analogy/practice material only.",
        ],
    }


def _tool_call(tool: str, payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise WorkbenchError("工具請求必須是 JSON object")
    version = version_metadata()
    try:
        result = agent_tools_mod._dispatch(tool, payload, version)
        envelope = agent_tools_mod.build_envelope(tool, result, request=payload, version=version)
    except ToolError as exc:
        raise WorkbenchError(f"{exc.code}: {exc.message}") from exc
    return {
        "ok": True,
        "tool": tool,
        "result": result,
        "provenance": envelope["provenance"],
        "version": {
            "engine_version": version.get("engine_version"),
            "source_commit": version.get("source_commit"),
            "source_content_hash": version.get("source_content_hash"),
            "tool_schema_version": version.get("tool_schema_version"),
            "index_hash": version.get("index_hash"),
        },
    }


def knowledge_search_query(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise WorkbenchError("knowledge search 請求必須是 JSON object")
    allowed = {
        "kind", "query", "q", "palace", "star", "sihua", "relation", "domain", "work",
        "entry_id", "claim_id", "assertion_id", "rule_id", "condition_field", "fact",
        "layer", "layer_scope", "review_status", "limit", "cursor", "max_bytes",
    }
    clean = {k: v for k, v in payload.items() if k in allowed}
    return _tool_call("knowledge.search", clean)


def session_init_query(payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {"session_id", "session_dir", "title", "metadata", "max_session_bytes", "max_session_calls"}
    clean = {k: v for k, v in payload.items() if k in allowed}
    return _tool_call("session.init", clean)


def session_view_query(payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {"session_id", "session_dir", "event_type", "seq_from", "seq_to"}
    clean = {k: v for k, v in payload.items() if k in allowed}
    return _tool_call("session.get", clean)


def session_verify_query(payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {"session_id", "session_dir", "require_final"}
    clean = {k: v for k, v in payload.items() if k in allowed}
    return _tool_call("session.verify", clean)


def session_list_query(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    if not isinstance(payload, dict):
        raise WorkbenchError("session list 請求必須是 JSON object")
    session_dir = payload.get("session_dir")
    if session_dir is not None and (not isinstance(session_dir, str) or not session_dir.strip()):
        raise WorkbenchError("session_dir 必須是非空字串")
    root = Path(session_dir) if session_dir else Path(os.environ.get("ZWDS_SESSION_DIR", str(ROOT / "var" / "sessions")))
    sessions: list[dict[str, Any]] = []
    if root.exists():
        for directory in sorted(p for p in root.iterdir() if p.is_dir()):
            meta_path = directory / "session.json"
            if not meta_path.exists():
                continue
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            if not isinstance(meta, dict):
                continue
            sessions.append({
                "session_id": meta.get("session_id") or directory.name,
                "title": meta.get("title"),
                "created_at": meta.get("created_at"),
                "event_count": meta.get("event_count"),
                "head_hash": meta.get("head_hash"),
                "tool_call_count": meta.get("tool_call_count", 0),
                "total_response_bytes": meta.get("total_response_bytes", 0),
            })
    return {"ok": True, "tool": "session.list", "sessions": sessions, "session_root": str(root)}


def _ensure_workbench_session(session_id: str, session_dir: Any = None) -> None:
    payload: dict[str, Any] = {"session_id": session_id}
    if session_dir is not None:
        payload["session_dir"] = session_dir
    root = agent_tools_mod._session_root(payload)
    _sdir, transcript, _meta, _lock = agent_tools_mod._session_paths(root, session_id)
    if not transcript.exists():
        init_payload = dict(payload)
        init_payload["title"] = "workbench case practice"
        _tool_call("session.init", init_payload)


def _case_request_from_workbench(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise WorkbenchError("case search 請求必須是 JSON object")
    allowed = {
        "chart", "chart_file", "birth", "pan_type", "pan", "query", "layer",
        "corpus", "topic", "topics", "palace", "focus_palace", "star",
        "birth_time_confidence", "limit", "cursor", "max_bytes",
    }
    if any(k in payload for k in ("chart", "chart_file", "birth")):
        return {k: v for k, v in payload.items() if k in allowed}
    # Convenience conversion from workbench form fields.
    out: dict[str, Any] = {}
    if any(k in payload for k in ("calendar", "date", "time", "time_branch", "gender", "location")):
        birth: dict[str, Any] = {}
        for key in ("calendar", "date", "time", "time_branch", "gender", "location", "leap", "dst", "year_ganzhi"):
            if key in payload and payload[key] not in (None, ""):
                birth[key] = payload[key]
        out["birth"] = birth
    if "pan_type" in payload:
        out["pan_type"] = payload["pan_type"]
    query: dict[str, Any] = {}
    for src, dst in (
        ("query_year", "year"), ("query_age", "age"), ("query_month", "month"),
        ("query_day", "day"), ("query_hour", "hour"),
    ):
        if payload.get(src) not in (None, ""):
            query[dst] = payload[src]
    if query:
        out["query"] = query
    for key in ("corpus", "topic", "topics", "palace", "focus_palace", "star", "birth_time_confidence", "layer", "limit", "cursor", "max_bytes"):
        if key in payload and payload[key] not in (None, ""):
            out[key] = payload[key]
    return out


def case_search_query(payload: dict[str, Any]) -> dict[str, Any]:
    return _tool_call("case.search", _case_request_from_workbench(payload))


def case_get_query(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict) or "handle" not in payload:
        raise WorkbenchError("case.get 需要 handle")
    return _tool_call("case.get", {"handle": payload["handle"]})


def case_reveal_query(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict) or "handle" not in payload:
        raise WorkbenchError("case.reveal 需要 handle")
    session_id = str(payload.get("session_id") or "workbench")
    session_dir = payload.get("session_dir")
    _ensure_workbench_session(session_id, session_dir)
    clean: dict[str, Any] = {"handle": payload["handle"], "session_id": session_id}
    for key in ("fields", "reason", "session_dir"):
        if key in payload and payload[key] is not None:
            clean[key] = payload[key]
    return _tool_call("case.reveal", clean)


def practice_exercise_query(payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {"handle", "corpus"}
    clean = {k: v for k, v in payload.items() if k in allowed}
    return _tool_call("practice.exercise", clean)


def practice_review_query(payload: dict[str, Any]) -> dict[str, Any]:
    return _tool_call("practice.review", payload)


def _options(values: list[str], include_blank: bool = False, default: str = "") -> str:
    from html import escape
    out = []
    if include_blank:
        out.append('<option value=""></option>')
    for v in values:
        selected = " selected" if v == default else ""
        out.append(f'<option value="{escape(v)}"{selected}>{escape(v)}</option>')
    return "\n".join(out)


def _index_html() -> str:
    from html import escape

    topics = ["不指定"] + list(TOPIC_PALACES)
    html = r'''<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>紫微斗數推理工作台 · 本地命盤與推理工作台</title>
<style>
:root{--bg:#0f172a;--panel:#111c33;--panel2:#16233f;--line:#2c3d63;--text:#e8eefc;--muted:#9db0d4;--accent:#6ea8fe;--accent2:#7dd3fc;--good:#4ade80;--warn:#fbbf24;--bad:#f87171;}
*{box-sizing:border-box} body{margin:0;background:linear-gradient(180deg,#0b1222,#0f172a 45%,#0b1222);color:var(--text);font-family:"Noto Sans TC","PingFang TC","Microsoft JhengHei",sans-serif;line-height:1.5}
.wrap{max-width:1380px;margin:0 auto;padding:24px 18px 60px}
header{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end;justify-content:space-between;margin-bottom:18px}
h1{font-size:26px;margin:0;letter-spacing:.5px} .sub{color:var(--muted);font-size:14px}
.badges{display:flex;gap:8px;flex-wrap:wrap}.badge{background:#1e293b;border:1px solid var(--line);border-radius:999px;padding:4px 10px;font-size:12px;color:var(--accent2)}
.layout{display:grid;grid-template-columns:390px minmax(0,1fr);gap:18px;align-items:start}
@media(max-width:980px){.layout{grid-template-columns:1fr}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:16px;box-shadow:0 10px 30px rgba(0,0,0,.18)}
.card h2{font-size:16px;margin:0 0 12px;color:#dbeafe}
label{display:block;font-size:12px;color:var(--muted);margin:10px 0 4px}
input,select,textarea{width:100%;background:var(--panel2);color:var(--text);border:1px solid var(--line);border-radius:8px;padding:8px 10px;font:inherit;font-size:14px}
input:focus,select:focus,textarea:focus{outline:2px solid #3b82f6;border-color:transparent}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:10px}.grid3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px}
.actions{display:flex;gap:10px;margin-top:16px}.btn{border:0;border-radius:9px;padding:10px 14px;font:inherit;font-weight:700;cursor:pointer}
.btn.primary{background:linear-gradient(135deg,#2563eb,#0ea5e9);color:white;flex:1}.btn.ghost{background:#1e293b;color:var(--text);border:1px solid var(--line)}
.btn:disabled{opacity:.55;cursor:wait}
.hint{font-size:12px;color:var(--muted);margin-top:8px}
.error{background:#3b1219;border:1px solid #7f1d1d;color:#fecaca;border-radius:10px;padding:10px 12px;margin-bottom:14px;white-space:pre-wrap}
.results{display:flex;flex-direction:column;gap:16px}
.summary-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:8px}
.stat{background:var(--panel2);border:1px solid var(--line);border-radius:10px;padding:10px}.stat .k{font-size:11px;color:var(--muted)}.stat .v{font-size:15px;font-weight:700;margin-top:2px;word-break:break-word}
.svg-box{background:#fff;border-radius:10px;overflow:auto;padding:8px;max-height:760px}.svg-box svg{width:100%;height:auto;min-width:920px;display:block}
pre.markdown{white-space:pre-wrap;word-break:break-word;background:#0b1326;border:1px solid var(--line);border-radius:10px;padding:14px;max-height:520px;overflow:auto;font-size:13px;margin:0}
.section-title{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px}.section-title h2{margin:0}
.muted{color:var(--muted);font-size:13px}
.match{border:1px solid var(--line);background:var(--panel2);border-radius:12px;padding:12px;margin-top:10px}
.match-head{display:flex;justify-content:space-between;gap:8px;align-items:center;flex-wrap:wrap}
.status{font-size:12px;padding:3px 9px;border-radius:999px;font-weight:700}
.status.conditional{background:#123b2a;color:#86efac}.status.contested{background:#3b2f12;color:#fde68a}.status.weakened{background:#3b1d12;color:#fdba74}.status.insufficient{background:#2a2f3a;color:#cbd5e1}
.kv{display:grid;grid-template-columns:110px minmax(0,1fr);gap:5px 10px;font-size:13px;margin-top:8px}.kv .k{color:var(--muted)}
.chips{display:flex;gap:6px;flex-wrap:wrap}.chip{font-size:11px;background:#1e293b;border:1px solid var(--line);border-radius:999px;padding:2px 8px;color:#c7d2fe}
ul.clean{margin:4px 0 0;padding-left:20px;font-size:13px}.entry{border-top:1px solid var(--line);padding:12px 0}.entry:first-child{border-top:0;padding-top:0}
.entry h3{font-size:14px;margin:0 0 4px}.entry .passage{border-left:3px solid #3b82f6;padding-left:10px;margin:8px 0;color:#dbeafe;font-size:13px;white-space:pre-wrap}
.hidden{display:none!important}.footnote{font-size:12px;color:var(--muted);margin-top:12px}
</style>
</head>
<body>
<div class="wrap">
<header>
  <div><h1>紫微斗數推理工作台 · 本地命盤與推理工作台</h1><div class="sub">真排盤 → 易象推理 → 原文檢索 → 變化分析 → 案例練習 → Session 檢視（紫微斗數推理工作台 read-only local research preview；全部 deterministic、本地執行；非專業建議）</div></div>
  <div class="badges"><span class="badge">deterministic engine</span><span class="badge">research preview</span><span class="badge">no learned weights</span><span class="badge">no network</span></div>
</header>
<div class="layout">
<form class="card" id="form" autocomplete="off">
  <h2>輸入資料</h2>
  <div class="grid2">
    <div><label>曆法</label><select id="calendar"><option value="solar" selected>西曆 solar</option><option value="lunar">農曆 lunar</option></select></div>
    <div><label>性別</label><select id="gender"><option value="male">男</option><option value="female">女</option></select></div>
  </div>
  <label>出生日期（YYYY-MM-DD；農曆可用過年日期，請自行確認閏月）</label>
  <input id="date" placeholder="例：1906-01-13" required>
  <div class="grid2">
    <div><label>出生時間 HH:MM（可留空，改選時辰）</label><input id="time" placeholder="例：12:00"></div>
    <div><label>時辰（無精確時間時用）</label><select id="time_branch">__TIME_BRANCH_OPTIONS__</select></div>
  </div>
  <label>出生地</label><input id="location" value="洛陽">
  <div class="grid2">
    <div><label>盤別</label><select id="pan_type"><option value="heaven">天盤</option><option value="earth">地盤</option><option value="human">人盤</option></select></div>
    <div><label>推理層級</label><select id="layer"><option value="natal" selected>本命 natal</option><option value="annual">流年 annual</option><option value="big_limit">大限 big_limit</option><option value="monthly">流月 monthly</option><option value="daily">流日 daily</option><option value="hourly">流時 hourly</option></select></div>
  </div>
  <div class="grid3">
    <div><label>查詢年份（流年用）</label><input id="query_year" inputmode="numeric" placeholder="例：2026"></div>
    <div><label>查詢年齡（大限用）</label><input id="query_age" inputmode="numeric" placeholder="例：35"></div>
    <div><label>查詢月份（可選）</label><input id="query_month" inputmode="numeric" placeholder="1-12"></div>
  </div>
  <div class="grid2">
    <div><label>查詢日（流日用）</label><input id="query_day" inputmode="numeric" placeholder="1-30"></div>
    <div><label>查詢時間（流時用 HH:MM）</label><input id="query_hour" placeholder="例：12:00"></div>
  </div>
  <div class="grid2">
    <div><label>主題</label><select id="topic">__TOPIC_OPTIONS__</select></div>
    <div><label>宮位</label><select id="palace">__PALACE_OPTIONS__</select></div>
  </div>
  <div class="grid2">
    <div><label>星曜（可選）</label><input id="star" placeholder="例：紫微"></div>
    <div><label>問題／備註（可選）</label><input id="question" placeholder="例：今年工作變動？"></div>
  </div>
  <div class="actions">
    <button class="btn primary" id="submitBtn" type="submit">開始分析</button>
    <button class="btn ghost" id="resetBtn" type="button">重設</button>
  </div>
  <div class="hint">紫微斗數推理工作台 local read-only research/debug console（只綁定 127.0.0.1）。流年／大限／流月／流日／流時請填對應查詢欄位。此 repo 唔自帶完整語料；只含 baseline/demo，請按 docs/AGENT_ONBOARDING.md 用自己 Agent BYO import 合法來源。</div>
</form>

<div class="results">
  <div id="error" class="error hidden"></div>
  <div id="placeholder" class="card muted">填好左邊資料後按「開始分析」。第一次分析需要載入 rules／SQLite index，通常幾秒內完成。</div>
  <div id="output" class="hidden results">
    <div class="card">
      <div class="section-title"><h2>命盤摘要</h2><button class="btn ghost" id="downloadBtn" type="button">下載 JSON</button></div>
      <div id="summary" class="summary-grid"></div>
    </div>
    <div class="card">
      <div class="section-title"><h2>星盤 SVG</h2><span class="muted">deterministic 紫微斗數安星</span></div>
      <div id="svgBox" class="svg-box"></div>
    </div>
    <div class="card">
      <div class="section-title"><h2>易象推理 Trace</h2><span class="muted">先看 trace，再參考原文象例</span></div>
      <pre id="trace" class="markdown"></pre>
    </div>
    <div class="card">
      <div class="section-title"><h2>原文條目與 citations</h2><span class="muted">draft／xiang_reference_only</span></div>
      <div id="entries"></div>
      <div id="gaps" class="footnote"></div>
    </div>
    <div class="card"><div class="footnote" id="limitations"></div></div>
  </div>
  <div class="card" style="margin-top:16px">
    <div class="section-title"><h2>Knowledge 條文檢索</h2><span class="muted">knowledge.search（citations / quarantine exclusion）</span></div>
    <div class="grid3">
      <div><label>查詢文字</label><input id="knowledge_query" placeholder="例：紫微"></div>
      <div><label>類型</label><select id="knowledge_kind"><option value="entry">entry</option><option value="assertion">assertion</option><option value="rule">rule</option><option value="claim">claim</option></select></div>
      <div><label>Limit</label><input id="knowledge_limit" inputmode="numeric" value="5"></div>
    </div>
    <div class="actions"><button class="btn ghost" id="knowledgeBtn" type="button">搜尋條文</button></div>
    <pre id="knowledgeOutput" class="markdown" style="margin-top:10px">未搜尋。</pre>
  </div>
  <div class="card" style="margin-top:16px">
    <div class="section-title"><h2>Case practice（blind 檢索與 reveal）</h2><span class="muted">cases are analogy/practice only, not ground truth</span></div>
    <div class="grid3">
      <div><label>Corpus</label><select id="case_corpus"><option value="ordinary">ordinary</option><option value="biography">biography</option><option value="all">all</option></select></div>
      <div><label>Practice session_id</label><input id="case_session_id" value="workbench"></div>
      <div><label>Reveal fields（逗號分隔，可留空）</label><input id="case_reveal_fields" placeholder="identity,life_facts,source"></div>
    </div>
    <div class="actions"><button class="btn ghost" id="caseSearchBtn" type="button">用上方命盤搜尋相似案例（blind）</button></div>
    <div id="caseOutput" class="footnote" style="margin-top:10px"></div>
  </div>
  <div class="card" style="margin-top:16px">
    <div class="section-title"><h2>Session / Practice 檢視</h2><span class="muted">local transcript / verify / practice exercise</span></div>
    <div class="grid3">
      <div><label>Session ID</label><input id="session_id_input" placeholder="workbench"></div>
      <div><label>Practice handle（可選）</label><input id="practice_handle" placeholder="case:ordinary:..."></div>
      <div><label>Practice corpus</label><select id="practice_corpus"><option value="ordinary">ordinary</option><option value="biography">biography</option></select></div>
    </div>
    <div class="actions">
      <button class="btn ghost" id="sessionListBtn" type="button">列出 sessions</button>
      <button class="btn ghost" id="sessionViewBtn" type="button">檢視 transcript</button>
      <button class="btn ghost" id="sessionVerifyBtn" type="button">Verify</button>
      <button class="btn ghost" id="practiceExerciseBtn" type="button">建立練習</button>
    </div>
    <pre id="sessionOutput" class="markdown" style="margin-top:10px">未載入 session。</pre>
  </div>
</div>
</div>
</div>
<script>
const $ = id => document.getElementById(id);
let lastResult = null;
function esc(v){return String(v ?? '').replace(/[&<>"']/g, s => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));}
function renderSummary(s){
  const items=[["盤別",s.pan_type],["命宮",s.ming_branch],["身宮",s.shen_branch],["五行局",s.wuxing_ju],["年干支",s.year_ganzhi],["時辰",s.hour_branch],["命主（年支法）",s.life_master],["身主",s.body_master],["層級",s.layer],["層級可用",s.layer_available?"是":"否"]];
  $("summary").innerHTML = items.map(([k,v])=>`<div class="stat"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div></div>`).join("");
}

function renderEntries(packet){
  const entries=packet.entries||[];
  if(!entries.length){ $("entries").innerHTML='<div class="muted">沒有選中 entries。</div>'; }
  else{
    $("entries").innerHTML=entries.map(e=>{
      const passages=(e.passages||[]).map(p=>`<div class="passage"><strong>[${esc(e.entry_id)}/${esc(p.claim_id)}]</strong>\n${esc(p.raw_text||"")}</div>`).join("");
      return `<div class="entry"><h3>${esc(e.title||"")} <span class="muted">${esc(e.entry_id)} · ${esc(e.domain||"")} · ${esc(e.review_status||"")}</span></h3>${passages}</div>`;
    }).join("");
  }
  const gaps=packet.gaps||[];
  $("gaps").textContent = gaps.length ? "Gaps：" + gaps.map(g=>`${g.code}（${g.reason}）`).join("；") : "Gaps：無";
}
async function submitForm(ev){
  ev.preventDefault();
  $("error").classList.add("hidden");
  $("submitBtn").disabled=true; $("submitBtn").textContent="分析中…";
  try{
    const payload={
      calendar:$("calendar").value, date:$("date").value.trim(), time:$("time").value.trim(),
      time_branch:$("time_branch").value, gender:$("gender").value, location:$("location").value.trim(),
      pan_type:$("pan_type").value, layer:$("layer").value,
      query_year:$("query_year").value.trim(), query_age:$("query_age").value.trim(), query_month:$("query_month").value.trim(),
      query_day:$("query_day").value.trim(), query_hour:$("query_hour").value.trim(),
      topic:$("topic").value, palace:$("palace").value, star:$("star").value.trim(), question:$("question").value.trim()
    };
    const res=await fetch("/api/analyze",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    const data=await res.json().catch(()=>({ok:false,error:"伺服器回應格式錯誤"}));
    if(!res.ok || !data.ok) throw new Error(data.error || ("HTTP "+res.status));
    lastResult=data;
    $("placeholder").classList.add("hidden"); $("output").classList.remove("hidden");
    renderSummary(data.summary||{}); $("svgBox").innerHTML=data.svg||""; $("trace").textContent=data.trace_markdown||"";
    renderEntries(data.packet||{});
    $("limitations").innerHTML=(data.limitations||[]).map(x=>`• ${esc(x)}`).join("<br>");
  }catch(err){ $("error").textContent="錯誤："+err.message; $("error").classList.remove("hidden"); }
  finally{ $("submitBtn").disabled=false; $("submitBtn").textContent="開始分析"; }
}
$("form").addEventListener("submit",submitForm);
$("resetBtn").addEventListener("click",()=>{ $("form").reset(); $("output").classList.add("hidden"); $("placeholder").classList.remove("hidden"); lastResult=null; });
$("downloadBtn").addEventListener("click",()=>{
  if(!lastResult) return;
  const blob=new Blob([JSON.stringify(lastResult,null,2)],{type:"application/json"});
  const a=document.createElement("a"); a.href=URL.createObjectURL(blob); a.download="ziwei-workbench-result.json"; a.click(); setTimeout(()=>URL.revokeObjectURL(a.href),1000);
});

async function postJson(url, payload){
  const res=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
  const data=await res.json().catch(()=>({ok:false,error:"伺服器回應格式錯誤"}));
  if(!res.ok || !data.ok) throw new Error(data.error || ("HTTP "+res.status));
  return data;
}
$("knowledgeBtn").addEventListener("click",async()=>{
  $("knowledgeOutput").textContent="搜尋中…";
  try{
    const data=await postJson("/api/knowledge/search",{
      kind:$("knowledge_kind").value, query:$("knowledge_query").value.trim(), limit:Number($("knowledge_limit").value||5)
    });
    const r=data.result||{};
    const lines=(r.items||[]).map(i=>`${i.kind} ${i.id} ${i.title||i.description||i.raw_text||""} | ${(i.citations||[]).join(" ")} | status=${i.status_label||i.review_status||""}`);
    $("knowledgeOutput").textContent=`total=${r.page_info?.total} returned=${r.page_info?.returned} truncated=${r.page_info?.truncated}\n`+lines.join("\n");
  }catch(err){ $("knowledgeOutput").textContent="錯誤："+err.message; }
});
async function caseSearch(){
  if(!lastResult || !lastResult.chart){ $("caseOutput").textContent="請先按「開始分析」取得命盤。"; return; }
  $("caseOutput").textContent="搜尋中…";
  try{
    const data=await postJson("/api/case/search",{
      chart:lastResult.chart, corpus:$("case_corpus").value, limit:5
    });
    const r=data.result||{};
    $("caseOutput").innerHTML="";
    (r.items||[]).forEach(item=>{
      const div=document.createElement("div"); div.className="match";
      const matched=((item.similarity||{}).matched_features||[]).map(f=>f.feature).join(", ");
      const missing=((item.similarity||{}).missing_features||[]).map(f=>f.feature).join(", ");
      div.innerHTML=`<div class="match-head"><strong>${esc(item.handle)}</strong><span class="status conditional">${esc(item.corpus)} blind</span></div>`+
        `<div class="kv"><div class="k">score</div><div>${esc((item.similarity||{}).score)}</div>`+
        `<div class="k">quality</div><div>${esc(JSON.stringify(item.quality_flags||{}))}</div>`+
        `<div class="k">matched</div><div>${esc(matched)}</div><div class="k">missing</div><div>${esc(missing)}</div></div>`;
      const btn=document.createElement("button"); btn.className="btn ghost"; btn.type="button"; btn.textContent="Reveal（記入 session）";
      btn.onclick=()=>revealCase(item.handle, div);
      div.appendChild(btn);
      $("caseOutput").appendChild(div);
    });
  }catch(err){ $("caseOutput").textContent="錯誤："+err.message; }
}
async function revealCase(handle, container){
  const fieldsText=$("case_reveal_fields").value.trim();
  const payload={handle:handle, session_id:$("case_session_id").value.trim()||"workbench"};
  if(fieldsText) payload.fields=fieldsText.split(",").map(x=>x.trim()).filter(Boolean);
  try{
    const data=await postJson("/api/case/reveal",payload);
    const pre=document.createElement("pre"); pre.className="markdown"; pre.textContent=JSON.stringify(data.result,null,2);
    container.appendChild(pre);
  }catch(err){ const pre=document.createElement("pre"); pre.textContent="Reveal 錯誤："+err.message; container.appendChild(pre); }
}
$("caseSearchBtn").addEventListener("click",caseSearch);
$("sessionListBtn").addEventListener("click",async()=>{
  try{ const res=await fetch("/api/sessions"); const data=await res.json(); $("sessionOutput").textContent=JSON.stringify(data,null,2); }
  catch(err){ $("sessionOutput").textContent="錯誤："+err.message; }
});
$("sessionViewBtn").addEventListener("click",async()=>{
  const sid=$("session_id_input").value.trim()||"workbench";
  try{ const res=await fetch("/api/session?session_id="+encodeURIComponent(sid)); const data=await res.json(); if(!data.ok) throw new Error(data.error||"HTTP "+res.status); $("sessionOutput").textContent=JSON.stringify(data.result||data,null,2); }
  catch(err){ $("sessionOutput").textContent="錯誤："+err.message; }
});
$("sessionVerifyBtn").addEventListener("click",async()=>{
  const sid=$("session_id_input").value.trim()||"workbench";
  try{ const data=await postJson("/api/session/verify",{session_id:sid}); $("sessionOutput").textContent=JSON.stringify(data.result||data,null,2); }
  catch(err){ $("sessionOutput").textContent="錯誤："+err.message; }
});
$("practiceExerciseBtn").addEventListener("click",async()=>{
  const payload={};
  const handle=$("practice_handle").value.trim();
  if(handle) payload.handle=handle; else payload.corpus=$("practice_corpus").value;
  try{ const data=await postJson("/api/practice/exercise",payload); $("sessionOutput").textContent=JSON.stringify(data.result||data,null,2); }
  catch(err){ $("sessionOutput").textContent="錯誤："+err.message; }
});
</script>
</body>
</html>
'''
    html = html.replace("__TIME_BRANCH_OPTIONS__", _options(["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"], include_blank=True))
    html = html.replace("__TOPIC_OPTIONS__", _options(topics, default="不指定"))
    html = html.replace("__PALACE_OPTIONS__", _options(PALACE_ORDER, include_blank=True, default="命宮"))
    return html


class WorkbenchHandler(BaseHTTPRequestHandler):
    server_version = "ZiweiWorkbench/2.0"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, data: dict[str, Any]) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _read_json_body(self) -> Any:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0 or length > 1_000_000:
            raise WorkbenchError("request body 大小無效")
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:  # noqa: N802
        from urllib.parse import parse_qs, urlparse

        parsed = urlparse(self.path)
        path = parsed.path
        if path in {"/", "/index.html"}:
            self._send(200, _index_html().encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/health":
            self._send_json(200, {
                "ok": True,
                "service": "ziwei-workbench",
                "project": "2.0",
                "console": "read-only local research/debug console",
                "bind": "127.0.0.1-only",
                "llm": False,
                "learned_weights": False,
                "features": [
                    "chart_svg", "yishu_trace", "knowledge_search",
                    "session_viewer", "case_practice",
                ],
            })
        elif path == "/api/sessions":
            try:
                data = session_list_query({})
            except WorkbenchError as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
            else:
                self._send_json(200, data)
        elif path == "/api/session":
            query = parse_qs(parsed.query)
            session_id = (query.get("session_id") or [""])[0]
            try:
                if not session_id:
                    raise WorkbenchError("session_id query parameter is required")
                data = session_view_query({"session_id": session_id})
            except WorkbenchError as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
            else:
                self._send_json(200, data)
        else:
            self._send_json(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        routes = {
            "/api/analyze": analyze_query,
            "/api/knowledge/search": knowledge_search_query,
            "/api/case/search": case_search_query,
            "/api/case/get": case_get_query,
            "/api/case/reveal": case_reveal_query,
            "/api/session/init": session_init_query,
            "/api/session/verify": session_verify_query,
            "/api/practice/exercise": practice_exercise_query,
            "/api/practice/review": practice_review_query,
        }
        handler = routes.get(self.path)
        if handler is None:
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        try:
            payload = self._read_json_body()
            result = handler(payload)
        except WorkbenchError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
            return
        except json.JSONDecodeError:
            self._send_json(400, {"ok": False, "error": "Invalid JSON body"})
            return
        except Exception as exc:  # noqa: BLE001
            self._send_json(500, {"ok": False, "error": f"Internal error: {exc}"})
            return
        self._send_json(200, result)


def make_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    if host not in LOCAL_ONLY_HOSTS:
        raise WorkbenchError("workbench is local-only and binds only to 127.0.0.1/localhost")
    return ThreadingHTTPServer((host, port), WorkbenchHandler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="常駐本地 Zi Wei 命盤與推理工作台（stdlib HTTP server）")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--open", action="store_true", help="啟動後自動開瀏覽器")
    args = parser.parse_args(argv)
    server = make_server(args.host, args.port)
    url = f"http://{args.host}:{server.server_address[1]}"
    print(f"Zi Wei workbench ready: {url}", flush=True)
    print("Press Ctrl+C to stop.", flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
