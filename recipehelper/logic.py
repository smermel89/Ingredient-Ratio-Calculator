"""Baking calculations. Pure functions: no I/O, no database, no web.

Ported from releases 1-1/1-2. Since v2.1.0 (LOG Q4/Q5/Q16-Q18): hydration
uses all flours together, starters/poolish/discard count as their flour and
water, vital wheat gluten stays on top of the 100%, and SDD comes off the
flours and water in proportion. For a recipe with one flour and one water the
numbers are the same as before.
"""

from . import units

FLOUR_HINTS = ["flour"]
LIQUID_HINTS = ["water", "milk"]
INF = float("inf")

# Ingredient roles, for hydration and baker's percentages (LOG Q4/Q5/Q17/Q18).
FLOUR, LIQUID, PREFERMENT, OTHER = "flour", "liquid", "preferment", "other"
ROLES = {"": "Automatic", FLOUR: "Flour (part of the 100%)", LIQUID: "Liquid (counts for hydration)",
         PREFERMENT: "Starter / poolish / discard", OTHER: "Other (fat, salt, VWG, …)"}
LIQUID_WORDS = ["water", "milk", "beer", "whey"]
PREFERMENT_WORDS = ["sdd", "discard", "starter", "levain", "poolish", "biga", "preferment", "sponge"]
DEFAULT_PREFERMENT_HYDRATION = 100.0


def detect_ingredient(keys, hints):
    """First key whose lower-cased name contains any hint (original order)."""
    for k in keys:
        for h in hints:
            if h in k.lower():
                return k
    return None


def auto_role(name):
    """Role from the name: starters/poolish/discard, then flour, then water/milk.
    Vital wheat gluten, fats, eggs, salt etc. are 'other'."""
    n = (name or "").lower()
    if any(w in n.split() or w in n for w in PREFERMENT_WORDS):
        return PREFERMENT
    if "flour" in n and "cornflour" not in n.replace(" ", "") or n in ("semolina", "durum"):
        return FLOUR
    if any(w in n for w in LIQUID_WORDS):
        return LIQUID
    return OTHER


def info(name, meta=None):
    """{'role', 'unit', 'pf_h'} for an ingredient; meta overrides the defaults."""
    m = (meta or {}).get(name) or {}
    return {"role": m.get("role") or auto_role(name),
            "unit": units.normalize_unit(m.get("unit")) or "g",
            "pf_h": m.get("pf_h") if m.get("pf_h") is not None else DEFAULT_PREFERMENT_HYDRATION}


def breakdown(amounts, meta=None):
    """Flour and liquid in grams. All flours together are the 100%; starters,
    poolish and discard are split into their flour and water by their
    hydration (100% unless set); other ingredients don't count.
    Returns {'flour', 'liquid', 'rows', 'unconverted'}."""
    flour = liquid = 0.0
    rows, unconverted = [], []
    for name, amt in amounts.items():
        i = info(name, meta)
        g, exact = units.to_grams(amt, i["unit"], name)
        row = {"name": name, "amount": amt, "unit": i["unit"], "grams": g, "exact": exact,
               "role": i["role"], "flour_g": 0.0, "liquid_g": 0.0}
        if g is None:
            if amt and i["role"] != OTHER:
                unconverted.append(name)
        elif i["role"] == FLOUR:
            row["flour_g"] = g
        elif i["role"] == LIQUID:
            row["liquid_g"] = g
        elif i["role"] == PREFERMENT:
            row["flour_g"] = g / (1 + i["pf_h"] / 100.0)
            row["liquid_g"] = g - row["flour_g"]
        flour += row["flour_g"]
        liquid += row["liquid_g"]
        rows.append(row)
    return {"flour": flour, "liquid": liquid, "rows": rows, "unconverted": unconverted}


