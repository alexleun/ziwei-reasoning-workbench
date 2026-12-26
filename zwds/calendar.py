"""Self-contained calendar helpers backed by the pinned lunar_python package."""
from __future__ import annotations

from datetime import date as Date
from typing import Any

from lunar_python import Lunar, LunarYear, Solar

from .errors import CalendarError

BRANCHES = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]
STEMS = ["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]


def _parse_date(date_str: str) -> tuple[int, int, int]:
    try:
        parts = date_str.split("-")
        if len(parts) != 3:
            raise ValueError
        y, m, d = (int(x) for x in parts)
    except Exception as exc:  # noqa: BLE001
        raise CalendarError(f"Invalid date format (expected YYYY-MM-DD): {date_str!r}") from exc
    try:
        Date(y, m, d)
    except ValueError as exc:
        raise CalendarError(f"Invalid Gregorian date: {date_str}") from exc
    return y, m, d


def year_ganzhi_from_lunar_year(year: int) -> tuple[str, str]:
    if not isinstance(year, int) or year <= 0:
        raise CalendarError(f"Invalid lunar year: {year!r}")
    s = STEMS[(year - 4) % 10]
    b = BRANCHES[(year - 4) % 12]
    return s + b, b


def solar_to_lunar(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> dict[str, Any]:
    try:
        Date(year, month, day)
    except ValueError as exc:
        raise CalendarError(f"Invalid Gregorian date: {year}-{month:02d}-{day:02d}") from exc
    try:
        solar = Solar.fromYmdHms(year, month, day, hour, minute, 0)
        lunar = solar.getLunar()
        signed_month = int(lunar.getMonth())
        prev_jq = lunar.getPrevJieQi()
        return {
            "solar": {"year": year, "month": month, "day": day, "hour": hour, "minute": minute},
            "lunar": {
                "year": int(lunar.getYear()),
                "month": abs(signed_month),
                "day": int(lunar.getDay()),
                "leap": signed_month < 0,
            },
            "year_ganzhi": lunar.getYearInGanZhi(),
            "month_ganzhi": lunar.getMonthInGanZhi(),
            "day_ganzhi": lunar.getDayInGanZhi(),
            "prev_solar_term": {
                "name": prev_jq.getName(),
                "datetime": prev_jq.getSolar().toYmdHms(),
            },
        }
    except CalendarError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise CalendarError(f"Solar to lunar conversion failed for {year}-{month:02d}-{day:02d}: {exc}") from exc


def lunar_to_solar_date(year: int, month: int, day: int, leap: bool = False) -> Date:
    try:
        lunar = Lunar.fromYmd(year, -month if leap else month, day)
        s = lunar.getSolar()
        return Date(s.getYear(), s.getMonth(), s.getDay())
    except Exception as exc:  # noqa: BLE001
        raise CalendarError(f"Invalid lunar date: {year}-{month:02d}-{day:02d} leap={leap}") from exc


def lunar_info(year: int, month: int, day: int, leap: bool = False, hour: int = 0, minute: int = 0) -> dict[str, Any]:
    if not (1 <= month <= 12) or not (1 <= day <= 30):
        raise CalendarError(f"Invalid lunar month/day: {month}/{day}")
    try:
        lunar = Lunar.fromYmdHms(year, -month if leap else month, day, hour, minute, 0)
        signed_month = int(lunar.getMonth())
        if signed_month != (-month if leap else month):
            raise CalendarError(f"Lunar date does not exist (leap mismatch): {year}-{month:02d}-{day:02d} leap={leap}")
        prev_jq = lunar.getPrevJieQi()
        solar = lunar.getSolar()
        return {
            "solar": {"year": solar.getYear(), "month": solar.getMonth(), "day": solar.getDay()},
            "lunar": {"year": year, "month": month, "day": day, "leap": leap},
            "year_ganzhi": lunar.getYearInGanZhi(),
            "month_ganzhi": lunar.getMonthInGanZhi(),
            "day_ganzhi": lunar.getDayInGanZhi(),
            "prev_solar_term": {
                "name": prev_jq.getName(),
                "datetime": prev_jq.getSolar().toYmdHms(),
            },
        }
    except CalendarError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise CalendarError(f"Invalid lunar date/time: {year}-{month:02d}-{day:02d} leap={leap}: {exc}") from exc


def get_leap_month(year: int) -> int:
    """Return leap month number (positive) or 0 if none for a lunar year."""
    try:
        return int(LunarYear.fromYear(year).getLeapMonth())
    except Exception as exc:  # noqa: BLE001
        raise CalendarError(f"Unable to determine leap month for year {year}: {exc}") from exc


def lunar_month_solar_date_range(year: int, month: int, leap: bool = False) -> dict[str, Any] | None:
    """Return inclusive Gregorian date range for a lunar year/month (deterministic).

    Returns ``None`` when the requested (leap) month does not exist in that lunar
    year instead of guessing dates.  Uses the pinned ``lunar_python`` month table.
    """
    if isinstance(year, bool) or not isinstance(year, int) or year <= 0:
        raise CalendarError(f"Invalid lunar year: {year!r}")
    if isinstance(month, bool) or not isinstance(month, int) or not 1 <= month <= 12:
        raise CalendarError(f"Invalid lunar month: {month!r}")
    if not isinstance(leap, bool):
        raise CalendarError(f"Invalid lunar leap flag: {leap!r}")
    try:
        months = LunarYear.fromYear(year).getMonths()
    except Exception as exc:  # noqa: BLE001
        raise CalendarError(f"Unable to determine lunar months for year {year}: {exc}") from exc
    matched = None
    for item in months or []:
        try:
            if int(item.getYear()) != year:
                continue
            signed = int(item.getMonth())
        except Exception:  # noqa: BLE001
            continue
        if abs(signed) == month and (signed < 0) == leap:
            matched = item
            break
    if matched is None:
        return None
    try:
        first_jd = int(matched.getFirstJulianDay())
        day_count = int(matched.getDayCount())
        start = Solar.fromJulianDay(first_jd)
        end = Solar.fromJulianDay(first_jd + day_count - 1)
        return {
            "start": f"{start.getYear():04d}-{start.getMonth():02d}-{start.getDay():02d}",
            "end": f"{end.getYear():04d}-{end.getMonth():02d}-{end.getDay():02d}",
            "day_count": day_count,
            "lunar_month": month,
            "leap": leap,
            "basis": "lunar_month",
        }
    except Exception as exc:  # noqa: BLE001
        raise CalendarError(
            f"Unable to derive Gregorian range for lunar {year}-{month:02d} leap={leap}: {exc}"
        ) from exc


def lunar_day_solar_date_range(
    year: int, month: int, day: int, leap: bool = False
) -> dict[str, Any] | None:
    """Return inclusive Gregorian date range for one lunar day (deterministic).

    A lunar day maps to one Gregorian date, so ``start == end`` and
    ``day_count == 1``. Returns ``None`` when the requested lunar date does not
    exist in that year (for example day 30 in a 29-day month) instead of guessing.
    """
    if isinstance(year, bool) or not isinstance(year, int) or year <= 0:
        raise CalendarError(f"Invalid lunar year: {year!r}")
    if isinstance(month, bool) or not isinstance(month, int) or not 1 <= month <= 12:
        raise CalendarError(f"Invalid lunar month: {month!r}")
    if isinstance(day, bool) or not isinstance(day, int) or not 1 <= day <= 30:
        raise CalendarError(f"Invalid lunar day: {day!r}")
    if not isinstance(leap, bool):
        raise CalendarError(f"Invalid lunar leap flag: {leap!r}")
    try:
        lunar = Lunar.fromYmd(year, -month if leap else month, day)
        solar = lunar.getSolar()
        iso = f"{solar.getYear():04d}-{solar.getMonth():02d}-{solar.getDay():02d}"
    except Exception:  # noqa: BLE001
        return None
    return {
        "start": iso,
        "end": iso,
        "day_count": 1,
        "lunar_month": month,
        "lunar_day": day,
        "leap": leap,
        "basis": "lunar_day",
    }


def prev_solar_term(year: int, month: int, day: int, hour: int = 12, minute: int = 0) -> dict[str, Any]:
    data = solar_to_lunar(year, month, day, hour, minute)
    return data["prev_solar_term"]


def lunar_day_ganzhi(year: int, month: int, day: int, leap: bool = False) -> str:
    try:
        lunar = Lunar.fromYmd(year, -month if leap else month, day)
        return lunar.getDayInGanZhi()
    except Exception as exc:  # noqa: BLE001
        raise CalendarError(f"Unable to compute day ganzhi for lunar {year}-{month:02d}-{day:02d}: {exc}") from exc


def lunar_month_stem(year_stem: str, month: int) -> str:
    """五虎遁月干：寅月干由年干起，順排至農曆月。"""
    if year_stem not in STEMS:
        raise CalendarError(f"Invalid year stem: {year_stem!r}")
    if not 1 <= month <= 12:
        raise CalendarError(f"Invalid month: {month}")
    start = {"甲": "丙", "己": "丙", "乙": "戊", "庚": "戊", "丙": "庚",
             "辛": "庚", "丁": "壬", "壬": "壬", "戊": "甲", "癸": "甲"}[year_stem]
    return STEMS[(STEMS.index(start) + (month - 1)) % 10]


def hour_ganzhi(day_stem: str, hour_branch: str) -> tuple[str, str]:
    """五鼠遁時干。"""
    if day_stem not in STEMS or hour_branch not in BRANCHES:
        raise CalendarError(f"Invalid day stem/hour branch: {day_stem}/{hour_branch}")
    start_branch = "子"
    start_stem = {"甲": "甲", "己": "甲", "乙": "丙", "庚": "丙", "丙": "戊",
                  "辛": "戊", "丁": "庚", "壬": "庚", "戊": "壬", "癸": "壬"}[day_stem]
    offset = (BRANCHES.index(hour_branch) - BRANCHES.index(start_branch)) % 12
    return STEMS[(STEMS.index(start_stem) + offset) % 10] + hour_branch, hour_branch
