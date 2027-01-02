# Recipe Helper

Keep your recipes and dough formulas, plan a batch, and log every bake: what you actually used, what
you changed and how it turned out. A small self-hosted web app for your phone and computer, running in
a Proxmox container on your home network.

**Version 2.4.0** · Python 3.9+ · Flask + Gunicorn · one SQLite file · no internet needed at run time

---

## What it does

* **Recipes.** Ingredients with their own units (grams by default; kg/oz/lb convert exactly, and
  mL/tsp/tbsp/cups convert approximately for common ingredients). Also a method, links to the websites
  they came from, and notes. **Just the recipe** gives a clean, printable card.
* **Hydration and baker's %.** All flours together are the 100%. Starter, levain, poolish and
  sourdough discard count as half flour and half water, or by the hydration you set, or by the recipe
  they're made from. Vital wheat gluten, oil, salt and the rest go on top. Recipes can be entered in
  grams or in baker's %.
* **Plan a bake** in one of three ways:
  * *Use what I have* finds the biggest batch your stock allows and names the limiting ingredient.
  * *Servings* scales to any number of servings.
  * *Dough balls* works out "4 balls of 215 g".
  * *One ingredient* scales everything to the amount of one ingredient ("I have 338 g of discard").
  Optional sourdough discard (SDD): half comes off the flour and half off the water, so the dough
  stays the same.
* **Bake log:** date mixed and date eaten, actual amounts, extras, a *changes from the recipe* note,
  notes, rating and links (several, if you combined recipes). Each bake is compared with its plan or
  with the recipe. Anything incomplete is marked **⚑ needs attention**.
* **Lists and reports:** sort by any column, search, filter and page through. Reports show stats per
  recipe and charts.
* **Import** by pasting from Google Sheets / Excel / Numbers, or uploading CSV or JSON, always with a
  preview first. Recipes that don't exist yet are created for you to finish later. Dates without a year
  get the year you give. Duplicates are only imported if you confirm you made it twice. See
  [docs/IMPORT-FORMAT.md](docs/IMPORT-FORMAT.md).
* **Half-star ratings** (1–5 in steps of ½) and **timing**: steps with durations or ranges ("12–36 h") on each recipe, a schedule worked out forwards from a start time or backwards from when you want to eat, and per-bake actual start times / durations.
* **Share** a recipe or a bake as text (share sheet, copy or download) or as a file another Recipe Helper can import.
* **Export** to JSON and CSV.
* **Safety nets:** automatic backups (30 kept by default, adjustable in Settings), one-click undo,
  change history, a warning when two people edit the same thing, and confirmation before deleting.
* **The original terminal menu** still works on the same data (command in the table under *Everyday operations*).

## Project layout

```
recipehelper/
  __init__.py      version
  config.py        settings from the environment / .env
  logic.py         the baking calculations (pure functions, no I/O)
  units.py         units and conversion to grams
  storage.py       SQLite: schema & upgrades, changes, history/undo, backups, export
  importer.py      paste / CSV / JSON parsing and import previews
  charts.py        server-drawn SVG charts
  web.py           Flask routes
  sharing.py       plain-text versions of a recipe or bake
  cli.py           the original terminal menu
  manage.py        admin commands (check, backup, import) used by the scripts
  templates/  static/
wsgi.py            WSGI entry point (gunicorn wsgi:app)
deploy/            app.env, recipehelper.service, .env.example, TEST.md, install.sh + recipehelper-update (from the shared kit; don't edit)
tools/check.sh     checks to run before a release
VERSION            the version number (matches recipehelper/__init__.py)
docs/              IMPORT-FORMAT.md, PROJECT-RULES.md
tests/             pytest suite
.env.example       every setting, explained
LOG.md             questions, answers, decisions, changes, suggestions
```

