"""Importing: pasted tables (Google Sheets, Excel, Numbers), CSV files and
JSON files. Nothing is written here: build_preview() works out what would
happen, the person confirms, then storage.Store.apply_import() runs it.

Two table shapes are understood:

* Bakes  - one row per bake: date mixed, date eaten, recipe, rating, servings,
           changes, notes, links, and one column per ingredient amount, with
           its unit in the header: "Flour (g)", "Milk (ml)". Columns named
           "planned: <ingredient>" hold planned amounts.
* Recipes - one row per ingredient: recipe, servings, ingredient, amount (for
           the whole batch) or per serving, unit, role, links, method, notes.

The exact format is in docs/IMPORT-FORMAT.md.
"""
import csv
import io
import json
import os
import re
import secrets
import time
from datetime import date, datetime, timedelta

from . import logic, timing, units

MAX_TEXT = 2 * 1024 * 1024
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")

BAKE_FIELDS = {
    "date": "Date mixed",
    "eaten": "Date eaten",
    "recipe": "Recipe",
    "rating": "Rating",
    "servings": "Servings made",
    "changes": "Changes from the recipe",
    "notes": "Notes",
    "link": "Link(s)",
    "ingredient": "Ingredient amount",
    "planned": "Planned amount",
    "ignore": "Ignore",
}
RECIPE_FIELDS = {
    "recipe": "Recipe",
    "servings": "Servings (batch)",
    "ingredient": "Ingredient",
    "amount": "Amount (whole batch)",
    "per_serving": "Amount per serving",
    "unit": "Unit",
    "role": "Role",
    "pf_h": "Starter hydration %",
    "made_from": "Made from recipe",
    "link": "Link(s)",
    "method": "Method",
    "notes": "Notes",
    "ignore": "Ignore",
}
BAKE_ALIASES = {
    "date": ["date", "date mixed", "date mix", "mixed", "mix date", "baked", "baked on", "bake date",
             "day", "when", "date baked"],
    "eaten": ["date eaten", "eaten", "eaten on", "eat date", "date ate"],
    "recipe": ["recipe", "recipe name", "bread", "name", "bake", "what", "pizza"],
    "rating": ["rating", "stars", "score", "rate", "rating 1 5", "rating out of 5", "rating 5"],
    "servings": ["servings", "servings made", "yield", "made", "loaves", "pieces", "qty made", "balls"],
    "changes": ["changes", "change", "changes from recipe", "changes from the recipe", "deviation",
                "deviations", "what i changed", "differences"],
    "notes": ["notes", "note", "comments", "comment", "remarks", "notes comments"],
    "link": ["link", "links", "url", "urls", "source", "recipe link", "website"],
}
IGNORED_BAKE_ALIASES = {
    "hydration": "calculated by the app",
    "hydration %": "calculated by the app",
    "hyd": "calculated by the app",
    "sum": "calculated by the app",
    "total": "calculated by the app",
    "total dough": "calculated by the app",
    "dough weight": "calculated by the app",
    "id": "not needed",
    "bake id": "not needed",
    "num": "not needed",
    "#": "not needed",
}
RECIPE_ALIASES = {
    "recipe": ["recipe", "recipe name", "bread", "name"],
    "servings": ["servings", "batch servings", "yield", "makes", "serves"],
    "unit": ["unit", "units", "uom"],
    "ingredient": ["ingredient", "ingredients", "item", "ingredient name"],
    "amount": ["amount", "total", "quantity", "qty", "batch amount", "weight", "grams", "amount batch"],
    "per_serving": ["per serving", "amount per serving", "per portion"],
    "role": ["role", "type", "kind"],
    "pf_h": ["starter hydration", "starter hydration %", "preferment hydration", "poolish hydration"],
    "made_from": ["made from", "made from recipe", "sub recipe", "uses recipe"],
    "link": ["link", "links", "url", "urls", "source", "website"],
    "method": ["method", "steps", "instructions", "directions"],
    "notes": ["notes", "note", "comments", "comment"],
}
ROLE_WORDS = {"flour": "flour", "liquid": "liquid", "water": "liquid", "starter": "preferment",
              "preferment": "preferment", "poolish": "preferment", "levain": "preferment",
              "sdd": "preferment", "discard": "preferment", "other": "other", "auto": "",
              "automatic": "", "": ""}
SUMMARY_RE = re.compile(r"^(grand total|total|totals|sum|average|avg|mean|median|count)\b")
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


# --------------------------------------------------------------- value parsing

def normalize_header(h):
    h = (h or "").replace(" ", " ").lower()
    h = re.sub(r"[^a-z0-9%#]+", " ", h)
    return re.sub(r"\s+", " ", h).strip()


def clean_name(h):
    """Header -> ingredient name: one line, without a trailing '(g)' unit."""
    h = re.sub(r"\s+", " ", (h or "").replace(" ", " ")).strip()
    h = re.sub(r"\s*\((g|kg|grams?|ml|l|oz|lb|%|tsp|tbsp|cups?)\)\s*$", "", h, flags=re.I)
    return h.strip()


def parse_duration(s):
    """'8:34:29' -> seconds; '34:29' -> seconds (minutes:seconds)."""
    m = re.fullmatch(r"\s*(\d+):(\d{2})(?::(\d{2}))?\s*", s or "")
    if not m:
        raise ValueError(f"“{s}” isn't a duration")
    a, b, c = m.groups()
    if c is None:
        return int(a) * 60 + int(b)
    return int(a) * 3600 + int(b) * 60 + int(c)


