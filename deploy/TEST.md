# What to test in v2.4.0

- **New:** More → Import → paste the discard-cracker log (ingredients across the top, an "Amount (g)" row). Type the recipe name and the year, check the preview, import.
- **New:** on a recipe and on a bake, use the **Share** card: *Share…* (phone share sheet or copy), *Download as text*, *Download for Recipe Helper*. Import that file on another copy (More → Import → JSON) or check it opens as text.

- **New:** open a recipe → Plan a bake → *One ingredient*. Choose an ingredient, type how much you have, and check the other amounts scale to match.

Still worth a look from 2.2.x:

- Open the app and check the footer says v2.2.1, then open `/healthz` (status ok, version 2.2.1).
- **Half stars**: log a bake and pick 3.5★ or 4.5★. Check the list, the recipe page and the "at least" filter.
- **Timing steps**: edit a recipe, add steps (try "12-36 h" for a cold proof), or use "Paste a list of steps".
- On the recipe page press **Work out times**: try "When I start" and "When I want to eat".
- Log a bake from that recipe: the steps come pre-filled; add a start time and/or how long each took, then open the bake.
- Undo from History after editing steps.
- **Upgrading from the older install** (first run of the new updater): your data is kept and backed up, and your old settings (`BIND`, `TIMEZONE`, `SECURE_COOKIES`…) are carried into `/opt/recipehelper/.env`. Check the app still opens on the same address and port 8038.
- The `recipehelper-cli` command no longer exists. Run the terminal menu with: `cd /opt/recipehelper/app && set -a && . /opt/recipehelper/.env && set +a && runuser -u recipehelper -- python3 -m recipehelper.cli`

## Also new in 2.3.1: the testing checklist
Open **More > Testing checklist**. It lists everything only a person can check (iPhone look, the real deploy, your own data). Tap a box yourself to tick it; nothing is ticked for you. Ticks are kept in `testing-checklist.json` in the data folder (`/var/lib/recipehelper`).

## New in 2.4.0: offline, read only
Open the app from its https address on your phone, check More > Settings > Offline use says *Offline: Ready*, then try it in Airplane Mode. The checklist (More > Testing checklist) has the steps.
