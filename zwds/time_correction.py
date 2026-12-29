"""Normalize birth input and apply time-correction rules.

Three explicit correction modes are supported:

* ``trad_luoyang`` (default): traditional Ansheng city offset to Luoyang
  basis from ``time.city_offsets``.  This preserves the historical public
  ruleset behaviour.
* ``clock``: use the local civil clock time directly after any DST
  adjustment; no longitude offset is applied.
* ``true_solar_time``: modern true-solar-time conversion using the city
  longitude and standard timezone offset (``time.city_astronomy``), plus a
  deterministic equation-of-time approximation (NOAA/Spencer).  This mode
  records ``equation_of_time_applied=true`` in chart metadata.
"""
from __future__ import annotations

import math
from datetime import date as Date
from datetime import timedelta
from typing import Any

from .calendar import BRANCHES, STEMS, lunar_info, lunar_to_solar_date, solar_to_lunar
from .errors import CalendarError, InputValidationError
from .rules import Ruleset, load_ruleset

BRANCH_MIDPOINT_TIME = {
    "子": "00:30", "丑": "02:00", "寅": "04:00", "卯": "06:00",
    "辰": "08:00", "巳": "10:00", "午": "12:00", "未": "14:00",
    "申": "16:00", "酉": "18:00", "戌": "20:00", "亥": "22:00",
}
CORRECTION_MODES = ("trad_luoyang", "clock", "true_solar_time")
CORRECTION_MODE_ALIASES = {
    "trad_luoyang": "trad_luoyang",
    "luoyang": "trad_luoyang",
    "traditional": "trad_luoyang",
    "trad": "trad_luoyang",
    "clock": "clock",
    "civil": "clock",
    "standard": "clock",
    "true_solar_time": "true_solar_time",
    "true_solar": "true_solar_time",
    "solar_time": "true_solar_time",
}


def _parse_time(value: str) -> tuple[int, int]:
    if not isinstance(value, str):
        raise InputValidationError(f"time must be HH:MM string, got {value!r}")
    parts = value.strip().split(":")
    if len(parts) not in (2, 3):
        raise InputValidationError(f"Invalid time (expected HH:MM): {value!r}")
    try:
        h = int(parts[0])
        m = int(parts[1])
        if len(parts) == 3:
            int(parts[2])
    except ValueError as exc:
        raise InputValidationError(f"Invalid time: {value!r}") from exc
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise InputValidationError(f"Time out of range: {value!r}")
    return h, m


def _mins(hhmm: str) -> int:
    h, m = (int(x) for x in hhmm.split(":"))
    return h * 60 + m


def _fmt(mins: int) -> str:
    mins %= 24 * 60
    return f"{mins // 60:02d}:{mins % 60:02d}"


def _find_city(ruleset: Ruleset, location: str) -> dict[str, Any]:
    if not isinstance(location, str) or not location.strip():
        raise InputValidationError("location is required")
    needle = location.strip().lower()
    for row in ruleset.table("time.city_offsets")["rows"]:
        names = [row["city"]] + list(row.get("aliases", []))
        if any(needle == str(n).lower() for n in names):
            return row
    raise InputValidationError(f"Unknown location/city: {location!r}")


def _find_city_astronomy(ruleset: Ruleset, city: str) -> dict[str, Any] | None:
    if "time.city_astronomy" not in ruleset.tables:
        return None
    needle = str(city).strip().lower()
    for row in ruleset.table("time.city_astronomy")["rows"]:
        names = [row["city"]] + list(row.get("aliases", []))
        if any(needle == str(n).lower() for n in names):
            return row
    return None


def _dst_period(ruleset: Ruleset, city: str, date_obj: Date) -> dict[str, Any] | None:
    iso = date_obj.isoformat()
    is_hk = city == "香港"
    is_tw = city == "台北" or city == "台灣"
    if is_hk:
        for row in ruleset.table("time.hk_dst")["rows"]:
            if row["start"] <= iso <= row["end"]:
                return {"type": "hk_dst", "name": row.get("name", "香港夏令時間"),
                        "start": row["start"], "end": row["end"], "minutes": -60,
                        "source": "time.hk_dst"}
    if is_tw:
        gy = date_obj.year
        md = date_obj.strftime("%m-%d")
        for row in ruleset.table("time.taiwan_dst")["rows"]:
            if int(row["start_year"]) <= gy <= int(row["end_year"]) and row["start_md"] <= md <= row["end_md"]:
                return {"type": "taiwan_dst", "name": row.get("name", "台灣日光節約/夏令時間"),
                        "start": f"{gy}-{row['start_md']}", "end": f"{gy}-{row['end_md']}",
                        "minutes": -60, "source": "time.taiwan_dst"}
    return None