def parse_number(s, decimal_comma=False):
    """Numbers as people type them in spreadsheets: '1,234.5', '1.234,5',
    '$12', '75%', ' 980 g'. Blank -> None. Raises ValueError otherwise."""
    s = (s or "").replace(" ", " ").replace(" ", " ").strip()
    if s == "":
        return None
    if re.fullmatch(r"-?\d+:\d{2}(:\d{2})?", s):
        raise ValueError(f"“{s}” looks like a time, not an amount")
    neg = s.startswith("(") and s.endswith(")")
    if neg:
        s = s[1:-1]
    s = re.sub(r"(?i)[$€£¥₹]|\b(usd|eur|gbp|cad|aud)\b", "", s).strip()
    s = re.sub(r"(?i)\s*(g|kg|grams?|ml|oz|lb)$", "", s).strip()
    s = s.rstrip("%").strip()
    s = s.replace(" ", "").replace("'", "")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        if not decimal_comma and re.fullmatch(r"-?\d{1,3}(,\d{3})+", s):
            s = s.replace(",", "")
        else:
            s = s.replace(",", ".")
    try:
        v = float(s)
    except ValueError:
        raise ValueError(f"“{s}” isn't a number") from None
    if v != v or v in (float("inf"), float("-inf")):
        raise ValueError(f"“{s}” isn't a number")
    return -v if neg else v


def parse_rating(s):
    """'4', '4.5', '4½', '★★★★', '4/5' -> 4 or 4.5. Half stars are allowed (v2.2.0)."""
    s = (s or "").strip()
    if not s or s in ("-", "–"):
        return None
    half = 0.0
    if s.endswith("½") or s.endswith("1/2"):
        half = 0.5
        s = s[:-1].strip() if s.endswith("½") else s[:-3].strip()
    if "★" in s or "*" in s:
        n = float(s.count("★") + s.count("*"))
    else:
        m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*(?:/\s*5|stars?|out of 5)?", s, flags=re.I)
        if not m:
            raise ValueError(f"rating “{s}” should be from 1 to 5, in steps of a half (like 4.5)")
        n = float(m.group(1).replace(",", "."))
    n += half
    if n * 2 != int(n * 2):
        raise ValueError(f"rating “{s}” should be a whole or half number (like 4 or 4.5)")
    if not 1 <= n <= 5:
        raise ValueError(f"rating “{s}” should be from 1 to 5")
    return int(n) if n == int(n) else n


def parse_date(s, us=True):
    """Common spreadsheet date formats -> date. Raises ValueError."""
    raw = s
    s = (s or "").strip()
    if not s:
        raise ValueError("the date is missing")
    s = re.sub(r"[T ]\d{1,2}:\d{2}(:\d{2})?(\.\d+)?\s*(am|pm)?([+-]\d{2}:?\d{2}|Z)?$", "", s, flags=re.I)
    s = re.sub(r"^(mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+", "", s, flags=re.I).strip()
    try:
        if re.fullmatch(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}", s):
            y, m, d = map(int, re.split(r"[-/.]", s))
            return date(y, m, d)
        m = re.fullmatch(r"(\d{1,2})([/.-])(\d{1,2})\2(\d{2}|\d{4})", s)
        if m:
            a, sep, b, y = int(m.group(1)), m.group(2), int(m.group(3)), int(m.group(4))
            if y < 100:
                y += 2000
            day_first = (sep == ".") or not us
            if a > 12:
                day_first = True
            elif b > 12:
                day_first = False
            return date(y, b, a) if day_first else date(y, a, b)
        if re.fullmatch(r"\d{5}(\.\d+)?", s):
            n = float(s)
            if 20000 <= n <= 80000:  # spreadsheet serial day number
                return date(1899, 12, 30) + timedelta(days=int(n))
        t = re.sub(r"[,]", " ", s.lower())
        t = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", t)
        parts = [p for p in re.split(r"[\s\-/]+", t) if p]
        if len(parts) == 3:
            mon = [p for p in parts if p[:3] in MONTHS and not p.isdigit()]
            nums = [p for p in parts if p.isdigit()]
            if len(mon) == 1 and len(nums) == 2:
                month = MONTHS[mon[0][:3]]
                yi = [n for n in nums if len(n) == 4]
                year = int(yi[0]) if yi else int(nums[1]) + 2000
                day = int([n for n in nums if n != (yi[0] if yi else nums[1])][0]) if yi else int(nums[0])
                return date(year, month, day)
    except ValueError:
        pass
    raise ValueError(f"couldn't read the date “{raw}”")


def parse_date_parts(s, us=True):
    """Like parse_date, but a date with no year ('1/2', 'Nov 5') comes back as
    (None, month, day). Full dates come back as (date, None, None)."""
    t = (s or "").strip()
    m = re.fullmatch(r"(\d{1,2})([/.-])(\d{1,2})", t)
    if m:
        a, sep, b = int(m.group(1)), m.group(2), int(m.group(3))
        day_first = (sep == ".") or not us
        if a > 12:
            day_first = True
        elif b > 12:
            day_first = False
        month, day = (b, a) if day_first else (a, b)
        if 1 <= month <= 12 and 1 <= day <= 31:
            return None, month, day
        raise ValueError(f"couldn't read the date “{s}”")
    words = [w for w in re.split(r"[\s,\-/]+", t.lower()) if w]
    if len(words) == 2 and sum(1 for w in words if w[:3] in MONTHS and not w.isdigit()) == 1:
        mon = next(w for w in words if w[:3] in MONTHS and not w.isdigit())
        num = next((w for w in words if re.fullmatch(r"\d{1,2}(st|nd|rd|th)?", w)), None)
        if num:
            return None, MONTHS[mon[:3]], int(re.sub(r"\D", "", num))
    return parse_date(s, us), None, None


