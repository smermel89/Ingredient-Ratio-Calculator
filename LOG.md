# Recipe Helper — Log

Last updated: 2026-12-24 · Current version: **v2.3.0** (`releases/recipehelper-web-v2.3.0.zip`) ·
Next: v2.3.0 (notebook-style organising)

Questions are asked one at a time. Status: ❓ = asked, waiting · ⏳ = not asked yet. Each has the
default the app uses until you answer.

## Open questions

- **Q30 ⏳ — "corn flour" (two words).** "cornflour" is cornstarch, so it isn't counted as flour. US
  "corn flour" (masa/fine cornmeal) is caught by the same rule. *Default:* neither counts as flour; you
  can set a single ingredient's role to Flour under *More*.
- **Q31 ⏳ — Recipes created from imported bakes keep the discard.** E.g. "Nyc" is created with
  SDD 200 g, flour 270 g and water 137 g, exactly as logged. *Default:* kept as logged. Alternative:
  the new recipe takes the discard out and puts half back into flour and water (370 / 237).
- **Q33 ⏳ — Notebook-style organising (v2.3.0).** Folders (e.g. Pizza ▸ NY, Breads ▸ Baguettes,
  Sauces), free notes that can link to recipes and bakes with `[[Recipe name]]`, and "linked from"
  lists on each page. *Default:* as described; questions follow when we start v2.3.0.

## Answered

- **2026-12-23 — Q10 Half-star ratings** → Yes, half stars. *Done in v2.2.0:* 1 to 5 in steps of ½ in the
  form, list filter, import and CLI.
- **2026-12-23 — Q32 Timing** → Clock times when called for, sometimes just a duration (Q23). *Done in
  v2.2.0:* both. Recipe steps have a duration or range; bakes record a start time and/or how long.

- **2026-11-23 — Q1 Deleting old backups** → Keep 30 by default, changeable in Settings. *Done in v2.1.0*
  (the setting is *Automatic backups to keep*; manual, pre-update and upgrade backups are never deleted).
- **2026-11-23 — Q2 Pasted dates like 05/11/2026** → US order is fine. *Unchanged.*
- **2026-11-23 — Q3 Duplicate bakes** → same recipe, date and amounts. Two bakes on the same day are
  kept if you really made it twice, so ask to confirm. *Done:* import holds duplicates back with an
  "I made it twice" box per row; logging an identical bake asks you to confirm.
- **2026-11-23 — Q4 Two kinds of flour** → Add all flours together, then total water ÷ total flour × 100.
  Liquids include milk and the water inside preferments/starters; fats and eggs don't count. *Done.*
- **2026-11-23 — Q5 Water inside the discard** → Covered by Q4: discard counts as its flour and water.
  *Done.*
- **2026-11-23 — Q6/Q27 Units** → Grams by default; eggs etc. are counted as whole; recipes use many
  measures, so support them and convert to grams where possible. *Done:* a unit per ingredient, exact
  conversion for weights, approximate (≈) conversion for volumes of common ingredients, counts kept
  as counts.
- **2026-11-23 — Q7 Who can use it** → Anyone on the network; credentials maybe later. Take out all
  references to Tailscale. *Done:* removed from the app, docs and scripts. New installs listen on
  `0.0.0.0:8038` over plain http.
- **2026-11-23 — Q8 Bakes for a recipe that doesn't exist** → Create the recipe and let the user finish
  it now or later. *Done:* created and marked ⚑ *needs attention* with a note.
- **2026-11-23 — Q9 Names differing only in capitals** → Unique ignoring capitals. *Unchanged.*
- **2026-11-23 — Q11 Send the sheet** → No; ask questions instead. *Done:* questions asked, and an import
  format defined for you to match (docs/IMPORT-FORMAT.md).
- **2026-11-23 — Q12 Which tabs / how to organise** → Organise like OneNote/Zettlr, with tiers and
  cross-references, around the recipe ("just the recipe"), the hydration breakdown, the log
  (date, deviations), step-by-step timing and the builder/calculator. Not everything has SDD or timing.
  Chip taste test is out. *Done in v2.1.0:* "Just the recipe" card, hydration breakdown, log with
  changes, calculator. Timing → v2.2.0 (Q32); folders and cross-linking → v2.3.0 (Q33).
- **2026-11-23 — Q13 Dates without a year** → Default rule, ask for the year, and note the assumption.
  *Done.*