## Run it locally (development)

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt pytest
cp .env.example .env          # then set: DATA_DIR=data
python wsgi.py                # http://127.0.0.1:8080  (PORT=8038 python wsgi.py for another port)
pytest -q                     # the test suite
python -m recipehelper.cli    # the terminal menu
```

---

## Deploy: Proxmox LXC + systemd

Commands marked **host** run in the Proxmox host shell. Commands marked **CT** run inside the
container as root.

### 1. Create the container (host)

Proxmox web UI → **Create CT**:

| Setting | Value |
|---|---|
| Hostname | `recipehelper` |
| Template | Debian 12 / 13 or Ubuntu 24.04 |
| Unprivileged | ✔ (default) |
| CPU / Memory / Disk | 1 core / 512 MB / 4 GB |
| Network | DHCP, or a fixed IP so the address doesn't change |

Then **Options → Features → nesting** ✔ (the service's sandboxing needs it), and start the container.

### 2. Install the app (host → CT)

Apps are installed and updated from the shared **Homelab-tools** repo. On the Proxmox host:

```sh
appsync recipehelper
```

It sends the app's `main` branch from GitHub into the container and runs `deploy/install.sh`, which:
* installs `python3`, `python3-flask`, `python3-gunicorn` and `curl` with apt (no virtualenv)
* creates the `recipehelper` system user (no login shell)
* puts the code in `/opt/recipehelper/app` (owned by root, read-only to the service)
* creates `/opt/recipehelper/.env` from `deploy/.env.example` (mode 640, root:recipehelper)
* keeps data in `/var/lib/recipehelper` (owner recipehelper), with `backups/` inside
* installs, enables and starts the service, then polls `/healthz` until it shows the new version
* prints **What to test** from `deploy/TEST.md`

A container that already runs an older Recipe Helper (venv layout) is converted: the old files go to
`/var/backups/recipehelper/<time>_v<old>_to_v<new>/` and the data is kept.

Manual route, inside the container, from an unpacked copy of the repo: `bash deploy/install.sh`.

### 3. Open it

`http://<container IP>:8038` from any device on your network. On an iPhone, open it in Safari and use
Share → **Add to Home Screen** to get it like an app.

The port and address come from `BIND` in `/opt/recipehelper/.env`
(default `0.0.0.0:8038`, meaning every address of the container). After changing it, run
`systemctl restart recipehelper`. There's no login: anyone who can reach the container can use the app.

### 4. The service

`deploy/recipehelper.service` runs Gunicorn on `BIND`, restarts it on failure and at boot, and
sandboxes it with `ProtectSystem=strict`, `ReadWritePaths=/var/lib/recipehelper`, `NoNewPrivileges`,
`PrivateTmp`, `PrivateDevices`, no capabilities, and more.

### 5. Updating

On the host: `appsync recipehelper`. Or by hand, in the container, from an unpacked copy of the repo:
`bash deploy/install.sh` (it hands off to the updater), or
`recipehelper-update --from-dir /root/recipehelper`.

The updater:

1. stops the app
2. backs up the data, `.env`, unit and current app to `/var/backups/recipehelper/<time>_v<old>_to_v<new>/`
3. installs the new version, runs `python3 -m recipehelper.manage check` (upgrades the data file after
   its own `pre-migrate-vN` backup) and starts it
4. checks `/healthz` for the new version number

If anything fails it **rolls back automatically**. Backups are never deleted. Also:
`recipehelper-update --check <tree>` (dry run), `recipehelper-update --rollback`.

**Upgrading to 2.2.0:** the data file gets a `steps` table (`pre-migrate-v4` backup). Half stars need
no change to existing data. The first `appsync` converts an older venv install to the layout above and carries your old settings
(`BIND`, `TIMEZONE`…) into `/opt/recipehelper/.env`.

### 6. Everyday operations

| What | Command (CT) |
|---|---|
| Status | `systemctl status recipehelper` |
| Logs (live) | `journalctl -u recipehelper -f` |
| Restart (after changing settings) | `systemctl restart recipehelper` |
| Health | `curl -s localhost:8038/healthz` → `{"status":"ok","version":"2.1.0",…}` |
| Which address/port | `ss -ltnp \| grep gunicorn` |
| Version | the footer of any page, or `/healthz` |
| Terminal menu | `cd /opt/recipehelper/app && set -a && . /opt/recipehelper/.env && set +a && runuser -u recipehelper -- python3 -m recipehelper.cli` |
| Back up now | web: More → Backups → *Back up now* |
| Settings | `nano /opt/recipehelper/.env`, then restart |