def links_from(text):
    """URLs in a cell: separated by spaces, commas, '|' or new lines."""
    return [{"label": "", "url": u} for u in re.findall(r"https?://[^\s,|<>\"']+", text or "")]


# ---------------------------------------------------------------- table reader

def detect_delimiter(text):
    lines = [ln for ln in text.splitlines() if ln.strip()][:10]
    if not lines:
        return ","
    best, best_score = ",", -1
    for d in ("\t", ",", ";"):
        try:
            rows = list(csv.reader(io.StringIO("\n".join(lines)), delimiter=d))
        except csv.Error:
            continue
        counts = [len(r) for r in rows if any(c.strip() for c in r)]
        if not counts or max(counts) < 2:
            continue
        mode = max(set(counts), key=counts.count)
        score = counts.count(mode) * 10 + mode + (5 if d == "\t" else 0)
        if score > best_score:
            best, best_score = d, score
    return best


def read_table(text, delimiter=None):
    """-> (delimiter, headers, [(line_number, cells)]). Blank rows dropped."""
    text = text.lstrip("﻿")
    d = delimiter or detect_delimiter(text)
    reader = csv.reader(io.StringIO(text), delimiter=d)
    headers, rows = None, []
    for cells in reader:
        line = reader.line_num
        if not any((c or "").strip() for c in cells):
            continue
        if headers is None:
            headers = [re.sub(r"\s+", " ", c).strip() for c in cells]
            continue
        rows.append((line, [c.strip() for c in cells]))
    return d, headers or [], rows


def is_summary_row(cells):
    first = [c for c in cells if c.strip()][:2]
    return any(SUMMARY_RE.match(normalize_header(c)) for c in first)


def _match(header, aliases):
    n = normalize_header(header)
    for field, names in aliases.items():
        if n in names:
            return field
    return None


