"""本機個人與家族紫微筆記本：人物、盤別情境、問事紀錄與備份。

所有資料預設位於 gitignored 的 ``var/studio/``。個人模式接受較自由的筆記格式；
可選 strict 模式會交由現有 ``evidence.validate`` 檢查結構化輸出。
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from html import escape as html_escape
from pathlib import Path
from typing import Any

import yaml

from scripts.kb import agent_tools as at
from scripts.kb import provenance as prov
from scripts.kb.common import ROOT

DEFAULT_STUDIO_DIR = ROOT / "var" / "studio"
DEFAULT_CONFIG = {
    "schema_version": 1,
    "mode": "personal",
    "ui": {
        "host": "0.0.0.0",
        "port": 8790,
        "access_token": None,
    },
}
ALLOWED_CALENDARS = {"solar", "lunar"}
ALLOWED_GENDERS = {"male", "female"}
ALLOWED_THREAD_STATUS = {"open", "following", "closed"}
ALLOWED_MODES = {"personal", "strict"}


class StudioError(RuntimeError):
    """Deterministic personal-studio error."""


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _studio_dir(studio_dir: Path | str | None = None) -> Path:
    if studio_dir is not None:
        return Path(studio_dir)
    env = os.environ.get("ZWDS_STUDIO_DIR")
    return Path(env) if env else DEFAULT_STUDIO_DIR


def _ensure_layout(root: Path) -> None:
    for sub in ("people", "threads", "charts", "notes", "exports", "backups"):
        (root / sub).mkdir(parents=True, exist_ok=True)


def _read_yaml(path: Path) -> Any:
    if not path.exists():
        raise StudioError(f"file not found: {path}")
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise StudioError(f"invalid YAML {path}: {exc}") from exc


def _read_yaml_optional(path: Path, default: Any) -> Any:
    if not path.exists():
        return copy.deepcopy(default)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise StudioError(f"invalid YAML {path}: {exc}") from exc
    return default if data is None else data


def _atomic_write_yaml(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _slug(value: Any, fallback: str = "item") -> str:
    raw = str(value or "").strip().lower()
    raw = re.sub(r"[^a-z0-9]+", "-", raw).strip("-")
    return raw or fallback


def _unique_id(base: str, existing: set[str]) -> str:
    if base not in existing:
        return base
    idx = 2
    while f"{base}-{idx}" in existing:
        idx += 1
    return f"{base}-{idx}"


# ---------------------------------------------------------------------------
# config


def get_config(studio_dir: Path | str | None = None) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    _ensure_layout(root)
    cfg = _read_yaml_optional(root / "config.yaml", DEFAULT_CONFIG)
    if not isinstance(cfg, dict):
        cfg = copy.deepcopy(DEFAULT_CONFIG)
    merged = copy.deepcopy(DEFAULT_CONFIG)
    for key in ("schema_version", "mode"):
        if key in cfg:
            merged[key] = cfg[key]
    if isinstance(cfg.get("ui"), dict):
        merged["ui"].update(cfg["ui"])
    if merged.get("mode") not in ALLOWED_MODES:
        raise StudioError(f"invalid mode: {merged.get('mode')!r}")
    return merged


def update_config(
    studio_dir: Path | str | None = None,
    *,
    mode: str | None = None,
    ui_host: str | None = None,
    ui_port: int | None = None,
    access_token: str | None = None,
    clear_token: bool = False,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    cfg = get_config(root)
    if mode is not None:
        if mode not in ALLOWED_MODES:
            raise StudioError(f"mode must be one of {sorted(ALLOWED_MODES)}")
        cfg["mode"] = mode
    if ui_host is not None:
        if not isinstance(ui_host, str) or not ui_host.strip():
            raise StudioError("ui_host must be a non-empty string")
        cfg["ui"]["host"] = ui_host.strip()
    if ui_port is not None:
        if isinstance(ui_port, bool) or not isinstance(ui_port, int) or ui_port < 1 or ui_port > 65535:
            raise StudioError("ui_port must be an integer 1..65535")
        cfg["ui"]["port"] = ui_port
    if clear_token:
        cfg["ui"]["access_token"] = None
    elif access_token is not None:
        cfg["ui"]["access_token"] = access_token.strip() or None
    _atomic_write_yaml(root / "config.yaml", cfg)
    return cfg


# ---------------------------------------------------------------------------
# people/family profiles


def _normalize_birth_data(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise StudioError("birth_data must be an object")
    calendar = str(value.get("calendar") or "solar").strip().lower()
    if calendar not in ALLOWED_CALENDARS:
        raise StudioError("birth_data.calendar must be solar or lunar")
    date_val = str(value.get("date") or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_val):
        raise StudioError("birth_data.date must be YYYY-MM-DD")
    gender = str(value.get("gender") or "").strip().lower()
    if gender not in ALLOWED_GENDERS:
        raise StudioError("birth_data.gender must be male or female")
    time_val = str(value.get("time") or "").strip()
    branch_val = str(value.get("time_branch") or "").strip()
    if not time_val and not branch_val:
        raise StudioError("birth_data requires time or time_branch")
    out: dict[str, Any] = {
        "calendar": calendar,
        "date": date_val,
        "gender": gender,
        "location": str(value.get("location") or "洛陽").strip() or "洛陽",
    }
    if time_val:
        out["time"] = time_val
    if branch_val:
        out["time_branch"] = branch_val
    for key in (
        "leap", "dst", "year_ganzhi", "correction_mode",
        "longitude", "timezone_offset_minutes",
    ):
        if key in value and value[key] not in (None, ""):
            out[key] = value[key]
    return out


def _normalize_scenarios(birth_data: dict[str, Any], scenarios: Any) -> list[dict[str, Any]]:
    if scenarios is None:
        return [{
            "scenario_id": "primary",
            "label": "主盤",
            "status": "candidate",
            "birth_input": copy.deepcopy(birth_data),
            "notes": "default primary scenario from birth_data",
        }]
    if not isinstance(scenarios, list) or not scenarios:
        raise StudioError("chart_scenarios must be a non-empty list when provided")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for idx, raw in enumerate(scenarios):
        if not isinstance(raw, dict):
            raise StudioError(f"chart_scenarios[{idx}] must be an object")
        sid = str(raw.get("scenario_id") or raw.get("id") or "").strip()
        if not sid:
            sid = f"scenario-{idx + 1}"
        if sid in seen:
            raise StudioError(f"duplicate chart scenario_id: {sid}")
        seen.add(sid)
        birth = raw.get("birth_input") or raw.get("birth_data")
        if birth is not None:
            birth_norm = _normalize_birth_data(birth)
        else:
            birth_norm = copy.deepcopy(birth_data)
            for key in (
                "calendar", "date", "time", "time_branch", "gender", "location",
                "leap", "dst", "correction_mode", "longitude", "timezone_offset_minutes",
            ):
                if raw.get(key) not in (None, ""):
                    birth_norm[key] = raw[key]
            birth_norm = _normalize_birth_data(birth_norm)
        out.append({
            "scenario_id": sid,
            "label": str(raw.get("label") or raw.get("name") or sid),
            "status": str(raw.get("status") or "candidate"),
            "birth_input": birth_norm,
            "notes": str(raw.get("notes") or ""),
        })
    return out


def _person_path(root: Path, person_id: str) -> Path:
    return root / "people" / f"{person_id}.yaml"


def _thread_path(root: Path, thread_id: str) -> Path:
    return root / "threads" / f"{thread_id}.yaml"


def _normalize_life_events(events: Any) -> list[dict[str, Any]]:
    if events is None:
        return []
    if not isinstance(events, list):
        raise StudioError("life_events must be a list")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for idx, raw in enumerate(events):
        if not isinstance(raw, dict):
            raise StudioError(f"life_events[{idx}] must be an object")
        text = str(raw.get("description") or raw.get("text") or "").strip()
        if not text:
            raise StudioError(f"life_events[{idx}] requires non-empty description")
        eid = str(raw.get("event_id") or f"event-{idx + 1}").strip()
        if not eid or Path(eid).name != eid:
            raise StudioError(f"life_events[{idx}] invalid event_id")
        if eid in seen:
            raise StudioError(f"duplicate life event_id: {eid}")
        seen.add(eid)
        event: dict[str, Any] = {"event_id": eid, "description": text}
        for key in ("date", "age", "theme", "source", "note", "created_at"):
            if raw.get(key) not in (None, ""):
                event[key] = str(raw[key])
        event["tags"] = [str(t) for t in (raw.get("tags") or [])]
        out.append(event)
    return out


def _validate_person(doc: Any) -> dict[str, Any]:
    if not isinstance(doc, dict):
        raise StudioError("person document must be an object")
    pid = str(doc.get("person_id") or "")
    if not pid or Path(pid).name != pid:
        raise StudioError("invalid person_id")
    if not str(doc.get("display_name") or "").strip():
        raise StudioError("person requires non-empty display_name")
    _normalize_birth_data(doc.get("birth_data"))
    if not isinstance(doc.get("chart_scenarios"), list) or not doc["chart_scenarios"]:
        raise StudioError("person requires non-empty chart_scenarios")
    if "life_events" in doc:
        _normalize_life_events(doc.get("life_events"))
    return doc


def people_list(studio_dir: Path | str | None = None) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    _ensure_layout(root)
    people: list[dict[str, Any]] = []
    for path in sorted((root / "people").glob("*.yaml")):
        doc = _read_yaml(path)
        if isinstance(doc, dict):
            people.append(_person_summary(doc))
    return {"ok": True, "studio_dir": str(root), "count": len(people), "people": people}


def _person_summary(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "person_id": doc.get("person_id"),
        "display_name": doc.get("display_name"),
        "relationship": doc.get("relationship"),
        "birth_data": copy.deepcopy(doc.get("birth_data") or {}),
        "birth_uncertainty": copy.deepcopy(doc.get("birth_uncertainty")),
        "chart_scenarios": [
            {
                "scenario_id": s.get("scenario_id"),
                "label": s.get("label"),
                "status": s.get("status"),
                "birth_input": copy.deepcopy(s.get("birth_input") or {}),
                "notes": s.get("notes"),
            }
            for s in (doc.get("chart_scenarios") or []) if isinstance(s, dict)
        ],
        "tags": list(doc.get("tags") or []),
        "notes": copy.deepcopy(doc.get("notes") or []),
        "life_events": copy.deepcopy(_normalize_life_events(doc.get("life_events") or [])),
        "physiognomy_notes": copy.deepcopy(doc.get("physiognomy_notes")),
        "health_notes": copy.deepcopy(doc.get("health_notes")),
        "created_at": doc.get("created_at"),
        "updated_at": doc.get("updated_at"),
    }


def person_get(studio_dir: Path | str | None, person_id: str) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    _ensure_layout(root)
    doc = _validate_person(_read_yaml(_person_path(root, person_id)))
    return {"ok": True, "person": _person_summary(doc), "path": str(_person_path(root, person_id))}


def person_create(
    studio_dir: Path | str | None = None,
    *,
    display_name: str,
    birth_data: dict[str, Any],
    relationship: str | None = None,
    birth_uncertainty: Any = None,
    chart_scenarios: list[dict[str, Any]] | None = None,
    tags: list[str] | None = None,
    notes: list[Any] | None = None,
    life_events: list[dict[str, Any]] | None = None,
    physiognomy_notes: Any = None,
    health_notes: Any = None,
    person_id: str | None = None,
    at: str | None = None,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    _ensure_layout(root)
    if not isinstance(display_name, str) or not display_name.strip():
        raise StudioError("display_name must be a non-empty string")
    birth = _normalize_birth_data(birth_data)
    scenarios = _normalize_scenarios(birth, chart_scenarios)
    events = _normalize_life_events(life_events)
    existing = {p.stem for p in (root / "people").glob("*.yaml")}
    pid = person_id.strip() if isinstance(person_id, str) and person_id.strip() else _unique_id(
        f"person-{_slug(display_name, 'person')}", existing
    )
    if Path(pid).name != pid:
        raise StudioError("invalid person_id")
    if pid in existing:
        raise StudioError(f"person already exists: {pid}")
    now = at or _now()
    doc = {
        "schema_version": 1,
        "person_id": pid,
        "display_name": display_name.strip(),
        "relationship": relationship,
        "birth_data": birth,
        "birth_uncertainty": copy.deepcopy(birth_uncertainty),
        "chart_scenarios": scenarios,
        "tags": [str(t) for t in (tags or [])],
        "notes": copy.deepcopy(notes or []),
        "life_events": events,
        "physiognomy_notes": copy.deepcopy(physiognomy_notes),
        "health_notes": copy.deepcopy(health_notes),
        "created_at": now,
        "updated_at": now,
    }
    _atomic_write_yaml(_person_path(root, pid), doc)
    return {"ok": True, "person": _person_summary(doc), "path": str(_person_path(root, pid))}


def person_update(
    studio_dir: Path | str | None,
    person_id: str,
    *,
    display_name: str | None = None,
    relationship: str | None = None,
    birth_data: dict[str, Any] | None = None,
    birth_uncertainty: Any = None,
    chart_scenarios: list[dict[str, Any]] | None = None,
    tags: list[str] | None = None,
    notes: list[Any] | None = None,
    life_events: list[dict[str, Any]] | None = None,
    physiognomy_notes: Any = None,
    health_notes: Any = None,
    at: str | None = None,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    _ensure_layout(root)
    path = _person_path(root, person_id)
    doc = _validate_person(_read_yaml(path))
    if display_name is not None:
        if not str(display_name).strip():
            raise StudioError("display_name must be non-empty")
        doc["display_name"] = str(display_name).strip()
    if relationship is not None:
        doc["relationship"] = relationship
    if birth_data is not None:
        doc["birth_data"] = _normalize_birth_data(birth_data)
    if birth_uncertainty is not None:
        doc["birth_uncertainty"] = copy.deepcopy(birth_uncertainty)
    if chart_scenarios is not None:
        doc["chart_scenarios"] = _normalize_scenarios(doc["birth_data"], chart_scenarios)
    if tags is not None:
        doc["tags"] = [str(t) for t in tags]
    if notes is not None:
        doc["notes"] = copy.deepcopy(notes)
    if life_events is not None:
        doc["life_events"] = _normalize_life_events(life_events)
    if physiognomy_notes is not None:
        doc["physiognomy_notes"] = copy.deepcopy(physiognomy_notes)
    if health_notes is not None:
        doc["health_notes"] = copy.deepcopy(health_notes)
    doc["updated_at"] = at or _now()
    _atomic_write_yaml(path, doc)
    return {"ok": True, "person": _person_summary(doc), "path": str(path)}


def scenario_add(
    studio_dir: Path | str | None,
    person_id: str,
    *,
    label: str | None = None,
    scenario_id: str | None = None,
    birth_input: dict[str, Any] | None = None,
    overrides: dict[str, Any] | None = None,
    status: str = "candidate",
    notes: str = "",
    at: str | None = None,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    _ensure_layout(root)
    path = _person_path(root, person_id)
    doc = _validate_person(_read_yaml(path))
    scenarios = list(doc.get("chart_scenarios") or [])
    existing_ids = {str(s.get("scenario_id")) for s in scenarios if isinstance(s, dict)}
    if isinstance(scenario_id, str) and scenario_id.strip():
        sid = scenario_id.strip()
        if sid in existing_ids:
            raise StudioError(f"chart scenario already exists: {sid}")
    else:
        base_sid = f"scenario-{len(scenarios) + 1}"
        sid = _unique_id(base_sid, existing_ids)
    if birth_input is not None:
        birth = _normalize_birth_data(birth_input)
    else:
        birth = _overridden_birth(doc["birth_data"], overrides)
    scenario = {
        "scenario_id": sid,
        "label": str(label or sid),
        "status": str(status or "candidate"),
        "birth_input": birth,
        "notes": str(notes or ""),
    }
    scenarios.append(scenario)
    doc["chart_scenarios"] = scenarios
    doc["updated_at"] = at or _now()
    _atomic_write_yaml(path, doc)
    return {
        "ok": True,
        "scenario": copy.deepcopy(scenario),
        "person": _person_summary(doc),
        "path": str(path),
    }


def _overridden_birth(base_birth: dict[str, Any], overrides: dict[str, Any] | None) -> dict[str, Any]:
    merged = copy.deepcopy(base_birth)
    for key, value in (overrides or {}).items():
        if value not in (None, ""):
            merged[key] = value
    if isinstance(overrides, dict) and overrides.get("time") not in (None, ""):
        merged.pop("time_branch", None)
    if isinstance(overrides, dict) and overrides.get("time_branch") not in (None, ""):
        merged.pop("time", None)
    return _normalize_birth_data(merged)


def scenario_update(
    studio_dir: Path | str | None,
    person_id: str,
    scenario_id: str,
    *,
    label: str | None = None,
    birth_input: dict[str, Any] | None = None,
    overrides: dict[str, Any] | None = None,
    status: str | None = None,
    notes: str | None = None,
    at: str | None = None,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    _ensure_layout(root)
    path = _person_path(root, person_id)
    doc = _validate_person(_read_yaml(path))
    scenarios = list(doc.get("chart_scenarios") or [])
    idx = next(
        (i for i, s in enumerate(scenarios) if isinstance(s, dict) and s.get("scenario_id") == scenario_id),
        None,
    )
    if idx is None:
        raise StudioError(f"unknown chart scenario: {scenario_id}")
    current = copy.deepcopy(scenarios[idx])
    if label is not None:
        if not str(label).strip():
            raise StudioError("scenario label must be non-empty")
        current["label"] = str(label).strip()
    if status is not None:
        if not str(status).strip():
            raise StudioError("scenario status must be non-empty")
        current["status"] = str(status).strip()
    if notes is not None:
        current["notes"] = str(notes)
    if birth_input is not None:
        current["birth_input"] = _normalize_birth_data(birth_input)
    elif overrides:
        base_birth = current.get("birth_input") or doc["birth_data"]
        current["birth_input"] = _overridden_birth(base_birth, overrides)
    scenarios[idx] = current
    doc["chart_scenarios"] = scenarios
    doc["updated_at"] = at or _now()
    _atomic_write_yaml(path, doc)
    return {
        "ok": True,
        "scenario": copy.deepcopy(current),
        "person": _person_summary(doc),
        "path": str(path),
    }


def life_event_add(
    studio_dir: Path | str | None,
    person_id: str,
    *,
    description: str,
    date: str | None = None,
    age: str | int | None = None,
    theme: str | None = None,
    source: str | None = None,
    tags: list[str] | None = None,
    event_id: str | None = None,
    at: str | None = None,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    _ensure_layout(root)
    path = _person_path(root, person_id)
    doc = _validate_person(_read_yaml(path))
    if not isinstance(description, str) or not description.strip():
        raise StudioError("life event description must be non-empty")
    events = _normalize_life_events(doc.get("life_events") or [])
    existing_ids = {str(e.get("event_id")) for e in events}
    if isinstance(event_id, str) and event_id.strip():
        eid = event_id.strip()
        if eid in existing_ids:
            raise StudioError(f"life event already exists: {eid}")
    else:
        eid = _unique_id(f"event-{len(events) + 1}", existing_ids)
    now = at or _now()
    event: dict[str, Any] = {
        "event_id": eid,
        "description": description.strip(),
        "tags": [str(t) for t in (tags or [])],
        "created_at": now,
    }
    if date not in (None, ""):
        event["date"] = str(date)
    if age not in (None, ""):
        event["age"] = str(age)
    if theme not in (None, ""):
        event["theme"] = str(theme)
    if source not in (None, ""):
        event["source"] = str(source)
    events.append(event)
    doc["life_events"] = events
    doc["updated_at"] = now
    _atomic_write_yaml(path, doc)
    return {"ok": True, "event": event, "person": _person_summary(doc), "path": str(path)}


def life_event_list(studio_dir: Path | str | None, person_id: str) -> dict[str, Any]:
    doc = person_get(studio_dir, person_id)["person"]
    events = doc.get("life_events") or []
    return {"ok": True, "person_id": person_id, "count": len(events), "events": events}


# ---------------------------------------------------------------------------
# chart cast / scenarios


def _scenario_birth(doc: dict[str, Any], scenario_id: str | None) -> tuple[str, dict[str, Any]]:
    scenarios = doc.get("chart_scenarios") or []
    if not scenarios:
        raise StudioError("person has no chart scenarios")
    chosen = None
    if scenario_id:
        chosen = next((s for s in scenarios if s.get("scenario_id") == scenario_id), None)
        if chosen is None:
            raise StudioError(f"unknown chart scenario: {scenario_id}")
    else:
        chosen = scenarios[0]
    return str(chosen.get("scenario_id")), copy.deepcopy(chosen.get("birth_input") or doc["birth_data"])


def _chart_time_correction(chart: Any) -> dict[str, Any]:
    """Deterministic bounded birth/time-correction metadata from chart.cast."""
    if not isinstance(chart, dict):
        return {}
    inp = chart.get("input") if isinstance(chart.get("input"), dict) else {}
    corrected = inp.get("corrected") if isinstance(inp.get("corrected"), dict) else {}
    solar = inp.get("solar") if isinstance(inp.get("solar"), dict) else {}
    birth = chart.get("birth") if isinstance(chart.get("birth"), dict) else {}
    effective_time = corrected.get("corrected_time")
    effective_date = corrected.get("corrected_date")
    if not effective_time and solar:
        effective_time = f"{int(solar.get('hour') or 0):02d}:{int(solar.get('minute') or 0):02d}"
    if not effective_date and solar:
        effective_date = f"{int(solar.get('year') or 0):04d}-{int(solar.get('month') or 0):02d}-{int(solar.get('day') or 0):02d}"
    out: dict[str, Any] = {
        "original": copy.deepcopy(inp.get("original")),
        "effective_date": effective_date,
        "effective_time": effective_time,
        "hour_branch": corrected.get("hour_branch") or birth.get("hour_branch"),
        "shichen": copy.deepcopy(corrected.get("shichen") or birth.get("shichen")),
        "dst_applied": corrected.get("dst_applied"),
        "dst_period": copy.deepcopy(corrected.get("dst_period")),
        "city_offset_minutes": corrected.get("city_offset_minutes"),
        "correction_mode": corrected.get("correction_mode") or inp.get("correction_mode"),
        "longitude_correction_minutes": corrected.get("longitude_correction_minutes"),
        "equation_of_time_applied": corrected.get("equation_of_time_applied"),
        "equation_of_time_minutes": corrected.get("equation_of_time_minutes"),
        "longitude": corrected.get("longitude"),
        "timezone_offset_minutes": corrected.get("timezone_offset_minutes"),
        "standard_meridian": corrected.get("standard_meridian"),
        "corrections": copy.deepcopy(corrected.get("corrections") or []),
        "lunar": copy.deepcopy(inp.get("lunar") or birth.get("lunar")),
        "solar": copy.deepcopy(solar),
    }
    return {k: v for k, v in out.items() if v is not None}


def chart_cast(
    studio_dir: Path | str | None,
    person_id: str,
    *,
    scenario_id: str | None = None,
    pan_type: str = "heaven",
    query: dict[str, Any] | None = None,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    doc = _validate_person(_read_yaml(_person_path(root, person_id)))
    sid, birth = _scenario_birth(doc, scenario_id)
    version = prov.version_metadata()
    req: dict[str, Any] = {"birth": birth, "pan_type": pan_type}
    if query:
        req["query"] = query
    try:
        result = at._dispatch("chart.cast", req, version)
    except Exception as exc:  # noqa: BLE001
        raise StudioError(f"chart.cast failed: {exc}") from exc
    chart = result.get("chart")
    layers_obj = chart.get("layers") if isinstance(chart, dict) and isinstance(chart.get("layers"), dict) else {}
    layer_hashes = {
        str(layer_name): prov.sha256_domain(
            f"chart-layer-{layer_name}",
            {
                "scenario_id": sid,
                "pan_type": result.get("pan_type"),
                "layer": layer,
            },
        )
        for layer_name, layer in layers_obj.items()
    }
    return {
        "ok": True,
        "person_id": person_id,
        "scenario_id": sid,
        "birth_input": birth,
        "pan_type": result.get("pan_type"),
        "query": query or {},
        "chart_hash": result.get("chart_hash"),
        "input_hash": result.get("input_hash"),
        "evidence_id": result.get("evidence_id"),
        "available_layers": result.get("available_layers") or [],
        "layer_hashes": layer_hashes,
        "time_correction": _chart_time_correction(chart),
        "chart": chart,
    }


def chart_scenarios(
    studio_dir: Path | str | None,
    person_id: str,
    *,
    pan_type: str = "heaven",
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    doc = _validate_person(_read_yaml(_person_path(root, person_id)))
    results: list[dict[str, Any]] = []
    for scenario in doc.get("chart_scenarios") or []:
        sid = str(scenario.get("scenario_id"))
        cast = chart_cast(root, person_id, scenario_id=sid, pan_type=pan_type, query=None)
        results.append({
            "scenario_id": sid,
            "label": scenario.get("label"),
            "status": scenario.get("status"),
            "birth_input": cast["birth_input"],
            "chart_hash": cast["chart_hash"],
            "evidence_id": cast["evidence_id"],
            "available_layers": cast["available_layers"],
            "time_correction": cast.get("time_correction"),
            "summary": (cast.get("chart") or {}).get("summary") if isinstance(cast.get("chart"), dict) else None,
        })
    return {"ok": True, "person_id": person_id, "pan_type": pan_type, "scenarios": results}


# ---------------------------------------------------------------------------
# threads / readings / observations / notes


def _validate_thread(doc: Any) -> dict[str, Any]:
    if not isinstance(doc, dict):
        raise StudioError("thread document must be an object")
    tid = str(doc.get("thread_id") or "")
    if not tid or Path(tid).name != tid:
        raise StudioError("invalid thread_id")
    if not str(doc.get("person_id") or ""):
        raise StudioError("thread requires person_id")
    if doc.get("status") not in ALLOWED_THREAD_STATUS:
        raise StudioError(f"thread status must be one of {sorted(ALLOWED_THREAD_STATUS)}")
    if not isinstance(doc.get("readings"), list):
        raise StudioError("thread readings must be a list")
    if not isinstance(doc.get("observations"), list):
        raise StudioError("thread observations must be a list")
    if not isinstance(doc.get("notes"), list):
        raise StudioError("thread notes must be a list")
    return doc


def _thread_summary(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "thread_id": doc.get("thread_id"),
        "person_id": doc.get("person_id"),
        "topic": doc.get("topic"),
        "title": doc.get("title"),
        "original_question": doc.get("original_question"),
        "status": doc.get("status"),
        "tags": list(doc.get("tags") or []),
        "created_at": doc.get("created_at"),
        "updated_at": doc.get("updated_at"),
        "reading_count": len(doc.get("readings") or []),
        "observation_count": len(doc.get("observations") or []),
        "note_count": len(doc.get("notes") or []),
        "last_reading_id": (doc.get("readings") or [{}])[-1].get("reading_id") if doc.get("readings") else None,
    }


def _all_threads(root: Path) -> list[dict[str, Any]]:
    _ensure_layout(root)
    out: list[dict[str, Any]] = []
    for path in sorted((root / "threads").glob("*.yaml")):
        doc = _validate_thread(_read_yaml(path))
        out.append(doc)
    return out


def thread_create(
    studio_dir: Path | str | None = None,
    *,
    person_id: str,
    topic: str = "",
    title: str = "",
    original_question: str = "",
    tags: list[str] | None = None,
    thread_id: str | None = None,
    at: str | None = None,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    _ensure_layout(root)
    if not _person_path(root, person_id).exists():
        raise StudioError(f"unknown person_id: {person_id}")
    existing = {p.stem for p in (root / "threads").glob("*.yaml")}
    if isinstance(thread_id, str) and thread_id.strip():
        tid = thread_id.strip()
        if Path(tid).name != tid:
            raise StudioError("invalid thread_id")
        if tid in existing:
            raise StudioError(f"thread already exists: {tid}")
    else:
        base = f"thread-{_slug(person_id, 'person')}-{_slug(topic or title or 'question', 'question')}-{_today()}"
        tid = _unique_id(base, existing)
    now = at or _now()
    doc = {
        "schema_version": 1,
        "thread_id": tid,
        "person_id": person_id,
        "topic": str(topic or ""),
        "title": str(title or original_question[:80] or tid),
        "original_question": str(original_question or ""),
        "status": "open",
        "tags": [str(t) for t in (tags or [])],
        "readings": [],
        "observations": [],
        "notes": [],
        "created_at": now,
        "updated_at": now,
    }
    _atomic_write_yaml(_thread_path(root, tid), doc)
    return {"ok": True, "thread": _thread_summary(doc), "path": str(_thread_path(root, tid))}


def thread_get(studio_dir: Path | str | None, thread_id: str) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    path = _thread_path(root, thread_id)
    doc = _validate_thread(_read_yaml(path))
    return {"ok": True, "thread": doc, "summary": _thread_summary(doc), "path": str(path)}


def thread_list(
    studio_dir: Path | str | None = None,
    *,
    person_id: str | None = None,
    status: str | None = None,
    topic: str | None = None,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    threads = []
    for doc in _all_threads(root):
        if person_id and doc.get("person_id") != person_id:
            continue
        if status and doc.get("status") != status:
            continue
        if topic and doc.get("topic") != topic:
            continue
        threads.append(_thread_summary(doc))
    return {"ok": True, "count": len(threads), "threads": threads}


def thread_update(
    studio_dir: Path | str | None,
    thread_id: str,
    *,
    title: str | None = None,
    topic: str | None = None,
    status: str | None = None,
    tags: list[str] | None = None,
    at: str | None = None,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    path = _thread_path(root, thread_id)
    doc = _validate_thread(_read_yaml(path))
    if title is not None:
        doc["title"] = str(title)
    if topic is not None:
        doc["topic"] = str(topic)
    if status is not None:
        if status not in ALLOWED_THREAD_STATUS:
            raise StudioError(f"thread status must be one of {sorted(ALLOWED_THREAD_STATUS)}")
        doc["status"] = status
    if tags is not None:
        doc["tags"] = [str(t) for t in tags]
    doc["updated_at"] = at or _now()
    _atomic_write_yaml(path, doc)
    return {"ok": True, "thread": _thread_summary(doc), "path": str(path)}


def _locate_reading(root: Path, reading_id: str) -> tuple[dict[str, Any], dict[str, Any], Path]:
    for doc in _all_threads(root):
        for reading in doc.get("readings") or []:
            if isinstance(reading, dict) and reading.get("reading_id") == reading_id:
                return doc, reading, _thread_path(root, str(doc["thread_id"]))
    raise StudioError(f"unknown reading_id: {reading_id}")


def _strict_validate_reading(payload: dict[str, Any]) -> dict[str, Any]:
    output = payload.get("structured_output")
    if not isinstance(output, dict):
        raise StudioError(
            "strict mode requires payload.structured_output for existing evidence.validate semantics"
        )
    version = prov.version_metadata()
    try:
        result = at._dispatch("evidence.validate", {"output": output}, version)
    except Exception as exc:  # noqa: BLE001
        raise StudioError(f"strict mode evidence.validate failed: {exc}") from exc
    return {
        "valid": bool(result.get("valid")),
        "evidence_id": result.get("evidence_id"),
        "validation_hash": result.get("validation_hash"),
        "mode": "strict_evidence_validate",
    }


def _normalize_layers_pans(value: Any) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        parts = [p.strip() for p in re.split(r"[,/]", value) if p.strip()]
    elif isinstance(value, list):
        parts = [str(p).strip() for p in value if str(p).strip()]
    else:
        raise StudioError("layers/pans must be a string or list of strings")
    return parts or None


def _normalize_reading_metadata(payload: dict[str, Any], root: Path, person_id: str | None) -> None:
    """Validate/additive-normalize optional chart/source metadata in a reading dict."""
    scenario_id = payload.get("chart_scenario_id")
    if scenario_id not in (None, ""):
        if not isinstance(scenario_id, str) or not scenario_id.strip():
            raise StudioError("chart_scenario_id must be a non-empty string")
        sid = scenario_id.strip()
        if person_id and _person_path(root, person_id).exists():
            pdoc = _validate_person(_read_yaml(_person_path(root, person_id)))
            valid_ids = {str(s.get("scenario_id")) for s in pdoc.get("chart_scenarios") or [] if isinstance(s, dict)}
            if sid not in valid_ids:
                raise StudioError(f"unknown chart_scenario_id for person {person_id}: {sid}")
        payload["chart_scenario_id"] = sid
    for key in ("layers", "pans"):
        if key in payload and payload[key] is not None:
            norm = _normalize_layers_pans(payload[key])
            if norm is None:
                payload.pop(key, None)
            else:
                payload[key] = norm
    for key in ("chart_hash", "chart_evidence_id"):
        if key in payload and payload[key] is not None:
            if not isinstance(payload[key], str) or not payload[key].strip():
                raise StudioError(f"{key} must be a non-empty string")
            payload[key] = payload[key].strip()
    if "birth_input" in payload and payload["birth_input"] is not None:
        if not isinstance(payload["birth_input"], dict):
            raise StudioError("birth_input must be an object")
    if "time_correction" in payload and payload["time_correction"] is not None:
        if not isinstance(payload["time_correction"], dict):
            raise StudioError("time_correction must be an object")
    if "layer_hashes" in payload and payload["layer_hashes"] is not None:
        if not isinstance(payload["layer_hashes"], dict):
            raise StudioError("layer_hashes must be an object")
        norm_layer_hashes = {}
        for layer_name, digest in payload["layer_hashes"].items():
            if not isinstance(layer_name, str) or not layer_name.strip():
                raise StudioError("layer_hashes keys must be non-empty strings")
            if not isinstance(digest, str) or not digest.strip():
                raise StudioError("layer_hashes values must be non-empty strings")
            norm_layer_hashes[layer_name.strip()] = digest.strip()
        payload["layer_hashes"] = norm_layer_hashes
    if "source_notes" in payload and payload["source_notes"] is not None:
        if not isinstance(payload["source_notes"], (list, str, dict)):
            raise StudioError("source_notes must be a list, string or object")
    if "questions_for_owner" in payload and payload["questions_for_owner"] is not None:
        if not isinstance(payload["questions_for_owner"], (list, str)):
            raise StudioError("questions_for_owner must be a list or string")


def reading_add(
    studio_dir: Path | str | None = None,
    *,
    thread_id: str,
    payload: dict[str, Any],
    strict_mode: bool | None = None,
    at: str | None = None,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    path = _thread_path(root, thread_id)
    doc = _validate_thread(_read_yaml(path))
    if not isinstance(payload, dict):
        raise StudioError("reading payload must be an object")
    if not isinstance(doc.get("readings"), list):
        doc["readings"] = []
    now = at or _now()
    cfg = get_config(root)
    use_strict = (cfg.get("mode") == "strict") if strict_mode is None else bool(strict_mode)
    reading_core = copy.deepcopy(payload)
    reading_core.pop("reading_id", None)
    existing = {str(r.get("reading_id")) for r in doc["readings"] if isinstance(r, dict)}
    revision_of = reading_core.get("revision_of")
    if revision_of not in (None, ""):
        if not isinstance(revision_of, str) or not revision_of.strip():
            raise StudioError("revision_of must be a non-empty reading_id string")
        revision_of = revision_of.strip()
        if revision_of not in existing:
            raise StudioError(f"unknown revision_of reading_id in thread {thread_id}: {revision_of}")
        reading_core["revision_of"] = revision_of
    else:
        reading_core.pop("revision_of", None)
    _normalize_reading_metadata(reading_core, root, doc.get("person_id"))
    summary = reading_core.get("answer_summary")
    if not isinstance(summary, str) or not summary.strip():
        for alt in ("text", "content", "summary"):
            if isinstance(reading_core.get(alt), str) and reading_core[alt].strip():
                summary = reading_core[alt]
                reading_core["answer_summary"] = summary
                break
    if (not isinstance(summary, str) or not summary.strip()) and not isinstance(reading_core.get("structured_output"), dict):
        raise StudioError("reading requires non-empty answer_summary/text/content or structured_output")
    strict_validation = None
    if use_strict:
        strict_validation = _strict_validate_reading(reading_core)
    explicit = payload.get("reading_id")
    if isinstance(explicit, str) and explicit.strip():
        rid = explicit.strip()
        if rid in existing:
            raise StudioError(f"reading already exists: {rid}")
    else:
        base = f"reading-{_thread_slug(doc)}-{len(doc['readings']) + 1:03d}"
        rid = _unique_id(base, existing)
    reading = copy.deepcopy(reading_core)
    reading["reading_id"] = rid
    reading["created_at"] = now
    reading["thread_id"] = thread_id
    reading["person_id"] = doc.get("person_id")
    if strict_validation is not None:
        reading["strict_validation"] = strict_validation
    reading["mode"] = "strict" if use_strict else "personal"
    doc["readings"].append(reading)
    doc["updated_at"] = now
    _atomic_write_yaml(path, doc)
    return {
        "ok": True,
        "reading": reading,
        "thread_id": thread_id,
        "path": str(path),
        "strict_validation": strict_validation,
    }


def _thread_slug(doc: dict[str, Any]) -> str:
    return _slug(doc.get("thread_id") or "thread", "thread")


def reading_revise(
    studio_dir: Path | str | None = None,
    *,
    thread_id: str,
    reading_id: str,
    payload: dict[str, Any],
    strict_mode: bool | None = None,
    at: str | None = None,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    path = _thread_path(root, thread_id)
    doc = _validate_thread(_read_yaml(path))
    original = next(
        (r for r in doc.get("readings") or [] if isinstance(r, dict) and r.get("reading_id") == reading_id),
        None,
    )
    if original is None:
        raise StudioError(f"unknown reading_id in thread {thread_id}: {reading_id}")
    if not isinstance(payload, dict):
        raise StudioError("revision payload must be an object")
    now = at or _now()
    cfg = get_config(root)
    use_strict = (cfg.get("mode") == "strict") if strict_mode is None else bool(strict_mode)
    revised = copy.deepcopy(original)
    for key, value in payload.items():
        if key in ("reading_id", "created_at", "thread_id", "person_id"):
            continue
        revised[key] = copy.deepcopy(value)
    revised.pop("strict_validation", None)
    _normalize_reading_metadata(revised, root, doc.get("person_id"))
    revised["mode"] = "strict" if use_strict else "personal"
    strict_validation = None
    if use_strict:
        strict_validation = _strict_validate_reading(revised)
        revised["strict_validation"] = strict_validation
    existing = {str(r.get("reading_id")) for r in doc["readings"] if isinstance(r, dict)}
    explicit = payload.get("reading_id")
    if isinstance(explicit, str) and explicit.strip():
        new_rid = explicit.strip()
        if new_rid in existing:
            raise StudioError(f"reading already exists: {new_rid}")
    else:
        base = f"reading-{_thread_slug(doc)}-{len(doc['readings']) + 1:03d}"
        new_rid = _unique_id(base, existing)
    revised["reading_id"] = new_rid
    revised["revision_of"] = reading_id
    revised["created_at"] = now
    revised["thread_id"] = thread_id
    revised["person_id"] = doc.get("person_id")
    doc["readings"].append(revised)
    doc["updated_at"] = now
    _atomic_write_yaml(path, doc)
    return {
        "ok": True,
        "original_reading_id": reading_id,
        "reading": revised,
        "thread_id": thread_id,
        "path": str(path),
        "strict_validation": strict_validation,
    }


def observation_add(
    studio_dir: Path | str | None = None,
    *,
    thread_id: str,
    text: str,
    date: str | None = None,
    linked_reading_ids: list[str] | None = None,
    tags: list[str] | None = None,
    source: str | None = None,
    at: str | None = None,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    path = _thread_path(root, thread_id)
    doc = _validate_thread(_read_yaml(path))
    if not isinstance(text, str) or not text.strip():
        raise StudioError("observation text must be non-empty")
    existing = {str(o.get("observation_id")) for o in doc.get("observations") or [] if isinstance(o, dict)}
    reading_ids = [
        str(r.get("reading_id")) for r in (doc.get("readings") or [])
        if isinstance(r, dict) and r.get("reading_id")
    ]
    auto_linked = False
    if linked_reading_ids is None:
        if reading_ids:
            linked_ids = [reading_ids[-1]]
            auto_linked = True
        else:
            linked_ids = []
    else:
        linked_ids = [str(x).strip() for x in linked_reading_ids if str(x).strip()]
        unknown = sorted(set(linked_ids) - set(reading_ids))
        if unknown:
            raise StudioError(f"linked_reading_ids not in thread {thread_id}: {unknown}")
    base = f"obs-{_thread_slug(doc)}-{len(doc.get('observations') or []) + 1:03d}"
    oid = _unique_id(base, existing)
    now = at or _now()
    obs = {
        "observation_id": oid,
        "date": str(date or _today()),
        "text": text.strip(),
        "linked_reading_ids": linked_ids,
        "auto_linked": auto_linked,
        "tags": [str(t) for t in (tags or [])],
        "source": source,
        "created_at": now,
    }
    doc["observations"].append(obs)
    doc["updated_at"] = now
    _atomic_write_yaml(path, doc)
    return {"ok": True, "observation": obs, "thread_id": thread_id, "path": str(path)}


def note_add(
    studio_dir: Path | str | None = None,
    *,
    text: str,
    person_id: str | None = None,
    thread_id: str | None = None,
    source_id: str | None = None,
    citation: str | list[str] | None = None,
    source_title: str | None = None,
    tags: list[str] | None = None,
    at: str | None = None,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    _ensure_layout(root)
    if not isinstance(text, str) or not text.strip():
        raise StudioError("note text must be non-empty")
    now = at or _now()
    note: dict[str, Any] = {
        "note_id": f"note-{now.replace(':', '').replace('-', '')}",
        "text": text.strip(),
        "tags": [str(t) for t in (tags or [])],
        "created_at": now,
    }
    if source_id is not None:
        if not isinstance(source_id, str) or not source_id.strip():
            raise StudioError("source_id must be a non-empty string when provided")
        note["source_id"] = source_id.strip()
    if citation is not None:
        if isinstance(citation, str):
            if not citation.strip():
                raise StudioError("citation must be non-empty when provided")
            note["citation"] = citation.strip()
        elif isinstance(citation, list) and all(isinstance(c, str) and c.strip() for c in citation):
            note["citation"] = [c.strip() for c in citation]
        else:
            raise StudioError("citation must be a non-empty string or list of strings")
    if source_title is not None:
        if not isinstance(source_title, str) or not source_title.strip():
            raise StudioError("source_title must be a non-empty string when provided")
        note["source_title"] = source_title.strip()
    if person_id:
        path = _person_path(root, person_id)
        doc = _validate_person(_read_yaml(path))
        doc["notes"].append(note)
        doc["updated_at"] = now
        _atomic_write_yaml(path, doc)
        return {"ok": True, "note": note, "person_id": person_id, "path": str(path)}
    if thread_id:
        path = _thread_path(root, thread_id)
        doc = _validate_thread(_read_yaml(path))
        doc["notes"].append(note)
        doc["updated_at"] = now
        _atomic_write_yaml(path, doc)
        return {"ok": True, "note": note, "thread_id": thread_id, "path": str(path)}
    path = root / "notes" / f"{note['note_id']}.yaml"
    _atomic_write_yaml(path, note)
    return {"ok": True, "note": note, "path": str(path)}


# ---------------------------------------------------------------------------
# context / compare / search


def context_for(
    studio_dir: Path | str | None = None,
    *,
    person_id: str | None = None,
    thread_id: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise StudioError("limit must be a positive integer")
    person = None
    thread = None
    threads: list[dict[str, Any]] = []
    if thread_id:
        thread_doc = _validate_thread(_read_yaml(_thread_path(root, thread_id)))
        thread = thread_doc
        person_id = str(thread_doc.get("person_id"))
    if person_id:
        if _person_path(root, person_id).exists():
            person = _person_summary(_validate_person(_read_yaml(_person_path(root, person_id))))
        threads = [
            doc for doc in _all_threads(root)
            if doc.get("person_id") == person_id
        ]
    else:
        threads = _all_threads(root)
    if thread is not None:
        threads = [thread] + [t for t in threads if t.get("thread_id") != thread.get("thread_id")]
    readings: list[dict[str, Any]] = []
    raw_thread_readings: dict[str, list[dict[str, Any]]] = {}
    unknowns: list[Any] = []
    falsifiers: list[Any] = []
    observations: list[dict[str, Any]] = []
    notes: list[Any] = []
    if person is not None:
        notes.extend(person.get("notes") or [])
    for doc in threads:
        tid = str(doc.get("thread_id") or "")
        use_readings = [r for r in (doc.get("readings") or []) if isinstance(r, dict)]
        use_obs = list(doc.get("observations") or [])
        raw_thread_readings[tid] = use_readings
        for reading in use_readings:
            if thread is not None and tid != str(thread.get("thread_id")) and not person_id:
                continue
            readings.append({
                "thread_id": tid,
                "reading_id": reading.get("reading_id"),
                "created_at": reading.get("created_at"),
                "question": reading.get("question") or doc.get("original_question"),
                "answer_summary": reading.get("answer_summary"),
                "revision_of": reading.get("revision_of"),
                "chart_scenario_id": reading.get("chart_scenario_id"),
                "chart_hash": reading.get("chart_hash"),
                "chart_evidence_id": reading.get("chart_evidence_id"),
                "layer_hashes": copy.deepcopy(reading.get("layer_hashes")),
                "layers": copy.deepcopy(reading.get("layers")),
                "pans": copy.deepcopy(reading.get("pans")),
                "citations": copy.deepcopy(reading.get("citations") or []),
                "source_notes": copy.deepcopy(reading.get("source_notes")),
                "unknowns": copy.deepcopy(reading.get("unknowns") or []),
                "falsifiers": copy.deepcopy(reading.get("falsifiers") or []),
                "questions_for_owner": copy.deepcopy(reading.get("questions_for_owner") or []),
                "time_scope": reading.get("time_scope"),
                "subject_type": reading.get("subject_type"),
                "age_basis": reading.get("age_basis"),
                "hypotheses": copy.deepcopy(reading.get("hypotheses")),
                "evidence_checks": copy.deepcopy(reading.get("evidence_checks")),
                "questioner_answers": copy.deepcopy(reading.get("questioner_answers")),
                "critic_audit": copy.deepcopy(reading.get("critic_audit")),
            })
            for u in reading.get("unknowns") or []:
                if u not in unknowns:
                    unknowns.append(copy.deepcopy(u))
            for f in reading.get("falsifiers") or []:
                if f not in falsifiers:
                    falsifiers.append(copy.deepcopy(f))
        for obs in use_obs:
            if isinstance(obs, dict):
                observations.append({"thread_id": tid, **copy.deepcopy(obs)})
        for note in doc.get("notes") or []:
            if note not in notes:
                notes.append(copy.deepcopy(note))
    readings.sort(key=lambda r: (str(r.get("created_at") or ""), str(r.get("reading_id") or "")))
    observations.sort(key=lambda o: (str(o.get("date") or ""), str(o.get("observation_id") or "")))

    revision_chains: dict[str, list[list[str]]] = {}
    for tid in sorted(raw_thread_readings):
        rs = raw_thread_readings[tid]
        by_id = {str(r.get("reading_id")): r for r in rs if r.get("reading_id")}
        children: dict[str, list[str]] = {}
        roots: list[str] = []
        for r in rs:
            rid = str(r.get("reading_id") or "")
            if not rid:
                continue
            parent = r.get("revision_of")
            if isinstance(parent, str) and parent in by_id:
                children.setdefault(parent, []).append(rid)
            else:
                roots.append(rid)
        chains: list[list[str]] = []
        seen_ids: set[str] = set()
        for root_id in roots:
            chain = [root_id]
            seen_ids.add(root_id)
            cur = root_id
            while children.get(cur):
                nxt = sorted(children[cur])[0]
                if nxt in chain:
                    break
                chain.append(nxt)
                seen_ids.add(nxt)
                cur = nxt
            chains.append(chain)
        for rid in sorted(set(by_id) - seen_ids):
            chains.append([rid])
        revision_chains[tid] = chains

    # Latest reading and last diff summary (for thread_id if provided, else latest overall).
    last_reading = None
    last_diff = None
    target_tid = str(thread.get("thread_id")) if thread is not None else None
    if target_tid and raw_thread_readings.get(target_tid):
        rs = raw_thread_readings[target_tid]
        last_reading = rs[-1]
        prev = None
        if last_reading.get("revision_of"):
            prev = next((r for r in rs if r.get("reading_id") == last_reading.get("revision_of")), None)
        if prev is None and len(rs) >= 2:
            prev = rs[-2]
        if prev is not None:
            d = _compare_reading_docs(prev, last_reading)
            last_diff = {
                "from_reading_id": prev.get("reading_id"),
                "to_reading_id": last_reading.get("reading_id"),
                "changed_field_names": d["changed_field_names"],
                "changed_fields": d["changed_fields"],
            }
    elif readings:
        last_summary = readings[-1]
        last_tid = str(last_summary.get("thread_id") or "")
        rs = raw_thread_readings.get(last_tid) or []
        last_reading = rs[-1] if rs else None
        if last_reading is not None:
            prev = None
            if last_reading.get("revision_of"):
                prev = next((r for r in rs if r.get("reading_id") == last_reading.get("revision_of")), None)
            if prev is None and len(rs) >= 2:
                prev = rs[-2]
            if prev is not None:
                d = _compare_reading_docs(prev, last_reading)
                last_diff = {
                    "from_reading_id": prev.get("reading_id"),
                    "to_reading_id": last_reading.get("reading_id"),
                    "changed_field_names": d["changed_field_names"],
                    "changed_fields": d["changed_fields"],
                }

    return {
        "ok": True,
        "studio_dir": str(root),
        "person": person,
        "thread": {
            "thread_id": thread.get("thread_id"),
            "person_id": thread.get("person_id"),
            "topic": thread.get("topic"),
            "title": thread.get("title"),
            "status": thread.get("status"),
            "original_question": thread.get("original_question"),
        } if thread else None,
        "threads": [_thread_summary(doc) for doc in threads][:limit],
        "recent_readings": readings[-limit:],
        "revision_chains": revision_chains,
        "last_reading": copy.deepcopy(last_reading) if last_reading else None,
        "last_reading_diff": last_diff,
        "last_reading_changed_fields": last_diff["changed_field_names"] if last_diff else [],
        "open_unknowns": unknowns[:limit],
        "falsifiers": falsifiers[:limit],
        "recent_observations": observations[-limit:],
        "linked_observations": [
            o for o in observations if o.get("linked_reading_ids")
        ][-limit:],
        "observations_by_reading": {
            rid: [
                copy.deepcopy(o) for o in observations
                if rid in (o.get("linked_reading_ids") or [])
            ]
            for rid in sorted({
                str(link)
                for o in observations
                for link in (o.get("linked_reading_ids") or [])
            })
        },
        "notes": notes[-limit:],
        "counts": {
            "threads": len(threads),
            "readings": len(readings),
            "observations": len(observations),
            "linked_observations": sum(1 for o in observations if o.get("linked_reading_ids")),
            "unknowns": len(unknowns),
            "falsifiers": len(falsifiers),
            "life_events": len((person or {}).get("life_events") or []),
        },
    }


_LIST_FIELDS = (
    "directions", "conditions", "counter_evidence", "falsifiers",
    "timing_windows", "unknowns", "citations",
)


def _diff_value(old: Any, new: Any) -> Any:
    if old == new:
        return {"changed": False}
    return {
        "changed": True,
        "from": copy.deepcopy(old),
        "to": copy.deepcopy(new),
        "added": [x for x in (new or []) if x not in (old or [])] if isinstance(new, list) and isinstance(old, list) else None,
        "removed": [x for x in (old or []) if x not in (new or [])] if isinstance(new, list) and isinstance(old, list) else None,
    }


def _compare_reading_docs(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    changed: dict[str, Any] = {}
    fields = sorted(set(old) | set(new))
    for field in fields:
        if field in {"reading_id", "created_at", "thread_id", "person_id", "revision_of"}:
            continue
        d = _diff_value(old.get(field), new.get(field))
        if d.get("changed"):
            changed[field] = d
    return {
        "changed_fields": changed,
        "changed_field_names": sorted(changed),
        "compared_field_count": len(fields),
    }


def compare(
    studio_dir: Path | str | None = None,
    *,
    kind: str = "reading",
    from_id: str,
    to_id: str,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    if kind not in {"reading", "thread"}:
        raise StudioError("compare kind must be 'reading' or 'thread'")
    if kind == "reading":
        from_thread, old, _ = _locate_reading(root, from_id)
        to_thread, new, _ = _locate_reading(root, to_id)
        diff = _compare_reading_docs(old, new)
        return {
            "ok": True,
            "kind": "reading",
            "from": {"thread_id": from_thread.get("thread_id"), "reading_id": from_id},
            "to": {"thread_id": to_thread.get("thread_id"), "reading_id": to_id},
            "changed_fields": diff["changed_fields"],
            "changed_field_names": diff["changed_field_names"],
            "unchanged_field_count": diff["compared_field_count"] - len(diff["changed_fields"]) - 5,
        }
    old_doc = _validate_thread(_read_yaml(_thread_path(root, from_id)))
    new_doc = _validate_thread(_read_yaml(_thread_path(root, to_id)))
    changed = {}
    for field in sorted(set(old_doc) | set(new_doc)):
        if field in {"thread_id", "created_at", "updated_at"}:
            continue
        d = _diff_value(old_doc.get(field), new_doc.get(field))
        if d.get("changed"):
            changed[field] = d
    return {
        "ok": True,
        "kind": "thread",
        "from": {"thread_id": from_id},
        "to": {"thread_id": to_id},
        "changed_fields": changed,
        "changed_field_names": sorted(changed),
        "reading_counts": {
            "from": len(old_doc.get("readings") or []),
            "to": len(new_doc.get("readings") or []),
        },
    }


def _iter_searchable_text(studio_dir: Path | str | None = None) -> list[tuple[str, str, Any, str, Path]]:
    root = _studio_dir(studio_dir)
    _ensure_layout(root)
    items: list[tuple[str, str, Any, str, Path]] = []
    for path in sorted((root / "people").glob("*.yaml")):
        doc = _read_yaml(path)
        if isinstance(doc, dict):
            pid = str(doc.get("person_id"))
            text = " ".join(str(x) for x in [
                doc.get("display_name"), doc.get("relationship"),
                json.dumps(doc.get("tags") or [], ensure_ascii=False),
                json.dumps(doc.get("notes") or [], ensure_ascii=False),
                json.dumps(doc.get("birth_uncertainty"), ensure_ascii=False),
                json.dumps(doc.get("life_events") or [], ensure_ascii=False, default=str),
                json.dumps(doc.get("physiognomy_notes"), ensure_ascii=False, default=str),
                json.dumps(doc.get("health_notes"), ensure_ascii=False, default=str),
            ])
            items.append(("person", pid, {"title": doc.get("display_name"), "path": str(path)}, text, path))
            for note in (doc.get("notes") or []):
                if isinstance(note, dict):
                    ntext = " ".join(str(x) for x in [
                        note.get("text"), note.get("source_id"), note.get("source_title"),
                        json.dumps(note.get("citation"), ensure_ascii=False, default=str),
                        json.dumps(note.get("tags") or [], ensure_ascii=False),
                    ])
                    items.append((
                        "note", str(note.get("note_id") or ""),
                        {"person_id": pid, "title": str(note.get("text") or "")[:80], "path": str(path)},
                        ntext, path,
                    ))
            for event in (doc.get("life_events") or []):
                if isinstance(event, dict):
                    eid = str(event.get("event_id") or "")
                    etext = " ".join(str(x) for x in [
                        event.get("description"), event.get("theme"), event.get("date"),
                        event.get("age"), event.get("source"),
                        json.dumps(event.get("tags") or [], ensure_ascii=False),
                        event.get("note"),
                    ])
                    items.append((
                        "life_event", eid,
                        {"person_id": pid, "title": str(event.get("description") or "")[:120], "path": str(path)},
                        etext, path,
                    ))
    for path in sorted((root / "threads").glob("*.yaml")):
        doc = _read_yaml(path)
        if not isinstance(doc, dict):
            continue
        tid = str(doc.get("thread_id"))
        base_text = " ".join(str(x) for x in [
            doc.get("topic"), doc.get("title"), doc.get("original_question"),
            json.dumps(doc.get("tags") or [], ensure_ascii=False),
            json.dumps(doc.get("notes") or [], ensure_ascii=False),
        ])
        items.append(("thread", tid, {"person_id": doc.get("person_id"), "title": doc.get("title"), "path": str(path)}, base_text, path))
        for note in (doc.get("notes") or []):
            if isinstance(note, dict):
                ntext = " ".join(str(x) for x in [
                    note.get("text"), note.get("source_id"), note.get("source_title"),
                    json.dumps(note.get("citation"), ensure_ascii=False, default=str),
                    json.dumps(note.get("tags") or [], ensure_ascii=False),
                ])
                items.append((
                    "note", str(note.get("note_id") or ""),
                    {"thread_id": tid, "person_id": doc.get("person_id"), "title": str(note.get("text") or "")[:80], "path": str(path)},
                    ntext, path,
                ))
        for r in doc.get("readings") or []:
            if isinstance(r, dict):
                text = " ".join(str(x) for x in [
                    r.get("question"), r.get("answer_summary"),
                    json.dumps(r, ensure_ascii=False, default=str),
                ])
                items.append(("reading", str(r.get("reading_id")), {"thread_id": tid, "person_id": doc.get("person_id"), "title": r.get("question") or r.get("reading_id"), "path": str(path)}, text, path))
        for o in doc.get("observations") or []:
            if isinstance(o, dict):
                text = " ".join(str(x) for x in [
                    o.get("text"), o.get("date"), o.get("source"),
                    json.dumps(o.get("tags") or [], ensure_ascii=False),
                    json.dumps(o.get("linked_reading_ids") or [], ensure_ascii=False),
                ])
                items.append(("observation", str(o.get("observation_id")), {"thread_id": tid, "person_id": doc.get("person_id"), "title": o.get("text"), "path": str(path)}, text, path))
    for path in sorted((root / "notes").glob("*.yaml")):
        doc = _read_yaml(path)
        if isinstance(doc, dict):
            text = " ".join(str(x) for x in [
                doc.get("text"), doc.get("source_id"), doc.get("source_title"),
                json.dumps(doc.get("citation"), ensure_ascii=False, default=str),
            ])
            items.append(("note", str(doc.get("note_id")), {"title": str(doc.get("text") or "")[:80], "path": str(path)}, text, path))
    return items


def search(
    studio_dir: Path | str | None = None,
    *,
    query: str,
    person_id: str | None = None,
    limit: int = 50,
    kinds: list[str] | None = None,
) -> dict[str, Any]:
    if not isinstance(query, str) or not query.strip():
        raise StudioError("query must be a non-empty string")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise StudioError("limit must be a positive integer")
    needle = query.strip().lower()
    kind_order = {"person": 0, "life_event": 4, "thread": 1, "reading": 2, "observation": 3, "note": 4}
    matches: list[dict[str, Any]] = []
    kind_filter = set(kinds) if kinds else None
    for kind, item_id, meta, text, path in _iter_searchable_text(studio_dir):
        if kind_filter is not None and kind not in kind_filter:
            continue
        if person_id and meta.get("person_id") not in {None, person_id}:
            continue
        if person_id and kind == "person" and item_id != person_id:
            continue
        if person_id and kind == "thread" and meta.get("person_id") != person_id:
            continue
        if needle in text.lower():
            idx = text.lower().find(needle)
            snippet = text[max(0, idx - 40): idx + len(needle) + 80]
            matches.append({
                "kind": kind,
                "id": item_id,
                "title": meta.get("title"),
                "snippet": snippet,
                "matched_fields": ["text"],
                "path": meta.get("path") or str(path),
                "person_id": meta.get("person_id"),
                "thread_id": meta.get("thread_id"),
                "person_match": kind == "person",
            })
    matches.sort(key=lambda m: (kind_order.get(str(m["kind"]), 99), str(m["id"])))
    total = len(matches)
    return {
        "ok": True,
        "query": query.strip(),
        "count": total,
        "returned": min(total, limit),
        "truncated": total > limit,
        "items": matches[:limit],
    }


# ---------------------------------------------------------------------------
# export / backup / restore


def _reading_markdown(
    person: dict[str, Any] | None,
    thread: dict[str, Any] | None,
    reading: dict[str, Any],
    observations: list[dict[str, Any]] | None = None,
) -> str:
    lines: list[str] = []
    lines.append(f"# {reading.get('question') or (thread or {}).get('title') or reading.get('reading_id')}")
    lines.append("")
    if person:
        lines.append(f"- Person: {person.get('display_name')} ({person.get('person_id')})")
    if thread:
        lines.append(f"- Thread: {thread.get('thread_id')} / topic: {thread.get('topic')} / status: {thread.get('status')}")
    lines.append(f"- Reading: {reading.get('reading_id')} at {reading.get('created_at')}")
    if reading.get("revision_of"):
        lines.append(f"- Revision of: {reading.get('revision_of')}")
    if reading.get("query") or reading.get("layer") or reading.get("pan_type"):
        lines.append(f"- Query/Layer/Pan: {json.dumps(reading.get('query') or {}, ensure_ascii=False)} / {reading.get('layer') or ''} / {reading.get('pan_type') or ''}")
    if reading.get("chart_scenario_id") or reading.get("chart_hash"):
        lines.append(
            f"- Chart scenario/hash/evidence: {reading.get('chart_scenario_id') or ''} / "
            f"{reading.get('chart_hash') or ''} / {reading.get('chart_evidence_id') or ''}"
        )
    if reading.get("layers") or reading.get("pans"):
        lines.append(f"- Layers/Pans: {reading.get('layers') or []} / {reading.get('pans') or []}")
    if reading.get("layer_hashes"):
        lines.append(f"- Layer hashes: {json.dumps(reading.get('layer_hashes'), ensure_ascii=False, sort_keys=True)}")
    if reading.get("time_correction"):
        lines.append(f"- Time correction: {json.dumps(reading.get('time_correction'), ensure_ascii=False, sort_keys=True)}")
    reasoning_meta = []
    for key in ("time_scope", "subject_type", "age_basis"):
        if reading.get(key):
            reasoning_meta.append(f"{key}={reading.get(key)}")
    if reasoning_meta:
        lines.append(f"- Reasoning frame: {'; '.join(reasoning_meta)}")
    lines.append("")
    lines.append("## Reading")
    lines.append("")
    lines.append(str(reading.get("answer_summary") or ""))
    lines.append("")
    for field, label in (
        ("directions", "Directions"),
        ("conditions", "Conditions"),
        ("counter_evidence", "Counter evidence"),
        ("falsifiers", "Falsifiers"),
        ("timing_windows", "Timing windows"),
        ("questions_for_owner", "Questions for owner"),
        ("unknowns", "Unknowns"),
        ("hypotheses", "Hypotheses"),
        ("evidence_checks", "Evidence checks"),
        ("questioner_answers", "Questioner answers"),
        ("critic_audit", "Critic audit"),
        ("citations", "Citations"),
        ("source_notes", "Source notes"),
    ):
        value = reading.get(field)
        if value:
            lines.append(f"## {label}")
            lines.append("")
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        lines.append(f"- {json.dumps(item, ensure_ascii=False, sort_keys=True)}")
                    else:
                        lines.append(f"- {item}")
            else:
                lines.append(str(value))
            lines.append("")
    if observations:
        lines.append("## Follow-up observations")
        lines.append("")
        for obs in observations:
            if isinstance(obs, dict):
                lines.append(
                    f"- {obs.get('date') or ''} [{obs.get('observation_id') or ''}] "
                    f"{obs.get('text') or ''}"
                )
                if obs.get("source"):
                    lines.append(f"  - Source: {obs.get('source')}")
                if obs.get("linked_reading_ids"):
                    lines.append(f"  - Linked readings: {', '.join(str(x) for x in obs.get('linked_reading_ids') or [])}")
        lines.append("")
    if person and (person.get("life_events") or person.get("physiognomy_notes") or person.get("health_notes")):
        lines.append("## Person events and personal notes")
        lines.append("")
        for event in person.get("life_events") or []:
            if isinstance(event, dict):
                lines.append(
                    f"- [{event.get('event_id')}] {event.get('date') or ''} "
                    f"{event.get('age') or ''} {event.get('theme') or ''}: {event.get('description') or ''}"
                )
        if person.get("physiognomy_notes"):
            lines.append(f"- Physiognomy notes: {json.dumps(person.get('physiognomy_notes'), ensure_ascii=False, default=str)}")
        if person.get("health_notes"):
            lines.append(f"- Health notes: {json.dumps(person.get('health_notes'), ensure_ascii=False, default=str)}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def export_note(
    studio_dir: Path | str | None = None,
    *,
    thread_id: str | None = None,
    reading_id: str | None = None,
    fmt: str = "markdown",
    output: Path | str | None = None,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    _ensure_layout(root)
    if fmt not in {"markdown", "json", "html"}:
        raise StudioError("format must be markdown, json or html")
    thread = None
    reading = None
    if reading_id:
        thread, reading, _ = _locate_reading(root, reading_id)
    elif thread_id:
        thread = _validate_thread(_read_yaml(_thread_path(root, thread_id)))
        readings = [r for r in (thread.get("readings") or []) if isinstance(r, dict)]
        reading = readings[-1] if readings else None
    else:
        raise StudioError("export note requires thread_id or reading_id")
    person = None
    pid = (thread or {}).get("person_id")
    if pid and _person_path(root, str(pid)).exists():
        person = _person_summary(_validate_person(_read_yaml(_person_path(root, str(pid)))))
    if reading is None:
        raise StudioError("no reading to export in thread")
    read_id = str(reading.get("reading_id") or "")
    observations = [
        copy.deepcopy(o) for o in ((thread or {}).get("observations") or [])
        if isinstance(o, dict) and read_id in [str(x) for x in (o.get("linked_reading_ids") or [])]
    ]
    if fmt == "json":
        payload = {"person": person, "thread": thread, "reading": reading, "observations": observations}
        content = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    elif fmt == "html":
        md = _reading_markdown(person, thread, reading, observations)
        content = (
            "<!doctype html><html lang='zh-Hant'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>Zi Wei Studio Note</title></head><body><pre>"
            + html_escape(md) + "</pre></body></html>\n"
        )
    else:
        content = _reading_markdown(person, thread, reading, observations)
    if output is not None:
        path = Path(output)
    else:
        suffix = {"markdown": "md", "json": "json", "html": "html"}[fmt]
        base = f"{(thread or {}).get('thread_id')}-{(reading or {}).get('reading_id')}"
        path = root / "exports" / f"{base}.{suffix}"
    _atomic_write_text(path, content)
    return {"ok": True, "format": fmt, "path": str(path), "content": content}


def backup_create(
    studio_dir: Path | str | None = None,
    *,
    name: str | None = None,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    _ensure_layout(root)
    if name:
        if Path(name).name != name or not name.strip():
            raise StudioError("invalid backup name")
        bname = name.strip()
    else:
        bname = "backup-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = root / "backups" / bname
    if dest.exists():
        raise StudioError(f"backup already exists: {bname}")
    tmp = root / "backups" / (bname + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    for sub in ("people", "threads", "charts", "notes", "exports"):
        src = root / sub
        if src.exists():
            shutil.copytree(src, tmp / sub)
    if (root / "config.yaml").exists():
        shutil.copy2(root / "config.yaml", tmp / "config.yaml")
    os.replace(tmp, dest)
    count_files = sum(1 for _ in dest.rglob("*") if _.is_file())
    return {"ok": True, "backup": bname, "path": str(dest), "file_count": count_files}


def backup_restore(
    studio_dir: Path | str | None = None,
    *,
    backup_path: Path | str,
) -> dict[str, Any]:
    root = _studio_dir(studio_dir)
    _ensure_layout(root)
    src = Path(backup_path)
    if not src.exists() or not src.is_dir():
        raise StudioError(f"backup directory not found: {src}")
    # Validate minimal backup shape before writing.
    for sub in ("people", "threads"):
        if not (src / sub).exists():
            raise StudioError(f"invalid backup missing {sub}/: {src}")
    if (src / "config.yaml").exists():
        cfg = _read_yaml(src / "config.yaml")
        if not isinstance(cfg, dict):
            raise StudioError("invalid backup config.yaml")
    for path in sorted((src / "people").glob("*.yaml")):
        _validate_person(_read_yaml(path))
    for path in sorted((src / "threads").glob("*.yaml")):
        _validate_thread(_read_yaml(path))
    restored = 0
    for sub in ("people", "threads", "charts", "notes", "exports"):
        src_sub = src / sub
        if not src_sub.exists():
            continue
        for path in sorted(src_sub.rglob("*")):
            if path.is_file():
                rel = path.relative_to(src)
                dest = root / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dest)
                restored += 1
    if (src / "config.yaml").exists():
        shutil.copy2(src / "config.yaml", root / "config.yaml")
    return {
        "ok": True,
        "restored_files": restored,
        "people": len(list((root / "people").glob("*.yaml"))),
        "threads": len(list((root / "threads").glob("*.yaml"))),
    }


# ---------------------------------------------------------------------------
# CLI


def _json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True)


def _parse_tags(value: str | None) -> list[str] | None:
    if value is None:
        return None
    return [x.strip() for x in value.split(",") if x.strip()]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="本機個人與家族紫微筆記本 (local Studio store/CLI)")
    parser.add_argument("--studio-dir", default=None)
    sub = parser.add_subparsers(dest="group", required=True)

    for group_name in ("people", "person"):
        p = sub.add_parser(group_name)
        ps = p.add_subparsers(dest="cmd", required=True)
        ps.add_parser("list")
        pg = ps.add_parser("get"); pg.add_argument("person_id")
        pc = ps.add_parser("create")
        pc.add_argument("--person-id", default=None)
        pc.add_argument("--name", required=True)
        pc.add_argument("--relationship", default=None)
        pc.add_argument("--calendar", default="solar")
        pc.add_argument("--date", required=True)
        pc.add_argument("--time", default=None)
        pc.add_argument("--time-branch", default=None)
        pc.add_argument("--gender", required=True)
        pc.add_argument("--location", default="洛陽")
        pc.add_argument("--correction-mode", default=None)
        pc.add_argument("--longitude", type=float, default=None)
        pc.add_argument("--timezone-offset-minutes", type=float, default=None)
        pc.add_argument("--uncertainty", default=None)
        pc.add_argument("--tags", default=None)
        pu = ps.add_parser("update"); pu.add_argument("person_id")
        pu.add_argument("--name", default=None)
        pu.add_argument("--relationship", default=None)
        pu.add_argument("--tags", default=None)
        pea = ps.add_parser("event-add")
        pea.add_argument("--person-id", required=True)
        pea.add_argument("--description", required=True)
        pea.add_argument("--date", default=None)
        pea.add_argument("--age", default=None)
        pea.add_argument("--theme", default=None)
        pea.add_argument("--source", default=None)
        pea.add_argument("--tags", default=None)
        pea.add_argument("--event-id", default=None)
        pel = ps.add_parser("event-list"); pel.add_argument("--person-id", required=True)
        psa = ps.add_parser("scenario-add")
        psa.add_argument("--person-id", required=True)
        psa.add_argument("--scenario-id", default=None)
        psa.add_argument("--label", default=None)
        psa.add_argument("--status", default="candidate")
        psa.add_argument("--notes", default="")
        psa.add_argument("--calendar", default=None)
        psa.add_argument("--date", default=None)
        psa.add_argument("--time", default=None)
        psa.add_argument("--time-branch", default=None)
        psa.add_argument("--gender", default=None)
        psa.add_argument("--location", default=None)
        psa.add_argument("--correction-mode", default=None)
        psa.add_argument("--longitude", type=float, default=None)
        psa.add_argument("--timezone-offset-minutes", type=float, default=None)
        psa.add_argument("--birth-json", default=None)
        psa.add_argument("--overrides-json", default=None)
        psu = ps.add_parser("scenario-update")
        psu.add_argument("--person-id", required=True)
        psu.add_argument("--scenario-id", required=True)
        psu.add_argument("--label", default=None)
        psu.add_argument("--status", default=None)
        psu.add_argument("--notes", default=None)
        psu.add_argument("--calendar", default=None)
        psu.add_argument("--date", default=None)
        psu.add_argument("--time", default=None)
        psu.add_argument("--time-branch", default=None)
        psu.add_argument("--gender", default=None)
        psu.add_argument("--location", default=None)
        psu.add_argument("--correction-mode", default=None)
        psu.add_argument("--longitude", type=float, default=None)
        psu.add_argument("--timezone-offset-minutes", type=float, default=None)
        psu.add_argument("--birth-json", default=None)
        psu.add_argument("--overrides-json", default=None)

    c = sub.add_parser("chart")
    cs = c.add_subparsers(dest="cmd", required=True)
    cc = cs.add_parser("cast"); cc.add_argument("person_id")
    cc.add_argument("--scenario", default=None)
    cc.add_argument("--pan", default="heaven")
    cc.add_argument("--query-year", type=int, default=None)
    cc.add_argument("--query-month", type=int, default=None)
    cc.add_argument("--query-day", type=int, default=None)
    cc.add_argument("--query-hour", default=None)
    cc.add_argument("--compact", action="store_true")
    csc = cs.add_parser("scenarios"); csc.add_argument("person_id")
    csc.add_argument("--pan", default="heaven")

    t = sub.add_parser("thread")
    ts = t.add_subparsers(dest="cmd", required=True)
    tc = ts.add_parser("create")
    tc.add_argument("--thread-id", default=None)
    tc.add_argument("--person-id", required=True)
    tc.add_argument("--topic", default="")
    tc.add_argument("--title", default="")
    tc.add_argument("--question", default="")
    tc.add_argument("--tags", default=None)
    tl = ts.add_parser("list")
    tl.add_argument("--person-id", default=None)
    tl.add_argument("--status", default=None)
    tl.add_argument("--topic", default=None)
    tg = ts.add_parser("get"); tg.add_argument("thread_id")
    tu = ts.add_parser("update"); tu.add_argument("thread_id")
    tu.add_argument("--title", default=None)
    tu.add_argument("--topic", default=None)
    tu.add_argument("--status", default=None)
    tu.add_argument("--tags", default=None)
    tsr = ts.add_parser("search"); tsr.add_argument("--query", required=True); tsr.add_argument("--person-id", default=None); tsr.add_argument("--limit", type=int, default=50)

    r = sub.add_parser("reading")
    rs = r.add_subparsers(dest="cmd", required=True)
    ra = rs.add_parser("add")
    ra.add_argument("--thread-id", required=True)
    ra.add_argument("--payload-json", required=True)
    ra.add_argument("--strict-mode", action="store_true")
    rr = rs.add_parser("revise")
    rr.add_argument("--thread-id", required=True)
    rr.add_argument("--reading-id", required=True)
    rr.add_argument("--payload-json", required=True)
    rr.add_argument("--strict-mode", action="store_true")

    o = sub.add_parser("observation")
    os_ = o.add_subparsers(dest="cmd", required=True)
    oa = os_.add_parser("add")
    oa.add_argument("--thread-id", required=True)
    oa.add_argument("--text", required=True)
    oa.add_argument("--date", default=None)
    oa.add_argument("--linked-readings", default=None)
    oa.add_argument("--tags", default=None)
    oa.add_argument("--source", default=None)

    n = sub.add_parser("note")
    ns = n.add_subparsers(dest="cmd", required=True)
    na = ns.add_parser("add")
    na.add_argument("--text", required=True)
    na.add_argument("--person-id", default=None)
    na.add_argument("--thread-id", default=None)
    na.add_argument("--source-id", default=None)
    na.add_argument("--citation", default=None)
    na.add_argument("--source-title", default=None)
    na.add_argument("--tags", default=None)

    ctx = sub.add_parser("context")
    ctx.add_argument("--person-id", default=None)
    ctx.add_argument("--thread-id", default=None)
    ctx.add_argument("--limit", type=int, default=20)

    cp = sub.add_parser("compare")
    cp.add_argument("--kind", choices=["reading", "thread"], default="reading")
    cp.add_argument("--from-id", required=True)
    cp.add_argument("--to-id", required=True)

    sr = sub.add_parser("search")
    sr.add_argument("--query", required=True)
    sr.add_argument("--person-id", default=None)
    sr.add_argument("--limit", type=int, default=50)

    ex = sub.add_parser("export")
    exs = ex.add_subparsers(dest="cmd", required=True)
    en = exs.add_parser("note")
    en.add_argument("--thread-id", default=None)
    en.add_argument("--reading-id", default=None)
    en.add_argument("--format", choices=["markdown", "json", "html"], default="markdown")
    en.add_argument("--output", default=None)

    b = sub.add_parser("backup")
    bs = b.add_subparsers(dest="cmd", required=True)
    bc = bs.add_parser("create"); bc.add_argument("--name", default=None)
    br = bs.add_parser("restore"); br.add_argument("backup_path")

    cfg = sub.add_parser("config")
    cfgs = cfg.add_subparsers(dest="cmd", required=True)
    cfgs.add_parser("get")
    cfset = cfgs.add_parser("set")
    cfset.add_argument("--mode", choices=sorted(ALLOWED_MODES), default=None)
    cfset.add_argument("--ui-host", default=None)
    cfset.add_argument("--ui-port", type=int, default=None)
    cfset.add_argument("--access-token", default=None)
    cfset.add_argument("--clear-token", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    studio_dir = args.studio_dir
    try:
        if args.group in {"people", "person"}:
            if args.cmd == "list":
                out = people_list(studio_dir)
            elif args.cmd == "get":
                out = person_get(studio_dir, args.person_id)
            elif args.cmd == "create":
                birth = {
                    "calendar": args.calendar, "date": args.date,
                    "gender": args.gender, "location": args.location,
                }
                if args.time:
                    birth["time"] = args.time
                if args.time_branch:
                    birth["time_branch"] = args.time_branch
                if args.correction_mode:
                    birth["correction_mode"] = args.correction_mode
                if args.longitude is not None:
                    birth["longitude"] = args.longitude
                if args.timezone_offset_minutes is not None:
                    birth["timezone_offset_minutes"] = args.timezone_offset_minutes
                out = person_create(
                    studio_dir, display_name=args.name, birth_data=birth,
                    relationship=args.relationship,
                    birth_uncertainty=args.uncertainty,
                    tags=_parse_tags(args.tags),
                    person_id=args.person_id,
                )
            elif args.cmd == "update":
                out = person_update(
                    studio_dir, args.person_id,
                    display_name=args.name, relationship=args.relationship,
                    tags=_parse_tags(args.tags),
                )
            elif args.cmd == "event-add":
                out = life_event_add(
                    studio_dir, args.person_id, description=args.description,
                    date=args.date, age=args.age, theme=args.theme,
                    source=args.source, tags=_parse_tags(args.tags),
                    event_id=args.event_id,
                )
            elif args.cmd == "event-list":
                out = life_event_list(studio_dir, args.person_id)
            elif args.cmd == "scenario-add":
                birth_input = json.loads(args.birth_json) if args.birth_json else None
                overrides = json.loads(args.overrides_json) if args.overrides_json else {}
                for key, val in (
                    ("calendar", args.calendar), ("date", args.date),
                    ("time", args.time), ("time_branch", args.time_branch),
                    ("gender", args.gender), ("location", args.location),
                    ("correction_mode", args.correction_mode),
                    ("longitude", args.longitude),
                    ("timezone_offset_minutes", args.timezone_offset_minutes),
                ):
                    if val not in (None, ""):
                        overrides[key] = val
                out = scenario_add(
                    studio_dir, args.person_id, label=args.label,
                    scenario_id=args.scenario_id, birth_input=birth_input,
                    overrides=overrides, status=args.status, notes=args.notes,
                )
            elif args.cmd == "scenario-update":
                birth_input = json.loads(args.birth_json) if args.birth_json else None
                overrides = json.loads(args.overrides_json) if args.overrides_json else {}
                for key, val in (
                    ("calendar", args.calendar), ("date", args.date),
                    ("time", args.time), ("time_branch", args.time_branch),
                    ("gender", args.gender), ("location", args.location),
                    ("correction_mode", args.correction_mode),
                    ("longitude", args.longitude),
                    ("timezone_offset_minutes", args.timezone_offset_minutes),
                ):
                    if val not in (None, ""):
                        overrides[key] = val
                out = scenario_update(
                    studio_dir, args.person_id, args.scenario_id,
                    label=args.label, birth_input=birth_input,
                    overrides=overrides, status=args.status, notes=args.notes,
                )
            else:
                raise StudioError(f"unknown person command: {args.cmd}")
        elif args.group == "chart":
            if args.cmd == "cast":
                query = {}
                for key, attr in (("year", "query_year"), ("month", "query_month"), ("day", "query_day")):
                    if getattr(args, attr) is not None:
                        query[key] = getattr(args, attr)
                if args.query_hour:
                    query["hour"] = args.query_hour
                out = chart_cast(
                    studio_dir, args.person_id, scenario_id=args.scenario,
                    pan_type=args.pan, query=query or None,
                )
                if args.compact:
                    out = {k: v for k, v in out.items() if k != "chart"}
            else:
                out = chart_scenarios(studio_dir, args.person_id, pan_type=args.pan)
        elif args.group == "thread":
            if args.cmd == "create":
                out = thread_create(
                    studio_dir, person_id=args.person_id, topic=args.topic,
                    title=args.title, original_question=args.question,
                    tags=_parse_tags(args.tags), thread_id=args.thread_id,
                )
            elif args.cmd == "list":
                out = thread_list(studio_dir, person_id=args.person_id, status=args.status, topic=args.topic)
            elif args.cmd == "get":
                out = thread_get(studio_dir, args.thread_id)
            elif args.cmd == "update":
                out = thread_update(
                    studio_dir, args.thread_id, title=args.title, topic=args.topic,
                    status=args.status, tags=_parse_tags(args.tags),
                )
            else:
                out = search(
                    studio_dir, query=args.query, person_id=args.person_id,
                    limit=args.limit, kinds=["thread"],
                )
                out["kind_filter"] = "thread"
        elif args.group == "reading":
            payload = json.loads(args.payload_json)
            if args.cmd == "add":
                out = reading_add(
                    studio_dir, thread_id=args.thread_id, payload=payload,
                    strict_mode=True if args.strict_mode else None,
                )
            else:
                out = reading_revise(
                    studio_dir, thread_id=args.thread_id, reading_id=args.reading_id,
                    payload=payload, strict_mode=True if args.strict_mode else None,
                )
        elif args.group == "observation":
            out = observation_add(
                studio_dir, thread_id=args.thread_id, text=args.text,
                date=args.date, linked_reading_ids=_parse_tags(args.linked_readings),
                tags=_parse_tags(args.tags), source=args.source,
            )
        elif args.group == "note":
            out = note_add(
                studio_dir, text=args.text, person_id=args.person_id,
                thread_id=args.thread_id, source_id=args.source_id,
                citation=args.citation, source_title=args.source_title,
                tags=_parse_tags(args.tags),
            )
        elif args.group == "context":
            out = context_for(studio_dir, person_id=args.person_id, thread_id=args.thread_id, limit=args.limit)
        elif args.group == "compare":
            out = compare(studio_dir, kind=args.kind, from_id=args.from_id, to_id=args.to_id)
        elif args.group == "search":
            out = search(studio_dir, query=args.query, person_id=args.person_id, limit=args.limit)
        elif args.group == "export":
            out = export_note(
                studio_dir, thread_id=args.thread_id, reading_id=args.reading_id,
                fmt=args.format, output=args.output,
            )
        elif args.group == "backup":
            if args.cmd == "create":
                out = backup_create(studio_dir, name=args.name)
            else:
                out = backup_restore(studio_dir, backup_path=args.backup_path)
        elif args.group == "config":
            if args.cmd == "get":
                out = {"ok": True, "config": get_config(studio_dir)}
            else:
                out = {"ok": True, "config": update_config(
                    studio_dir, mode=args.mode, ui_host=args.ui_host, ui_port=args.ui_port,
                    access_token=args.access_token, clear_token=args.clear_token,
                )}
        else:
            raise StudioError("unknown command")
        print(_json(out))
        return 0
    except (StudioError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