def _shichen(ruleset: Ruleset, minutes: int) -> dict[str, Any]:
    for row in ruleset.table("time.shichen")["rows"]:
        start = _mins(row["start"])
        end = _mins(row["end"])
        if start <= minutes < end:
            return dict(row)
    raise InputValidationError(f"Unable to map minutes {minutes} to shichen")


def _effective_lunar_month(lunar: dict[str, Any]) -> tuple[int, str]:
    """Apply the book's leap-month rule: days 1-15 stay in the month, 16+ move on."""
    month = int(lunar["month"])
    if lunar.get("leap") and int(lunar["day"]) >= 16:
        return (month % 12) + 1, "leap_second_half_to_next_month"
    if lunar.get("leap"):
        return month, "leap_first_half_to_current_month"
    return month, "regular_month"


def _normalize_correction_mode(raw: Any) -> str:
    if raw is None or raw == "":
        return "trad_luoyang"
    if not isinstance(raw, str):
        raise InputValidationError(
            f"correction_mode must be one of {list(CORRECTION_MODES)}: {raw!r}"
        )
    key = raw.strip().lower()
    mode = CORRECTION_MODE_ALIASES.get(key)
    if mode is None:
        raise InputValidationError(
            f"correction_mode must be one of {list(CORRECTION_MODES)}: {raw!r}"
        )
    return mode


def _optional_float(data: dict[str, Any], key: str) -> float | None:
    val = data.get(key)
    if val is None or val == "":
        return None
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise InputValidationError(f"{key} must be a number")
    return float(val)


def _equation_of_time_minutes(date_obj: Date, standard_hour: float) -> float:
    """Deterministic NOAA/Spencer equation-of-time approximation in minutes."""
    day_of_year = date_obj.timetuple().tm_yday
    gamma = 2.0 * math.pi / 365.0 * (day_of_year - 1 + (standard_hour - 12.0) / 24.0)
    return 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2.0 * gamma)
        - 0.040849 * math.sin(2.0 * gamma)
    )