def _looks_numeric(values, decimal_comma):
    vals = [v for v in values if v.strip()]
    if not vals:
        return False
    ok = 0
    for v in vals:
        try:
            parse_number(v, decimal_comma)
            ok += 1
        except ValueError:
            pass
    return ok >= max(1, len(vals) // 2)


def transposed_log(headers, rows):
    """A log laid out with ingredients across the top and one bake per row:

        Ingredient | Sourdough discard | Flour | ...
        Amount (g) | 224               | 113   | ...     <- the recipe itself
        9/4        | 283               | 142.8 | ...     <- one bake

    -> (headers, rows, base, units) turned into an ordinary bakes table, or None."""
    if len(headers) < 3 or normalize_header(headers[0]) != "ingredient" or not rows:
        return None
    first = rows[0][1]
    label = normalize_header(first[0]) if first else ""
    if not label.startswith("amount"):
        return None
    m = re.search(r"\(([^)]+)\)", first[0])
    unit = (m.group(1).strip() if m else "g") or "g"
    names = [re.sub(r"\s+", " ", h).strip() for h in headers[1:]]
    new_headers = ["date mixed"] + [f"{n} ({unit})" if n else "" for n in names]
    base, units_ = {}, {}
    for n, v in zip(names, first[1:]):
        try:
            x = parse_number(v)
        except ValueError:
            x = None
        if n and x:
            base[n] = x
            units_[n] = unit
    return new_headers, rows[1:], base, units_


def guess_kind(headers):
    fields = {_match(h, RECIPE_ALIASES) for h in headers}
    if "ingredient" in fields and ({"amount", "per_serving"} & fields):
        return "recipes"
    return "bakes"


def default_mapping(kind, headers, rows, decimal_comma):
    mapping, notes = [], []
    used = set()
    for i, h in enumerate(headers):
        col = [cells[i] if i < len(cells) else "" for _, cells in rows]
        norm = normalize_header(h)
        if not norm:
            mapping.append("ignore")
            notes.append("empty header")
            continue
        if kind == "recipes":
            f = _match(h, RECIPE_ALIASES)
            if f is None and normalize_header(h).startswith("starter hydration"):
                f = "pf_h"
            if f and f not in used:
                mapping.append(f)
                used.add(f)
                notes.append("")
            else:
                mapping.append("ignore")
                notes.append("not recognised" if not f else "already used by another column")
            continue
        if norm.startswith("planned"):
            mapping.append("planned")
            notes.append("")
            continue
        if norm in IGNORED_BAKE_ALIASES:
            mapping.append("ignore")
            notes.append(IGNORED_BAKE_ALIASES[norm])
            continue
        if re.fullmatch(r"\d+(\.\d+)?\s*g?", norm):
            mapping.append("ignore")
            notes.append("looks like a calculated column")
            continue
        f = _match(h, BAKE_ALIASES)
        if f and f not in used:
            mapping.append(f)
            used.add(f)
            notes.append("")
        elif _looks_numeric(col, decimal_comma):
            mapping.append("ingredient")
            notes.append("")
        else:
            mapping.append("ignore")
            notes.append("not recognised")
    return mapping, notes


def ingredient_from_header(h):
    """'Bread flour (g)' -> ('Bread flour', 'g'); 'planned: Water (ml)' ->
    ('Water', 'ml'); 'SDD' -> ('SDD', '')."""
    name = re.sub(r"\s+", " ", (h or "").replace("\u00a0", " ")).strip()
    if normalize_header(name).startswith("planned"):
        name = re.sub(r"(?i)^planned\s*[:\-]?\s*", "", name).strip()
    unit, rest = units.split_unit(name)
    if unit:
        return rest, unit
    m = re.match(r"^(.*?)\s*\((%)\)$", name)
    return (m.group(1).strip(), "") if m else (name, "")


# ------------------------------------------------------------------- previews

def new_job(cfg, kind, source, text=None, data=None, us_dates=True):
    os.makedirs(cfg.import_dir, exist_ok=True)
    _cleanup(cfg)
    token = secrets.token_urlsafe(18)
    job = {"token": token, "kind": kind, "source": source, "created": time.time(),
           "text": text, "data": data, "mapping": None, "mode": "skip",
           "default_recipe": "", "us_dates": us_dates, "start_year": None, "force_lines": []}
    save_job(cfg, job)
    return job


def _job_path(cfg, token):
    if not TOKEN_RE.match(token or ""):
        raise KeyError(token)
    return os.path.join(cfg.import_dir, token + ".json")


def save_job(cfg, job):
    path = _job_path(cfg, job["token"])
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(job, f)
    os.replace(tmp, path)


def load_job(cfg, token):
    try:
        with open(_job_path(cfg, token), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        raise KeyError(token) from None


def drop_job(cfg, token):
    try:
        os.remove(_job_path(cfg, token))
    except (OSError, KeyError):
        pass


def _cleanup(cfg, max_age=86400):
    """Remove unfinished import previews older than a day (temporary files,
    not backups)."""
    try:
        for n in os.listdir(cfg.import_dir):
            p = os.path.join(cfg.import_dir, n)
            if n.endswith(".json") and time.time() - os.path.getmtime(p) > max_age:
                os.remove(p)
    except OSError:
        pass


def build_preview(store, job):
    if job["kind"] == "json":
        return _preview_json(store, job)
    d, headers, rows = read_table(job["text"] or "")
    decimal_comma = d == ";"
    flipped = transposed_log(headers, rows) if job["kind"] != "recipes" else None
    if flipped:
        headers, rows, base, base_units = flipped
        job = dict(job, kind="bakes", base=base, base_units=base_units)
    kind = job["kind"] if job["kind"] in ("bakes", "recipes") else guess_kind(headers)
    fields = RECIPE_FIELDS if kind == "recipes" else BAKE_FIELDS
    auto_map, notes = default_mapping(kind, headers, rows, decimal_comma)
    mapping = job.get("mapping") or auto_map
    if len(mapping) != len(headers):
        mapping = auto_map
    mapping = [m if m in fields else "ignore" for m in mapping]
    columns = [{"index": i, "header": h, "field": mapping[i], "auto": auto_map[i],
                "note": notes[i] if mapping[i] == auto_map[i] else "changed by you"}
               for i, h in enumerate(headers)]
    pv = {"kind": kind, "delimiter": {"\t": "tab", ",": "comma", ";": "semicolon"}[d],
          "columns": columns, "fields": fields, "rows": [], "errors": [],
          "unknown": [c["header"] for c in columns if c["note"] == "not recognised"],
          "mode": job.get("mode", "skip"), "actions": [], "transposed": bool(flipped)}
    if not headers:
        pv["errors"].append("No header row found. Paste the table including its first row of column names.")
        return _finish(pv)
    if kind == "recipes":
        _preview_recipe_rows(store, job, pv, rows, mapping, decimal_comma)
    else:
        _preview_bake_rows(store, job, pv, headers, rows, mapping, decimal_comma)
    return _finish(pv)


def _finish(pv):
    counts = {"add": 0, "update": 0, "skip": 0, "error": 0}
    for r in pv["rows"]:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    pv["counts"] = counts
    pv["can_import"] = not pv["errors"] and (counts["add"] + counts["update"]) > 0
    return pv


def _cell(cells, i):
    return cells[i] if i is not None and i < len(cells) else ""


def _preview_bake_rows(store, job, pv, headers, rows, mapping, decimal_comma):
    col = {f: mapping.index(f) if f in mapping else None
           for f in ("date", "eaten", "recipe", "rating", "servings", "notes", "changes", "link")}
    ing_cols = [(i,) + ingredient_from_header(headers[i]) for i, m in enumerate(mapping) if m == "ingredient"]
    plan_cols = [(i,) + ingredient_from_header(headers[i]) for i, m in enumerate(mapping) if m == "planned"]
    pv["key_desc"] = "same recipe, date and amounts"
    pv["new_recipes"] = []
    if col["date"] is None and col["eaten"] is None:
        pv["errors"].append("No column is set as Date mixed. Pick one in the column list.")
    if col["recipe"] is None and not job.get("default_recipe"):
        pv["errors"].append("No column is set as Recipe. Pick one, or choose a recipe for every row.")
    if pv["errors"]:
        return
    us = job.get("us_dates", True)
    recipes = {}
    for name in store.recipe_names():
        r = store.recipe_by_name(name)
        recipes[name.strip().lower()] = r
    existing = store.bake_keys()
    seen = {}
    mode = job.get("mode", "skip")
    force = set(job.get("force_lines") or [])
    start_year = job.get("start_year")
    year = start_year
    last_month = None
    yearless = False
    new_recipes = {}

    def resolve(raw):
        """-> (date or None, note) using the running year for dates with no year."""
        nonlocal year, last_month, yearless
        d, month, day = parse_date_parts(raw, us)
        if d is not None:
            year, last_month = d.year, d.month
            return d, ""
        yearless = True
        if year is None:
            return None, "no year"
        if last_month is not None and month < last_month:
            year += 1
        last_month = month
        return date(year, month, day), f"No year in the source; assumed {year}."

    for line, cells in rows:
        row = {"line": line, "status": "add", "reason": "", "summary": "", "key": "", "dup": False}
        pv["rows"].append(row)
        if is_summary_row(cells):
            row.update(status="skip", reason="summary row (total / average)")
            continue
        raw_date = _cell(cells, col["date"])
        raw_eaten = _cell(cells, col["eaten"])
        rname = (_cell(cells, col["recipe"]) or job.get("default_recipe", "")).strip()
        if not raw_date and not raw_eaten and not _cell(cells, col["recipe"]):
            row.update(status="skip", reason="no date — add one and import again" if job.get("base")
                       else "no date and no recipe")
            continue
        errs, notes, review = [], [], []
        d = eaten = None
        try:
            if raw_date:
                d, note = resolve(raw_date)
                if note:
                    notes.append(note)
            if raw_eaten:
                saved = (year, last_month)
                e, _ = resolve(raw_eaten)
                year, last_month = saved
                if e is not None and d is not None and e < d and e.year == d.year and e.month < d.month:
                    e = e.replace(year=e.year + 1)
                eaten = e
            if d is None and eaten is not None:
                d = eaten
                review.append("no mix date: used the date eaten")
        except ValueError as e:
            errs.append(str(e))
        if (raw_date or raw_eaten) and d is None and not errs:
            errs.append("this date has no year — enter the year of the first row above")
        if not rname:
            errs.append("no recipe")
        recipe = recipes.get(rname.lower())
        canon = {k.lower(): k for k in (recipe["ingredients"] if recipe else
                                        new_recipes.get(rname.lower(), {}).get("ingredients", {}))}
        amounts, planned, units_ = {}, {}, {}
        for target, cols in ((amounts, ing_cols), (planned, plan_cols)):
            for i, name, unit in cols:
                try:
                    v = parse_number(_cell(cells, i), decimal_comma)
                except ValueError as e:
                    errs.append(f"{name}: {e}")
                    continue
                if v is None or v == 0:
                    continue
                if v < 0:
                    errs.append(f"{name}: can't be negative")
                    continue
                key = canon.get(name.lower(), name)
                target[key] = v
                if unit:
                    units_[key] = unit
        rating = servings = None
        try:
            rating = parse_rating(_cell(cells, col["rating"]))
        except ValueError as e:
            errs.append(str(e))
        try:
            servings = parse_number(_cell(cells, col["servings"]), decimal_comma)
            if servings is not None and servings < 0:
                errs.append("servings can't be negative")
        except ValueError as e:
            errs.append(f"servings: {e}")
        if errs:
            row.update(status="error", reason="; ".join(errs))
            continue
        if not amounts:
            review.append("no amounts recorded")
        if recipe is None:
            k = rname.lower()
            if k not in new_recipes:
                serv = servings or 1.0
                new_recipes[k] = {
                    "name": rname, "servings": serv, "unit": "g", "notes": "",
                    "ingredients": {n: v / serv for n, v in amounts.items()},
                    "meta": {n: {"unit": u} for n, u in units_.items()},
                    "needs_review": True,
                    "review_note": (f"Created from the import of a bake on {d.isoformat()} "
                                    f"(line {line}). Check the servings and amounts, and add "
                                    "the method and links."),
                    "from_bake": True,
                }
                if job.get("base"):
                    new_recipes[k].update(
                        servings=1.0, ingredients=dict(job["base"]),
                        meta={n: {"unit": u} for n, u in job["base_units"].items()},
                        review_note="Created from the “Amount” row of an imported log (one serving = "
                                    "that batch). Check the name, add the method and links.")
                pv["new_recipes"].append(rname)
                pv["actions"].append({"op": "add", "type": "recipe", "data": new_recipes[k]})
                pv["rows"].insert(len(pv["rows"]) - 1, {
                    "line": line, "status": "add", "reason": "not in your recipes yet — created, marked "
                    "“needs attention” so you can finish it later", "summary": f"New recipe: {rname}",
                    "key": "", "dup": False})
            canon_name = new_recipes[k]["name"]
        else:
            canon_name = recipe["name"]
        data = {"recipe": canon_name, "date": d.isoformat(), "amounts": amounts, "units": units_,
                "servings": servings, "rating": rating, "notes": _cell(cells, col["notes"]),
                "changes": _cell(cells, col["changes"]), "eaten_on": eaten.isoformat() if eaten else None,
                "links": links_from(_cell(cells, col["link"])),
                "needs_review": bool(review), "review_note": " ".join(notes + [r.capitalize() + "." for r in review])}
        if planned:
            data["planned"] = planned
        key = logic.bake_key(canon_name, data["date"], amounts)
        row["key"] = logic.describe_bake_key(key)
        row["summary"] = f"{canon_name} · {data['date']}" + (f" · {rating}★" if rating else "")
        if review:
            row["reason"] = "imported with “needs attention”: " + "; ".join(review)
        elif notes:
            row["reason"] = notes[0]
        dup_id = existing.get(key)
        dup_line = seen.get(key)
        seen.setdefault(key, line)
        if (dup_line is not None or dup_id is not None) and mode != "add" and line not in force:
            if dup_id is not None and mode == "update":
                row.update(status="update", reason="will update the matching bake")
                pv["actions"].append({"op": "update", "type": "bake", "target_id": dup_id, "data": data})
                continue
            row.update(status="skip", dup=True,
                       reason=(f"same as line {dup_line} of this import" if dup_line is not None
                               else "already in your bake log") + " — tick if you really made it twice")
            continue
        if line in force:
            row["reason"] = "you confirmed this is a separate bake"
        pv["actions"].append({"op": "add", "type": "bake", "data": data})
    pv["needs_year"] = yearless and start_year is None
    if pv["needs_year"]:
        pv["errors"].append("Some dates have no year. Enter the year of the first row, and the app "
                            "moves to the next year whenever the month goes backwards.")


def _preview_recipe_rows(store, job, pv, rows, mapping, decimal_comma):
    col = {f: mapping.index(f) if f in mapping else None for f in RECIPE_FIELDS}
    pv["key_desc"] = "same recipe name (capitals ignored)"
    if col["recipe"] is None:
        pv["errors"].append("No column is set as Recipe.")
    if col["ingredient"] is None:
        pv["errors"].append("No column is set as Ingredient.")
    if col["amount"] is None and col["per_serving"] is None:
        pv["errors"].append("No column is set as Amount (whole batch) or Amount per serving.")
    if pv["errors"]:
        return
    groups, order, errors_by_line = {}, [], {}
    current = None
    for line, cells in rows:
        if is_summary_row(cells):
            pv["rows"].append({"line": line, "status": "skip", "reason": "summary row (total / average)",
                               "summary": "", "key": "", "dup": False})
            continue
        name = _cell(cells, col["recipe"]) or (current or "")
        if not name:
            errors_by_line[line] = "no recipe name"
            continue
        current = name
        k = name.strip().lower()
        if k not in groups:
            groups[k] = {"name": name.strip(), "lines": [], "servings": None, "notes": "",
                         "method": "", "links": [], "items": [], "errors": []}
            order.append(k)
        g = groups[k]
        g["lines"].append(line)
        try:
            sv = parse_number(_cell(cells, col["servings"]), decimal_comma)
            if sv is not None:
                if sv <= 0:
                    g["errors"].append(f"line {line}: servings must be more than 0")
                elif g["servings"] is None:
                    g["servings"] = sv
        except ValueError as e:
            g["errors"].append(f"line {line}: servings: {e}")
        g["notes"] = g["notes"] or _cell(cells, col["notes"])
        g["method"] = g["method"] or _cell(cells, col["method"])
        g["links"] += links_from(_cell(cells, col["link"]))
        ing = _cell(cells, col["ingredient"])
        try:
            amt = parse_number(_cell(cells, col["amount"]), decimal_comma)
            per = parse_number(_cell(cells, col["per_serving"]), decimal_comma)
            pf_h = parse_number(_cell(cells, col["pf_h"]), decimal_comma)
        except ValueError as e:
            g["errors"].append(f"line {line}: {e}")
            continue
        if not ing:
            if amt is not None or per is not None:
                g["errors"].append(f"line {line}: amount without an ingredient name")
            continue
        if amt is None and per is None:
            g["errors"].append(f"line {line}: {ing} has no amount")
            continue
        if (amt is not None and amt < 0) or (per is not None and per < 0):
            g["errors"].append(f"line {line}: {ing} can't be negative")
            continue
        unit = units.normalize_unit(_cell(cells, col["unit"]))
        if not unit:
            unit, ing2 = units.split_unit(ing)
            ing = ing2 if unit else ing
        role = ROLE_WORDS.get(normalize_header(_cell(cells, col["role"])), "")
        g["items"].append((line, ing.strip(), amt, per, unit or units.guess_count_unit(ing) or "g",
                           role, pf_h, _cell(cells, col["made_from"])))
    for line, msg in errors_by_line.items():
        pv["rows"].append({"line": line, "status": "error", "reason": msg, "summary": "", "key": "",
                           "dup": False})
    index = store.recipe_index()
    mode = job.get("mode", "skip")
    for k in order:
        g = groups[k]
        first = g["lines"][0]
        row = {"line": first, "status": "add", "reason": "", "key": g["name"].lower(), "dup": False,
               "summary": f"{g['name']} · {len(g['items'])} ingredient(s)"}
        pv["rows"].append(row)
        errs = list(g["errors"])
        if g["servings"] is None:
            errs.append(f"line {first}: servings missing for {g['name']}")
        ingredients, meta = {}, {}
        for line, ing, amt, per, unit, role, pf_h, made_from in g["items"]:
            if ing.lower() in {x.lower() for x in ingredients}:
                errs.append(f"line {line}: {ing} is listed twice")
                continue
            if g["servings"]:
                ingredients[ing] = amt / g["servings"] if amt is not None else per
                sub = index.get(made_from.strip().lower()) if made_from else None
                meta[ing] = {"unit": unit, "role": role, "pf_h": pf_h, "sub": sub}
        if errs:
            row.update(status="error", reason="; ".join(errs))
            continue
        data = {"name": g["name"], "servings": g["servings"], "unit": "g", "notes": g["notes"],
                "method": g["method"], "links": g["links"], "ingredients": ingredients, "meta": meta}
        if k in index:
            if mode == "skip":
                row.update(status="skip", reason="you already have this recipe")
                continue
            if mode == "update":
                row.update(status="update", reason="will replace its servings and ingredients")
                pv["actions"].append({"op": "update", "type": "recipe", "data": data})
                continue
            row["reason"] = "duplicate name, added as a copy"
        pv["actions"].append({"op": "add", "type": "recipe", "data": data})
    pv["rows"].sort(key=lambda r: r["line"])


# ------------------------------------------------------------------------ JSON

def parse_json_text(text):
    """-> (format description, [recipe dicts]). Raises ValueError."""
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ValueError(f"That isn't valid JSON ({e}).") from None
    if isinstance(data, dict) and isinstance(data.get("recipes"), list):
        ver = data.get("schema_version")
        if not isinstance(ver, int) or ver > 4:
            raise ValueError(f"Unknown export version {ver!r}; this app reads versions 1–4.")
        recipes = []
        for r in data["recipes"]:
            if not isinstance(r, dict):
                raise ValueError("A recipe entry isn't an object.")
            ings = r.get("ingredients") or []
            if isinstance(ings, dict):
                ings = [{"name": k, "per_serving": v} for k, v in ings.items()]
            recipes.append({
                "name": r.get("name"), "servings": r.get("servings"),
                "unit": r.get("unit") or "g", "notes": r.get("notes") or "",
                "method": r.get("method") or "", "links": r.get("links") or [],
                "needs_review": bool(r.get("needs_review")), "review_note": r.get("review_note") or "",
                "ingredients": [(i.get("name"), i.get("per_serving"),
                                 {"unit": i.get("unit"), "role": i.get("role") or "",
                                  "pf_h": i.get("preferment_hydration"), "made_from": i.get("made_from")})
                                for i in ings if isinstance(i, dict)],
                "bakes": r.get("bakes") or r.get("attempts") or [],
                "steps": r.get("steps") or [],
            })
        return f"Recipe Helper export (schema {ver})", recipes
    if isinstance(data, dict) and data and all(
            isinstance(v, dict) and "ingredients" in v for v in data.values()):
        recipes = []
        for name, r in data.items():
            ings = r.get("ingredients") or {}
            items = []
            for k, v in (ings.items() if isinstance(ings, dict) else []):
                u, clean = units.split_unit(k) if isinstance(k, str) else ("", k)
                items.append((clean if u else k, v,
                              {"unit": u or units.guess_count_unit(k) or "g", "old_name": k}))
            recipes.append({
                "name": name, "servings": r.get("servings"), "unit": "g", "notes": "",
                "method": "", "links": [], "needs_review": False, "review_note": "",
                "ingredients": items, "bakes": r.get("attempts") or [], "steps": [],
            })
        return "original script’s recipes.json", recipes
    raise ValueError("This JSON isn't a Recipe Helper file (no recipes found).")


def _num(v, what, errs, allow_none=True, positive=False):
    if v is None or v == "":
        if not allow_none:
            errs.append(f"{what} is missing")
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        errs.append(f"{what} isn't a number")
        return None
    try:
        x = float(v) if not isinstance(v, str) else parse_number(v)
    except ValueError:
        errs.append(f"{what} isn't a number")
        return None
    if x is None:
        return None
    if x < 0 or (positive and x <= 0):
        errs.append(f"{what} must be {'more than 0' if positive else 'at least 0'}")
        return None
    return x


def _json_minutes(v, what, errs):
    """A number of minutes, or text such as '1h30'. None if blank."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        errs.append(f"{what} isn't a time")
        return None
    if isinstance(v, (int, float)):
        if v < 0:
            errs.append(f"{what} can't be negative")
            return None
        return v
    try:
        return timing.parse_duration(str(v))[0]
    except ValueError as e:
        errs.append(f"{what}: {e}")
        return None


def json_recipe_steps(raw, errs):
    """JSON steps of a recipe -> [{'name', 'min', 'max', 'note'}]. Also accepts
    {'name', 'duration': '12-36 h'} when written by hand."""
    out = []
    for i, st in enumerate(raw or [], 1):
        if not isinstance(st, dict) or not str(st.get("name") or "").strip():
            errs.append(f"step {i} has no name")
            continue
        name = str(st["name"]).strip()
        lo = hi = None
        if st.get("duration") not in (None, ""):
            try:
                lo, hi = timing.parse_duration(str(st["duration"]))
            except ValueError as e:
                errs.append(f"step “{name}”: {e}")
                continue
        else:
            lo = _json_minutes(st.get("min_minutes"), f"step “{name}” time", errs)
            hi = _json_minutes(st.get("max_minutes"), f"step “{name}” longest time", errs)
        if lo is None:
            errs.append(f"step “{name}” has no time")
            continue
        if hi is not None and hi <= lo:
            hi = None
        out.append({"name": name[:120], "min": lo, "max": hi, "note": str(st.get("note") or "")})
    return out


def json_bake_steps(raw, errs):
    out = []
    for i, st in enumerate(raw or [], 1):
        if not isinstance(st, dict) or not str(st.get("name") or "").strip():
            errs.append(f"step {i} of the bake has no name")
            continue
        name = str(st["name"]).strip()
        started = None
        if st.get("started"):
            try:
                started = timing.when_text(timing.parse_when(str(st["started"])))
            except ValueError:
                errs.append(f"step “{name}”: the start time isn't a date and time")
                continue
        took = _json_minutes(st.get("took_minutes"), f"step “{name}” time taken", errs)
        lo = _json_minutes(st.get("planned_min_minutes"), f"step “{name}” planned time", errs)
        hi = _json_minutes(st.get("planned_max_minutes"), f"step “{name}” planned longest time", errs)
        if hi is not None and lo is not None and hi <= lo:
            hi = None
        out.append({"name": name[:120], "min": lo, "max": hi, "note": str(st.get("note") or ""),
                    "start": started, "took": took})
    return out


def _preview_json(store, job):
    pv = {"kind": "json", "columns": [], "fields": {}, "rows": [], "errors": [], "unknown": [],
          "mode": job.get("mode", "skip"), "actions": [], "delimiter": None,
          "key_desc": "recipes: same name · bakes: same recipe, date and amounts"}
    try:
        fmt, recipes = parse_json_text(job["data"] or "")
    except ValueError as e:
        pv["errors"].append(str(e))
        return _finish(pv)
    pv["format"] = fmt
    index = store.recipe_index()
    existing = store.bake_keys()
    mode = job.get("mode", "skip")
    seen = set()
    n = 0
    for r in recipes:
        n += 1
        errs = []
        name = (r["name"] or "").strip() if isinstance(r["name"], str) else ""
        if not name:
            errs.append("recipe has no name")
        servings = _num(r["servings"], "servings", errs, allow_none=False, positive=True)
        ingredients, meta, renames = {}, {}, {}
        for iname, val, m in r["ingredients"]:
            if not isinstance(iname, str) or not iname.strip():
                errs.append("an ingredient has no name")
                continue
            v = _num(val, iname, errs, allow_none=False)
            if v is not None:
                ingredients[iname] = v
                meta[iname] = {"unit": units.normalize_unit(m.get("unit")) or "g",
                               "role": m.get("role") or "", "pf_h": m.get("pf_h"),
                               "sub": index.get((m.get("made_from") or "").strip().lower())}
                if m.get("old_name"):
                    renames[m["old_name"]] = iname
        row = {"line": f"recipe {n}", "status": "add", "reason": "", "key": name.lower(),
               "summary": f"Recipe: {name or '?'}"}
        pv["rows"].append(row)
        if errs:
            row.update(status="error", reason="; ".join(errs))
            continue
        steps = json_recipe_steps(r.get("steps"), errs)
        if errs:
            row.update(status="error", reason="; ".join(errs))
            continue
        data = {"name": name, "servings": servings, "unit": r["unit"], "notes": r["notes"],
                "ingredients": ingredients, "meta": meta, "method": r["method"], "steps": steps,
                "links": [l for l in r["links"] if isinstance(l, dict) and l.get("url")],
                "needs_review": r["needs_review"], "review_note": r["review_note"]}
        target_name = name
        if name.lower() in index:
            if mode == "skip":
                row.update(status="skip", reason="you already have this recipe (its bakes are still checked)")
            elif mode == "update":
                row.update(status="update", reason="will replace its servings and ingredients")
                pv["actions"].append({"op": "update", "type": "recipe", "data": data})
            else:
                row["reason"] = "duplicate name, added as a copy (its bakes go with the copy)"
                pv["actions"].append({"op": "add", "type": "recipe", "data": data})
                target_name = None  # bakes follow the copy
        else:
            pv["actions"].append({"op": "add", "type": "recipe", "data": data})
        for j, b in enumerate(r["bakes"], 1):
            brow = {"line": f"recipe {n}, bake {j}", "status": "add", "reason": "", "key": "",
                    "summary": ""}
            pv["rows"].append(brow)
            berrs = []
            if not isinstance(b, dict):
                brow.update(status="error", reason="bake entry isn't an object")
                continue
            try:
                d = parse_date(str(b.get("date", "")), us=job.get("us_dates", True)).isoformat()
            except ValueError as e:
                berrs.append(str(e))
                d = None
            amounts, units_ = {}, {}
            for k, v in (b.get("amounts") or {}).items():
                x = _num(v, k, berrs, allow_none=True)
                if x is not None:
                    amounts[renames.get(k, k)] = x
            for k, v in (b.get("units") or {}).items():
                units_[renames.get(k, k)] = v
            for old, new in renames.items():
                if new in amounts and new not in units_:
                    units_[new] = meta[new]["unit"]
            planned = {}
            for k, v in (b.get("planned") or {}).items():
                x = _num(v, f"planned {k}", berrs, allow_none=True)
                if x is not None:
                    planned[renames.get(k, k)] = x
            rating = None
            if b.get("rating") not in (None, ""):
                try:
                    rating = parse_rating(str(b.get("rating")))
                except ValueError as e:
                    berrs.append(str(e))
            bserv = _num(b.get("servings"), "servings", berrs)
            bsteps = json_bake_steps(b.get("steps"), berrs)
            if berrs:
                brow.update(status="error", reason="; ".join(berrs))
                continue
            eaten = None
            if b.get("eaten_on"):
                try:
                    eaten = parse_date(str(b["eaten_on"]), us=job.get("us_dates", True)).isoformat()
                except ValueError:
                    eaten = None
            bdata = {"recipe": name, "date": d, "amounts": amounts, "units": units_,
                     "servings": bserv, "rating": rating, "notes": str(b.get("notes") or ""),
                     "changes": str(b.get("changes") or ""), "eaten_on": eaten,
                     "links": [l for l in (b.get("links") or []) if isinstance(l, dict) and l.get("url")],
                     "needs_review": bool(b.get("needs_review")),
                     "review_note": str(b.get("review_note") or ""), "steps": bsteps}
            if planned:
                bdata["planned"] = planned
            if target_name is None:
                bdata["follow_copy"] = True
            key = logic.bake_key(name, d, amounts)
            brow["key"] = logic.describe_bake_key(key)
            brow["summary"] = f"{name} · {d}"
            if key in seen and mode != "add":
                brow.update(status="skip", reason="repeated in this file")
                continue
            seen.add(key)
            dup = existing.get(key)
            if dup is not None and target_name is not None:
                if mode == "skip":
                    brow.update(status="skip", reason="already in your bake log")
                    continue
                if mode == "update":
                    brow.update(status="update", reason="will update the matching bake")
                    pv["actions"].append({"op": "update", "type": "bake", "target_id": dup,
                                          "data": bdata})
                    continue
                brow["reason"] = "duplicate, added anyway"
            pv["actions"].append({"op": "add", "type": "bake", "data": bdata})
    pv["actions"].sort(key=lambda a: 0 if a["type"] == "recipe" else 1)
    return _finish(pv)


def decode_upload(raw):
    if len(raw) > MAX_TEXT:
        raise ValueError("That file is too big (over 2 MB).")
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("Couldn't read the file's text.")