**Troubleshooting**

| Symptom | Fix |
|---|---|
| Can't open `http://<ip>:8038` from another device | `ss -ltnp \| grep 8038` must show `0.0.0.0:8038`. If it shows `127.0.0.1:8038`, set `BIND=0.0.0.0:8038` in the env file and restart. Check the container's IP with `hostname -I`. |
| "This form expired" on every save | On plain `http://`, set `SECURE_COOKIES=false`, then restart. |
| Service fails with `status=226/NAMESPACE` | Turn on **nesting** for the container (Options → Features), then restart the CT. |
| Dates are a day off / backups named with the wrong time | Set `TIMEZONE=` (e.g. `America/New_York`) in the env file, and `timedatectl set-timezone …` in the CT. Restart. |
| "Your data file can't be opened" page | The app refused to touch an unreadable file. `systemctl stop recipehelper`, then `mv /var/lib/recipehelper/recipes.db /var/lib/recipehelper/recipes.db.broken`, then `cp /var/lib/recipehelper/backups/<newest good>.db /var/lib/recipehelper/recipes.db`, then `chown recipehelper: /var/lib/recipehelper/recipes.db`, then `systemctl start recipehelper`. |
| Install fails at "apt" | The CT needs internet access to its Debian mirrors while installing. |
| "database is locked" in the log | Something held a long write (e.g. a manual `sqlite3` session). Close it. |

### 7. Optional: keep the data on a host dataset

Stop the CT, then on the **host**:

```sh
mkdir -p /tank/recipehelper
pct set <CTID> -mp0 /tank/recipehelper,mp=/var/lib/recipehelper
```

In an unprivileged CT, user IDs are shifted by **+100000** on the host. If `id -u recipehelper` in the CT
prints `999`, the host owner must be `100999`:

```sh
chown -R 100999:100999 /tank/recipehelper && chmod 750 /tank/recipehelper
```

Proxmox's own backups (`vzdump`) **don't include bind mounts**. The `backup=1` option only applies to
storage-backed volume mount points. Back up the dataset yourself (e.g. ZFS snapshots), or use a
volume mount point with `backup=1` instead.

**What the container needs to reach:** Debian/Ubuntu mirrors and `pypi.org` /
`files.pythonhosted.org`, only while installing or updating. The app itself makes no outside requests.

---

## Data, backups, import and export

* **One file:** `/var/lib/recipehelper/recipes.db` (SQLite, schema version 4 in `PRAGMA user_version`).
  Older files are upgraded automatically after a backup.
* **Every save is one transaction**, so a crash can't leave half a change. A file that isn't a readable
  database is never overwritten.
* **Automatic backups** before the first change each day and before every import, restore and update.
  The newest 30 automatic ones are kept (Settings → *Automatic backups to keep*; 0 keeps all). Manual,
  pre-update and upgrade backups are never deleted. Backups can be downloaded and restored under
  More → Backups.
* **Undo:** More → History lists every change. *Undo* reverses the latest one, and pressing it again
  steps further back.
* **Import / export:** see [docs/IMPORT-FORMAT.md](docs/IMPORT-FORMAT.md). Exports use the same
  format, so they can be imported again.

## Testing checklist

**More > Testing checklist** lists what only you can check after an update (how it looks on your iPhone, the first deploy, your own data). Tap a box to tick it. Nothing ticks itself. Ticks are saved in the data folder.

## Using it with no internet (read only)

Recipes, bakes, lists and reports stay readable with no connection. Adding or changing things still needs a connection, and the app says so instead of pretending it saved.

1. Use the **https** address: `https://recipehelper.home.smmtech.win` (set up with `./home-page.sh` in Homelab-control; the app must be listed in its `projects.json`). The plain `http://<ip>:8038` address works online but phones won't keep it for offline use.
2. Add that address to your Home Screen (Safari: Share > Add to Home Screen).
3. Open it **once with a connection from the Home Screen icon**. The icon and Safari keep separate copies on an iPhone. Then **More > Settings > Offline use** should say *Offline: Ready*.
4. Each time you open it with a connection, it refreshes what it keeps.

Full offline editing (changes saved on the phone and sent later) is planned for later.