def hydration(amounts, meta=None):
    """100 x total liquid / total flour (both including what's inside starters,
    poolish and discard), or None when there's no flour."""
    b = breakdown(amounts, meta)
    if b["flour"] > 0:
        return 100 * b["liquid"] / b["flour"]
    return None


def baker_percentages(amounts, meta=None):
    """Each ingredient as a % of the total flour (flour = 100%). VWG and other
    extras are on top of the 100%. Returns (rows, breakdown) or ([], b)."""
    b = breakdown(amounts, meta)
    if b["flour"] <= 0:
        return [], b
    out = []
    for r in b["rows"]:
        pct = None if r["grams"] is None else 100 * r["grams"] / b["flour"]
        out.append({**r, "pct": pct})
    return out, b


def _take(amounts, keys, grams, meta):
    """Take `grams` off these ingredients in proportion to their weight.
    Returns False if there wasn't enough (everything goes to 0)."""
    gpu = {k: units.grams_per_unit(info(k, meta)["unit"], k)[0] for k in keys}
    usable = [k for k in keys if gpu[k]]
    total = sum(amounts[k] * gpu[k] for k in usable)
    if not usable:
        return True
    if grams > total:
        for k in usable:
            amounts[k] = 0
        return False
    for k in usable:
        share = (amounts[k] * gpu[k] / total) if total else 1 / len(usable)
        amounts[k] = max(0, amounts[k] - grams * share / gpu[k])
    return True


def apply_sdd(amounts, sdd, meta=None):
    """Sourdough discard (taken as 100% hydration): half its weight comes off
    the flour and half off the water, so the dough stays the same. With
    several flours (or liquids) each gives up its share by weight; water is
    used before other liquids. Mutates and returns amounts, plus warnings."""
    warnings = []
    flours = [k for k in amounts if info(k, meta)["role"] == FLOUR]
    liquids = [k for k in amounts if info(k, meta)["role"] == LIQUID]
    waters = [k for k in liquids if "water" in k.lower()] or liquids
    if flours and not _take(amounts, flours, 0.5 * sdd, meta):
        warnings.append("SDD exceeds flour; flour reduced to 0")
    if waters and not _take(amounts, waters, 0.5 * sdd, meta):
        warnings.append("SDD exceeds liquid; liquid reduced to 0")
    amounts["sdd"] = sdd
    return amounts, warnings


def batch_grams(ratios, meta=None):
    """Weight of one serving in grams, or (None, [names that can't convert])."""
    total, missing = 0.0, []
    for name, amt in ratios.items():
        g, _ = units.to_grams(amt, info(name, meta)["unit"], name)
        if g is None:
            if amt:
                missing.append(name)
        else:
            total += g
    return (None, missing) if missing else (total, [])


def compute_plan(ratios, use_sdd=False, sdd=0, target_servings=None, available=None,
                 meta=None):
    """Scale a recipe ({ingredient: amount per serving}).

    target_servings given -> scale to that many servings.
    Otherwise maximize: the largest batch the `available` amounts allow
    ({ingredient: amount}, missing or inf = unlimited); 1 serving if nothing
    limits it. An ingredient used at 0 per serving never limits the batch.

    Returns (servings, amounts, warnings).
    """
    finite = {}
    if target_servings is not None:
        servings = target_servings
    else:
        available = available or {}
        finite = {k: available[k] for k in ratios if available.get(k, INF) != INF}
        limits = {k: v for k, v in finite.items() if ratios[k] > 0}
        servings = min(v / ratios[k] for k, v in limits.items()) if limits else 1.0

    amounts = {k: v * servings for k, v in ratios.items()}
    warnings = []
    if use_sdd:
        if target_servings is None and list(finite) == ["sdd"]:
            # Original behaviour when the only limit is an ingredient named "sdd".
            scale = sdd / max(1e-9, sdd)
            amounts = {k: v * scale for k, v in amounts.items()}
        amounts, warnings = apply_sdd(amounts, sdd, meta)
    return servings, amounts, warnings


