"""convert_time: exact time-zone conversion in code, so the model never does time arithmetic itself.

Daylight-saving changes fall on different dates in different countries (e.g. the New York–Israel gap is usually
7 hours but sometimes 6), so the conversion is done per date with the IANA time-zone database.
"""
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

# Hebrew labels for the zones users ask about most; others are labelled by their city.
LABELS = {
    "America/New_York": "שעון ניו יורק",
    "Asia/Jerusalem": "שעון ישראל",
    "Europe/London": "שעון לונדון",
    "Europe/Paris": "שעון פריז",
    "Europe/Berlin": "שעון פרנקפורט",
    "Asia/Tokyo": "שעון טוקיו",
    "Asia/Hong_Kong": "שעון הונג קונג",
    "UTC": "UTC",
}
ALIASES = {"new_york": "America/New_York", "israel": "Asia/Jerusalem", "tel_aviv": "Asia/Jerusalem",
           "london": "Europe/London", "utc": "UTC"}

TOOL_SPEC = {
    "type": "function",
    "name": "convert_time",
    "description": (
        "Convert a clock time on a specific date between any two time zones, e.g. a stock exchange's open or close "
        "time to Israel time. ALWAYS use this for any time-zone conversion; never convert in your head. "
        "Call once per time to convert."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "date": {"type": "string", "description": "Date of the time in from_zone, YYYY-MM-DD."},
            "time": {"type": "string", "description": "24-hour time, HH:MM."},
            "from_zone": {"type": "string", "description": "IANA time zone of the exchange, e.g. America/New_York, "
                                                           "Europe/London, Europe/Berlin, Asia/Tokyo."},
            "to_zone": {"type": "string", "description": "IANA time zone to convert to; Asia/Jerusalem for Israel."},
        },
        "required": ["date", "time", "from_zone", "to_zone"],
        "additionalProperties": False,
    },
    "strict": True,
}


def _zone(name: str) -> ZoneInfo | None:
    name = ALIASES.get(name.strip().lower(), name.strip())
    if name not in available_timezones() and name != "UTC":
        return None
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        return None


def _label(zone: ZoneInfo) -> str:
    key = str(zone)
    return LABELS.get(key, f"שעון {key.split('/')[-1].replace('_', ' ')}")


def convert_time(date: str, time: str, from_zone: str, to_zone: str) -> dict:
    src, dst = _zone(from_zone), _zone(to_zone)
    if not src or not dst:
        return {"error": "Unknown time zone; use an IANA name such as Europe/London or Asia/Jerusalem."}
    try:
        local = datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M").replace(tzinfo=src)
    except ValueError:
        return {"error": "Use date YYYY-MM-DD and time HH:MM (24-hour)."}
    target = local.astimezone(dst)
    return {
        "from": f"{local:%H:%M} {_label(src)}, {local:%Y-%m-%d}",
        "to": f"{target:%H:%M} {_label(dst)}, {target:%Y-%m-%d}",
        "to_time": f"{target:%H:%M}",
        "to_date": f"{target:%Y-%m-%d}",
        "hours_difference": (target.utcoffset() - local.utcoffset()).total_seconds() / 3600,
    }
