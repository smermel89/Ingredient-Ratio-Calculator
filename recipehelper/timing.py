"""Step-by-step timing (v2.2.0).

A recipe has an ordered list of steps. Each has a name, how long it takes (one
number of minutes, or a range such as "12-36 h" for a cold proof) and an
optional note. This module has no storage or web code:

* parse_duration / format_duration: "1h30", "12-36 h", "2 days" <-> minutes
* parse_steps_text: pasted lines such as "Autolyse - 30 min" -> steps
* schedule: clock times for every step, forwards from a start or backwards
  from the time you want to eat
* parse_when / format_when: the "YYYY-MM-DDTHH:MM" strings used for clock times
"""
import re
from datetime import datetime, timedelta

_UNIT_MIN = {
    "m": 1, "min": 1, "mins": 1, "minute": 1, "minutes": 1,
    "h": 60, "hr": 60, "hrs": 60, "hour": 60, "hours": 60,
    "d": 1440, "day": 1440, "days": 1440,
}
_UNIT_RE = r"(?:minutes?|mins?|m|hours?|hrs?|h|days?|d)"
_NUM = r"\d+(?:[.,]\d+)?"
# One quantity: "1h30", "1 h 30 min", "90", "1.5 hours", "2 d 12 h"
_QTY = re.compile(rf"^\s*(?:{_NUM}\s*(?:{_UNIT_RE})?\s*)+$", re.I)
_PART = re.compile(rf"({_NUM})\s*({_UNIT_RE})?(?![a-z])", re.I)
_RANGE_SPLIT = re.compile(r"\s*(?:–|—|-|\bto\b)\s*", re.I)

MAX_MINUTES = 60 * 24 * 60   # 60 days; a sanity limit


def _qty_minutes(text, default_unit_min=None):
    """'1h30' -> 90. A bare number uses default_unit_min (minutes if None).
    Returns (minutes, had_unit). Raises ValueError."""
    if not _QTY.match(text):
        raise ValueError(f"“{text.strip()}” isn't a time")
    parts = _PART.findall(text)
    if not parts:
        raise ValueError(f"“{text.strip()}” isn't a time")
    total, had_unit, last_mult = 0.0, False, None
    for n, u in parts:
        n = float(n.replace(",", "."))
        if u:
            mult = _UNIT_MIN[u.lower()]
            had_unit = True
        elif last_mult is not None and last_mult > 1:
            # "1h30": a bare number after a unit counts in the next smaller unit.
            mult = 60 if last_mult == 1440 else 1
        else:
            mult = default_unit_min or 1
        total += n * mult
        last_mult = mult
    return total, had_unit


def parse_duration(text):
    """'30' / '1h30' / '12-36 h' -> (min_minutes, max_minutes or None).
    A bare number is minutes. Raises ValueError with a message for the person."""
    s = (text or "").strip()
    if not s:
        raise ValueError("Enter how long it takes (e.g. 30 min, 1h30, 12-36 h).")
    pieces = [p for p in _RANGE_SPLIT.split(s) if p != ""]
    if len(pieces) == 1:
        lo, _ = _qty_minutes(pieces[0])
        hi = None
    elif len(pieces) == 2:
        lo0, lo_unit = None, False
        try:
            lo0, lo_unit = _qty_minutes(pieces[0])
        except ValueError:
            raise
        hi, hi_unit = _qty_minutes(pieces[1])
        lo = lo0
        if not lo_unit and hi_unit:
            # "12-36 h": the unit after the range applies to both ends.
            m = _PART.findall(pieces[1])
            unit = next((u for _, u in m if u), None)
            lo, _ = _qty_minutes(pieces[0], _UNIT_MIN[unit.lower()] if unit else None)
        if hi < lo:
            lo, hi = hi, lo
        if hi == lo:
            hi = None
    else:
        raise ValueError(f"“{s}” isn't a time or a range like 12-36 h.")
    if lo < 0 or (hi is not None and hi > MAX_MINUTES) or lo > MAX_MINUTES:
        raise ValueError("That's longer than 60 days.")
    return _clean(lo), (_clean(hi) if hi is not None else None)


def _clean(x):
    x = round(x, 2)
    return int(x) if float(x).is_integer() else x


def format_minutes(m):
    """90 -> '1 h 30 min'; 1440 -> '1 d'; 45 -> '45 min'."""
    if m is None:
        return ""
    m = round(float(m))
    if m <= 0:
        return "0 min"
    d, rest = divmod(m, 1440)
    h, mi = divmod(rest, 60)
    parts = []
    if d:
        parts.append(f"{d} d")
    if h:
        parts.append(f"{h} h")
    if mi:
        parts.append(f"{mi} min")
    return " ".join(parts)


def format_duration(lo, hi=None):
    """(720, 2160) -> '12–36 h'; (30, None) -> '30 min'."""
    if lo is None:
        return ""
    if hi is None or hi == lo:
        return format_minutes(lo)
    for size, label in ((1440, "d"), (60, "h")):
        if lo % size == 0 and hi % size == 0:
            return f"{_clean(lo / size)}–{_clean(hi / size)} {label}"
    return f"{format_minutes(lo)} – {format_minutes(hi)}"


