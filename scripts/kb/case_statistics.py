"""本機紫微個案統計資料庫（探索性研究工具）。

在 gitignored 的 ``var/statistics/ziwei_cases.sqlite`` 儲存具同意或公開來源的
個案中繼資料、事件、預測紀錄與確定性命盤特徵快照，供本機探索性列聯統計、
時間層核對與回溯整理。此工具不宣稱樣本代表母體、因果效度、機率校準或預測
準確率；所有結果僅屬探索性觀察。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from scripts.kb import agent_tools as at
from scripts.kb import provenance as prov
from scripts.kb import whole_chart_assessment as wca
from zwds.calendar import solar_to_lunar

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = ROOT / "var" / "statistics" / "ziwei_cases.sqlite"
ALLOWED_SOURCE_TYPES = {"public_case", "owner_consented", "anonymized_research", "synthetic_test"}
ALLOWED_CONSENT = {"public_published", "owner_consent", "synthetic"}
ALLOWED_DOMAINS = {
    "career", "wealth", "relationship", "family", "social", "migration",
    "inner", "education", "safety", "health", "other",
}
ALLOWED_POLARITY = {"positive", "negative", "mixed", "neutral", "unknown"}
ALLOWED_VERIFICATION = {
    "verified_public_record", "self_report", "third_party_case_report", "synthetic", "unknown",
}
ALLOWED_BIRTH_CONFIDENCE = {
    "high_verified", "published_case_time_branch", "published_case_exact_time",
    "estimated", "unknown", "synthetic",
}
ALLOWED_CASE_ROLES = {"case", "control"}
ALLOWED_AGE_BASIS = {"actual", "nominal", "unknown"}
ALLOWED_OUTCOME_STATUS = {"occurred", "absent", "unknown"}
ALLOWED_PREDICTION_DOMAINS = ALLOWED_DOMAINS | {"any"}
ALLOWED_PREDICTION_CONFIDENCE = {"high", "medium", "low", "conditional", "unknown"}
ALLOWED_PREDICTION_STATUS = {"open", "matched", "not_matched", "pending", "unclear"}
REQUIRED_CASE_FIELDS = {"case_id", "birth", "source_type", "consent_status"}
DOMAIN_PALACES = {str(d["id"]): [str(p) for p in d["palaces"]] for d in wca.DOMAINS}
DOMAIN_PALACES["other"] = ["命宮"]


class CaseStatisticsError(RuntimeError):
    """Raised for invalid statistics database operations or payloads."""


def _now(at: str | None = None) -> str:
    if at:
        return at
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _db_path(path: Path | str | None = None) -> Path:
    return Path(path) if path else DEFAULT_DB


def _connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    path = _db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: Path | str | None = None) -> dict[str, Any]:
    path = _db_path(db_path)
    conn = _connect(path)
    try:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS cases (
            case_id TEXT PRIMARY KEY,
            label TEXT NOT NULL DEFAULT '',
            school_or_method TEXT NOT NULL DEFAULT 'unknown',
            case_role TEXT NOT NULL DEFAULT 'case',
            source_type TEXT NOT NULL,
            source_url TEXT,
            license_note TEXT,
            consent_status TEXT NOT NULL,
            anonymized INTEGER NOT NULL DEFAULT 1,
            birth_calendar TEXT NOT NULL,
            birth_date TEXT NOT NULL,
            birth_time TEXT NOT NULL,
            birth_time_branch TEXT,
            gender TEXT NOT NULL,
            location TEXT NOT NULL,
            location_assumed INTEGER NOT NULL DEFAULT 0,
            birth_time_confidence TEXT NOT NULL DEFAULT 'unknown',
            chart_hash TEXT,
            ruleset_version TEXT,
            notes TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
            event_id TEXT PRIMARY KEY,
            case_id TEXT NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
            event_date TEXT,
            event_year INTEGER,
            age INTEGER,
            age_basis TEXT NOT NULL DEFAULT 'unknown',
            outcome_status TEXT NOT NULL DEFAULT 'occurred',
            domain TEXT NOT NULL,
            event_type TEXT NOT NULL,
            outcome TEXT NOT NULL,
            polarity TEXT NOT NULL DEFAULT 'unknown',
            severity TEXT,
            verification TEXT NOT NULL DEFAULT 'unknown',
            source_url TEXT,
            notes TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS features (
            case_id TEXT NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
            scope TEXT NOT NULL DEFAULT 'natal',
            feature_key TEXT NOT NULL,
            feature_value TEXT NOT NULL,
            PRIMARY KEY (case_id, scope, feature_key)
        );
        CREATE TABLE IF NOT EXISTS predictions (
            prediction_id TEXT PRIMARY KEY,
            case_id TEXT NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
            source_ref TEXT,
            domain TEXT NOT NULL,
            predicted_event_type TEXT,
            direction TEXT NOT NULL,
            confidence TEXT NOT NULL DEFAULT 'unknown',
            window_start_year INTEGER,
            window_end_year INTEGER,
            predicted_age INTEGER,
            predicted_age_basis TEXT NOT NULL DEFAULT 'unknown',
            conditions TEXT,
            counter_evidence TEXT,
            falsifiers TEXT,
            evidence TEXT,
            notes TEXT,
            outcome_status TEXT NOT NULL DEFAULT 'open',
            matched_event_ids TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_events_case ON events(case_id);
        CREATE INDEX IF NOT EXISTS idx_events_domain ON events(domain, event_type);
        CREATE INDEX IF NOT EXISTS idx_features_key_value ON features(feature_key, feature_value);
        CREATE INDEX IF NOT EXISTS idx_predictions_case ON predictions(case_id);
        CREATE INDEX IF NOT EXISTS idx_predictions_domain ON predictions(domain, outcome_status);
        """)
        existing_cols = {row[1] for row in conn.execute("PRAGMA table_info(cases)")}
        if "school_or_method" not in existing_cols:
            conn.execute("ALTER TABLE cases ADD COLUMN school_or_method TEXT NOT NULL DEFAULT 'unknown'")
        if "case_role" not in existing_cols:
            conn.execute("ALTER TABLE cases ADD COLUMN case_role TEXT NOT NULL DEFAULT 'case'")
        event_cols = {row[1] for row in conn.execute("PRAGMA table_info(events)")}
        if "age_basis" not in event_cols:
            conn.execute("ALTER TABLE events ADD COLUMN age_basis TEXT NOT NULL DEFAULT 'unknown'")
        if "outcome_status" not in event_cols:
            conn.execute("ALTER TABLE events ADD COLUMN outcome_status NOT NULL DEFAULT 'occurred'")
        conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', '2')")
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "db_path": str(path), "schema_version": 2}


def _validate_birth(birth: Any, *, case_id: str) -> dict[str, Any]:
    if not isinstance(birth, dict):
        raise CaseStatisticsError(f"{case_id}: birth must be an object")
    calendar = str(birth.get("calendar") or "solar").strip().lower()
    if calendar not in {"solar", "lunar"}:
        raise CaseStatisticsError(f"{case_id}: birth.calendar must be solar or lunar")
    date_val = str(birth.get("date") or "").strip()
    if not date_val:
        raise CaseStatisticsError(f"{case_id}: birth.date required")
    gender = str(birth.get("gender") or "").strip().lower()
    if gender not in {"male", "female"}:
        raise CaseStatisticsError(f"{case_id}: birth.gender must be male or female")
    time_val = str(birth.get("time") or "").strip()
    branch = str(birth.get("time_branch") or "").strip()
    if not time_val and not branch:
        raise CaseStatisticsError(f"{case_id}: birth.time or birth.time_branch required")
    out: dict[str, Any] = {
        "calendar": calendar,
        "date": date_val,
        "gender": gender,
        "location": str(birth.get("location") or "unknown").strip() or "unknown",
    }
    if time_val:
        out["time"] = time_val
    if branch:
        out["time_branch"] = branch
    for key in ("leap", "dst"):
        if key in birth and birth[key] not in (None, ""):
            out[key] = birth[key]
    return out


def _cast_chart(birth: dict[str, Any]) -> tuple[dict[str, Any], str | None, str | None]:
    version = prov.version_metadata()
    req: dict[str, Any] = {"birth": birth}
    # agent_tools chart.cast accepts birth with calendar/date/time/branch/gender/location
    result = at._dispatch("chart.cast", req, version)
    chart = result.get("chart")
    if not isinstance(chart, dict):
        raise CaseStatisticsError("chart.cast did not return a chart")
    chart_hash = result.get("chart_hash") or result.get("evidence_id")
    ruleset_version = chart.get("ruleset_version") or version.get("engine_version")
    return chart, str(chart_hash) if chart_hash else None, str(ruleset_version) if ruleset_version else None


def extract_features(chart: dict[str, Any]) -> list[dict[str, str]]:
    overview = wca.assess_whole_chart(chart, include_health=False)["chart_overview"]
    features: list[dict[str, str]] = []
    for palace in overview.get("palaces") or []:
        pname = str(palace["palace"])
        prefix = f"palace.{pname}"
        def add(key: str, value: Any) -> None:
            if isinstance(value, list):
                val = "|".join(str(x) for x in value)
            elif value is None:
                val = ""
            else:
                val = str(value)
            features.append({"scope": "natal", "feature_key": f"{prefix}.{key}", "feature_value": val})
        add("branch", palace.get("branch"))
        add("main_stars", palace.get("effective_main_stars") or [])
        add("direct_main_stars", palace.get("direct_main_stars") or [])
        add("borrowed_from", palace.get("borrowed_from") or "")
        add("is_empty", "1" if not (palace.get("direct_main_stars") or []) else "0")
        add("sha_stars", palace.get("sha_stars") or [])
        add("good_stars", palace.get("good_stars") or [])
        add("sihua", palace.get("sihua") or [])
        add("self_sihua", palace.get("self_sihua") or [])
        add("stem_sihua", [
            f"{k}:{v}" for k, v in (palace.get("stem_sihua") or {}).items()
        ])
        add("incoming_sihua", palace.get("incoming_sihua") or [])
        add("opposite_outgoing_sihua", palace.get("opposite_outgoing_sihua") or [])
        add("opposite_incoming_sihua", palace.get("opposite_incoming_sihua") or [])
        cross = overview.get("cross_school_features") or {}
        add("flying_sihua", [
            f"{edge.get('type')}:{edge.get('star')}->{edge.get('to_palace')}:{edge.get('relation')}"
            for edge in (cross.get("flying_sihua") or [])
            if isinstance(edge, dict) and edge.get("from_palace") == pname
        ])
    cross = overview.get("cross_school_features") or {}
    add_global = lambda key, value: features.append({
        "scope": "natal", "feature_key": key, "feature_value": str(value or ""),
    })
    add_global("chart.ming_palace", overview.get("ming_palace"))
    add_global("chart.shen_palace", overview.get("shen_palace"))
    for htype, loc in (overview.get("sihua_locations") or {}).items():
        add_global(f"sihua.{htype}.palace", loc.get("palace"))
        add_global(f"sihua.{htype}.star", loc.get("star"))
    add_global("chart.layers_available", "|".join(overview.get("layers_available") or []))
    add_global(
        "cross_school.self_sihua",
        [
            f"{e.get('palace')}:{e.get('stem')}:{e.get('type')}:{e.get('star')}"
            for e in (cross.get("self_sihua") or []) if isinstance(e, dict)
        ],
    )
    add_global(
        "cross_school.namespace", cross.get("school_namespace") or ""
    )
    add_global("cross_school.lens_version", cross.get("lens_version") or "")
    add_global(
        "cross_school.opposite_sihua",
        [
            f"{e.get('from_palace')}:{e.get('stem')}:{e.get('type')}:{e.get('star')}->{e.get('to_palace')}"
            for e in (cross.get("opposite_sihua") or []) if isinstance(e, dict)
        ],
    )
    body_use = cross.get("body_use") or {}
    add_global(
        "cross_school.body_use_links",
        [
            f"{link.get('edge')}:{link.get('palace')}:{link.get('type')}:{link.get('star')}:{link.get('body_use_relation')}"
            for key in ("self_sihua_links", "opposite_sihua_links")
            for link in (body_use.get(key) or [])
            if isinstance(link, dict)
        ],
    )
    return features