- **2026-11-23 — Q14 Date mixed vs date eaten** → Keep both; sort by date mixed. *Done.*
- **2026-11-23 — Q15 Recipe names in the log** → Use the name as logged; define an import format to
  match. *Done:* docs/IMPORT-FORMAT.md and downloadable templates.
- **2026-11-23 — Q16 SDD in the log** → Logged flour = flour − SDD/2 and water = water − SDD/2 (the
  calculator's output). *Done:* hydration adds the discard's halves back.
- **2026-11-23 — Q17 Poolish, starter, sour cream** → Sour cream is just an ingredient. Some recipes make
  a poolish first, some use active starter, and both need accounting for. *Done:* starter/levain/
  poolish/SDD count as flour + water (100% by default, or a hydration you set). A poolish can be linked
  to its own recipe and takes that recipe's hydration.
- **2026-11-23 — Q18 VWG** → Separate, as a baker's % on top of the 100% flour. *Done.*
- **2026-11-23 — Q19 Dough balls** → Go with the default. *Done:* Plan a bake → Dough balls.
- **2026-11-23 — Q20 Baker's %** → Show both and enter either. *Done.*
- **2026-11-23 — Q21–Q23 Timing** → Defaults look good; sometimes only durations are recorded.
  *Planned for v2.2.0* (Q32).
- **2026-11-23 — Q24 Links** → Optional, several per recipe; one bake can combine several. *Done:* several
  links per recipe and per bake.
- **2026-11-23 — Q25 Deviations** → A separate "changes" note. *Done.*
- **2026-11-23 — Q26 Unfinished rows** → Import with "needs attention". *Done.*
- **2026-11-23 — Q28 Existing data** → Assume recipes.json was imported. *Done:* v2.1.0 upgrades it in
  place (units split out of names, hydration recalculated).
- **2026-11-23 — Q29 Order** → Easiest first. *Done:* calculations, units and import first (v2.1.0),
  then timing (v2.2.0), then organising (v2.3.0).
- **2026-11-22 — Use the full self-hosted web app template** → Rebuilt as v2.0.0.
- **2026-11-22 — Spec vs Project rules** → The spec wins, but storage stays SQLite. The proposed
  Project instructions are in `docs/PROJECT-RULES.md`.

## Decisions

- **D1 — SQLite, not JSON.** Recipes and bakes are linked records, and the template allows SQLite
  where it fits. Schema version: `PRAGMA user_version` (3 since v2.1.0).
- **D2 — Undo replays the change history** (before/after snapshots). Undoing an import or restore
  puts back the backup made just before it.
- **D3 — Backups use SQLite's online-backup API** under a file lock.
- **D4 — The terminal menu stays** as `recipehelper-cli`. Since v2.1.0 its hydration figures follow the
  new rules (Q4/Q5); everything else prints exactly as 1-2.
- **D5 — Versions:** 2.0.0 continued from 1-2. Minor versions add features.
- **D6 — Tab bar: Home · List · + Add · Reports · More.**
- **D7 — Charts:** one series each, inline SVG, with a table view.
- **D8 — Served over plain http on the home network** (Q7). New installs use `BIND=0.0.0.0:8038` and
  `SECURE_COOKIES=false`. There's no login, so anyone who can reach the container can use the app.
  The Tailscale identity check from v2.0.0 was removed.
- **D9 — Form safety:** a CSRF token on every form, a `Sec-Fetch-Site` check, and one-time form ids
  against double-taps.
- **D10 — Content-Security-Policy with no outside sources and no inline script or style.** Every page
  works without JavaScript.
- **D11 — Exact amounts survive forms** (untouched values aren't rounded).
- **D12 — No background jobs, timers or outside APIs** (template section 9 doesn't apply).
- **D13 — Release files are `recipehelper-web-vX.Y.Z.zip`.** The Project can't store .zip files, so it
  keeps `releases/<zip>.b64.txt` (`base64 -d` gives back the identical zip; SHA-256 checked).
- **D14 — Ingredient roles** (v2.1.0): flour, liquid, starter/poolish/discard, other. They're worked out
  from the name (flour; water/milk/beer/whey; sdd/discard/starter/levain/poolish/biga) and can be
  changed per ingredient. "cornflour" isn't flour (Q30).
- **D15 — SDD with several flours or liquids:** each flour gives up its share by weight; water is used
  before other liquids. For one flour and one water the result is exactly as in 1-x (tested).
- **D16 — Volume → grams conversions are approximate** (shown with ≈) and only for ingredients in the
  density table (water, milk, oil, honey, syrups, sugars, flour, salt, yeast, butter, cream, yogurt,
  mayo, vinegar, citrus juice). Anything else stays in its own unit and is left out of totals, with a
  note saying so.
- **D17 — Zeros in an imported row mean "not used"**, the same as a blank cell.
- **D18 — Upgrading the data to v2.1.0** splits units out of ingredient names ("g flour" → flour, g),
  marks counted things ("garlic cloves") as counts, and recalculates every bake's stored hydration.
  A `pre-migrate-v3` backup is made first.

## Changes

### v2.3.0 — 2026-12-30
- **New import layout:** a log with the ingredients across the top and an "Amount (g)" row for the recipe, then one bake per row (docs/IMPORT-FORMAT.md). Undated rows are skipped with a reason; you type the recipe name in the preview. Tested with your discard-cracker sheet.
- **Share a recipe or a bake:** a Share card on each page. *Share…* opens the phone's share sheet (or copies the text where there isn't one); *Download as text* gives a plain-text copy; *Download for Recipe Helper* gives a file another Recipe Helper can import (More → Import → JSON). A recipe is shared with its ingredients, timing, method and links; a bake with what was used, rating, timing, changes and notes. No accounts or public links: nothing leaves the app unless you send it.

### v2.2.2 — 2026-12-30
- **Plan a bake → One ingredient:** pick any ingredient and the amount you have (e.g. 338 g of discard) and every other ingredient is scaled to match. Your discard-cracker example: 338 g discard → flour 168.3 g, butter 84.87 g, salt 0.7445 tsp, everything seasoning 29.78 g. Amounts show 4 significant digits, as everywhere in the app.

### v2.2.1 — 2026-12-25
- Uses Homelab-control's appkit 1.2.0 (it carries your old settings across and converts installs with an `app/` folder). Nothing in the app itself changed; v2.2.0 was never deployed.

### v2.2.0 — 2026-12-24
- **Half stars** (Q10): 4.5 is saved, shown as a half-filled star, filtered and imported. Existing data needs no change.
- **Timing steps** (Q32): each recipe can list steps with a duration or a range ("12–36 h"), entered as rows
  or pasted as a list ("Name - 30 min - note"). The recipe page and card show them with a start-to-finish total.
- **Work out times:** from a start time (forwards) or from when you want to eat (backwards); ranges show an
  earliest/latest spread, with a "use the longest times" option.
- **Bakes record timing:** rows start from the recipe's steps; add a start clock time and/or how long each
  step took, plus a note. The bake page compares planned and actual.
- Data schema 4 (a `steps` table, `pre-migrate-v4` backup). JSON export/import schema 4 carries steps; CSV has no timing columns.
- **Deployment:** adopted the Homelab-tools app contract (`deploy/app.env`, `VERSION`, shared installer and
  updater, `/healthz`, `deploy/TEST.md`). Deploy with `appsync recipehelper`. Debian packages replace the
  virtualenv; settings live in `/opt/recipehelper/.env`; `recipehelper-cli` is replaced by the command in the README.
  Kit: Homelab-control appkit 1.2.0 (the repo that replaced Homelab-tools).
- Tests: 506 pytest checks (70 new); sandboxed conversion of a 2.1.0 install, with data kept and rollback;
  phone and desktop layout checks.

### v2.1.0 — 2026-11-24
- **Hydration and baker's %:** all flours together are the 100%. Starter/levain/poolish/discard count as
  their flour and water. VWG and other extras sit on top. The recipe page shows a hydration breakdown
  and a baker's % column, and recipes can be entered in baker's %.
- **Units per ingredient**, with conversion to grams. Existing data is tidied on upgrade.
- **Preferments:** a hydration per starter, or link a poolish to its own recipe ("made from"). The
  recipe it's made from lists where it's used.
- **Plan a bake → Dough balls** ("4 balls of 215 g"). SDD is taken proportionally from several flours.
- **Recipes:** a method, several links, and a "Just the recipe" printable card.
- **Bakes:** date eaten, a "changes from the recipe" note, several links, units for extras, and a
  confirmation when logging an identical bake twice. "I didn't record amounts" is allowed.
- **Needs attention ⚑** on recipes and bakes, listed on Home and filterable in the list, with
  *Mark as checked*.
- **Import:** a defined format (docs/IMPORT-FORMAT.md) with downloadable templates. Units come from
  headers like `flour (g)`. Columns for date eaten, changes and links. Asks for the year when dates
  have none, rolls the year over, and notes it. Unknown recipes are created and flagged. Incomplete
  rows are imported and flagged. Duplicates need a per-row "I made it twice". Calculated columns
  (sum, 215g) and zeros are ignored. Legacy JSON names with units are tidied.
- **Backups:** keep 30 automatic backups by default, adjustable in Settings.
- **Removed Tailscale:** the sign-in check, the firewall rule and all docs references. New installs
  listen on `0.0.0.0:8038` over http. The updater warns when the app only listens inside its
  container, or when SECURE_COOKIES would break saving over http.
- Export: JSON schema 3 (units, roles, links, method, eaten date, changes). The bakes CSV matches the
  import format.
- Tests: 436 pytest checks, including your two-flour example (70%), your Pizzas-tab percentages, a
  pizza-log-shaped import, the v2→v3 upgrade, and SDD identical to 1-x for one flour and one water. Also
  a sandboxed v2.0.0 → v2.1.0 update with your recipes.json data, and phone/desktop layout checks.

### v2.0.0 — 2026-11-22
- Rebuilt as a multi-file Flask app served by Gunicorn, following the self-hosted web app template:
  edit and delete, lists with sorting and filters, reports with charts, import (paste/CSV/JSON) with a
  preview, export, backups and restore, history and undo, Help, `/healthz`, installer, an update script
  with rollback, and a home-screen app.

### 1-2 — 2026-11-18
- Single-file web app (Flask + Waitress) alongside the terminal menu.
- Fix: an ingredient at 0 per serving no longer crashes *maximize*.

### 1-1 — 2026-11-06
- Terminal app on SQLite (`recipes.db`), with automatic import of the older `recipes.json`.

## Planned

- **v2.2.0 — Step-by-step timing** (Q21–Q23, Q32): steps with durations and ranges, a schedule forwards
  from a start time or backwards from an eating time, and actual times or durations per bake.
- **v2.3.0 — Notebook-style organising** (Q12, Q33): folders, notes, `[[links]]` between recipes, bakes
  and notes, and "linked from" lists.

## Suggestions (not built — pick any)

- **S1 — Bake time and oven temperature as their own fields** (charts like "bake time vs rating").
- **S2 — A photo per bake** (crumb shots), stored next to the data and included in backups.
- **S4 — Recipe versions**, so bakes are compared with the recipe as it was on that day.
- **S6 — Works offline in the kitchen** (the last-viewed recipe opens without a connection).
- **S7 — Timers and reminders** for folds and proofing (fits with v2.2.0).
- **S8 — A login** (Q7 said maybe later): a simple password, or accounts per person.
- *S3 (baker's %) and S5 (all flours and liquids) were built in v2.1.0.*

## v2.3.1 — 2026-12-30
- Added **More > Testing checklist**: the shared Homelab-control checklist script (copied unchanged) with this app's own list of things only a person can check. Ticks are saved in `testing-checklist.json` in the data folder. Nothing ticks itself.
- Icon rule already met (drawn loaf, full-size iPhone icon). App kit stays 1.2.0.
- Pull request #2 on Ingredient-Ratio-Calculator (v2.3.0 / PR #1 is already merged).

## v2.4.0 — 2027-01-01
- **Offline, read only.** The app keeps itself and the pages you've seen (home, list, reports, every recipe, card, timing page and bake) on the device, so they open with no connection. A yellow bar says when the app can't be reached. Forms never claim to save while offline. More > Settings > Offline use shows *Offline: Ready*.
- Needs the https address (`https://recipehelper.home.smmtech.win`, suggested). Plain `http://<ip>:8038` still works online only.
- Decision (Scott, 2027-01-01): read only for now, **full offline editing later**. Address: not decided, recommended the home.smmtech.win one.
- Notebook-style notes (planned v2.4.0 earlier) move to **v2.5.0**.
- Not tested on a real iPhone yet: see the new "Offline (read only)" group in the checklist.
