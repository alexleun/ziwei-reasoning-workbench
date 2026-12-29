"""本機紫微個案統計資料庫（探索性研究工具）。

在 gitignored 的 ``var/statistics/ziwei_cases.sqlite`` 儲存個案中繼資料、事件與
確定性命盤特徵快照，供本機探索性列聯統計與時間層核對。此工具不宣稱樣本代表
母體、因果效度或預測準確率；所有結果僅屬探索性觀察。
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.kb import agent_tools as at
from scripts.kb import provenance as prov
from scripts.kb import whole_chart_assessment as wca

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
        CREATE INDEX IF NOT EXISTS idx_events_case ON events(case_id);
        CREATE INDEX IF NOT EXISTS idx_events_domain ON events(domain, event_type);
        CREATE INDEX IF NOT EXISTS idx_features_key_value ON features(feature_key, feature_value);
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
        return {
            "ok": True,
            "db_path": str(path),
            "counts": {
                "cases": cases,
                "events": events,
                "cases_with_events": case_ids_with_events,
                "features": conn.execute("SELECT COUNT(*) FROM features").fetchone()[0],
            },
            "events_by_domain": by_domain,
            "events_by_domain_occurred": by_domain_occurred,
            "events_by_type": by_event_type,
            "events_by_outcome_status": by_outcome_status,
            "cases_by_source_type": by_source,
            "cases_by_role": by_role,
            "cases_by_school": by_school,
            "cases_by_birth_confidence": by_confidence,
            "events_by_verification": by_verification,
            "temporal_coverage": temporal_coverage,
            "caveats": [
                "Small/exploratory local dataset; public case reports are selected, not population-representative controls.",
                "Control cases include synthetic/placeholder controls; absence of a recorded event is not verified real-world absence.",
                "Birth time/date confidence varies; check birth_time_confidence and location_assumed before interpreting.",
                "Contingency counts are exploratory; no causal or predictive accuracy claim.",
            ],
        }
    finally:
        conn.close()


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
    return out


def temporal_validation(db_path: Path | str | None = None) -> dict[str, Any]:
    """Return deterministic big-limit/annual layer facts for dated events.

    This is a data-coverage and layer-fact helper for temporal validation, not a
    scoring/accuracy claim. Events without a usable date/year/age anchor are
    reported as unresolved.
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
    out_events: list[dict[str, Any]] = []
    resolved_count = 0
    big_limit_count = 0
    annual_count = 0
    error_count = 0
    for event in events:
        case = cases.get(event["case_id"]) or {}
        resolved_year, resolved_from = _resolve_event_year(
            event, _birth_year_from_row(case) if case else None
        )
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
        }
        if resolved_year is not None and case:
            resolved_count += 1
            key = (event["case_id"], resolved_year)
            try:
                if key not in cache:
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
        out_events.append(record)
    return {
        "ok": True,
        "db_path": str(path),
        "coverage": {
            "events_total": len(out_events),
            "events_with_resolved_year": resolved_count,
            "events_with_big_limit_layer": big_limit_count,
            "events_with_annual_layer": annual_count,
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
            "Temporal layer facts are deterministic big-limit/annual snapshots for dated events, not prediction accuracy claims.",
            "event_year/event_date are used directly; ages are converted using age_basis (nominal/actual) and birth year and may be approximate.",
            "Events without event_date/event_year/resolvable age remain unresolved; many public snippet events still lack dates.",
            "Tiny selected/control dataset: layer hits are exploratory and not evidence of causal or predictive validity.",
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
            rows.append({"kind": "case", "case": dict(case), "events": events, "features": features})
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
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk:
            errors.append(f"foreign key violations: {len(fk)}")
        counts = {
            "cases": conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0],
            "events": conn.execute("SELECT COUNT(*) FROM events").fetchone()[0],
            "features": conn.execute("SELECT COUNT(*) FROM features").fetchone()[0],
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
    sub.add_parser("temporal", help="Show big-limit/annual layer facts for dated events")
    p_export = sub.add_parser("export", help="Export cases/events/features JSONL")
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