def _validate_event_payload(event: Any, *, case_id: str | None = None) -> dict[str, Any]:
    if not isinstance(event, dict):
        raise CaseStatisticsError("event must be an object")
    eid = str(event.get("event_id") or "").strip()
    if not eid:
        raise CaseStatisticsError("event_id required")
    domain = str(event.get("domain") or "").strip()
    if domain not in ALLOWED_DOMAINS:
        raise CaseStatisticsError(f"{eid}: invalid domain {domain!r}")
    event_type = str(event.get("event_type") or "").strip()
    if not event_type:
        raise CaseStatisticsError(f"{eid}: event_type required")
    outcome = str(event.get("outcome") or "").strip()
    if not outcome:
        raise CaseStatisticsError(f"{eid}: outcome required")
    polarity = str(event.get("polarity") or "unknown").strip()
    if polarity not in ALLOWED_POLARITY:
        raise CaseStatisticsError(f"{eid}: invalid polarity {polarity!r}")
    verification = str(event.get("verification") or "unknown").strip()
    if verification not in ALLOWED_VERIFICATION:
        raise CaseStatisticsError(f"{eid}: invalid verification {verification!r}")
    age_basis = str(event.get("age_basis") or "unknown").strip()
    if age_basis not in ALLOWED_AGE_BASIS:
        raise CaseStatisticsError(f"{eid}: invalid age_basis {age_basis!r}")
    outcome_status = str(event.get("outcome_status") or "occurred").strip()
    if outcome_status not in ALLOWED_OUTCOME_STATUS:
        raise CaseStatisticsError(f"{eid}: invalid outcome_status {outcome_status!r}")
    event_date = event.get("event_date")
    if event_date is not None:
        event_date = str(event_date).strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", event_date):
            raise CaseStatisticsError(f"{eid}: event_date must be YYYY-MM-DD")
        try:
            datetime.strptime(event_date, "%Y-%m-%d")
        except ValueError as exc:
            raise CaseStatisticsError(f"{eid}: invalid event_date {event_date!r}") from exc
    out = {
        "event_id": eid,
        "domain": domain,
        "event_type": event_type,
        "outcome": outcome,
        "polarity": polarity,
        "severity": event.get("severity"),
        "verification": verification,
        "source_url": event.get("source_url"),
        "notes": event.get("notes"),
        "event_date": event_date,
        "event_year": event.get("event_year"),
        "age": event.get("age"),
        "age_basis": age_basis,
        "outcome_status": outcome_status,
    }
    for key in ("event_year", "age"):
        val = out[key]
        if val is not None and (isinstance(val, bool) or not isinstance(val, int)):
            raise CaseStatisticsError(f"{eid}: {key} must be an integer")
    if case_id is not None:
        out["case_id"] = case_id
    elif not str(event.get("case_id") or "").strip():
        raise CaseStatisticsError("event requires case_id")
    return out


