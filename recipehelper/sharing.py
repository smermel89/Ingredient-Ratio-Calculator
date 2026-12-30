"""Plain-text versions of a recipe or a bake, for sending to someone."""
from . import logic, timing


def _rating(n):
    if not n:
        return ""
    whole = int(n)
    return "★" * whole + ("½" if n - whole >= 0.5 else "") + f" ({n:g} out of 5)"


def _links(links):
    return [l["url"] if not l.get("label") else f"{l['label']}: {l['url']}" for l in links or []]


def recipe_text(r, view):
    out = [r["name"], "=" * len(r["name"])]
    bits = [f"Makes {logic.fmt_amount(r['servings'])}"]
    if view.get("grams_total"):
        bits.append(f"{logic.fmt_amount(view['grams_total'])} g")
    if view.get("hydration") is not None:
        bits.append(f"{view['hydration']:.0f}% hydration")
    out += [" · ".join(bits), "", "Ingredients"]
    for ing, per in r["ingredients"].items():
        qty = logic.fmt_qty(per * r["servings"], r["meta"][ing]["unit"], ing)
        pct = view.get("pct", {}).get(ing)
        out.append(f"- {qty} {ing}" + (f" ({pct:.1f}%)" if pct is not None else ""))
    if r["steps"]:
        out += ["", "Timing"]
        for i, st in enumerate(r["steps"], 1):
            out.append(f"{i}. {st['name']} — {timing.format_duration(st['min'], st['max'])}"
                       + (f" ({st['note']})" if st["note"] else ""))
    if r["method"]:
        out += ["", "Method", r["method"].strip()]
    if r["links"]:
        out += ["", "Source"] + _links(r["links"])
    return "\n".join(out) + "\n"


def bake_text(r, a, rows, tv):
    out = [f"{r['name']} — baked {a['date']}", ""]
    if a.get("eaten_on"):
        out.append(f"Eaten: {a['eaten_on']}")
    if a.get("servings"):
        out.append(f"Made: {logic.fmt_amount(a['servings'])} serving{'s' if a['servings'] != 1 else ''}")
    if a.get("rating"):
        out.append(f"Rating: {_rating(a['rating'])}")
    if a.get("hydration") is not None:
        out.append(f"Hydration: {a['hydration']:.1f}%")
    out += ["", "What I used"]
    for row in rows:
        unit = a["units"].get(row["name"], "g")
        out.append(f"- {logic.fmt_amount(row['actual'])} {unit} {row['name']}")
    if tv:
        out += ["", "Timing"]
        for s in tv["rows"]:
            line = f"- {s['name']}"
            if s["start"]:
                line += f", started {timing.format_when(s['start'])}"
            if s["took"] is not None:
                line += f", took {timing.format_minutes(s['took'])}"
            if s["diff"]:
                line += f" ({s['diff']})"
            if s["note"]:
                line += f" — {s['note']}"
            out.append(line)
    if a.get("changes"):
        out += ["", "Changes from the recipe", a["changes"].strip()]
    if a.get("notes"):
        out += ["", "Notes", a["notes"].strip()]
    if a.get("links"):
        out += ["", "Links"] + _links(a["links"])
    return "\n".join(out) + "\n"