def edit_text(lo, hi=None):
    """The text to put back into a form field."""
    if lo is None:
        return ""
    if hi is None or hi == lo:
        return format_minutes(lo)
    return format_duration(lo, hi)


# ------------------------------------------------------------ pasted step lists

_TRAILING = re.compile(
    rf"^(?P<name>.*?\S)[\s:,;–—-]+(?P<dur>{_NUM}\s*(?:{_UNIT_RE})?(?:\s*(?:–|—|-|to)\s*{_NUM}\s*(?:{_UNIT_RE})?)?"
    rf"(?:\s*{_NUM}(?:\s*{_UNIT_RE})?)*)\s*$", re.I)
_LEADING_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")


def parse_steps_text(text):
    """Pasted lines -> ([{'name', 'min', 'max', 'note'}], [problem strings]).

    Each line is "name <tab or | or – or -> time <tab or | or – or -> note", for
    example "Fold x4 | 30 min | every 30 min". A line that only ends in a time
    ("Autolyse 30 min") works too."""
    steps, problems = [], []
    for raw in (text or "").splitlines():
        line = _LEADING_BULLET.sub("", raw).strip()
        if not line:
            continue
        name = dur = note = None
        if "\t" in line or "|" in line:
            cells = [c.strip() for c in re.split(r"\t|\|", line)]
            cells += [""] * (3 - len(cells))
            name, dur, note = cells[0], cells[1], " ".join(c for c in cells[2:] if c)
        else:
            m = re.match(r"^(.*?)\s+[–—-]\s+(.*?)(?:\s+[–—-]\s+(.*))?$", line)
            if m and _try(m.group(2)):
                name, dur, note = m.group(1), m.group(2), m.group(3) or ""
            else:
                m = _TRAILING.match(line)
                if m and _try(m.group("dur")):
                    name, dur, note = m.group("name"), m.group("dur"), ""
        if not name or not dur:
            problems.append(f"“{line}” — put the time after the step name, like “Rest - 30 min”.")
            continue
        try:
            lo, hi = parse_duration(dur)
        except ValueError as e:
            problems.append(f"“{line}” — {e}")
            continue
        steps.append({"name": name.strip()[:120], "min": lo, "max": hi, "note": (note or "").strip()})
    return steps, problems


def _try(s):
    try:
        parse_duration(s)
        return True
    except ValueError:
        return False


# ----------------------------------------------------------------- clock times

WHEN_FORMATS = ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S")


def parse_when(s):
    """'2026-12-20T09:15' -> datetime (naive, the person's own clock). Raises ValueError."""
    s = (s or "").strip()
    for f in WHEN_FORMATS:
        try:
            return datetime.strptime(s, f)
        except ValueError:
            continue
    raise ValueError(f"“{s}” isn't a date and time.")


def when_text(dt):
    """datetime -> the value for <input type=datetime-local> and the database."""
    return dt.strftime("%Y-%m-%dT%H:%M") if dt else ""


def format_when(dt, ref=None):
    """'Sat 9:15 pm'; adds the date when it isn't the same day as ref."""
    if dt is None:
        return ""
    clock = dt.strftime("%I:%M %p").lstrip("0").lower()
    if ref is not None and dt.date() == ref.date():
        return clock
    return f"{dt.strftime('%a %b')} {dt.day}, {clock}"


# --------------------------------------------------------------------- schedule

def schedule(steps, anchor, mode="start", use="min"):
    """Work out when each step starts and ends.

    steps: [{'name', 'min', 'max', 'note'}] in order.
    anchor: a datetime. mode "start": the first step starts then. mode "end":
      the last step ends then (work backwards, "I want to eat at 7 pm").
    use: "min" uses each step's shortest time, "max" its longest (a step with no
      range has one time).

    Returns {'rows': [{'name', 'note', 'start', 'end', 'minutes', 'range'}],
    'start', 'end', 'total_min', 'total_max', 'minutes'}."""
    def mins(st):
        return st["max"] if use == "max" and st.get("max") else st["min"]

    total_min = sum(st["min"] for st in steps)
    total_max = sum((st.get("max") or st["min"]) for st in steps)
    rows = []
    if mode == "end":
        t = anchor
        for st in reversed(steps):
            m = mins(st)
            end = t
            t = t - timedelta(minutes=m)
            rows.append({"name": st["name"], "note": st.get("note", ""), "start": t, "end": end,
                         "minutes": m, "range": format_duration(st["min"], st.get("max"))})
        rows.reverse()
    else:
        t = anchor
        for st in steps:
            m = mins(st)
            start = t
            t = t + timedelta(minutes=m)
            rows.append({"name": st["name"], "note": st.get("note", ""), "start": start, "end": t,
                         "minutes": m, "range": format_duration(st["min"], st.get("max"))})
    return {"rows": rows,
            "start": rows[0]["start"] if rows else anchor,
            "end": rows[-1]["end"] if rows else anchor,
            "total_min": total_min, "total_max": total_max,
            "minutes": sum(r["minutes"] for r in rows)}