def add_case(
    db_path: Path | str | None,
    payload: dict[str, Any],
    *,
    overwrite: bool = False,
    at: str | None = None,
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise CaseStatisticsError("case payload must be an object")
    missing = sorted(REQUIRED_CASE_FIELDS - set(payload))
    if missing:
        raise CaseStatisticsError(f"case missing required fields: {missing}")
    case_id = str(payload["case_id"]).strip()
    if not case_id:
        raise CaseStatisticsError("case_id must be non-empty")
    source_type = str(payload["source_type"]).strip()
    school_or_method = str(payload.get("school_or_method") or "unknown").strip()
    if not school_or_method:
        raise CaseStatisticsError(f"{case_id}: school_or_method must be non-empty when provided")
    case_role = str(payload.get("case_role") or "case").strip()
    if case_role not in ALLOWED_CASE_ROLES:
        raise CaseStatisticsError(f"{case_id}: invalid case_role {case_role!r}")
    consent = str(payload["consent_status"]).strip()
    if source_type not in ALLOWED_SOURCE_TYPES:
        raise CaseStatisticsError(f"{case_id}: invalid source_type {source_type!r}")
    if consent not in ALLOWED_CONSENT:
        raise CaseStatisticsError(f"{case_id}: invalid consent_status {consent!r}")
    if source_type == "public_case" and not payload.get("source_url"):
        raise CaseStatisticsError(f"{case_id}: public_case requires source_url")
    if source_type == "public_case" and consent != "public_published":
        raise CaseStatisticsError(f"{case_id}: public_case requires consent_status public_published")
    if source_type == "owner_consented" and consent != "owner_consent":
        raise CaseStatisticsError(f"{case_id}: owner_consented requires consent_status owner_consent")
    if source_type == "synthetic_test" and consent != "synthetic":
        raise CaseStatisticsError(f"{case_id}: synthetic_test requires consent_status synthetic")
    birth = _validate_birth(payload["birth"], case_id=case_id)
    confidence = str(payload.get("birth_time_confidence") or "unknown")
    if confidence not in ALLOWED_BIRTH_CONFIDENCE:
        raise CaseStatisticsError(f"{case_id}: invalid birth_time_confidence {confidence!r}")
    chart, chart_hash, ruleset_version = _cast_chart(birth)
    features = extract_features(chart)
    now = _now(at)
    path = _db_path(db_path)
    init_db(path)
    conn = _connect(path)
    try:
        existing = conn.execute("SELECT 1 FROM cases WHERE case_id=?", (case_id,)).fetchone()
        if existing and not overwrite:
            raise CaseStatisticsError(f"case already exists: {case_id} (use overwrite=true)")
        if existing:
            conn.execute("DELETE FROM cases WHERE case_id=?", (case_id,))
        conn.execute(
            """INSERT INTO cases(
                case_id,label,school_or_method,case_role,source_type,source_url,license_note,consent_status,anonymized,
                birth_calendar,birth_date,birth_time,birth_time_branch,gender,location,location_assumed,
                birth_time_confidence,chart_hash,ruleset_version,notes,created_at,updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                case_id, str(payload.get("label") or ""), school_or_method, case_role, source_type, payload.get("source_url"),
                payload.get("license_note"), consent, 1 if payload.get("anonymized", True) else 0,
                birth["calendar"], birth["date"], birth.get("time") or "", birth.get("time_branch"),
                birth["gender"], birth["location"], 1 if payload.get("location_assumed") else 0,
                confidence, chart_hash, ruleset_version, payload.get("notes"), now, now,
            ),
        )
        for feat in features:
            conn.execute(
                "INSERT INTO features(case_id,scope,feature_key,feature_value) VALUES (?,?,?,?)",
                (case_id, feat["scope"], feat["feature_key"], feat["feature_value"]),
            )
        events = payload.get("events") or []
        if not isinstance(events, list):
            raise CaseStatisticsError(f"{case_id}: events must be a list")
        for event in events:
            ev = _validate_event_payload(event, case_id=case_id)
            conn.execute(
                """INSERT INTO events(
                    event_id,case_id,event_date,event_year,age,age_basis,outcome_status,domain,event_type,outcome,polarity,
                    severity,verification,source_url,notes,created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    ev["event_id"], case_id, ev["event_date"], ev["event_year"], ev["age"],
                    ev["age_basis"], ev["outcome_status"],
                    ev["domain"], ev["event_type"], ev["outcome"], ev["polarity"], ev["severity"],
                    ev["verification"], ev["source_url"], ev["notes"], now,
                ),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {
        "ok": True,
        "case_id": case_id,
        "chart_hash": chart_hash,
        "feature_count": len(features),
        "event_count": len(events),
    }


def add_event(
    db_path: Path | str | None,
    payload: dict[str, Any],
    *,
    overwrite: bool = False,
    at: str | None = None,
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise CaseStatisticsError("event payload must be an object")
    ev = _validate_event_payload(payload)
    case_id = str(payload["case_id"]).strip()
    path = _db_path(db_path)
    init_db(path)
    conn = _connect(path)
    try:
        case = conn.execute("SELECT 1 FROM cases WHERE case_id=?", (case_id,)).fetchone()
        if not case:
            raise CaseStatisticsError(f"unknown case_id: {case_id}")
        existing = conn.execute("SELECT 1 FROM events WHERE event_id=?", (ev["event_id"],)).fetchone()
        if existing and not overwrite:
            raise CaseStatisticsError(f"event already exists: {ev['event_id']}")
        if existing:
            conn.execute("DELETE FROM events WHERE event_id=?", (ev["event_id"],))
        conn.execute(
            """INSERT INTO events(
                event_id,case_id,event_date,event_year,age,age_basis,outcome_status,domain,event_type,outcome,polarity,
                severity,verification,source_url,notes,created_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                ev["event_id"], case_id, ev["event_date"], ev["event_year"], ev["age"],
                ev["age_basis"], ev["outcome_status"],
                ev["domain"], ev["event_type"], ev["outcome"], ev["polarity"], ev["severity"],
                ev["verification"], ev["source_url"], ev["notes"], _now(at),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "event_id": ev["event_id"], "case_id": case_id}


def import_cases(
    db_path: Path | str | None,
    input_file: Path | str,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    path = Path(input_file)
    if not path.exists():
        raise CaseStatisticsError(f"input file not found: {path}")
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise CaseStatisticsError("input file is empty")
    if path.suffix.lower() == ".jsonl":
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    else:
        raw = json.loads(text)
        rows = raw if isinstance(raw, list) else raw.get("cases") if isinstance(raw, dict) else None
        if not isinstance(rows, list):
            raise CaseStatisticsError("JSON input must be a list or {'cases': [...]}")
    results = []
    for row in rows:
        results.append(add_case(db_path, row, overwrite=overwrite))
    return {"ok": True, "imported": len(results), "cases": results}


def _event_has_temporal_anchor(event: dict[str, Any]) -> bool:
    if _exact_event_date(event.get("event_date")) is not None:
        return True
    if event.get("event_year") is not None:
        return True
    return (
        event.get("age") is not None
        and event.get("age_basis") in {"actual", "nominal"}
    )


def _event_precision(event: dict[str, Any]) -> str:
    if _exact_event_date(event.get("event_date")) is not None:
        return "exact_date"
    if event.get("event_year") is not None:
        return "year_only"
    if event.get("age") is not None and event.get("age_basis") in {"actual", "nominal"}:
        return "age_only"
    return "unresolved"


def _control_evidence_errors(
    case_rows: list[dict[str, Any]],
    event_rows: list[dict[str, Any]],
) -> list[dict[str, str]]:
    events_by_case: dict[str, list[dict[str, Any]]] = {}
    for event in event_rows:
        events_by_case.setdefault(event["case_id"], []).append(event)
    errors: list[dict[str, str]] = []
    for case in case_rows:
        cid = case["case_id"]
        role = case["case_role"]
        source_type = case["source_type"]
        case_events = events_by_case.get(cid, [])
        occurred = [e for e in case_events if e["outcome_status"] == "occurred"]
        absent = [e for e in case_events if e["outcome_status"] == "absent"]
        if role != "control":
            if absent:
                errors.append({
                    "case_id": cid,
                    "error": "case_role=case contains absent event(s); mark the case as control or use occurred evidence",
                })
            continue
        if source_type == "synthetic_test":
            continue
        if not case_events:
            continue
        if source_type != "public_case":
            errors.append({
                "case_id": cid,
                "error": "control with events must be source_type=public_case or synthetic_test",
            })
        if not case.get("source_url"):
            errors.append({
                "case_id": cid,
                "error": "verified public negative control requires source_url",
            })
        if occurred:
            errors.append({
                "case_id": cid,
                "error": "placeholder/public negative control cannot contain occurred events",
            })
        if not absent:
            errors.append({
                "case_id": cid,
                "error": "public control with events requires at least one outcome_status=absent event",
            })
        for event in absent:
            eid = event["event_id"]
            if event.get("verification") not in {
                "verified_public_record", "third_party_case_report",
            }:
                errors.append({
                    "case_id": cid,
                    "error": f"{eid}: absent event requires verified_public_record or third_party_case_report verification",
                })
            if not _event_has_temporal_anchor(event):
                errors.append({
                    "case_id": cid,
                    "error": f"{eid}: absent event requires event_date/event_year or age with actual/nominal basis",
                })
    return errors


def _classify_control_classes(
    case_rows: list[dict[str, Any]],
    event_rows: list[dict[str, Any]],
) -> dict[str, int]:
    events_by_case: dict[str, list[dict[str, Any]]] = {}
    for event in event_rows:
        events_by_case.setdefault(event["case_id"], []).append(event)
    counts: dict[str, int] = {}
    for case in case_rows:
        if case["case_role"] != "control":
            cls = "case"
        else:
            cid = case["case_id"]
            case_events = events_by_case.get(cid, [])
            if case["source_type"] == "synthetic_test":
                cls = "synthetic_control"
            elif not case_events:
                cls = "placeholder_no_event_control"
            else:
                occurred = [e for e in case_events if e["outcome_status"] == "occurred"]
                absent = [e for e in case_events if e["outcome_status"] == "absent"]
                if (
                    case["source_type"] == "public_case"
                    and bool(case.get("source_url"))
                    and absent
                    and not occurred
                    and all(
                        e.get("verification") in {
                            "verified_public_record", "third_party_case_report",
                        }
                        and _event_has_temporal_anchor(e)
                        for e in absent
                    )
                ):
                    cls = "verified_public_negative_control"
                else:
                    cls = "inconsistent_control_evidence"
        counts[cls] = counts.get(cls, 0) + 1
    return dict(sorted(counts.items()))


def summary(db_path: Path | str | None = None) -> dict[str, Any]:
    path = _db_path(db_path)
    if not path.exists():
        raise CaseStatisticsError(f"statistics database not found: {path}")
    init_db(path)
    conn = _connect(path)
    try:
        cases = conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
        events = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        by_domain = {
            row["domain"]: row["n"]
            for row in conn.execute("SELECT domain, COUNT(*) n FROM events GROUP BY domain ORDER BY domain")
        }
        by_event_type = {
            row["event_type"]: row["n"]
            for row in conn.execute("SELECT event_type, COUNT(*) n FROM events GROUP BY event_type ORDER BY event_type")
        }
        by_source = {
            row["source_type"]: row["n"]
            for row in conn.execute("SELECT source_type, COUNT(*) n FROM cases GROUP BY source_type ORDER BY source_type")
        }
        by_school = {
            row["school_or_method"]: row["n"]
            for row in conn.execute("SELECT school_or_method, COUNT(*) n FROM cases GROUP BY school_or_method ORDER BY school_or_method")
        }
        by_role = {
            row["case_role"]: row["n"]
            for row in conn.execute("SELECT case_role, COUNT(*) n FROM cases GROUP BY case_role ORDER BY case_role")
        }
        by_control_class = _classify_control_classes(
            [dict(r) for r in conn.execute(
                "SELECT case_id, case_role, source_type, source_url FROM cases"
            )],
            [dict(r) for r in conn.execute(
                "SELECT event_id, case_id, event_date, event_year, age, age_basis, "
                "outcome_status, verification FROM events"
            )],
        )
        by_confidence = {
            row["birth_time_confidence"]: row["n"]
            for row in conn.execute("SELECT birth_time_confidence, COUNT(*) n FROM cases GROUP BY birth_time_confidence ORDER BY birth_time_confidence")
        }
        by_verification = {
            row["verification"]: row["n"]
            for row in conn.execute("SELECT verification, COUNT(*) n FROM events GROUP BY verification ORDER BY verification")
        }
        by_outcome_status = {
            row["outcome_status"]: row["n"]
            for row in conn.execute("SELECT outcome_status, COUNT(*) n FROM events GROUP BY outcome_status ORDER BY outcome_status")
        }
        by_domain_occurred = {
            row["domain"]: row["n"]
            for row in conn.execute(
                "SELECT domain, COUNT(*) n FROM events WHERE outcome_status='occurred' GROUP BY domain ORDER BY domain"
            )
        }
        event_rows = conn.execute(
            "SELECT event_date,event_year,age,age_basis,outcome_status FROM events"
        ).fetchall()
        temporal_coverage = {
            "events_total": len(event_rows),
            "occurred_events": sum(1 for r in event_rows if r["outcome_status"] == "occurred"),
            "absent_events": sum(1 for r in event_rows if r["outcome_status"] == "absent"),
            "events_with_event_date": sum(1 for r in event_rows if r["event_date"]),
            "events_with_event_year": sum(1 for r in event_rows if r["event_year"] is not None),
            "events_with_age": sum(1 for r in event_rows if r["age"] is not None),
            "events_with_any_temporal_anchor": sum(
                1 for r in event_rows
                if r["event_date"] or r["event_year"] is not None or r["age"] is not None
            ),
            "events_resolvable_to_year": sum(
                1 for r in event_rows
                if r["event_date"] or r["event_year"] is not None
                or (r["age"] is not None and r["age_basis"] in {"actual", "nominal"})
            ),
        }
        case_ids_with_events = conn.execute("SELECT COUNT(DISTINCT case_id) FROM events").fetchone()[0]
        predictions_by_status = {
            row["outcome_status"]: row["n"]
            for row in conn.execute(
                "SELECT outcome_status, COUNT(*) n FROM predictions GROUP BY outcome_status ORDER BY outcome_status"
            )
        }
        return {
            "ok": True,
            "db_path": str(path),
            "counts": {
                "cases": cases,
                "events": events,
                "cases_with_events": case_ids_with_events,
                "features": conn.execute("SELECT COUNT(*) FROM features").fetchone()[0],
                "predictions": conn.execute("SELECT COUNT(*) FROM predictions").fetchone()[0],
            },
            "predictions_by_status": predictions_by_status,
            "events_by_domain": by_domain,
            "events_by_domain_occurred": by_domain_occurred,
            "events_by_type": by_event_type,
            "events_by_outcome_status": by_outcome_status,
            "cases_by_source_type": by_source,
            "cases_by_role": by_role,
            "cases_by_control_class": by_control_class,
            "cases_by_school": by_school,
            "cases_by_birth_confidence": by_confidence,
            "events_by_verification": by_verification,
            "temporal_coverage": temporal_coverage,
            "caveats": [
                "Small/exploratory local dataset; public case reports are selected, not population-representative controls.",
                "Control classes reported separately: verified_public_negative_control vs placeholder_no_event_control vs synthetic_control; placeholder/synthetic controls are not verified real-world absence or a population baseline.",
                "Birth time/date confidence varies; check birth_time_confidence and location_assumed before interpreting.",
                "Contingency counts are exploratory; no causal or predictive accuracy claim.",
            ],
        }
    finally:
        conn.close()


def quality(db_path: Path | str | None = None) -> dict[str, Any]:
    path = _db_path(db_path)
    if not path.exists():
        raise CaseStatisticsError(f"statistics database not found: {path}")
    init_db(path)
    summ = summary(path)
    temporal = temporal_validation(path)
    conn = _connect(path)
    try:
        case_rows = [dict(r) for r in conn.execute(
            "SELECT case_id, case_role, source_type, source_url, birth_time_confidence, location_assumed "
            "FROM cases ORDER BY case_id"
        )]
        event_rows = [dict(r) for r in conn.execute(
            "SELECT event_id, case_id, event_date, event_year, age, age_basis, "
            "outcome_status, verification FROM events ORDER BY case_id, event_id"
        )]
    finally:
        conn.close()
    precision = {"exact_date": 0, "year_only": 0, "age_only": 0, "unresolved": 0}
    occurred_precision = {"exact_date": 0, "year_only": 0, "age_only": 0, "unresolved": 0}
    for event in event_rows:
        bucket = _event_precision(event)
        precision[bucket] += 1
        if event["outcome_status"] == "occurred":
            occurred_precision[bucket] += 1
    control_errors = _control_evidence_errors(case_rows, event_rows)
    verified_count = summ["cases_by_control_class"].get("verified_public_negative_control", 0)
    placeholder_or_synthetic = sum(
        summ["cases_by_control_class"].get(key, 0)
        for key in ("placeholder_no_event_control", "synthetic_control")
    )
    gaps: list[dict[str, str]] = []
    if verified_count == 0:
        gaps.append({
            "code": "verified_public_negative_controls_zero",
            "message": "No verified_public_negative_control cases in dataset.",
        })
    if verified_count == 0 and placeholder_or_synthetic:
        gaps.append({
            "code": "placeholder_or_synthetic_controls_only",
            "message": "Only placeholder/synthetic controls exist; they are not verified real-world absence or a population baseline.",
        })
    if precision["exact_date"] < 5:
        gaps.append({
            "code": "few_exact_event_dates",
            "message": f"Only {precision['exact_date']} event(s) have exact event_date; monthly layer coverage is limited.",
        })
    if precision["unresolved"]:
        gaps.append({
            "code": "unresolved_temporal_events",
            "message": f"{precision['unresolved']} event(s) lack a usable date/year/age anchor.",
        })
    if summ["counts"]["cases"] < 30:
        gaps.append({
            "code": "small_pilot_sample",
            "message": f"Only {summ['counts']['cases']} cases; not a population basis for inference.",
        })
    if control_errors:
        gaps.append({
            "code": "control_evidence_inconsistencies",
            "message": f"{len(control_errors)} control evidence validation error(s).",
        })
    location_assumed_true = sum(1 for r in case_rows if r["location_assumed"])
    return {
        "ok": True,
        "db_path": str(path),
        "counts": summ["counts"],
        "cases_by_role": summ["cases_by_role"],
        "cases_by_control_class": summ["cases_by_control_class"],
        "cases_by_school": summ["cases_by_school"],
        "cases_by_source_type": summ["cases_by_source_type"],
        "events_by_outcome_status": summ["events_by_outcome_status"],
        "events_by_domain_occurred": summ["events_by_domain_occurred"],
        "temporal_precision": precision,
        "occurred_events_by_temporal_precision": occurred_precision,
        "temporal_coverage": temporal["coverage"],
        "birth_quality": {
            "cases_by_birth_confidence": summ["cases_by_birth_confidence"],
            "location_assumed_true": location_assumed_true,
            "location_assumed_false": len(case_rows) - location_assumed_true,
        },
        "verified_public_negative_controls": verified_count,
        "control_evidence_inconsistencies": control_errors,
        "gaps": gaps,
        "caveats": [
            "Quality report is descriptive for a tiny selected/placeholder pilot; it is not a readiness or statistical-validity certificate.",
            "Public cases are selected/non-representative; placeholder/synthetic controls are not verified absence or a population baseline.",
            "Temporal precision describes recorded database anchors, not whether every public event date was found.",
        ],
    }


def query_feature(
    db_path: Path | str | None,
    *,
    feature_key: str,
    feature_value: str | None = None,
    domain: str | None = None,
    event_type: str | None = None,
    school: str | None = None,
) -> dict[str, Any]:
    if not feature_key or not isinstance(feature_key, str):
        raise CaseStatisticsError("feature_key must be a non-empty string")
    if domain is not None and domain not in ALLOWED_DOMAINS:
        raise CaseStatisticsError(f"invalid domain {domain!r}")
    path = _db_path(db_path)
    if not path.exists():
        raise CaseStatisticsError(f"statistics database not found: {path}")
    init_db(path)
    conn = _connect(path)
    try:
        if school:
            case_rows = conn.execute(
                "SELECT * FROM cases WHERE school_or_method=?", (school,)
            ).fetchall()
        else:
            case_rows = conn.execute("SELECT * FROM cases").fetchall()
        all_cases = {row["case_id"]: dict(row) for row in case_rows}
        allowed_case_ids = set(all_cases)
        if feature_value is None:
            feat_rows = conn.execute(
                "SELECT case_id, feature_value FROM features WHERE feature_key=?", (feature_key,)
            ).fetchall()
        else:
            feat_rows = conn.execute(
                "SELECT case_id, feature_value FROM features WHERE feature_key=? AND feature_value=?",
                (feature_key, feature_value),
            ).fetchall()
        feature_map = {
            row["case_id"]: row["feature_value"]
            for row in feat_rows if row["case_id"] in allowed_case_ids
        }
        where = ["outcome_status='occurred'"]
        params: list[Any] = []
        if domain:
            where.append("domain=?")
            params.append(domain)
        if event_type:
            where.append("event_type=?")
            params.append(event_type)
        sql = "SELECT * FROM events WHERE " + " AND ".join(where)
        event_rows = [
            dict(row) for row in conn.execute(sql, params)
            if row["case_id"] in allowed_case_ids
        ]
        outcome_case_ids = {row["case_id"] for row in event_rows}
        feature_case_ids = set(feature_map)
        if feature_value is None:
            # No specific value: simply report distribution of feature values.
            value_counts: dict[str, int] = {}
            for cid, val in feature_map.items():
                value_counts[val] = value_counts.get(val, 0) + 1
            return {
                "ok": True,
                "feature_key": feature_key,
                "feature_value": None,
                "school": school,
                "value_counts": dict(sorted(value_counts.items())),
                "case_count_with_feature": len(feature_case_ids),
                "outcome_case_count": len(outcome_case_ids),
                "caveats": ["Feature value distribution only; choose feature_value for outcome contingency."],
            }
        both = sorted(feature_case_ids & outcome_case_ids)
        feat_only = sorted(feature_case_ids - outcome_case_ids)
        out_only = sorted(outcome_case_ids - feature_case_ids)
        neither = sorted(set(all_cases) - feature_case_ids - outcome_case_ids)
        def rate(num: int, den: int) -> float | None:
            return round(num / den, 4) if den else None
        with_rate = rate(len(both), len(feature_case_ids))
        without_rate = rate(len(out_only), len(out_only) + len(neither))
        lift = round(with_rate / without_rate, 3) if with_rate is not None and without_rate not in (None, 0) else None
        return {
            "ok": True,
            "feature_key": feature_key,
            "feature_value": feature_value,
            "domain": domain,
            "event_type": event_type,
            "school": school,
            "contingency": {
                "feature_and_outcome": len(both),
                "feature_no_outcome": len(feat_only),
                "no_feature_outcome": len(out_only),
                "no_feature_no_outcome": len(neither),
            },
            "cases_with_feature": len(feature_case_ids),
            "outcome_cases": len(outcome_case_ids),
            "rate_with_feature": with_rate,
            "rate_without_feature": without_rate,
            "lift": lift,
            "matched_case_ids": both,
            "matched_outcomes": [
                {
                    "case_id": row["case_id"], "event_id": row["event_id"],
                    "domain": row["domain"], "event_type": row["event_type"],
                    "outcome": row["outcome"], "verification": row["verification"],
                }
                for row in event_rows if row["case_id"] in both
            ],
            "caveats": [
                "Tiny/pilot sample: rates and lift are unstable and not evidence of accuracy/causation.",
                "Public cases and dramatic events are selected; control cases are few/partly synthetic or placeholder no-event controls, not population controls.",
                "Only outcome_status='occurred' events count as outcomes; absent/control events are recorded separately.",
                "Birth time/place confidence and school differences can change features.",
            ],
        }
    finally:
        conn.close()


def _birth_year_from_row(row: sqlite3.Row | dict[str, Any]) -> int | None:
    match = re.match(r"^(\d{4})-\d{2}-\d{2}$", str(row["birth_date"] or "").strip())
    return int(match.group(1)) if match else None


def _resolve_event_year(
    event: sqlite3.Row | dict[str, Any],
    birth_year: int | None,
) -> tuple[int | None, str]:
    if event["event_date"]:
        return int(str(event["event_date"])[:4]), "event_date"
    if event["event_year"] is not None:
        return int(event["event_year"]), "event_year"
    if event["age"] is not None and birth_year is not None:
        if event["age_basis"] == "nominal":
            return birth_year + int(event["age"]) - 1, "age_nominal"
        if event["age_basis"] == "actual":
            return birth_year + int(event["age"]), "age_actual_approx"
    return None, "unresolved"


def _layer_summary(
    chart: dict[str, Any],
    layer_name: str,
    domain: str,
) -> dict[str, Any] | None:
    layer = (chart.get("layers") or {}).get(layer_name)
    if not isinstance(layer, dict):
        return None
    palaces = layer.get("palaces") or []
    sihua = layer.get("sihua") or {}
    domain_palaces = DOMAIN_PALACES.get(domain, ["命宮"])
    sihua_locations: dict[str, dict[str, Any]] = {}
    domain_sihua_hits: list[dict[str, Any]] = []
    for htype, star in sihua.items():
        star_s = str(star)
        found = next(
            (
                p for p in palaces
                if star_s in [
                    s.get("name") if isinstance(s, dict) else s
                    for s in (p.get("stars") or [])
                ]
            ),
            None,
        )
        location = {
            "star": star_s,
            "layer_palace": found.get("palace") if found else None,
            "natal_palace": found.get("natal_palace") if found else None,
            "branch": found.get("branch") if found else None,
        }
        sihua_locations[str(htype)] = location
        if location["natal_palace"] in domain_palaces:
            domain_sihua_hits.append({
                "type": str(htype),
                "star": star_s,
                "layer_palace": location["layer_palace"],
                "natal_palace": location["natal_palace"],
            })
    ming_palace = next((p for p in palaces if p.get("palace") == "命宮"), None)
    out: dict[str, Any] = {
        "sihua": {str(k): str(v) for k, v in sihua.items()},
        "sihua_locations": sihua_locations,
        "ming_branch": layer.get("ming_branch"),
        "ming_natal_palace": ming_palace.get("natal_palace") if ming_palace else None,
        "domain_palaces": domain_palaces,
        "ming_in_domain_palaces": bool(
            ming_palace and ming_palace.get("natal_palace") in domain_palaces
        ),
        "domain_sihua_hits": domain_sihua_hits,
    }
    if layer_name == "big_limit":
        out.update({
            "age": layer.get("age"),
            "order": layer.get("order"),
            "age_start": layer.get("age_start"),
            "age_end": layer.get("age_end"),
            "branch": layer.get("branch"),
            "stem": layer.get("stem"),
        })
    elif layer_name == "annual":
        out.update({
            "age": layer.get("age"),
            "year_ganzhi": layer.get("year_ganzhi"),
        })
    elif layer_name == "monthly":
        out.update({
            "lunar_month": layer.get("lunar_month"),
            "effective_month": layer.get("effective_month"),
            "leap": layer.get("leap"),
            "leap_rule": layer.get("leap_rule"),
            "month_ganzhi": layer.get("month_ganzhi"),
            "solar_date_range": layer.get("solar_date_range"),
        })
    return out


def _birth_from_case_row(case: dict[str, Any]) -> dict[str, Any]:
    birth: dict[str, Any] = {
        "calendar": case["birth_calendar"],
        "date": case["birth_date"],
        "gender": case["gender"],
        "location": case["location"],
    }
    if case.get("birth_time"):
        birth["time"] = case["birth_time"]
    elif case.get("birth_time_branch"):
        birth["time_branch"] = case["birth_time_branch"]
    return birth


def _exact_event_date(event_date: Any) -> tuple[int, int, int] | None:
    if not event_date:
        return None
    text = str(event_date).strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        return None
    return parsed.year, parsed.month, parsed.day


def temporal_validation(db_path: Path | str | None = None) -> dict[str, Any]:
    """Return deterministic big-limit/annual/monthly layer facts for dated events.

    This is a data-coverage and layer-fact helper for temporal validation, not a
    scoring/accuracy claim. Events without a usable date/year/age anchor are
    reported as unresolved; monthly facts require an exact ISO event_date.
    """
    path = _db_path(db_path)
    if not path.exists():
        raise CaseStatisticsError(f"statistics database not found: {path}")
    init_db(path)
    conn = _connect(path)
    try:
        cases = {
            row["case_id"]: dict(row)
            for row in conn.execute("SELECT * FROM cases ORDER BY case_id")
        }
        events = [dict(row) for row in conn.execute("SELECT * FROM events ORDER BY case_id, event_id")]
    finally:
        conn.close()
    version = prov.version_metadata()
    cache: dict[tuple[str, int], dict[str, Any]] = {}
    monthly_cache: dict[tuple[str, str], dict[str, Any]] = {}
    out_events: list[dict[str, Any]] = []
    resolved_count = 0
    big_limit_count = 0
    annual_count = 0
    error_count = 0
    exact_date_count = 0
    monthly_count = 0
    monthly_error_count = 0
    for event in events:
        case = cases.get(event["case_id"]) or {}
        resolved_year, resolved_from = _resolve_event_year(
            event, _birth_year_from_row(case) if case else None
        )
        exact_date = _exact_event_date(event.get("event_date"))
        if exact_date is not None:
            exact_date_count += 1
        record: dict[str, Any] = {
            "event_id": event["event_id"],
            "case_id": event["case_id"],
            "case_role": case.get("case_role"),
            "school_or_method": case.get("school_or_method"),
            "domain": event["domain"],
            "event_type": event["event_type"],
            "outcome_status": event["outcome_status"],
            "event_date": event["event_date"],
            "event_year": event["event_year"],
            "age": event["age"],
            "age_basis": event["age_basis"],
            "resolved_year": resolved_year,
            "resolved_from": resolved_from,
            "big_limit": None,
            "annual": None,
            "monthly": None,
        }
        if resolved_year is not None and case:
            resolved_count += 1
            birth = _birth_from_case_row(case)
            key = (event["case_id"], resolved_year)
            try:
                if key not in cache:
                    result = at._dispatch(
                        "chart.cast", {"birth": birth, "query": {"year": resolved_year}}, version
                    )
                    cache[key] = result["chart"]
                chart = cache[key]
                record["big_limit"] = _layer_summary(chart, "big_limit", event["domain"])
                record["annual"] = _layer_summary(chart, "annual", event["domain"])
                if record["big_limit"] is not None:
                    big_limit_count += 1
                if record["annual"] is not None:
                    annual_count += 1
            except Exception as exc:  # noqa: BLE001
                error_count += 1
                record["layer_error"] = str(exc)
        if exact_date is not None and case:
            try:
                y, m, d = exact_date
                lunar_cal = solar_to_lunar(y, m, d)
                lunar = lunar_cal["lunar"]
                month_key = (event["case_id"], str(event["event_date"]))
                if month_key not in monthly_cache:
                    month_query = {
                        "year": int(lunar["year"]),
                        "year_ganzhi": lunar_cal["year_ganzhi"],
                        "month": int(lunar["month"]),
                        "day": int(lunar["day"]),
                        "leap": bool(lunar["leap"]),
                    }
                    month_result = at._dispatch(
                        "chart.cast",
                        {"birth": _birth_from_case_row(case), "query": month_query},
                        version,
                    )
                    monthly_cache[month_key] = month_result["chart"]
                record["monthly"] = _layer_summary(
                    monthly_cache[month_key], "monthly", event["domain"]
                )
                if record["monthly"] is not None:
                    monthly_count += 1
            except Exception as exc:  # noqa: BLE001
                monthly_error_count += 1
                record["monthly_error"] = str(exc)
        out_events.append(record)
    return {
        "ok": True,
        "db_path": str(path),
        "coverage": {
            "events_total": len(out_events),
            "events_with_resolved_year": resolved_count,
            "events_with_big_limit_layer": big_limit_count,
            "events_with_annual_layer": annual_count,
            "events_with_exact_event_date": exact_date_count,
            "events_with_monthly_layer": monthly_count,
            "events_with_monthly_error": monthly_error_count,
            "events_unresolved": len(out_events) - resolved_count,
            "events_with_layer_error": error_count,
            "cases_with_resolved_temporal_events": len({
                e["case_id"] for e in out_events if e["resolved_year"] is not None
            }),
            "resolved_from": {
                source: sum(1 for e in out_events if e["resolved_from"] == source)
                for source in sorted({e["resolved_from"] for e in out_events})
            },
        },
        "events": out_events,
        "caveats": [
            "Temporal layer facts are deterministic big-limit/annual/monthly snapshots for dated events, not prediction accuracy claims.",
            "event_year/event_date are used directly; ages are converted using age_basis (nominal/actual) and birth year and may be approximate.",
            "Monthly facts require an exact ISO event_date and use deterministic solar-to-lunar conversion and engine monthly query semantics; reviewed KB monthly rule coverage is low, so monthly facts are structural layer signals only.",
            "Events without event_date/event_year/resolvable age remain unresolved; many public snippet events still lack dates.",
            "Tiny selected/control pilot: layer hits are exploratory and not evidence of causal or predictive validity.",
        ],
    }


def _storage_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _validate_prediction_payload(prediction: Any) -> dict[str, Any]:
    if not isinstance(prediction, dict):
        raise CaseStatisticsError("prediction payload must be an object")
    pid = str(prediction.get("prediction_id") or "").strip()
    if not pid:
        raise CaseStatisticsError("prediction_id required")
    case_id = str(prediction.get("case_id") or "").strip()
    if not case_id:
        raise CaseStatisticsError(f"{pid}: case_id required")
    domain = str(prediction.get("domain") or "").strip()
    if domain not in ALLOWED_PREDICTION_DOMAINS:
        raise CaseStatisticsError(f"{pid}: invalid prediction domain {domain!r}")
    direction = str(prediction.get("direction") or "").strip()
    if not direction:
        raise CaseStatisticsError(f"{pid}: direction required")
    confidence = str(prediction.get("confidence") or "unknown").strip()
    if confidence not in ALLOWED_PREDICTION_CONFIDENCE:
        raise CaseStatisticsError(f"{pid}: invalid confidence {confidence!r}")
    outcome_status = str(prediction.get("outcome_status") or "open").strip()
    if outcome_status not in ALLOWED_PREDICTION_STATUS:
        raise CaseStatisticsError(f"{pid}: invalid prediction outcome_status {outcome_status!r}")
    age_basis = str(prediction.get("predicted_age_basis") or "unknown").strip()
    if age_basis not in ALLOWED_AGE_BASIS:
        raise CaseStatisticsError(f"{pid}: invalid predicted_age_basis {age_basis!r}")
    out = {
        "prediction_id": pid,
        "case_id": case_id,
        "source_ref": prediction.get("source_ref"),
        "domain": domain,
        "predicted_event_type": str(prediction["predicted_event_type"]).strip()
        if prediction.get("predicted_event_type") not in (None, "") else None,
        "direction": direction,
        "confidence": confidence,
        "window_start_year": prediction.get("window_start_year"),
        "window_end_year": prediction.get("window_end_year"),
        "predicted_age": prediction.get("predicted_age"),
        "predicted_age_basis": age_basis,
        "conditions": _storage_text(prediction.get("conditions")),
        "counter_evidence": _storage_text(prediction.get("counter_evidence")),
        "falsifiers": _storage_text(prediction.get("falsifiers")),
        "evidence": _storage_text(prediction.get("evidence")),
        "notes": prediction.get("notes"),
        "outcome_status": outcome_status,
        "matched_event_ids": _storage_text(prediction.get("matched_event_ids")),
    }
    for key in ("window_start_year", "window_end_year", "predicted_age"):
        val = out[key]
        if val is not None and (isinstance(val, bool) or not isinstance(val, int)):
            raise CaseStatisticsError(f"{pid}: {key} must be an integer")
    if (
        out["window_start_year"] is not None
        and out["window_end_year"] is not None
        and out["window_start_year"] > out["window_end_year"]
    ):
        raise CaseStatisticsError(f"{pid}: window_start_year must be <= window_end_year")
    return out


def add_prediction(
    db_path: Path | str | None,
    payload: dict[str, Any],
    *,
    overwrite: bool = False,
    at: str | None = None,
) -> dict[str, Any]:
    pred = _validate_prediction_payload(payload)
    path = _db_path(db_path)
    init_db(path)
    conn = _connect(path)
    try:
        case = conn.execute(
            "SELECT 1 FROM cases WHERE case_id=?", (pred["case_id"],)
        ).fetchone()
        if not case:
            raise CaseStatisticsError(f"unknown case_id: {pred['case_id']}")
        existing = conn.execute(
            "SELECT 1 FROM predictions WHERE prediction_id=?", (pred["prediction_id"],)
        ).fetchone()
        if existing and not overwrite:
            raise CaseStatisticsError(
                f"prediction already exists: {pred['prediction_id']}"
            )
        if existing:
            conn.execute(
                "DELETE FROM predictions WHERE prediction_id=?", (pred["prediction_id"],)
            )
        now = _now(at)
        conn.execute(
            """INSERT INTO predictions(
                prediction_id,case_id,source_ref,domain,predicted_event_type,direction,
                confidence,window_start_year,window_end_year,predicted_age,
                predicted_age_basis,conditions,counter_evidence,falsifiers,evidence,
                notes,outcome_status,matched_event_ids,created_at,updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                pred["prediction_id"], pred["case_id"], pred["source_ref"], pred["domain"],
                pred["predicted_event_type"], pred["direction"], pred["confidence"],
                pred["window_start_year"], pred["window_end_year"], pred["predicted_age"],
                pred["predicted_age_basis"], pred["conditions"], pred["counter_evidence"],
                pred["falsifiers"], pred["evidence"], pred["notes"], pred["outcome_status"],
                pred["matched_event_ids"], now, now,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "prediction_id": pred["prediction_id"], "case_id": pred["case_id"]}


def list_predictions(
    db_path: Path | str | None = None,
    *,
    case_id: str | None = None,
    outcome_status: str | None = None,
) -> dict[str, Any]:
    path = _db_path(db_path)
    if not path.exists():
        raise CaseStatisticsError(f"statistics database not found: {path}")
    init_db(path)
    if outcome_status is not None and outcome_status not in ALLOWED_PREDICTION_STATUS:
        raise CaseStatisticsError(f"invalid outcome_status {outcome_status!r}")
    conn = _connect(path)
    try:
        where = []
        params: list[Any] = []
        if case_id:
            where.append("case_id=?")
            params.append(case_id)
        if outcome_status:
            where.append("outcome_status=?")
            params.append(outcome_status)
        sql = "SELECT * FROM predictions" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY prediction_id"
        rows = [dict(row) for row in conn.execute(sql, params)]
        return {"ok": True, "count": len(rows), "predictions": rows}
    finally:
        conn.close()


def backtest_predictions(
    db_path: Path | str | None = None,
    *,
    prediction_id: str | None = None,
    as_of_year: int | None = None,
) -> dict[str, Any]:
    path = _db_path(db_path)
    if not path.exists():
        raise CaseStatisticsError(f"statistics database not found: {path}")
    init_db(path)
    if as_of_year is None:
        as_of_year = datetime.now(timezone.utc).year
    conn = _connect(path)
    try:
        if prediction_id:
            pred_rows = [dict(r) for r in conn.execute(
                "SELECT * FROM predictions WHERE prediction_id=?", (prediction_id,)
            )]
            if not pred_rows:
                raise CaseStatisticsError(f"unknown prediction_id: {prediction_id}")
        else:
            pred_rows = [dict(r) for r in conn.execute(
                "SELECT * FROM predictions ORDER BY prediction_id"
            )]
        cases = {
            row["case_id"]: dict(row)
            for row in conn.execute("SELECT * FROM cases")
        }
        event_rows: dict[str, list[dict[str, Any]]] = {}
        for row in conn.execute(
            "SELECT * FROM events WHERE outcome_status='occurred' ORDER BY event_id"
        ):
            event_rows.setdefault(row["case_id"], []).append(dict(row))
        results: list[dict[str, Any]] = []
        counts: dict[str, int] = {}
        now = _now()
        for pred in pred_rows:
            case = cases.get(pred["case_id"])
            birth_year = _birth_year_from_row(case) if case else None
            effective_start = pred["window_start_year"]
            effective_end = pred["window_end_year"]
            if (
                effective_start is None
                and effective_end is None
                and pred["predicted_age"] is not None
                and birth_year is not None
            ):
                if pred["predicted_age_basis"] == "nominal":
                    derived = birth_year + int(pred["predicted_age"]) - 1
                elif pred["predicted_age_basis"] == "actual":
                    derived = birth_year + int(pred["predicted_age"])
                else:
                    derived = None
                if derived is not None:
                    effective_start = effective_end = derived
            matched: list[dict[str, Any]] = []
            for ev in event_rows.get(pred["case_id"], []):
                if pred["domain"] != "any" and ev["domain"] != pred["domain"]:
                    continue
                if (
                    pred["predicted_event_type"]
                    and ev["event_type"] != pred["predicted_event_type"]
                ):
                    continue
                ev_year, _ = _resolve_event_year(ev, birth_year)
                if effective_start is not None or effective_end is not None:
                    if ev_year is None:
                        continue
                    if effective_start is not None and ev_year < effective_start:
                        continue
                    if effective_end is not None and ev_year > effective_end:
                        continue
                matched.append(ev)
            if matched:
                status = "matched"
            elif effective_start is None and effective_end is None:
                status = "unclear"
            elif effective_start is not None and as_of_year < effective_start:
                status = "pending"
            elif effective_end is not None and as_of_year >= effective_end:
                status = "not_matched"
            else:
                status = "pending"
            matched_ids = [ev["event_id"] for ev in matched]
            conn.execute(
                """UPDATE predictions
                   SET outcome_status=?, matched_event_ids=?, updated_at=?
                   WHERE prediction_id=?""",
                (
                    status,
                    _storage_text(matched_ids) if matched_ids else None,
                    now,
                    pred["prediction_id"],
                ),
            )
            counts[status] = counts.get(status, 0) + 1
            results.append({
                "prediction_id": pred["prediction_id"],
                "case_id": pred["case_id"],
                "domain": pred["domain"],
                "predicted_event_type": pred["predicted_event_type"],
                "direction": pred["direction"],
                "effective_window": {
                    "start_year": effective_start,
                    "end_year": effective_end,
                },
                "as_of_year": as_of_year,
                "outcome_status": status,
                "matched_event_ids": matched_ids,
                "matched_events": [
                    {
                        "event_id": ev["event_id"],
                        "domain": ev["domain"],
                        "event_type": ev["event_type"],
                        "outcome": ev["outcome"],
                        "event_date": ev["event_date"],
                        "event_year": ev["event_year"],
                        "age": ev["age"],
                        "age_basis": ev["age_basis"],
                    }
                    for ev in matched
                ],
            })
        conn.commit()
        return {
            "ok": True,
            "as_of_year": as_of_year,
            "counts_by_status": counts,
            "predictions": results,
            "caveats": [
                "Backtest matching is a structural/date-window comparison against recorded occurred events, not proof of predictive accuracy.",
                "Tiny selected/pilot data: matched/not_matched counts are descriptive only; control/placeholder events may be absent.",
            ],
        }
    finally:
        conn.close()


def exploratory_analysis(
    db_path: Path | str | None = None,
    *,
    sample_limit: int = 20,
    feature_key: str | None = None,
) -> dict[str, Any]:
    path = _db_path(db_path)
    if not path.exists():
        raise CaseStatisticsError(f"statistics database not found: {path}")
    summ = summary(path)
    init_db(path)
    conn = _connect(path)
    try:
        total_cases = conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
        domain_case_counts: dict[str, int] = {}
        for row in conn.execute(
            "SELECT domain, COUNT(DISTINCT case_id) n FROM events WHERE outcome_status='occurred' GROUP BY domain"
        ):
            domain_case_counts[row["domain"]] = row["n"]
        base_rates = {
            domain: {
                "cases_with_occurred_event": count,
                "total_cases": total_cases,
                "rate": round(count / total_cases, 4) if total_cases else None,
            }
            for domain, count in sorted(domain_case_counts.items())
        }
        feature_summary: dict[str, Any]
        if feature_key:
            dist_rows = conn.execute(
                """SELECT feature_value, COUNT(DISTINCT case_id) n
                   FROM features WHERE feature_key=? AND feature_value!=''
                   GROUP BY feature_value ORDER BY n DESC, feature_value""",
                (feature_key,),
            ).fetchall()
            feature_summary = {
                "feature_key": feature_key,
                "value_counts": {row["feature_value"]: row["n"] for row in dist_rows},
                "distinct_cases_with_key": sum(row["n"] for row in dist_rows),
            }
        else:
            top_rows = conn.execute(
                """SELECT feature_key, feature_value, COUNT(DISTINCT case_id) n
                   FROM features WHERE feature_value!=''
                   GROUP BY feature_key, feature_value
                   ORDER BY n DESC, feature_key, feature_value LIMIT ?""",
                (max(1, int(sample_limit)),),
            ).fetchall()
            feature_summary = {
                "top_feature_values": [
                    {
                        "feature_key": row["feature_key"],
                        "feature_value": row["feature_value"],
                        "case_count": row["n"],
                    }
                    for row in top_rows
                ],
                "feature_key_count": conn.execute(
                    "SELECT COUNT(DISTINCT feature_key) FROM features"
                ).fetchone()[0],
            }
        return {
            "ok": True,
            "db_path": str(path),
            "counts": summ["counts"],
            "cases_by_role": summ["cases_by_role"],
            "cases_by_control_class": summ["cases_by_control_class"],
            "cases_by_school": summ["cases_by_school"],
            "events_by_outcome_status": summ["events_by_outcome_status"],
            "events_by_domain_occurred": summ["events_by_domain_occurred"],
            "temporal_coverage": summ["temporal_coverage"],
            "base_rates_by_domain": base_rates,
            "feature_summary": feature_summary,
            "caveats": [
                "Exploratory/descriptive only: tiny selected pilot, no population representativeness and no significance/causal claim.",
                "Base rates count cases with at least one recorded occurred event in a domain; absent/placeholder controls and missing event data can bias them.",
                "Multiple feature comparisons inflate apparent patterns; pre-register hypotheses before treating any feature as evidence.",
            ],
        }
    finally:
        conn.close()


def _studio_root(studio_dir: Path | str | None = None) -> Path:
    if studio_dir is not None:
        return Path(studio_dir)
    env = os.environ.get("ZWDS_STUDIO_DIR")
    return Path(env) if env else ROOT / "var" / "studio"


def _infer_domain_from_text(text: str) -> str:
    lowered = text.lower()
    keyword_domains = [
        ("health", ("health", "illness", "sick", "disease", "hospital", "手術", "病", "醫", "癌", "心臟", "牙")),
        ("relationship", ("relationship", "marriage", "divorce", "widow", "partner", "感情", "婚", "離婚", "喪偶", "伴侶", "分手")),
        ("family", ("family", "children", "child", "parent", "sibling", "家庭", "子女", "父母", "兄弟", "家人")),
        ("wealth", ("wealth", "money", "finance", "invest", "property", "debt", "財", "錢", "投資", "置業", "樓", "債")),
        ("career", ("career", "work", "job", "business", "promotion", "company", "事業", "工作", "升職", "轉工", "創業", "退休")),
        ("migration", ("migration", "move", "relocat", "abroad", "immigrat", "搬家", "移民", "移居", "外國", "海外")),
        ("education", ("education", "study", "school", "exam", "degree", "學業", "讀書", "考試", "學位", "進修")),
        ("safety", ("accident", "injury", "surgery", "violence", "意外", "手術", "受傷", "骨折", "交通", "打架")),
        ("social", ("friend", "social", "partner", "team", "friend", "朋友", "社交", "合作", "同事")),
        ("inner", ("mental", "emotion", "anxiety", "sleep", "spiritual", "情緒", "失眠", "焦慮", "精神", "信仰")),
    ]
    for domain, words in keyword_domains:
        if any(word in lowered for word in words):
            return domain
    return "other"


def _studio_person_document(
    studio_dir: Path | str | None,
    person_id: str,
) -> dict[str, Any]:
    if not isinstance(person_id, str) or not person_id.strip() or Path(person_id).name != person_id:
        raise CaseStatisticsError("invalid Studio person_id")
    root = _studio_root(studio_dir)
    person_path = root / "people" / f"{person_id.strip()}.yaml"
    if not person_path.exists():
        raise CaseStatisticsError(f"Studio person not found: {person_path}")
    try:
        doc = yaml.safe_load(person_path.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # noqa: BLE001
        raise CaseStatisticsError(f"invalid Studio person YAML: {exc}") from exc
    if not isinstance(doc, dict):
        raise CaseStatisticsError("Studio person document must be an object")
    return doc


def _studio_person_birth(
    doc: dict[str, Any],
    person_id: str,
    scenario_id: str | None = None,
) -> dict[str, Any]:
    birth = doc.get("birth_data")
    if scenario_id:
        scenarios = doc.get("chart_scenarios") or []
        scenario = next(
            (
                s for s in scenarios
                if isinstance(s, dict) and str(s.get("scenario_id")) == str(scenario_id)
            ),
            None,
        )
        if not scenario:
            raise CaseStatisticsError(f"unknown Studio scenario_id: {scenario_id}")
        birth = scenario.get("birth_input") or scenario.get("birth_data") or birth
    if not isinstance(birth, dict) or not birth:
        raise CaseStatisticsError(f"{person_id}: Studio person has no birth_data")
    return birth


def _studio_anon_case_id(person_id: str, birth: dict[str, Any]) -> str:
    digest = hashlib.sha256(
        f"owner-consented:{person_id}:{birth.get('date')}".encode("utf-8")
    ).hexdigest()
    return f"OWNER-ANON-{digest[:10].upper()}"


def import_studio_person(
    db_path: Path | str | None,
    *,
    studio_dir: Path | str | None = None,
    person_id: str,
    consent: bool = False,
    consent_note: str | None = None,
    scenario_id: str | None = None,
    case_id: str | None = None,
    school_or_method: str = "unknown",
    overwrite: bool = False,
    at: str | None = None,
) -> dict[str, Any]:
    if consent is not True:
        raise CaseStatisticsError(
            "explicit owner consent=True is required for Studio person import"
        )
    doc = _studio_person_document(studio_dir, person_id)
    birth = _studio_person_birth(doc, person_id, scenario_id)
    anon_id = case_id or _studio_anon_case_id(person_id, birth)
    events: list[dict[str, Any]] = []
    for idx, raw in enumerate(doc.get("life_events") or [], 1):
        if not isinstance(raw, dict):
            continue
        desc = str(raw.get("description") or raw.get("text") or "").strip()
        if not desc:
            continue
        theme = str(raw.get("theme") or "").strip()
        tags = [str(t) for t in (raw.get("tags") or [])]
        domain = _infer_domain_from_text(" ".join([theme, desc, " ".join(tags)]))
        event: dict[str, Any] = {
            "event_id": f"{anon_id}-EV-{idx:02d}",
            "domain": domain,
            "event_type": theme or "studio_life_event",
            "outcome": desc,
            "verification": "self_report",
            "outcome_status": "occurred",
        }
        raw_date = str(raw.get("date") or "").strip()
        notes: list[str] = []
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date):
            try:
                datetime.strptime(raw_date, "%Y-%m-%d")
                event["event_date"] = raw_date
            except ValueError:
                notes.append(f"source_date={raw_date}")
        elif re.match(r"^\d{4}", raw_date):
            event["event_year"] = int(raw_date[:4])
            notes.append(f"source_date={raw_date}")
        raw_age = raw.get("age")
        if raw_age not in (None, ""):
            try:
                event["age"] = int(str(raw_age).strip())
                event["age_basis"] = "unknown"
            except (TypeError, ValueError):
                notes.append(f"source_age={raw_age}")
        source = str(raw.get("source") or "").strip()
        if source.startswith("http://") or source.startswith("https://"):
            event["source_url"] = source
        elif source:
            notes.append(f"source={source}")
        notes.append(f"studio_life_event={raw.get('event_id') or f'event-{idx}'}")
        event["notes"] = "; ".join(notes)
        events.append(event)
    note_parts = [
        "Imported from local Studio with explicit owner consent; display_name/person_id not stored in DB.",
    ]
    if scenario_id:
        note_parts.append(f"scenario_id={scenario_id}")
    if consent_note:
        note_parts.append(f"consent_note={consent_note}")
    payload = {
        "case_id": anon_id,
        "label": "Owner-consented anonymized Studio case",
        "school_or_method": school_or_method or "unknown",
        "case_role": "case",
        "source_type": "owner_consented",
        "consent_status": "owner_consent",
        "anonymized": True,
        "license_note": "Owner-consented local import from Studio (anonymized); stored in gitignored var/statistics only.",
        "birth": birth,
        "location_assumed": False,
        "birth_time_confidence": "unknown",
        "notes": " ".join(note_parts),
        "events": events,
    }
    result = add_case(db_path, payload, overwrite=overwrite, at=at)
    return {
        **result,
        "anonymized_case_id": anon_id,
        "imported_events": len(events),
        "source": "studio_owner_consented",
    }


def _parse_year_window(text: Any) -> tuple[int | None, int | None]:
    years = [
        int(y) for y in re.findall(r"(?<!\d)((?:19|20)\d{2})(?!\d)", str(text or ""))
    ]
    if not years:
        return None, None
    return min(years), max(years)


def sync_reading(
    db_path: Path | str | None,
    *,
    studio_dir: Path | str | None = None,
    thread_id: str,
    reading_id: str | None = None,
    consent: bool = False,
    domain: str | None = None,
    overwrite: bool = False,
    at: str | None = None,
) -> dict[str, Any]:
    """Sync Studio reading timing windows into local prediction rows.

    Requires explicit owner consent; no DB or Studio files are modified when
    consent is absent. Predictions link to the deterministic anonymized owner
    case and reading source_ref; no display_name/person_id is stored.
    """
    if consent is not True:
        raise CaseStatisticsError(
            "explicit owner consent=True is required for Studio reading sync"
        )
    if not isinstance(thread_id, str) or not thread_id.strip() or Path(thread_id).name != thread_id:
        raise CaseStatisticsError("invalid Studio thread_id")
    root = _studio_root(studio_dir)
    thread_path = root / "threads" / f"{thread_id.strip()}.yaml"
    if not thread_path.exists():
        raise CaseStatisticsError(f"Studio thread not found: {thread_path}")
    try:
        thread = yaml.safe_load(thread_path.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # noqa: BLE001
        raise CaseStatisticsError(f"invalid Studio thread YAML: {exc}") from exc
    if not isinstance(thread, dict):
        raise CaseStatisticsError("Studio thread document must be an object")
    person_id = str(thread.get("person_id") or "").strip()
    if not person_id:
        raise CaseStatisticsError(f"{thread_id}: Studio thread has no person_id")
    readings = thread.get("readings") or []
    if not isinstance(readings, list) or not readings:
        raise CaseStatisticsError(f"{thread_id}: Studio thread has no readings")
    if reading_id:
        reading = next(
            (
                r for r in readings
                if isinstance(r, dict) and str(r.get("reading_id")) == str(reading_id)
            ),
            None,
        )
        if reading is None:
            raise CaseStatisticsError(
                f"{thread_id}: unknown reading_id {reading_id!r}"
            )
    else:
        reading = readings[-1] if isinstance(readings[-1], dict) else None
        if reading is None:
            raise CaseStatisticsError(f"{thread_id}: latest reading is not an object")
    rid = str(reading.get("reading_id") or "").strip()
    if not rid:
        raise CaseStatisticsError(f"{thread_id}: selected reading has no reading_id")
    if domain is not None:
        if domain not in ALLOWED_PREDICTION_DOMAINS:
            raise CaseStatisticsError(f"invalid prediction domain {domain!r}")
        resolved_domain = domain
    else:
        infer_text = " ".join(
            str(x) for x in [
                thread.get("topic"),
                thread.get("title"),
                thread.get("original_question"),
                " ".join(str(t) for t in (thread.get("tags") or [])),
                reading.get("question"),
                reading.get("answer_summary"),
            ]
            if x
        )
        resolved_domain = _infer_domain_from_text(infer_text)
    person_doc = _studio_person_document(studio_dir, person_id)
    birth = _studio_person_birth(person_doc, person_id)
    anon_id = _studio_anon_case_id(person_id, birth)
    path = _db_path(db_path)
    init_db(path)
    conn = _connect(path)
    try:
        case_exists = conn.execute(
            "SELECT 1 FROM cases WHERE case_id=?", (anon_id,)
        ).fetchone() is not None
    finally:
        conn.close()
    imported_case = False
    if not case_exists:
        import_studio_person(
            path,
            studio_dir=studio_dir,
            person_id=person_id,
            consent=True,
            consent_note=f"sync-reading thread={thread_id}",
            case_id=anon_id,
            overwrite=False,
            at=at,
        )
        imported_case = True
    answer_summary = str(
        reading.get("answer_summary") or reading.get("question") or ""
    ).strip()
    raw_windows = reading.get("timing_windows")
    if isinstance(raw_windows, list) and raw_windows:
        specs: list[Any] = raw_windows
    else:
        specs = [None]
    payloads: list[dict[str, Any]] = []
    for idx, raw in enumerate(specs, 1):
        pid = f"PRED-{rid}-{idx:02d}"
        if raw is None:
            if not answer_summary:
                raise CaseStatisticsError(
                    f"{thread_id}/{rid}: reading has no answer_summary or timing_windows"
                )
            payload = {
                "prediction_id": pid,
                "case_id": anon_id,
                "source_ref": rid,
                "domain": resolved_domain,
                "predicted_event_type": None,
                "direction": answer_summary,
                "confidence": "conditional",
                "window_start_year": None,
                "window_end_year": None,
                "conditions": reading.get("conditions"),
                "counter_evidence": reading.get("counter_evidence"),
                "falsifiers": reading.get("falsifiers"),
                "evidence": {
                    "reading_id": rid,
                    "citations": reading.get("citations"),
                    "source_notes": reading.get("source_notes"),
                },
                "notes": f"synced from Studio thread {thread_id} reading {rid}",
            }
        else:
            window_obj = raw if isinstance(raw, dict) else {"window": str(raw)}
            window_text = str(
                window_obj.get("window")
                or window_obj.get("timeframe")
                or window_obj.get("window_id")
                or ""
            ).strip()
            label = str(
                window_obj.get("label") or window_obj.get("note") or ""
            ).strip()
            direction = ": ".join(x for x in (label, window_text) if x)
            if not direction:
                direction = answer_summary or f"Studio timing window {idx}"
            start_year, end_year = _parse_year_window(
                " ".join([
                    window_text,
                    label,
                    str(window_obj.get("window_id") or ""),
                ])
            )
            conditions = (
                window_obj.get("conditions")
                if window_obj.get("conditions") is not None
                else reading.get("conditions")
            )
            counter_evidence = window_obj.get("counter_evidence")
            if counter_evidence is None:
                counter_evidence = window_obj.get("counter_examples")
            if counter_evidence is None:
                counter_evidence = reading.get("counter_evidence")
            falsifiers = (
                window_obj.get("falsifiers")
                if window_obj.get("falsifiers") is not None
                else reading.get("falsifiers")
            )
            payload = {
                "prediction_id": pid,
                "case_id": anon_id,
                "source_ref": rid,
                "domain": resolved_domain,
                "predicted_event_type": window_obj.get("predicted_event_type"),
                "direction": direction,
                "confidence": "conditional",
                "window_start_year": start_year,
                "window_end_year": end_year,
                "conditions": conditions,
                "counter_evidence": counter_evidence,
                "falsifiers": falsifiers,
                "evidence": {
                    "reading_id": rid,
                    "window_id": window_obj.get("window_id"),
                    "window": window_text,
                    "layers": window_obj.get("layers"),
                    "citations": reading.get("citations"),
                    "source_notes": reading.get("source_notes"),
                },
                "notes": (
                    f"synced from Studio thread {thread_id} reading {rid}"
                    + (
                        f" window_id={window_obj.get('window_id')}"
                        if window_obj.get("window_id") else ""
                    )
                ),
            }
        _validate_prediction_payload(payload)
        payloads.append(payload)
    conn = _connect(path)
    try:
        existing_ids = {
            row["prediction_id"]
            for row in conn.execute("SELECT prediction_id FROM predictions")
        }
    finally:
        conn.close()
    created: list[str] = []
    existing: list[str] = []
    overwritten: list[str] = []
    for payload in payloads:
        pid = payload["prediction_id"]
        exists = pid in existing_ids
        if exists and not overwrite:
            existing.append(pid)
            continue
        add_prediction(path, payload, overwrite=exists and overwrite, at=at)
        if exists:
            overwritten.append(pid)
        else:
            created.append(pid)
    return {
        "ok": True,
        "thread_id": thread_id,
        "reading_id": rid,
        "case_id": anon_id,
        "case_imported": imported_case,
        "domain": resolved_domain,
        "planned_predictions": len(payloads),
        "created_prediction_ids": created,
        "existing_prediction_ids": existing,
        "overwritten_prediction_ids": overwritten,
        "caveats": [
            "Prediction sync is conditional and structural; parsed year bounds come from reading timing-window text and may need review.",
            "Only explicit-consent anonymized owner data is stored under gitignored var/statistics; display_name/person_id are not stored.",
        ],
    }


def _prediction_group_summary(predictions: list[dict[str, Any]]) -> dict[str, Any]:
    status_counts = {status: 0 for status in sorted(ALLOWED_PREDICTION_STATUS)}
    for pred in predictions:
        status = str(pred.get("outcome_status") or "open")
        status_counts[status] = status_counts.get(status, 0) + 1
    matched = status_counts.get("matched", 0)
    not_matched = status_counts.get("not_matched", 0)
    resolved = matched + not_matched
    return {
        "total_predictions": len(predictions),
        "status_counts": status_counts,
        "resolved_predictions": resolved,
        "candidate_match_rate_among_resolved": (
            round(matched / resolved, 4) if resolved else None
        ),
    }


def calibration(
    db_path: Path | str | None = None,
    *,
    as_of_year: int | None = None,
    run_backtest: bool = True,
) -> dict[str, Any]:
    path = _db_path(db_path)
    if not path.exists():
        raise CaseStatisticsError(f"statistics database not found: {path}")
    if as_of_year is None:
        as_of_year = datetime.now(timezone.utc).year
    backtest_result = None
    if run_backtest:
        backtest_result = backtest_predictions(path, as_of_year=as_of_year)
    init_db(path)
    conn = _connect(path)
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM predictions ORDER BY prediction_id")]
    finally:
        conn.close()
    overall = _prediction_group_summary(rows)
    by_confidence: dict[str, list[dict[str, Any]]] = {}
    by_domain: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_confidence.setdefault(str(row["confidence"]), []).append(row)
        by_domain.setdefault(str(row["domain"]), []).append(row)
    return {
        "ok": True,
        "db_path": str(path),
        "as_of_year": as_of_year,
        "backtest_run": bool(run_backtest),
        "total_predictions": overall["total_predictions"],
        "status_counts": overall["status_counts"],
        "resolved_predictions": overall["resolved_predictions"],
        "candidate_match_rate_among_resolved": overall[
            "candidate_match_rate_among_resolved"
        ],
        "by_confidence": {
            key: _prediction_group_summary(value)
            for key, value in sorted(by_confidence.items())
        },
        "by_domain": {
            key: _prediction_group_summary(value)
            for key, value in sorted(by_domain.items())
        },
        "caveats": [
            "Tiny selected/placeholder pilot: candidate match rates are descriptive only and not accuracy or probability-calibration claims.",
            "Backtest matching is structural/date-window comparison against recorded occurred events, not independent outcome adjudication.",
            "Pending/unclear predictions and absent/placeholder controls affect denominators; multiple comparisons can inflate apparent patterns.",
        ],
    }


def export_jsonl(db_path: Path | str | None, output_file: Path | str) -> dict[str, Any]:
    path = _db_path(db_path)
    if not path.exists():
        raise CaseStatisticsError(f"statistics database not found: {path}")
    init_db(path)
    out = Path(output_file)
    out.parent.mkdir(parents=True, exist_ok=True)
    conn = _connect(path)
    try:
        rows: list[dict[str, Any]] = []
        for case in conn.execute("SELECT * FROM cases ORDER BY case_id"):
            cid = case["case_id"]
            events = [dict(e) for e in conn.execute("SELECT * FROM events WHERE case_id=? ORDER BY event_id", (cid,))]
            features = [dict(f) for f in conn.execute("SELECT * FROM features WHERE case_id=? ORDER BY feature_key", (cid,))]
            predictions = [dict(p) for p in conn.execute("SELECT * FROM predictions WHERE case_id=? ORDER BY prediction_id", (cid,))]
            rows.append({
                "kind": "case", "case": dict(case), "events": events,
                "features": features, "predictions": predictions,
            })
        out.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
        return {"ok": True, "output": str(out), "case_count": len(rows)}
    finally:
        conn.close()


def validate_db(db_path: Path | str | None = None) -> dict[str, Any]:
    path = _db_path(db_path)
    errors: list[str] = []
    if not path.exists():
        return {"ok": False, "errors": [f"statistics database not found: {path}"]}
    init_db(path)
    conn = _connect(path)
    try:
        rows = conn.execute("SELECT * FROM cases").fetchall()
        for row in rows:
            cid = row["case_id"]
            if row["source_type"] not in ALLOWED_SOURCE_TYPES:
                errors.append(f"{cid}: invalid source_type")
            if row["consent_status"] not in ALLOWED_CONSENT:
                errors.append(f"{cid}: invalid consent_status")
            if row["source_type"] == "public_case" and not row["source_url"]:
                errors.append(f"{cid}: public_case missing source_url")
            if not str(row["school_or_method"] or "").strip():
                errors.append(f"{cid}: school_or_method missing")
            if row["case_role"] not in ALLOWED_CASE_ROLES:
                errors.append(f"{cid}: invalid case_role")
            if row["birth_time_confidence"] not in ALLOWED_BIRTH_CONFIDENCE:
                errors.append(f"{cid}: invalid birth_time_confidence")
        control_case_rows = [dict(r) for r in conn.execute(
            "SELECT case_id, case_role, source_type, source_url FROM cases"
        )]
        control_event_rows = [dict(r) for r in conn.execute(
            "SELECT event_id, case_id, event_date, event_year, age, age_basis, "
            "outcome_status, verification FROM events"
        )]
        for item in _control_evidence_errors(control_case_rows, control_event_rows):
            errors.append(f"{item['case_id']}: {item['error']}")
        for row in conn.execute("SELECT * FROM events").fetchall():
            if row["domain"] not in ALLOWED_DOMAINS:
                errors.append(f"{row['event_id']}: invalid domain")
            if row["polarity"] not in ALLOWED_POLARITY:
                errors.append(f"{row['event_id']}: invalid polarity")
            if row["verification"] not in ALLOWED_VERIFICATION:
                errors.append(f"{row['event_id']}: invalid verification")
            if row["age_basis"] not in ALLOWED_AGE_BASIS:
                errors.append(f"{row['event_id']}: invalid age_basis")
            if row["outcome_status"] not in ALLOWED_OUTCOME_STATUS:
                errors.append(f"{row['event_id']}: invalid outcome_status")
            if row["event_date"]:
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(row["event_date"])):
                    errors.append(f"{row['event_id']}: invalid event_date format")
        for row in conn.execute("SELECT * FROM predictions").fetchall():
            if row["domain"] not in ALLOWED_PREDICTION_DOMAINS:
                errors.append(f"{row['prediction_id']}: invalid prediction domain")
            if row["confidence"] not in ALLOWED_PREDICTION_CONFIDENCE:
                errors.append(f"{row['prediction_id']}: invalid confidence")
            if row["outcome_status"] not in ALLOWED_PREDICTION_STATUS:
                errors.append(f"{row['prediction_id']}: invalid prediction outcome_status")
            if row["predicted_age_basis"] not in ALLOWED_AGE_BASIS:
                errors.append(f"{row['prediction_id']}: invalid predicted_age_basis")
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk:
            errors.append(f"foreign key violations: {len(fk)}")
        counts = {
            "cases": conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0],
            "events": conn.execute("SELECT COUNT(*) FROM events").fetchone()[0],
            "features": conn.execute("SELECT COUNT(*) FROM features").fetchone()[0],
            "predictions": conn.execute("SELECT COUNT(*) FROM predictions").fetchone()[0],
        }
        return {"ok": not errors, "db_path": str(path), "counts": counts, "errors": errors}
    finally:
        conn.close()


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="本機紫微個案統計資料庫（探索性、非準確率證明）")
    parser.add_argument("--db", default=str(DEFAULT_DB))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="Create statistics database schema")
    p_add = sub.add_parser("add-case", help="Add one case from JSON payload")
    p_add.add_argument("--input-file", required=True)
    p_add.add_argument("--overwrite", action="store_true")
    p_imp = sub.add_parser("import", help="Import cases from JSON/JSONL")
    p_imp.add_argument("--input-file", required=True)
    p_imp.add_argument("--overwrite", action="store_true")
    sub.add_parser("summary", help="Show pilot dataset summary")
    p_query = sub.add_parser("query", help="Contingency query for a chart feature vs domain/event")
    p_query.add_argument("--feature-key", required=True)
    p_query.add_argument("--feature-value", default=None)
    p_query.add_argument("--domain", default=None)
    p_query.add_argument("--event-type", default=None)
    p_query.add_argument("--school", default=None)
    sub.add_parser("temporal", help="Show big-limit/annual/monthly layer facts for dated events")
    p_pred_add = sub.add_parser("add-prediction", help="Add one prediction from JSON payload")
    p_pred_add.add_argument("--input-file", required=True)
    p_pred_add.add_argument("--overwrite", action="store_true")
    p_predictions = sub.add_parser("predictions", help="List recorded predictions")
    p_predictions.add_argument("--case-id", default=None)
    p_predictions.add_argument("--status", default=None)
    p_backtest = sub.add_parser("backtest", help="Match predictions against recorded occurred events")
    p_backtest.add_argument("--prediction-id", default=None)
    p_backtest.add_argument("--as-of-year", type=int, default=None)
    p_analyze = sub.add_parser("analyze", help="Exploratory coverage/base-rate/feature summary")
    p_analyze.add_argument("--sample-limit", type=int, default=20)
    p_analyze.add_argument("--feature-key", default=None)
    p_import_studio = sub.add_parser(
        "import-studio", help="Import an anonymized Studio person with explicit owner consent"
    )
    p_import_studio.add_argument("--studio-dir", default=None)
    p_import_studio.add_argument("--person-id", required=True)
    p_import_studio.add_argument("--scenario-id", default=None)
    p_import_studio.add_argument("--case-id", default=None)
    p_import_studio.add_argument("--school-or-method", default="unknown")
    p_import_studio.add_argument("--consent", action="store_true")
    p_import_studio.add_argument("--consent-note", default=None)
    p_import_studio.add_argument("--overwrite", action="store_true")
    p_sync = sub.add_parser(
        "sync-reading", help="Sync Studio reading timing windows into predictions with explicit consent"
    )
    p_sync.add_argument("--studio-dir", default=None)
    p_sync.add_argument("--thread-id", required=True)
    p_sync.add_argument("--reading-id", default=None)
    p_sync.add_argument("--domain", default=None)
    p_sync.add_argument("--consent", action="store_true")
    p_sync.add_argument("--overwrite", action="store_true")
    sub.add_parser("quality", help="Local data coverage/gap quality report")
    p_cal = sub.add_parser("calibration", help="Descriptive prediction/backtest calibration summary")
    p_cal.add_argument("--as-of-year", type=int, default=None)
    p_cal.add_argument("--run-backtest", action=argparse.BooleanOptionalAction, default=True)
    p_export = sub.add_parser("export", help="Export cases/events/features/predictions JSONL")
    p_export.add_argument("--output-file", required=True)
    sub.add_parser("validate", help="Validate database integrity/provenance")
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            result = init_db(args.db)
        elif args.command == "add-case":
            result = add_case(args.db, json.loads(Path(args.input_file).read_text(encoding="utf-8")), overwrite=args.overwrite)
        elif args.command == "import":
            result = import_cases(args.db, args.input_file, overwrite=args.overwrite)
        elif args.command == "summary":
            result = summary(args.db)
        elif args.command == "query":
            result = query_feature(
                args.db, feature_key=args.feature_key, feature_value=args.feature_value,
                domain=args.domain, event_type=args.event_type, school=args.school,
            )
        elif args.command == "temporal":
            result = temporal_validation(args.db)
        elif args.command == "add-prediction":
            result = add_prediction(
                args.db,
                json.loads(Path(args.input_file).read_text(encoding="utf-8")),
                overwrite=args.overwrite,
            )
        elif args.command == "predictions":
            result = list_predictions(
                args.db, case_id=args.case_id, outcome_status=args.status
            )
        elif args.command == "backtest":
            result = backtest_predictions(
                args.db, prediction_id=args.prediction_id, as_of_year=args.as_of_year
            )
        elif args.command == "analyze":
            result = exploratory_analysis(
                args.db, sample_limit=args.sample_limit, feature_key=args.feature_key
            )
        elif args.command == "import-studio":
            result = import_studio_person(
                args.db,
                studio_dir=args.studio_dir,
                person_id=args.person_id,
                consent=args.consent,
                consent_note=args.consent_note,
                scenario_id=args.scenario_id,
                case_id=args.case_id,
                school_or_method=args.school_or_method,
                overwrite=args.overwrite,
            )
        elif args.command == "sync-reading":
            result = sync_reading(
                args.db,
                studio_dir=args.studio_dir,
                thread_id=args.thread_id,
                reading_id=args.reading_id,
                consent=args.consent,
                domain=args.domain,
                overwrite=args.overwrite,
            )
        elif args.command == "quality":
            result = quality(args.db)
        elif args.command == "calibration":
            result = calibration(
                args.db, as_of_year=args.as_of_year, run_backtest=args.run_backtest
            )
        elif args.command == "export":
            result = export_jsonl(args.db, args.output_file)
        elif args.command == "validate":
            result = validate_db(args.db)
            _print_json(result)
            return 0 if result.get("ok") else 1
        else:  # pragma: no cover
            raise CaseStatisticsError(f"unknown command: {args.command}")
    except (CaseStatisticsError, json.JSONDecodeError, OSError) as exc:
        _print_json({"ok": False, "error": str(exc)})
        return 1
    _print_json(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