def normalize_birth(data: dict[str, Any], ruleset: Ruleset | None = None) -> dict[str, Any]:
    ruleset = ruleset or load_ruleset()
    if not isinstance(data, dict):
        raise InputValidationError("Birth input must be a mapping")
    required = ["calendar", "date", "gender", "location"]
    missing = [k for k in required if data.get(k) in (None, "")]
    if not data.get("time") and not data.get("time_branch"):
        missing.append("time or time_branch")
    if missing:
        raise InputValidationError(f"Missing required birth fields: {', '.join(missing)}")
    calendar = str(data["calendar"]).lower()
    if calendar not in ("solar", "lunar"):
        raise InputValidationError(f"calendar must be 'solar' or 'lunar': {data['calendar']!r}")
    gender_raw = str(data["gender"]).lower()
    if gender_raw in ("male", "m", "男"):
        gender = "male"
    elif gender_raw in ("female", "f", "女"):
        gender = "female"
    else:
        raise InputValidationError(f"gender must be male/female: {data['gender']!r}")
    correction_mode = _normalize_correction_mode(data.get("correction_mode"))
    custom_longitude = _optional_float(data, "longitude")
    if custom_longitude is not None and not (-180.0 <= custom_longitude <= 180.0):
        raise InputValidationError("longitude must be between -180 and 180")
    custom_tz = _optional_float(data, "timezone_offset_minutes")
    if custom_tz is not None and not (-720.0 <= custom_tz <= 840.0):
        raise InputValidationError("timezone_offset_minutes must be between -720 and 840")
    if data.get("time") not in (None, ""):
        raw_time = data["time"]
        if data.get("time_branch") not in (None, ""):
            branch = str(data["time_branch"]).strip()
            if branch not in BRANCH_MIDPOINT_TIME:
                raise InputValidationError(
                    f"Invalid time_branch (expected one of {''.join(BRANCH_MIDPOINT_TIME)}): {data['time_branch']!r}"
                )
            raw_h_check, raw_m_check = _parse_time(raw_time)
            computed_branch = _shichen(ruleset, raw_h_check * 60 + raw_m_check)["branch"]
            if branch != computed_branch:
                raise InputValidationError(
                    f"time {raw_time!r} is inconsistent with time_branch {branch!r}; "
                    f"time falls in {computed_branch!r} branch; provide only time or time_branch"
                )
            raise InputValidationError(
                f"Provide only one of time or time_branch (received time {raw_time!r} and "
                f"time_branch {branch!r}, both in {computed_branch!r} branch)"
            )
    else:
        branch = str(data["time_branch"]).strip()
        if branch not in BRANCH_MIDPOINT_TIME:
            raise InputValidationError(f"Invalid time_branch (expected one of {''.join(BRANCH_MIDPOINT_TIME)}): {data['time_branch']!r}")
        raw_time = BRANCH_MIDPOINT_TIME[branch]
    raw_h, raw_m = _parse_time(raw_time)
    date_str = str(data["date"])
    try:
        parts = date_str.split("-")
        if len(parts) != 3:
            raise ValueError
        year, month, day = (int(x) for x in parts)
    except Exception as exc:  # noqa: BLE001
        raise InputValidationError(f"Invalid date format (expected YYYY-MM-DD): {date_str!r}") from exc
    if not (1 <= month <= 12 and 1 <= day <= 31):
        raise InputValidationError(f"Invalid date: {date_str}")
    city_row = _find_city(ruleset, str(data["location"]))
    city = city_row["city"]
    leap = bool(data.get("leap", False))

    # Validate the calendar date and obtain a concrete Gregorian date for DST lookup.
    if calendar == "solar":
        try:
            date_obj = Date(year, month, day)
        except ValueError as exc:
            raise InputValidationError(f"Invalid Gregorian date: {date_str}") from exc
    else:
        try:
            lunar_info(year, month, day, leap, raw_h, raw_m)
        except CalendarError as exc:
            raise InputValidationError(str(exc)) from exc
        try:
            date_obj = lunar_to_solar_date(year, month, day, leap)
        except CalendarError as exc:
            raise InputValidationError(str(exc)) from exc

    # DST handling. Auto mode consults the Hong Kong/Taiwan tables using the local date.
    dst_opt = data.get("dst", "auto")
    if isinstance(dst_opt, bool):
        dst_mode = "yes" if dst_opt else "no"
    else:
        dst_mode = str(dst_opt).lower()
        if dst_mode not in ("auto", "yes", "no"):
            raise InputValidationError(f"dst must be auto/yes/no/bool: {dst_opt!r}")
    corrections: list[dict[str, Any]] = []
    dst_applied = False
    dst_period = None
    if dst_mode == "yes":
        dst_period = _dst_period(ruleset, city, date_obj)
        if dst_period is None:
            dst_period = {"type": "manual_dst", "name": "手動指定夏令時間", "minutes": -60, "source": "manual"}
        corrections.append(dict(dst_period))
        dst_applied = True
    elif dst_mode == "auto":
        dst_period = _dst_period(ruleset, city, date_obj)
        if dst_period:
            corrections.append(dict(dst_period))
            dst_applied = True

    total_raw = raw_h * 60 + raw_m
    dst_minutes = sum(float(c["minutes"]) for c in corrections)
    standard_clock_minutes = total_raw + dst_minutes
    offset_minutes = 0.0
    longitude_correction: float | None = None
    equation_of_time: float | None = None
    equation_of_time_applied = False
    longitude_used: float | None = None
    timezone_used: float | None = None
    standard_meridian: float | None = None

    if correction_mode == "trad_luoyang":
        offset_minutes = float(city_row["offset_minutes"])
        corrections.append({
            "type": "city_offset", "city": city, "minutes": offset_minutes,
            "source": "time.city_offsets",
        })
    elif correction_mode == "clock":
        corrections.append({
            "type": "clock_time", "city": city, "minutes": 0.0,
            "source": "correction_mode",
            "note": "Use local civil clock time after DST; no longitude offset applied.",
        })
    else:  # true_solar_time
        astro = _find_city_astronomy(ruleset, city)
        longitude_used = custom_longitude if custom_longitude is not None else (
            float(astro["longitude"]) if astro is not None else None
        )
        timezone_used = custom_tz if custom_tz is not None else (
            float(astro["utc_offset_minutes"]) if astro is not None else None
        )
        if longitude_used is None or timezone_used is None:
            raise InputValidationError(
                f"true_solar_time requires city astronomy data or explicit longitude and "
                f"timezone_offset_minutes for location: {data['location']!r}"
            )
        standard_meridian = timezone_used / 4.0
        longitude_correction = 4.0 * (longitude_used - standard_meridian)
        standard_hour = (standard_clock_minutes % (24 * 60)) / 60.0
        equation_of_time = _equation_of_time_minutes(date_obj, standard_hour)
        equation_of_time_applied = True
        corrections.append({
            "type": "true_solar_longitude",
            "city": city,
            "minutes": round(longitude_correction, 3),
            "longitude": longitude_used,
            "timezone_offset_minutes": timezone_used,
            "standard_meridian": standard_meridian,
            "source": "time.city_astronomy" if astro is not None else "manual_coordinates",
        })
        corrections.append({
            "type": "equation_of_time",
            "minutes": round(equation_of_time, 3),
            "source": "noaa_spencer_approx",
            "approximation": True,
        })

    total = total_raw + sum(float(c["minutes"]) for c in corrections)
    date_shift = int(math.floor(total / (24 * 60)))
    remainder = total - date_shift * 24 * 60
    if correction_mode == "true_solar_time":
        corrected_minutes = int(round(remainder))
        if corrected_minutes >= 24 * 60:
            corrected_minutes -= 24 * 60
            date_shift += 1
        elif corrected_minutes < 0:
            corrected_minutes += 24 * 60
            date_shift -= 1
    else:
        # Preserve traditional behaviour (half-minute offsets truncated).
        corrected_minutes = int(remainder)
        corrected_minutes = max(0, min(24 * 60 - 1, corrected_minutes))
    corrected_h, corrected_m = divmod(corrected_minutes, 60)
    corrected_date = date_obj + timedelta(days=date_shift)
    corrected_iso = corrected_date.isoformat()

    # Recompute the calendar data at the corrected Luoyang/local date/time.
    try:
        if calendar == "solar":
            cal = solar_to_lunar(corrected_date.year, corrected_date.month, corrected_date.day,
                                 corrected_h, corrected_m)
        elif date_shift == 0:
            cal = lunar_info(year, month, day, leap, corrected_h, corrected_m)
        else:
            converted = solar_to_lunar(corrected_date.year, corrected_date.month, corrected_date.day,
                                       corrected_h, corrected_m)
            cal = lunar_info(
                converted["lunar"]["year"], converted["lunar"]["month"], converted["lunar"]["day"],
                converted["lunar"]["leap"], corrected_h, corrected_m,
            )
    except CalendarError as exc:
        raise InputValidationError(str(exc)) from exc

    year_ganzhi_override = data.get("year_ganzhi")
    year_ganzhi = str(year_ganzhi_override) if year_ganzhi_override else cal["year_ganzhi"]
    if len(year_ganzhi) != 2 or year_ganzhi[0] not in STEMS or year_ganzhi[1] not in BRANCHES:
        raise InputValidationError(f"Invalid year_ganzhi: {year_ganzhi!r}")
    chart_month, leap_rule = _effective_lunar_month(cal["lunar"])
    shichen = _shichen(ruleset, corrected_minutes)
    original: dict[str, Any] = {
        "calendar": calendar, "date": date_str, "time": raw_time, "gender": data["gender"],
        "location": data["location"], "leap": leap, "dst": data.get("dst", "auto"),
        "correction_mode": correction_mode,
    }
    if custom_longitude is not None:
        original["longitude"] = custom_longitude
    if custom_tz is not None:
        original["timezone_offset_minutes"] = custom_tz
    return {
        "original": original,
        "calendar": calendar,
        "lunar": cal["lunar"],
        "solar": cal.get("solar") or {
            "year": corrected_date.year, "month": corrected_date.month, "day": corrected_date.day,
        },
        "year_ganzhi": year_ganzhi,
        "year_stem": year_ganzhi[0],
        "year_branch": year_ganzhi[1],
        "month_ganzhi": cal.get("month_ganzhi"),
        "day_ganzhi": cal.get("day_ganzhi"),
        "prev_solar_term": cal.get("prev_solar_term"),
        "chart_month": chart_month,
        "leap_month_rule": leap_rule,
        "gender": gender,
        "city": city,
        "correction_mode": correction_mode,
        "corrected": {
            "input_minutes": total_raw,
            "corrected_minutes": corrected_minutes,
            "corrected_time": _fmt(corrected_minutes),
            "corrected_date": corrected_iso,
            "date_shift": date_shift,
            "dst_applied": dst_applied,
            "dst_period": dst_period,
            "city_offset_minutes": offset_minutes,
            "corrections": corrections,
            "shichen": shichen,
            "hour_branch": shichen["branch"],
            "correction_mode": correction_mode,
            "standard_clock_time": _fmt(int(standard_clock_minutes) % (24 * 60)),
            "longitude_correction_minutes": (
                round(longitude_correction, 3) if longitude_correction is not None else None
            ),
            "equation_of_time_applied": equation_of_time_applied,
            "equation_of_time_minutes": (
                round(equation_of_time, 3) if equation_of_time is not None else None
            ),
            "longitude": longitude_used,
            "timezone_offset_minutes": timezone_used,
            "standard_meridian": standard_meridian,
        },
    }
