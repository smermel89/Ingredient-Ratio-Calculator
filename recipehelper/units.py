"""Units for ingredient amounts, and converting them to grams.

Grams are the default. Weights (kg, oz, lb) convert exactly. Volumes (mL,
tsp, tbsp, cup, …) convert only for ingredients whose density is listed below,
and those results are approximate (shown with ≈). Counts (whole, clove, …)
aren't converted. Pure functions, no I/O.
"""
import re

MASS_G = {"g": 1.0, "kg": 1000.0, "mg": 0.001, "oz": 28.349523125, "lb": 453.59237}
VOLUME_ML = {"ml": 1.0, "l": 1000.0, "tsp": 4.92892159375, "tbsp": 14.78676478125,
             "cup": 236.5882365, "fl oz": 29.5735295625}
COUNT = {"whole", "clove", "pinch", "slice", "can", "packet", "stick"}

ALIASES = {
    "g": "g", "gr": "g", "gram": "g", "grams": "g", "gm": "g",
    "kg": "kg", "kilo": "kg", "kilos": "kg", "kilogram": "kg", "kilograms": "kg",
    "mg": "mg",
    "oz": "oz", "ounce": "oz", "ounces": "oz",
    "lb": "lb", "lbs": "lb", "pound": "lb", "pounds": "lb",
    "ml": "ml", "milliliter": "ml", "milliliters": "ml", "millilitre": "ml", "millilitres": "ml",
    "l": "l", "liter": "l", "liters": "l", "litre": "l", "litres": "l",
    "tsp": "tsp", "teaspoon": "tsp", "teaspoons": "tsp", "t": "tsp",
    "tbsp": "tbsp", "tablespoon": "tbsp", "tablespoons": "tbsp", "tbs": "tbsp", "tbl": "tbsp",
    "cup": "cup", "cups": "cup", "c": "cup",
    "fl oz": "fl oz", "floz": "fl oz", "fluid ounce": "fl oz", "fluid ounces": "fl oz",
    "whole": "whole", "each": "whole", "ea": "whole", "pc": "whole", "pcs": "whole",
    "piece": "whole", "pieces": "whole", "x": "whole",
    "clove": "clove", "cloves": "clove", "pinch": "pinch", "pinches": "pinch",
    "slice": "slice", "slices": "slice", "can": "can", "cans": "can",
    "packet": "packet", "packets": "packet", "stick": "stick", "sticks": "stick",
}
UNITS = ["g", "kg", "oz", "lb", "ml", "l", "tsp", "tbsp", "cup", "fl oz", "whole", "clove", "pinch"]

# grams per mL. First match wins, so specific words come before general ones.
DENSITY = [
    ("brown sugar", 0.90), ("powdered sugar", 0.56), ("icing sugar", 0.56),
    ("buttermilk", 1.03), ("milk", 1.03), ("water", 1.0),
    ("olive oil", 0.92), ("oil", 0.92),
    ("honey", 1.42), ("malt syrup", 1.40), ("maple syrup", 1.32), ("syrup", 1.37),
    ("sugar", 0.845), ("flour", 0.528), ("salt", 1.20), ("yeast", 0.63),
    ("butter", 0.96), ("sour cream", 1.0), ("cream", 1.0), ("yogurt", 1.04), ("yoghurt", 1.04),
    ("mayo", 0.93), ("vinegar", 1.0), ("lemon juice", 1.0), ("lime juice", 1.0),
]


def normalize_unit(u):
    """'Cups' -> 'cup', 'grams' -> 'g', '' -> ''. Unknown units are kept as typed."""
    s = re.sub(r"\s+", " ", (u or "").strip().lower().rstrip("."))
    if not s:
        return ""
    return ALIASES.get(s, s)


def split_unit(name):
    """'g flour' -> ('g', 'flour'); 'cups of mayo' -> ('cup', 'mayo');
    'flour (g)' -> ('g', 'flour'); 'garlic cloves' -> ('', 'garlic cloves')."""
    n = re.sub(r"\s+", " ", (name or "").strip())
    m = re.match(r"^(.*?)\s*\(([^)]+)\)$", n)
    if m and normalize_unit(m.group(2)) in ALIASES.values():
        return normalize_unit(m.group(2)), m.group(1).strip()
    for words in (2, 1):
        parts = n.split(" ", words)
        if len(parts) <= words:
            continue
        head = " ".join(parts[:words])
        rest = parts[words]
        u = normalize_unit(head)
        # Only weights and volumes count as a leading unit ("whole wheat flour"
        # and "can tomatoes" are names), and no single letters except "g".
        if head.lower() in ALIASES and (len(head) > 1 or head.lower() == "g") and (u in MASS_G or u in VOLUME_ML):
            rest = re.sub(r"^of\s+", "", rest, flags=re.I).strip()
            if rest:
                return u, rest
    return "", n


def density(name):
    n = (name or "").lower()
    for word, d in DENSITY:
        if word in n:
            return d
    return None


def grams_per_unit(unit, name=""):
    """How many grams one unit of this ingredient weighs, or None if unknown.
    Returns (grams, exact)."""
    u = normalize_unit(unit) or "g"
    if u in MASS_G:
        return MASS_G[u], True
    if u in VOLUME_ML:
        d = density(name)
        if d is not None:
            return VOLUME_ML[u] * d, False
    return None, False


def to_grams(amount, unit, name=""):
    """-> (grams or None, exact)."""
    if amount is None:
        return None, True
    g, exact = grams_per_unit(unit, name)
    if g is None:
        return None, False
    return amount * g, exact


def guess_count_unit(name):
    """Things usually counted rather than weighed: 'garlic cloves' -> 'clove',
    'eggs' -> 'whole'. '' when it looks like something weighed."""
    n = (name or "").lower()
    if "clove" in n:
        return "clove"
    if re.search(r"\beggs?\b|\byolks?\b|\bwhites?\b", n):
        return "whole"
    return ""