def limiting_ingredient(ratios, available, servings):
    """The ingredient that set the batch size in maximize mode, or None."""
    for k, v in (available or {}).items():
        if v == INF or k not in ratios or ratios[k] <= 0:
            continue
        if abs(v / ratios[k] - servings) < 1e-9 * max(1, servings):
            return k
    return None


def reference_amounts(attempt, ratios):
    """What a bake is compared against: the planned amounts if it came from a
    plan, otherwise the recipe scaled to the servings made (or to the flour
    actually used). Returns (amounts, label) or (None, None)."""
    if attempt.get("planned"):
        return attempt["planned"], "planned"
    s = attempt.get("servings")
    if not s:
        flours = [k for k in ratios if auto_role(k) == FLOUR and ratios[k] > 0]
        used = [k for k in flours if k in attempt["amounts"]]
        if used:
            s = sum(attempt["amounts"][k] for k in used) / sum(ratios[k] for k in used)
    if not s:
        return None, None
    return {k: v * s for k, v in ratios.items()}, f"recipe scaled to {s:.3g} servings"


def compare_attempt(attempt, ratios):
    """Returns (label, rows, skipped). Each row: name, actual, ref, diff, pct
    (None when there is nothing to compare) and extra (not in reference)."""
    ref, label = reference_amounts(attempt, ratios)
    rows = []
    for k, v in attempt["amounts"].items():
        row = {"name": k, "actual": v, "ref": None, "diff": None, "pct": None,
               "extra": False}
        if ref is not None:
            if k in ref and ref[k] > 0:
                diff = v - ref[k]
                row.update(ref=ref[k], diff=diff, pct=100 * diff / ref[k])
            elif k not in ref:
                row["extra"] = True
        rows.append(row)
    skipped = []
    if ref is not None:
        skipped = [k for k in ref if k not in attempt["amounts"] and ref[k] > 0]
    return label, rows, skipped


def bake_hydration(amounts, meta=None):
    """Hydration stored with a bake: rounded to 1 decimal, as the original did."""
    h = hydration(amounts, meta)
    return None if h is None else round(h, 1)


def rating_summary(attempts):
    """(average rating or None, 1-based position of the best bake or None),
    for bakes in date order. Ties go to the earliest, as in the original."""
    rated = [a["rating"] for a in attempts if a.get("rating")]
    if not rated:
        return None, None
    best = max(range(len(attempts)), key=lambda i: attempts[i].get("rating") or 0)
    return sum(rated) / len(rated), best + 1


def per_serving(totals, servings):
    """Batch totals -> amounts per serving (how recipes are stored)."""
    return {k: v / servings for k, v in totals.items()}


def bake_key(recipe_name, baked_on, amounts):
    """Duplicate key for imports: recipe (case-insensitive), date and amounts
    rounded to 0.01."""
    amt = tuple(sorted((k.strip().lower(), round(float(v), 2)) for k, v in amounts.items()))
    return (recipe_name.strip().lower(), baked_on, amt)


def describe_bake_key(key):
    name, d, amt = key
    parts = ", ".join(f"{k} {v:g}" for k, v in amt)
    return f"{name} · {d} · {parts}" if parts else f"{name} · {d}"


def fmt_amount(v):
    """Display format for amounts: 4 significant digits, like the terminal."""
    return "" if v is None else f"{v:.4g}"


def prefill(v):
    """Editable form value: up to 2 decimals, no trailing zeros."""
    return ("%.2f" % v).rstrip("0").rstrip(".")


def fmt_qty(amount, unit, name=""):
    """'1 cup (≈ 237 g)', '500 g', '3 whole'."""
    u = units.normalize_unit(unit) or "g"
    text = f"{fmt_amount(amount)} {u}"
    if u != "g":
        g, exact = units.to_grams(amount, u, name)
        if g is not None:
            text += f" ({'' if exact else '≈ '}{g:.4g} g)"
    return text
