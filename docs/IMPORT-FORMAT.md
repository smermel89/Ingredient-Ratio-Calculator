# Import format (v2.2.0)

Shape your sheet like this and paste it into **More → Import** (or download it as CSV and upload it).
The app shows a preview first; nothing is saved until you press *Import*. Templates are downloadable
from the Import page.

Header names are matched ignoring capitals, spaces and punctuation, so `Date Mixed`, `date mixed` and
`DATE-MIXED` are all the same. If a column isn't recognised, pick what it is in the preview.

## Bakes (your pizza log): one row per bake

| Column | What goes in it | Notes |
|---|---|---|
| `date mixed` | 2026-11-01, 11/1/2026, Nov 1 2026, or **1/2 with no year** | Also accepted: `date mix`, `date`. With no year you're asked for the first row's year, and the year goes up whenever the month goes backwards (12/27 → 2/8). Each such bake gets a note saying which year was assumed. |
| `date eaten` | same formats | Optional. If a row has only this date, it's used as the mix date and the bake is marked ⚑. |
| `recipe` | the recipe name as you want it in the app | Capitals don't matter. A name that isn't in the app yet becomes a **new recipe**, marked ⚑ for you to finish. |
| `rating` | 1–5, halves allowed (`4.5`, `4,5`, `4½`, `4/5`, `★★★★`) | Optional. Other fractions are reported as a problem. |
| `servings` | how many you made | Optional. |
| `changes` | what you did differently from the recipe | Optional. |
| `notes` | anything else | Optional. |
| `links` | one or more web addresses | Separate several with spaces, commas or `\|`. |
| one column per ingredient | the amount you actually used | Put the unit in brackets: `flour (g)`, `milk (ml)`, `honey (tbsp)`. No unit = grams. Blank or 0 = not used. |
| `planned: <ingredient>` | the planned amount | Optional. |

* **Sourdough discard:** put the discard in an `sdd (g)` column. Flour and water are what actually
  went in, which is *after* taking off half the discard each (as the calculator does). The app adds
  the discard's flour and water back when it works out hydration.
* **Poolish / starter / levain:** give each its own column (`poolish (g)`, `active starter (g)`).
  They count as half flour, half water unless the recipe says otherwise.
* Rows with a date and recipe but no amounts are imported and marked ⚑ *needs attention*.
* Rows with no date **and** no recipe are skipped, as are blank rows and Total / Sum / Average rows.
* Columns the app works out itself (`hydration`, `sum`, a dough-ball count like `215g`) are ignored.
* **Duplicates** (same recipe, date and amounts) are held back. Tick *I made it twice* in the preview
  to import them anyway.

```
date mixed,date eaten,recipe,rating,servings,changes,notes,links,flour (g),water (g),salt (g),yeast (g),oil (g),vwg (g),sdd (g)
1/2,1/8,Thin and crispy,4,3,,,https://example.com/thin-crispy,348,160,6,1,32,7,
2/16,2/20,Nyc,,3,Used discard,,,270,137,10,4,17,0,200
```

## Bakes, ingredients across the top (a log that's also the recipe)

```
Ingredient   Sourdough discard   Flour   Butter   Salt   Seasoning
Amount (g)   224                 113     57       0.5    20
9/4          283                 142.8   72.0     0.6    25.3
10/21        203                 102.4   51.7     0.5    18.1
```

* The first header cell is **Ingredient** and the first row below it starts with **Amount** (a unit in brackets, e.g. `Amount (g)`, applies to every column). That row is the recipe itself (one serving = that batch). It's created if the name isn't in the app yet.
* Every other row is one bake: the date first (no year is fine, as above), then what was actually used. A blank cell means not used.
* Rows with **no date** are skipped and listed in the preview, because a bake needs a date. Add the date and import again.
* Type the **recipe name** in the preview. Paste it as it is from Sheets/Excel (tab-separated) or as CSV.

## Recipes: one row per ingredient

| Column | What goes in it |
|---|---|
| `recipe` | the name (only needed on the first row of each recipe) |
| `servings` | servings one batch makes |
| `ingredient` | the ingredient's name |
| `amount` | amount for the **whole batch** (or use `per serving`) |
| `unit` | g, kg, oz, lb, ml, l, tsp, tbsp, cup, whole, clove… (blank = g) |
| `role` | optional: `flour`, `liquid`, `starter`, `other` (otherwise worked out from the name) |
| `starter hydration` | optional, for a starter/poolish that isn't 100% |
| `made from` | optional: the name of the recipe this ingredient is made with (e.g. a poolish) |
| `links`, `method`, `notes` | optional, on the recipe's first row |

```
recipe,servings,ingredient,amount,unit,role,starter hydration,made from,links,method,notes
Vito neo,5,flour,500,g,,,,https://example.com/vito,Mix; bulk 2 h; ball; cold 48 h.,
,,water,300,ml,,,,,,
,,poolish,370,g,starter,,Vito poolish,,,
,,salt,20,g,,,,,,
```

## JSON

* This app's own export (**More → Export → All data**), schema versions 1–4. Version 4 adds timing `steps` on recipes (`name`, `min_minutes`, `max_minutes`, `note`; a hand-written `duration` like `"12-36 h"` also works) and on bakes (`name`, `started`, `took_minutes`, `note`). CSV files have no timing columns.
* The original script's `recipes.json`. Units written into names ("g flour", "cups of mayo") are
  split out automatically.
