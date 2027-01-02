"""Flask routes. Business rules live in logic.py, data in storage.py."""
import hashlib
import json
import os
import math
import re
import secrets
from datetime import date, timedelta

from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template,
                   request, send_file, send_from_directory, session, url_for)

from . import sharing, __version__, charts, importer, logic, timing, units
from .config import Config
from .storage import (BAKE_SORTS, RECIPE_SORTS, Conflict, DataError, InvalidData, NotFound,
                      Store, parse_sort)

UNITS = units.UNITS
NO_CHECK_ENDPOINTS = {"healthz", "static", "manifest", "checklist_list",
                      "service_worker", "offline_assets", "offline_pages"}
URL_RE = re.compile(r"^https?://[^\s<>\"']+$", re.I)


# -------------------------------------------------------------- form helpers

def num(raw, label, errors, key, min_value=0.0, required=False, blank=None, gt=False):
    s = (raw or "").strip()
    if s == "":
        if required:
            errors[key] = f"Enter {label.lower()}."
        return blank
    try:
        v = importer.parse_number(s)
    except ValueError:
        errors[key] = f"“{s}” isn't a number."
        return blank
    if v is None:
        return blank
    if gt and v <= min_value:
        errors[key] = f"{label} must be more than {min_value:g}."
        return blank
    if v < min_value:
        errors[key] = f"{label} can't be negative." if min_value == 0 else \
            f"{label} must be at least {min_value:g}."
        return blank
    return v


def edit_value(v):
    """Form value that round-trips exactly for normal amounts."""
    return "" if v is None else format(v, ".10g")


def parse_planned(raw):
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: float(v) for k, v in data.items()
            if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool)}


def page_arg():
    try:
        return max(1, int(request.args.get("page", 1)))
    except ValueError:
        return 1


RATING_CHOICES = [1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5]


def rating_text(v):
    """4 -> '4', 4.5 -> '4.5', None -> ''."""
    if v is None or v == "":
        return ""
    v = float(v)
    return str(int(v)) if v == int(v) else str(v)


def rating_value(s):
    """Form value -> 1, 1.5 ... 5, or None."""
    try:
        v = float(s)
    except (TypeError, ValueError):
        return None
    if v in RATING_CHOICES:
        return int(v) if v == int(v) else v
    return None


def create_app(cfg=None):
    cfg = cfg or Config.from_env()
    cfg.ensure_dirs()
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=cfg.resolve_secret_key(),
        SESSION_COOKIE_NAME="recipehelper_session",
        SESSION_COOKIE_SECURE=cfg.secure_cookies,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(days=60),
        MAX_CONTENT_LENGTH=4 * 1024 * 1024,
        SEND_FILE_MAX_AGE_DEFAULT=86400,
    )
    store = Store(cfg)
    state = {"error": None}
    try:
        store.init()
    except DataError as e:
        state["error"] = str(e)
    app.extensions["recipehelper"] = {"cfg": cfg, "store": store, "state": state}

    # ------------------------------------------------------------ request hooks

    def who():
        return "web"

    @app.before_request
    def guard():
        if request.endpoint in NO_CHECK_ENDPOINTS:
            return None
        if state["error"] and request.endpoint not in ("help_page",):
            return render_template("data_error.html", error=state["error"],
                                   backup_dir=cfg.backup_dir, db_path=cfg.db_path), 503
        if request.method == "POST":
            site = request.headers.get("Sec-Fetch-Site")
            if site and site not in ("same-origin", "none"):
                abort(403)
            token = session.get("csrf")
            sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
            if not token or not secrets.compare_digest(token, sent):
                return render_template("message.html", title="This form expired",
                                       message="Go back, reload the page and try again. If this keeps "
                                               "happening, cookies aren't being saved: on plain http:// "
                                               "SECURE_COOKIES must be false."), 400
        return None

    @app.after_request
    def headers(resp):
        # The shared testing-checklist script adds its own <style> element, so that one
        # page (it only shows the fixed list and a person's ticks) allows inline styles.
        styles = "'self' 'unsafe-inline'" if request.endpoint == "checklist_page" else "'self'"
        resp.headers.setdefault(
            "Content-Security-Policy",
            f"default-src 'self'; img-src 'self' data:; style-src {styles}; script-src 'self'; "
            "font-src 'self'; connect-src 'self'; manifest-src 'self'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if resp.mimetype == "text/html":
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    # ------------------------------------------------------------ template glue

    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
            session.permanent = True
        return session["csrf"]

    def form_id():
        return secrets.token_urlsafe(12)

    def already_sent():
        fid = request.form.get("form_id", "")
        return bool(fid) and fid in session.get("sent_forms", [])

    def mark_sent():
        fid = request.form.get("form_id", "")
        if fid:
            sent = session.get("sent_forms", [])[-49:]
            sent.append(fid)
            session["sent_forms"] = sent

    def url_with(**changes):
        args = request.args.to_dict()
        args.update({k: v for k, v in changes.items()})
        args = {k: v for k, v in args.items() if v not in (None, "")}
        return url_for(request.endpoint, **(request.view_args or {}), **args)

    def sort_link(key, current, desc, default_desc=False):
        if key == current:
            new = key if desc else "-" + key
        else:
            new = "-" + key if default_desc else key
        return url_with(sort=new, page=None)

    @app.context_processor
    def inject():
        return {
            "version": __version__,
            "csrf_token": csrf_token,
            "form_id": form_id,
            "today": cfg.today().isoformat(),
            "yesterday": cfg.yesterday().isoformat(),
            "url_with": url_with,
            "sort_link": sort_link,
            "static_v": lambda f: url_for("static", filename=f, v=__version__),
        }

    app.jinja_env.filters["fmt"] = logic.fmt_amount
    app.jinja_env.globals["fmt_qty"] = logic.fmt_qty

    def grams(amount, unit, name=""):
        g, exact = units.to_grams(amount, unit, name)
        return "" if g is None else f"{'' if exact else '≈ '}{g:.4g} g"
    app.jinja_env.globals["grams"] = grams
    app.jinja_env.globals["roles"] = logic.ROLES
    app.jinja_env.filters["ev"] = edit_value
    app.jinja_env.globals["rating_choices"] = RATING_CHOICES
    app.jinja_env.filters["rating_text"] = rating_text
    app.jinja_env.filters["dur"] = lambda lo, hi=None: timing.format_duration(lo, hi)
    app.jinja_env.filters["mins"] = timing.format_minutes
    app.jinja_env.filters["when"] = lambda v, ref=None: (
        timing.format_when(timing.parse_when(v), ref) if isinstance(v, str) and v else
        timing.format_when(v, ref) if v else "")
    app.jinja_env.filters["kb"] = lambda n: f"{n / 1024:.0f} KB" if n < 1024 * 1024 else f"{n / 1048576:.1f} MB"

    def saved(msg):
        flash(msg, "undo")

    def recipe_or_404(rid):
        r = store.recipe(rid)
        if r is None:
            abort(404)
        return r

    def bake_or_404(aid):
        a = store.attempt(aid)
        if a is None:
            abort(404)
        return a

    # ----------------------------------------------------------------- basics

    @app.get("/healthz")
    def healthz():
        if state["error"]:
            return jsonify(status="error", version=__version__, error=state["error"]), 503
        try:
            h = store.health()
        except Exception as e:  # noqa: BLE001 - report, don't crash
            return jsonify(status="error", version=__version__, error=str(e)), 503
        return jsonify(status="ok", version=__version__, recipes=h["recipes"],
                       bakes=h["bakes"], records=h["recipes"] + h["bakes"])

    @app.get("/manifest.webmanifest")
    def manifest():
        body = {
            "name": "Recipe Helper", "short_name": "Recipes", "start_url": "/",
            "scope": "/", "display": "standalone", "background_color": "#faf6f0",
            "theme_color": "#b4561f", "description": "Plan bakes and keep a bake log.",
            "icons": [
                {"src": url_for("static", filename="icon-192.png"), "sizes": "192x192", "type": "image/png"},
                {"src": url_for("static", filename="icon-512.png"), "sizes": "512x512", "type": "image/png"},
                {"src": url_for("static", filename="icon.svg"), "sizes": "any", "type": "image/svg+xml"},
            ],
        }
        return Response(json.dumps(body), mimetype="application/manifest+json")

    @app.get("/")
    def home():
        ov = store.overview()
        recipes, _ = store.recipe_list(sort="last", desc=True, per_page=8)
        return render_template("home.html", ov=ov, recipes=recipes, tab="home")

    @app.get("/help")
    def help_page():
        return render_template("help.html", tab="more")

    # ------------------------------------------------------------------ lists

    @app.get("/list")
    def list_page():
        settings = store.settings()
        view = "bakes" if request.args.get("view") == "bakes" else "recipes"
        q = request.args.get("q", "").strip()
        page = page_arg()
        if view == "recipes":
            sort, desc = parse_sort(request.args.get("sort"), RECIPE_SORTS, settings["recipes_sort"])
            rows, total = store.recipe_list(q=q, sort=sort, desc=desc, page=page,
                                            per_page=cfg.page_size)
            filters = {}
        else:
            sort, desc = parse_sort(request.args.get("sort"), BAKE_SORTS, settings["bakes_sort"])
            try:
                recipe_id = int(request.args.get("recipe") or 0) or None
            except ValueError:
                recipe_id = None
            try:
                min_rating = rating_value(request.args.get("min_rating"))
            except ValueError:
                min_rating = None
            dfrom = request.args.get("from") or None
            dto = request.args.get("to") or None
            dfrom = dfrom if dfrom and _iso(dfrom) else None
            dto = dto if dto and _iso(dto) else None
            unrated = request.args.get("unrated") == "1"
            review = request.args.get("review") == "1"
            rows, total = store.bake_list(q=q, recipe_id=recipe_id, min_rating=min_rating,
                                          date_from=dfrom, date_to=dto, unrated=unrated,
                                          sort=sort, desc=desc, page=page, per_page=cfg.page_size,
                                          review=review)
            filters = {"recipe": recipe_id, "min_rating": min_rating, "from": dfrom, "to": dto,
                       "unrated": unrated, "review": review}
        pages = max(1, math.ceil(total / cfg.page_size))
        all_recipes = [(r["id"], r["name"]) for r in store.recipe_list(per_page=10000)[0]] \
            if view == "bakes" else []
        return render_template("list.html", view=view, rows=rows, total=total, page=page,
                               pages=pages, sort=sort, desc=desc, q=q, filters=filters,
                               all_recipes=all_recipes, tab="list")

    @app.get("/add")
    def add():
        recipes, _ = store.recipe_list(sort="last", desc=True, per_page=10000)
        return render_template("add.html", recipes=recipes, tab="add")

    # ---------------------------------------------------------------- recipes

    def form_links(prefix):
        """Link rows -> ([{'label', 'url'}], errors)."""
        out, errs = [], {}
        for i, (u, l) in enumerate(zip(request.form.getlist(f"{prefix}_url"),
                                       request.form.getlist(f"{prefix}_label"))):
            u, l = u.strip(), l.strip()
            if not u and not l:
                continue
            if u and "://" not in u:
                u = "https://" + u
            if not URL_RE.match(u):
                errs[f"{prefix}_{i}"] = "That doesn't look like a web address (https://…)."
                continue
            out.append({"url": u, "label": l[:80]})
        return out, errs

    def link_rows(links, minimum=1):
        rows = [(l["url"], l.get("label", "")) for l in links]
        return rows + [("", "")] * max(0, minimum - len(rows))

    def step_rows(steps):
        return [(st["name"], timing.edit_text(st["min"], st["max"]), st["note"]) for st in steps]

    def form_steps():
        """Step rows and the pasted list -> (steps, rows, pasted, errors)."""
        f = request.form
        names, times, notes = f.getlist("step_name"), f.getlist("step_time"), f.getlist("step_note")
        n = len(names)
        times += [""] * (n - len(times))
        notes += [""] * (n - len(notes))
        steps, rows, errors = [], [], {}
        for i, (nm, tm, no) in enumerate(zip(names, times, notes)):
            nm, tm, no = nm.strip(), tm.strip(), no.strip()
            if not nm and not tm and not no:
                continue
            rows.append((nm, tm, no))
            if not nm:
                errors[f"step_{len(rows) - 1}"] = "Add the step's name."
                continue
            try:
                lo, hi = timing.parse_duration(tm)
            except ValueError as e:
                errors[f"step_{len(rows) - 1}"] = f"{nm}: {e}"
                continue
            steps.append({"name": nm[:120], "min": lo, "max": hi, "note": no[:500]})
        pasted = f.get("steps_paste", "")
        if pasted.strip():
            more, problems = timing.parse_steps_text(pasted)
            if problems:
                errors["steps_paste"] = " ".join(problems[:5])
            else:
                steps += more
                rows += step_rows(more)
                pasted = ""
        if len(steps) > 60:
            errors["steps"] = "That's a lot of steps — keep it to 60 or fewer."
        return steps, rows, pasted, errors

    def read_recipe_form(original=None):
        """-> (values, errors). values: name, servings, unit, notes, method,
        ingredients (per serving), meta, links, rows (for re-display)."""
        f = request.form
        errors = {}
        name = f.get("name", "").strip()
        if not name:
            errors["name"] = "Give the recipe a name."
        servings = num(f.get("servings"), "Servings", errors, "servings", min_value=0,
                       required=True, gt=True)
        notes = f.get("notes", "").strip()
        method = f.get("method", "").strip()
        mode = "percent" if f.get("amount_mode") == "percent" else "batch"
        flour_total = num(f.get("percent_flour"), "Flour for the batch", errors, "percent_flour",
                          required=(mode == "percent"), gt=True) if mode == "percent" else None
        cols = [f.getlist(k) for k in ("ing_name", "ing_amount", "ing_unit", "ing_role", "ing_pfh", "ing_sub")]
        n = len(cols[0])
        cols = [c + [""] * (n - len(c)) for c in cols]
        rows = list(zip(*cols)) if n else []
        totals, meta = {}, {}
        for i, (nm, a, u, role, pfh, sub) in enumerate(rows):
            nm = nm.strip()
            if not nm and not a.strip():
                continue
            if not nm:
                errors[f"ing_{i}"] = "Add the ingredient's name."
                continue
            if nm.lower() in {k.lower() for k in totals}:
                errors[f"ing_{i}"] = f"{nm} is listed twice."
                continue
            v = num(a, nm, errors, f"ing_{i}", required=True)
            if v is None:
                continue
            unit = units.normalize_unit(u) or "g"
            if mode == "percent" and flour_total:
                v, unit = v / 100.0 * flour_total, "g"
            ph = num(pfh, f"{nm} hydration", errors, f"ing_{i}") if pfh.strip() else None
            try:
                sub_id = int(sub) if sub else None
            except ValueError:
                sub_id = None
            totals[nm] = v
            meta[nm] = {"unit": unit, "role": role if role in logic.ROLES else "", "pf_h": ph,
                        "sub": sub_id}
        if not totals and not errors:
            errors["ingredients"] = "Add at least one ingredient."
        links, link_errs = form_links("link")
        errors.update(link_errs)
        steps, srows, pasted, step_errs = form_steps()
        errors.update(step_errs)
        ingredients = {}
        if servings:
            orig = original or {}
            for k, total in totals.items():
                per = total / servings
                # An untouched amount keeps its exact stored value.
                if (orig.get("servings") == servings and k in orig.get("ingredients", {})
                        and edit_value(orig["ingredients"][k] * servings) == edit_value(total)):
                    per = orig["ingredients"][k]
                ingredients[k] = per
        return {"name": name, "servings": servings, "unit": "g", "notes": notes, "method": method,
                "ingredients": ingredients, "meta": meta, "links": links, "rows": rows,
                "link_rows": [(l["url"], l["label"]) for l in links] or [("", "")],
                "steps": steps, "step_rows": srows, "steps_paste": pasted,
                "amount_mode": mode, "percent_flour": f.get("percent_flour", "")}, errors

    def recipe_form_page(values, errors, editing=None, conflict=None):
        rows = [tuple(r) + ("",) * (6 - len(r)) for r in values["rows"]]
        rows += [("", "", store.settings()["default_unit"], "", "", "")] * max(0, (2 if editing else 4) - len(rows))
        choices = [(i, n) for i, n in store.recipe_choices() if not editing or i != editing["id"]]
        return render_template("recipe_form.html", values=values, rows=rows, errors=errors,
                               editing=editing, conflict=conflict, units=UNITS,
                               ing_names=store.ingredient_names(), recipe_choices=choices,
                               link_rows=values.get("link_rows") or [("", "")],
                               step_rows=(values.get("step_rows") or [])
                               + [("", "", "")] * max(1, 3 - len(values.get("step_rows") or [])),
                               steps_paste=values.get("steps_paste", ""),
                               tab="add" if not editing else "list")

    @app.route("/recipes/new", methods=["GET", "POST"])
    def recipe_new():
        errors = {}
        values = {"name": "", "servings": "", "notes": "", "method": "", "rows": [],
                  "amount_mode": "batch", "percent_flour": ""}
        if request.method == "POST":
            if already_sent():
                flash("That was already saved (the form was sent twice).")
                return redirect(url_for("list_page"))
            values, errors = read_recipe_form()
            if not errors:
                try:
                    rid = store.create_recipe(values["name"], values["servings"],
                                              values["ingredients"], who(), notes=values["notes"],
                                              meta=values["meta"], method=values["method"],
                                              links=values["links"], steps=values["steps"])
                except InvalidData as e:
                    errors["name"] = str(e)
                else:
                    mark_sent()
                    saved(f"Saved “{values['name']}”.")
                    return redirect(url_for("recipe_page", rid=rid))
        return recipe_form_page(values, errors), (400 if errors else 200)

    @app.route("/recipes/<int:rid>/edit", methods=["GET", "POST"])
    def recipe_edit(rid):
        r = recipe_or_404(rid)
        errors, conflict = {}, None
        values = {"name": r["name"], "servings": edit_value(r["servings"]), "notes": r["notes"],
                  "method": r["method"], "amount_mode": "batch", "percent_flour": "",
                  "rows": [(k, edit_value(v * r["servings"]), r["meta"][k]["unit"], r["meta"][k]["role"],
                            edit_value(r["meta"][k]["pf_h"]) if r["meta"][k]["pf_h"] is not None
                            and not r["meta"][k]["sub"] else "",
                            str(r["meta"][k]["sub"] or ""))
                           for k, v in r["ingredients"].items()],
                  "link_rows": link_rows(r["links"]), "step_rows": step_rows(r["steps"]),
                  "steps_paste": ""}
        if request.method == "POST":
            if already_sent():
                flash("That was already saved (the form was sent twice).")
                return redirect(url_for("recipe_page", rid=rid))
            values, errors = read_recipe_form(original=r)
            if not errors:
                try:
                    store.update_recipe(rid, values["name"], values["servings"],
                                        values["ingredients"], who(),
                                        expected_rev=int(request.form.get("rev", 0) or 0),
                                        force=request.form.get("force") == "1",
                                        notes=values["notes"], meta=values["meta"],
                                        method=values["method"], links=values["links"],
                                        steps=values["steps"],
                                        needs_review=request.form.get("still_review") == "1",
                                        review_note=r["review_note"])
                except InvalidData as e:
                    errors["name"] = str(e)
                except Conflict as e:
                    conflict = e.current
                else:
                    mark_sent()
                    saved(f"Saved changes to “{values['name']}”.")
                    return redirect(url_for("recipe_page", rid=rid))
        return recipe_form_page(values, errors, editing=r, conflict=conflict), \
            (409 if conflict else 400 if errors else 200)

    def recipe_view(r):
        """Everything the recipe page and the clean card show."""
        rows, b = logic.baker_percentages(r["ingredients"], r["meta"])
        batch = {k: v * r["servings"] for k, v in r["ingredients"].items()}
        batch_rows, bb = logic.baker_percentages(batch, r["meta"])
        dough = b["flour"] > 0 and b["liquid"] > 0
        return {"pct": {x["name"]: x["pct"] for x in batch_rows} if dough else {},
                "breakdown": bb if dough else None,
                "hydration": 100 * bb["liquid"] / bb["flour"] if dough else None,
                "grams_total": logic.batch_grams(batch, r["meta"])[0],
                "steps_total": (sum(st["min"] for st in r["steps"]),
                                sum(st["max"] or st["min"] for st in r["steps"]))}

    @app.get("/recipes/<int:rid>")
    def recipe_page(rid):
        r = recipe_or_404(rid)
        attempts = store.attempts_for_recipe(rid)
        avg, best = logic.rating_summary(attempts)
        numbered = list(enumerate(attempts, 1))[::-1]
        return render_template("recipe.html", r=r, v=recipe_view(r), attempts=numbered, avg=avg,
                               best=best, tab="list")

    @app.get("/recipes/<int:rid>/timing")
    def recipe_timing(rid):
        """Clock times for every step, from a start time or back from an eating time."""
        r = recipe_or_404(rid)
        args = request.args
        mode = "end" if args.get("mode") == "end" else "start"
        use = "max" if args.get("use") == "max" else "min"
        raw = args.get("when", "").strip()
        errors, result, spread = {}, None, None
        now = cfg.now().replace(tzinfo=None, second=0, microsecond=0)
        now += timedelta(minutes=(-now.minute) % 5)
        when = raw or timing.when_text(now)
        if r["steps"] and (raw or args.get("go")):
            try:
                anchor = timing.parse_when(when)
            except ValueError:
                errors["when"] = "That isn't a date and time."
            else:
                result = timing.schedule(r["steps"], anchor, mode, use)
                if result["total_min"] != result["total_max"]:
                    a = timing.schedule(r["steps"], anchor, mode, "min")
                    b = timing.schedule(r["steps"], anchor, mode, "max")
                    spread = ({"lo": b["start"], "hi": a["start"]} if mode == "end"
                              else {"lo": a["end"], "hi": b["end"]})
        return render_template("timing.html", r=r, mode=mode, use=use, when=when, errors=errors,
                               result=result, spread=spread, tab="list")

    @app.get("/recipes/<int:rid>/card")
    def recipe_card(rid):
        r = recipe_or_404(rid)
        return render_template("recipe_card.html", r=r, v=recipe_view(r), tab="list")

    @app.get("/recipes/<int:rid>/share.txt")
    def recipe_share_text(rid):
        r = recipe_or_404(rid)
        return _share_response(sharing.recipe_text(r, recipe_view(r)), r["name"], "txt")

    @app.get("/recipes/<int:rid>/share.json")
    def recipe_share_json(rid):
        r = recipe_or_404(rid)
        return _share_response(_share_json(rid, None), r["name"], "json")

    @app.post("/recipes/<int:rid>/checked")
    def recipe_checked(rid):
        recipe_or_404(rid)
        store.mark_reviewed("recipe", rid, who())
        saved("Marked as checked.")
        return redirect(url_for("recipe_page", rid=rid))

    @app.route("/recipes/<int:rid>/delete", methods=["GET", "POST"])
    def recipe_delete(rid):
        r = recipe_or_404(rid)
        if request.method == "POST":
            store.delete_recipe(rid, who())
            saved(f"Deleted “{r['name']}”.")
            return redirect(url_for("list_page"))
        return render_template("confirm.html", title=f"Delete “{r['name']}”?",
                               message=(f"This also deletes its {r['attempt_count']} logged "
                                        f"bake{'s' if r['attempt_count'] != 1 else ''}. "
                                        "You can undo it from History."
                                        if r["attempt_count"] else
                                        "You can undo it from History."),
                               action=url_for("recipe_delete", rid=rid), button="Delete recipe",
                               back=url_for("recipe_page", rid=rid), tab="list")

    @app.get("/recipes/<int:rid>/plan")
    def plan(rid):
        r = recipe_or_404(rid)
        ratios, meta = r["ingredients"], r["meta"]
        args = request.args
        mode = args.get("mode") if args.get("mode") in ("target", "balls", "scale") else "max"
        errors, result = {}, None
        if args.get("go"):
            use_sdd = bool(args.get("use_sdd"))
            sdd = num(args.get("sdd"), "Discard amount", errors, "sdd", required=True, blank=0) \
                if use_sdd else 0
            target = available = None
            if mode == "target":
                target = num(args.get("target"), "Servings", errors, "target", required=True,
                             min_value=0.0001)
            elif mode == "balls":
                n_balls = num(args.get("balls"), "Number of balls", errors, "balls", required=True, gt=True)
                ball_g = num(args.get("ball_g"), "Weight of each ball", errors, "ball_g", required=True, gt=True)
                per_serving_g, missing = logic.batch_grams(ratios, meta)
                if per_serving_g is None and not errors:
                    errors["balls"] = ("Can't work out the dough weight: " + ", ".join(missing) +
                                       " isn't in grams or a unit that converts.")
                elif not errors:
                    target = n_balls * ball_g / per_serving_g
            elif mode == "scale":
                which = args.get("scale_ing")
                if which not in ratios:
                    errors["scale_ing"] = "Choose which ingredient to scale by."
                amount = num(args.get("scale_amt"), "Amount", errors, "scale_amt", required=True, gt=True)
                if not errors and not ratios[which]:
                    errors["scale_ing"] = f"{which} isn't used in this recipe, so it can't set the size."
                if not errors:
                    target = amount / ratios[which]
            else:
                available = {}
                for i, ing in enumerate(ratios):
                    available[ing] = num(args.get(f"have_{i}"), ing, errors, f"have_{i}",
                                         blank=float("inf"))
            if not errors:
                servings, amounts, warnings = logic.compute_plan(
                    ratios, use_sdd, sdd, target_servings=target, available=available, meta=meta)
                result = {
                    "servings": servings, "amounts": amounts, "warnings": warnings,
                    "hydration": logic.hydration(amounts, meta),
                    "limiting": logic.limiting_ingredient(ratios, available, servings)
                    if mode == "max" else None,
                    "total_g": logic.batch_grams(amounts, meta)[0],
                    "planned": json.dumps(amounts), "target": target,
                }
        return render_template("plan.html", r=r, args=args, mode=mode, errors=errors,
                               result=result, tab="list")

    # ------------------------------------------------------------------ bakes

    def bake_rows_from_recipe(steps):
        """Blank timing rows for a new bake: (name, started, took, note, planned)."""
        return [(st["name"], "", "", "", timing.edit_text(st["min"], st["max"])) for st in steps]

    def bake_rows_from_bake(a):
        return [(st["name"], st["start"] or "",
                 timing.edit_text(st["took"]) if st["took"] is not None else "", st["note"],
                 timing.edit_text(st["min"], st["max"]) if st["min"] is not None else "")
                for st in a["steps"]]

    def read_bake_steps(errors):
        """Timing rows of the bake form -> steps to store. Rows with nothing filled
        in (no start, no time taken, no note) are left out."""
        f = request.form
        cols = [f.getlist(k) for k in ("bstep_name", "bstep_start", "bstep_took", "bstep_note",
                                       "bstep_plan")]
        n = len(cols[0])
        cols = [c + [""] * (n - len(c)) for c in cols]
        steps, rows = [], []
        for i, (nm, st, tk, no, pl) in enumerate(zip(*cols)):
            nm, st, tk, no, pl = nm.strip(), st.strip(), tk.strip(), no.strip(), pl.strip()
            if not (nm or st or tk or no):
                continue
            rows.append((nm, st, tk, no, pl))
            if not (st or tk or no):
                continue
            if not nm:
                errors[f"bstep_{len(rows) - 1}"] = "Add the step's name."
                continue
            start = took = lo = hi = None
            if st:
                try:
                    start = timing.when_text(timing.parse_when(st))
                except ValueError:
                    errors[f"bstep_{len(rows) - 1}"] = f"{nm}: that isn't a date and time."
                    continue
            if tk:
                try:
                    took, top = timing.parse_duration(tk)
                except ValueError as e:
                    errors[f"bstep_{len(rows) - 1}"] = f"{nm}: {e}"
                    continue
                if top is not None:
                    errors[f"bstep_{len(rows) - 1}"] = f"{nm}: enter the one time it really took, not a range."
                    continue
            if pl:
                try:
                    lo, hi = timing.parse_duration(pl)
                except ValueError:
                    lo = hi = None
            steps.append({"name": nm[:120], "min": lo, "max": hi, "note": no[:500],
                          "start": start, "took": took})
        if len(steps) > 60:
            errors["bsteps"] = "That's a lot of steps — keep it to 60 or fewer."
        g.bstep_rows = rows
        return steps

    def bake_steps_view(a):
        """A bake's timing for display: planned against what happened."""
        rows, took_total = [], 0
        starts, ends = [], []
        for st in a["steps"]:
            start = timing.parse_when(st["start"]) if st["start"] else None
            end = start + timedelta(minutes=st["took"]) if start and st["took"] is not None else None
            if start:
                starts.append(start)
            if end:
                ends.append(end)
            if st["took"] is not None:
                took_total += st["took"]
            note = ""
            if st["took"] is not None and st["min"] is not None:
                hi = st["max"] if st["max"] is not None else st["min"]
                if st["took"] < st["min"]:
                    note = f"{timing.format_minutes(st['min'] - st['took'])} shorter"
                elif st["took"] > hi:
                    note = f"{timing.format_minutes(st['took'] - hi)} longer"
                else:
                    note = "as planned" if st["max"] is None else "within the range"
            rows.append({"name": st["name"], "note": st["note"], "planned": timing.format_duration(st["min"], st["max"]),
                         "start": start, "end": end, "took": st["took"], "diff": note})
        elapsed = (max(ends) - min(starts)).total_seconds() / 60 if starts and ends else None
        return {"rows": rows, "took_total": took_total or None, "elapsed": elapsed,
                "first": min(starts) if starts else None}

    def read_bake_form(order, planned, ratios, original_amounts=None):
        f = request.form
        errors = {}
        d = _iso(f.get("date", ""))
        if not d:
            errors["date"] = "Pick the date you mixed it."
        eaten = _iso(f.get("eaten_on", "")) if f.get("eaten_on", "").strip() else None
        if f.get("eaten_on", "").strip() and not eaten:
            errors["eaten_on"] = "That isn't a date."
        actual, unit_map = {}, {}
        for i, ing in enumerate(order):
            raw = f.get(f"amt_{i}", "")
            if ing in planned and raw.strip() == logic.prefill(planned[ing]):
                actual[ing] = planned[ing]   # untouched: keep the exact planned amount
                continue
            if original_amounts and ing in original_amounts and \
                    raw.strip() == edit_value(original_amounts[ing]):
                actual[ing] = original_amounts[ing]
                continue
            v = num(raw, ing, errors, f"amt_{i}")
            if v is not None:
                actual[ing] = v
        extras = list(zip(f.getlist("extra_name"), f.getlist("extra_amount"), f.getlist("extra_unit")
                          + [""] * len(f.getlist("extra_name"))))
        for i, (n, a, u) in enumerate(extras):
            n = n.strip()
            if not n and not a.strip():
                continue
            if not n:
                errors[f"extra_{i}"] = "Add the ingredient's name."
                continue
            if n in actual:
                errors[f"extra_{i}"] = f"{n} is already listed above."
                continue
            v = num(a, n, errors, f"extra_{i}", required=True)
            if v is not None:
                actual[n] = v
                unit_map[n] = units.normalize_unit(u) or "g"
        servings = num(f.get("servings"), "Servings made", errors, "servings")
        rating = rating_value(f.get("rating", ""))
        links, link_errs = form_links("link")
        errors.update(link_errs)
        bsteps = read_bake_steps(errors)
        if not actual and not errors and f.get("no_amounts") != "1":
            errors["amounts"] = "Enter at least one amount you used (or tick “I didn't record amounts”)."
        return {"date": d, "eaten_on": eaten, "amounts": actual, "units": unit_map,
                "servings": servings, "rating": rating, "notes": f.get("notes", "").strip(),
                "changes": f.get("changes", "").strip(), "links": links, "steps": bsteps}, errors, \
            [(n, a, u) for n, a, u in extras]

    def bake_fields(order, planned, r, values, bake_units=None):
        ratios = r["ingredients"]
        return [{"i": i, "name": ing, "value": values[i], "planned": planned.get(ing),
                 "unit": (bake_units or {}).get(ing) or r["meta"].get(ing, {}).get("unit") or "g",
                 "label": "Sourdough discard (sdd)" if ing == "sdd" and ing not in ratios else ing}
                for i, ing in enumerate(order)]

    def bake_form_page(r, fields, extras, errors, form, editing=None, conflict=None,
                       planned_json="", dup=False, links=None, step_rows=None):
        while len(extras) < (1 if editing else 2):
            extras.append(("", "", "g"))
        return render_template("bake_form.html", r=r, fields=fields, extras=extras, errors=errors,
                               form=form, editing=editing, conflict=conflict, dup=dup,
                               planned_json=planned_json, units=UNITS,
                               link_rows=link_rows(links or [], 1),
                               bstep_rows=step_rows if step_rows is not None else g.get("bstep_rows", []),
                               ing_names=store.ingredient_names(),
                               tab="add" if not editing else "list")

    @app.route("/bakes/new", methods=["GET", "POST"])
    def bake_new():
        src = request.form if request.method == "POST" else request.args
        try:
            rid = int(src.get("recipe") or 0)
        except ValueError:
            rid = 0
        if not rid:
            return redirect(url_for("add"))
        r = recipe_or_404(rid)
        ratios = r["ingredients"]
        planned = parse_planned(src.get("planned"))
        order = list(ratios) + [k for k in planned if k not in ratios]
        errors, extras, dup, links = {}, [], False, []
        if request.method == "POST":
            if already_sent():
                flash("That bake was already saved (the form was sent twice).")
                return redirect(url_for("recipe_page", rid=rid))
            a, errors, extras = read_bake_form(order, planned, ratios)
            links = a["links"]
            if not errors and request.form.get("confirm_dup") != "1" and \
                    store.same_bake_exists(rid, a["date"], a["amounts"]):
                dup = True
                errors["dup"] = ("You already logged a bake of this recipe on this date with exactly "
                                 "these amounts. Tick the box below if you really made it twice.")
            if not errors:
                if planned:
                    a["planned"] = planned
                aid = store.create_attempt(rid, a, who())
                mark_sent()
                saved("Bake logged.")
                return redirect(url_for("bake_page", aid=aid))
            values = [request.form.get(f"amt_{i}", "") for i in range(len(order))]
        else:
            values = [logic.prefill(planned[ing]) if ing in planned else "" for ing in order]
        return bake_form_page(r, bake_fields(order, planned, r, values), extras, errors,
                              request.form, planned_json=json.dumps(planned) if planned else "",
                              dup=dup, links=links,
                              step_rows=None if request.method == "POST"
                              else bake_rows_from_recipe(r["steps"])), (400 if errors else 200)

    @app.route("/bakes/<int:aid>/edit", methods=["GET", "POST"])
    def bake_edit(aid):
        a = bake_or_404(aid)
        r = recipe_or_404(a["recipe_id"])
        ratios = r["ingredients"]
        planned = a.get("planned") or {}
        order = list(ratios) + [k for k in planned if k not in ratios]
        errors, conflict = {}, None
        if request.method == "POST":
            if already_sent():
                flash("That was already saved (the form was sent twice).")
                return redirect(url_for("bake_page", aid=aid))
            vals, errors, extras = read_bake_form(order, {}, ratios, original_amounts=a["amounts"])
            links = vals["links"]
            if not errors:
                vals["needs_review"] = request.form.get("still_review") == "1"
                vals["review_note"] = a["review_note"]
                vals["units"] = {**{k: u for k, u in a["units"].items() if k in vals["amounts"]},
                                 **vals["units"]}
                try:
                    store.update_attempt(aid, vals, who(),
                                         expected_rev=int(request.form.get("rev", 0) or 0),
                                         force=request.form.get("force") == "1")
                except Conflict as e:
                    conflict = e.current
                else:
                    mark_sent()
                    saved("Saved changes to the bake.")
                    return redirect(url_for("bake_page", aid=aid))
            values = [request.form.get(f"amt_{i}", "") for i in range(len(order))]
            form = request.form
        else:
            values = [edit_value(a["amounts"].get(ing)) for ing in order]
            extras = [(k, edit_value(v), a["units"].get(k, "g")) for k, v in a["amounts"].items()
                      if k not in order]
            links = a["links"]
            g.bstep_rows = bake_rows_from_bake(a) or bake_rows_from_recipe(r["steps"])
            form = {"date": a["date"], "eaten_on": a["eaten_on"] or "", "rating": rating_text(a["rating"]),
                    "servings": edit_value(a["servings"]), "notes": a["notes"],
                    "changes": a["changes"], "still_review": "1" if a["needs_review"] else ""}
        return bake_form_page(r, bake_fields(order, planned, r, values, a["units"]), extras, errors,
                              form, editing=a, conflict=conflict, links=links), \
            (409 if conflict else 400 if errors else 200)

    @app.get("/bakes/<int:aid>")
    def bake_page(aid):
        a = bake_or_404(aid)
        r = recipe_or_404(a["recipe_id"])
        idx = store.attempt_position(r["id"], a["date"], aid)
        label, rows, skipped = logic.compare_attempt(a, r["ingredients"])
        return render_template("bake.html", r=r, a=a, idx=idx, label=label, rows=rows,
                               skipped=skipped, total=r["attempt_count"],
                               tv=bake_steps_view(a) if a["steps"] else None, tab="list")

    @app.get("/bakes/<int:aid>/share.txt")
    def bake_share_text(aid):
        a = bake_or_404(aid)
        r = recipe_or_404(a["recipe_id"])
        _, rows, _ = logic.compare_attempt(a, r["ingredients"])
        return _share_response(sharing.bake_text(r, a, rows, bake_steps_view(a) if a["steps"] else None),
                               f"{r['name']} {a['date']}", "txt")

    @app.get("/bakes/<int:aid>/share.json")
    def bake_share_json(aid):
        a = bake_or_404(aid)
        r = recipe_or_404(a["recipe_id"])
        return _share_response(_share_json(r["id"], aid), f"{r['name']} {a['date']}", "json")

    @app.post("/bakes/<int:aid>/checked")
    def bake_checked(aid):
        bake_or_404(aid)
        store.mark_reviewed("bake", aid, who())
        saved("Marked as checked.")
        return redirect(url_for("bake_page", aid=aid))

    @app.route("/bakes/<int:aid>/delete", methods=["GET", "POST"])
    def bake_delete(aid):
        a = bake_or_404(aid)
        r = recipe_or_404(a["recipe_id"])
        if request.method == "POST":
            store.delete_attempt(aid, who())
            saved(f"Deleted the bake from {a['date']}.")
            return redirect(url_for("recipe_page", rid=r["id"]))
        return render_template("confirm.html", title="Delete this bake?",
                               message=f"{r['name']}, baked {a['date']}. You can undo it from History.",
                               action=url_for("bake_delete", aid=aid), button="Delete bake",
                               back=url_for("bake_page", aid=aid), tab="list")

    # ---------------------------------------------------------------- reports

    @app.get("/reports")
    def reports():
        try:
            rid = int(request.args.get("recipe") or 0) or None
        except ValueError:
            rid = None
        rows = store.recipe_report()
        cols = {"name": lambda x: x["name"].lower(), "bakes": lambda x: x["n_bakes"],
                "rating": lambda x: x["avg_rating"], "best": lambda x: x["best_rating"],
                "hydration": lambda x: x["avg_hydration"], "last": lambda x: x["last_baked"]}
        sort, desc = parse_sort(request.args.get("sort"), cols, "name")
        present = [x for x in rows if cols[sort](x) is not None]
        missing = [x for x in rows if cols[sort](x) is None]
        present.sort(key=cols[sort], reverse=desc)
        rows = present + missing
        points = store.chart_points(rid)
        return render_template("reports.html", rows=rows, sort=sort, desc=desc, rid=rid,
                               recipes=[(x["id"], x["name"]) for x in store.recipe_report()],
                               points=points,
                               chart_time=charts.rating_over_time(points),
                               chart_scatter=charts.hydration_vs_rating(points), tab="reports")

    # ------------------------------------------------------------ more/settings

    @app.get("/more")
    def more():
        return render_template("more.html", tab="more", undo=store.last_undoable())

    @app.route("/settings", methods=["GET", "POST"])
    def settings_page():
        settings = store.settings()
        if request.method == "POST":
            new = {}
            rs = request.form.get("recipes_sort", "")
            bs = request.form.get("bakes_sort", "")
            if rs.lstrip("-") in RECIPE_SORTS:
                new["recipes_sort"] = rs
            if bs.lstrip("-") in BAKE_SORTS:
                new["bakes_sort"] = bs
            unit = units.normalize_unit(request.form.get("default_unit", ""))[:12]
            new["default_unit"] = unit or "g"
            keep = request.form.get("backup_keep", "").strip()
            if keep.isdigit():
                new["backup_keep"] = str(min(int(keep), 10000))
            store.set_settings(new, who())
            saved("Settings saved.")
            return redirect(url_for("settings_page"))
        return render_template("settings.html", settings=settings, backups=store.list_backups(),
                               cfg=cfg, units=UNITS, backup_keep=store.backup_keep(), tab="more")

    @app.post("/backups/new")
    def backup_new():
        name = store.backup("manual")
        flash(f"Backup made: {name}")
        return redirect(url_for("settings_page") + "#backups")

    @app.get("/backups/<name>")
    def backup_download(name):
        try:
            path = store.backup_path(name)
        except NotFound:
            abort(404)
        return send_file(path, as_attachment=True, download_name=name,
                         mimetype="application/vnd.sqlite3", max_age=0)

    @app.route("/backups/<name>/restore", methods=["GET", "POST"])
    def backup_restore(name):
        try:
            store.backup_path(name)
        except NotFound:
            abort(404)
        if request.method == "POST":
            try:
                safety = store.restore(name, who())
            except InvalidData as e:
                flash(str(e))
                return redirect(url_for("settings_page") + "#backups")
            saved(f"Restored {name}. Your data from just before is saved as {safety}.")
            return redirect(url_for("home"))
        return render_template("confirm.html", title="Restore this backup?",
                               message=(f"Your recipes and bakes will go back to {name}. "
                                        "The current data is backed up first, so you can undo this."),
                               action=url_for("backup_restore", name=name), button="Restore",
                               back=url_for("settings_page"), tab="more")

    def _share_json(rid, aid):
        """This app's own export, cut down to one recipe (and one bake, if given)."""
        data = store.export_data()
        data["recipes"] = [dict(x, bakes=[b for b in x["bakes"] if aid is not None and b["id"] == aid])
                           for x in data["recipes"] if x["id"] == rid]
        return json.dumps(data, indent=2, ensure_ascii=False)

    def _share_response(body, title, kind):
        safe = "".join(ch if ch.isalnum() or ch in " ._-" else "" for ch in title).strip() or "recipe"
        if request.args.get("download") or kind == "json":
            return _download(body, f"{safe}.{kind}",
                             "application/json" if kind == "json" else "text/plain; charset=utf-8")
        return Response(body, mimetype="text/plain")

    def _download(body, filename, mimetype):
        resp = Response(body, mimetype=mimetype)
        resp.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        return resp

    @app.get("/export/recipehelper.json")
    def export_json():
        return _download(json.dumps(store.export_data(), indent=2, ensure_ascii=False),
                         f"recipehelper-{cfg.today().isoformat()}.json", "application/json")

    @app.get("/export/bakes.csv")
    def export_bakes():
        return _download("﻿" + store.export_bakes_csv(),
                         f"recipehelper-bakes-{cfg.today().isoformat()}.csv", "text/csv")

    @app.get("/export/recipes.csv")
    def export_recipes():
        return _download("﻿" + store.export_recipes_csv(),
                         f"recipehelper-recipes-{cfg.today().isoformat()}.csv", "text/csv")

    @app.get("/import/template/<kind>.csv")
    def import_template(kind):
        if kind == "bakes":
            body = ("date mixed,date eaten,recipe,rating,servings,changes,notes,links,"
                    "flour (g),water (g),salt (g),yeast (g),oil (g),vwg (g),sdd (g)\n"
                    "2026-11-01,2026-11-02,Thin and crispy,4,3,Used 10 g more salt,"
                    "Great crust,https://example.com/recipe,522,240,9,1.125,48,11,\n")
        elif kind == "recipes":
            body = ("recipe,servings,ingredient,amount,unit,role,starter hydration,made from,links,method,notes\n"
                    "Thin and crispy,3,flour,522,g,,,,https://example.com/recipe,Mix; rest 1 h; bake 8 min.,\n"
                    "Thin and crispy,3,water,240,g,,,,,,\n"
                    "Thin and crispy,3,salt,9,g,,,,,,\n"
                    "Thin and crispy,3,active starter,100,g,starter,100,,,,\n")
        else:
            abort(404)
        return _download("\ufeff" + body, f"recipehelper-{kind}-template.csv", "text/csv")

    # ---------------------------------------------------------------- history

    @app.get("/history")
    def history():
        return render_template("history.html", changes=store.history(200),
                               undo=store.last_undoable(), tab="more")

    @app.post("/history/undo")
    def undo():
        if already_sent():
            flash("That undo was already done.")
            return redirect(url_for("history"))
        try:
            ch = store.undo_last(who())
        except NotFound:
            flash("There's nothing to undo.")
        except InvalidData as e:
            flash(str(e))
        else:
            mark_sent()
            flash(f"Undone: {ch['summary']}")
        return redirect(request.form.get("next") or url_for("history"))

    # ---------------------------------------------------------- offline (read only)

    OFFLINE_FILES = ("app.css", "app.js", "offline.js", "icon.svg", "icon-192.png", "icon-512.png",
                     "favicon-32.png", "apple-touch-icon.png")

    def _offline_cache_name():
        h = hashlib.sha256()
        for name in OFFLINE_FILES + ("sw.js",):
            with open(os.path.join(app.static_folder, name), "rb") as f:
                h.update(name.encode() + b"\0" + f.read())
        return f"rh-{__version__}-{h.hexdigest()[:10]}"

    offline_cache = _offline_cache_name()

    def _nocache(resp):
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.get("/sw.js")
    def service_worker():
        with open(os.path.join(app.static_folder, "sw.js"), encoding="utf-8") as f:
            body = f.read().replace("__CACHE__", offline_cache)
        resp = Response(body, mimetype="text/javascript")
        resp.headers["Service-Worker-Allowed"] = "/"
        return _nocache(resp)

    @app.get("/offline/assets.json")
    def offline_assets():
        urls = [url_for("static", filename=n, v=__version__) for n in OFFLINE_FILES]
        urls.append(url_for("manifest"))
        return _nocache(jsonify(urls))

    @app.get("/offline/pages.json")
    def offline_pages():
        """Every page worth keeping on a device: the main pages, each recipe and each bake."""
        if state["error"]:
            return _nocache(jsonify([]))
        rids, aids = store.all_ids()
        urls = [url_for("home"), url_for("reports"), url_for("more"), url_for("help_page"),
                url_for("history"), url_for("list_page"), url_for("list_page", view="bakes")]
        per = max(1, cfg.page_size)
        for view, n in (("recipes", len(rids)), ("bakes", len(aids))):
            for pg in range(2, min((n - 1) // per + 1, 20) + 1):
                urls.append(url_for("list_page", view=view, page=pg))
        for r in rids:
            urls += [url_for("recipe_page", rid=r), url_for("recipe_card", rid=r),
                     url_for("recipe_timing", rid=r)]
        for a in aids:
            urls.append(url_for("bake_page", aid=a))
        return _nocache(jsonify(urls))

    @app.context_processor
    def offline_info():
        return {"offline_cache": offline_cache}

    # ------------------------------------------------------- testing checklist

    def _checklist_file():
        return os.path.join(cfg.data_dir, "testing-checklist.json")

    @app.get("/checklist")
    def checklist_page():
        return render_template("checklist.html", tab="more")

    @app.get("/test-checklist.json")
    def checklist_list():
        return send_from_directory(app.static_folder, "test-checklist.json", mimetype="application/json",
                                   max_age=0)

    @app.get("/checklist/results")
    def checklist_results():
        try:
            with open(_checklist_file(), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        return jsonify(data if isinstance(data, dict) else {})

    @app.post("/checklist/save")
    def checklist_save():
        body = request.get_json(silent=True) or {}
        item, entry = body.get("id"), body.get("entry")
        if not isinstance(item, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,59}", item):
            abort(400)
        if entry is not None and not (isinstance(entry, dict) and entry.get("result") in ("pass", "problem")):
            abort(400)
        try:
            with open(_checklist_file(), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        if entry is None:
            data.pop(item, None)
        else:
            data[item] = {k: entry.get(k) for k in ("result", "note", "rev", "version", "by", "at")}
            data[item]["note"] = str(data[item]["note"] or "")[:500]
        tmp = _checklist_file() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, _checklist_file())
        return jsonify({"ok": True})

    # ----------------------------------------------------------------- import

    @app.route("/import", methods=["GET", "POST"])
    def import_start():
        errors = {}
        if request.method == "POST":
            how = request.form.get("how", "paste")
            kind = request.form.get("kind", "auto")
            if kind not in ("auto", "bakes", "recipes"):
                kind = "auto"
            try:
                if how == "paste":
                    text = request.form.get("text", "")
                    if not text.strip():
                        raise ValueError("Paste a table first, including its header row.")
                    if len(text) > importer.MAX_TEXT:
                        raise ValueError("That's too much text (over 2 MB).")
                    job = importer.new_job(cfg, kind, "pasted table", text=text, us_dates=cfg.us_dates)
                else:
                    up = request.files.get("file")
                    if up is None or not up.filename:
                        raise ValueError("Choose a file first.")
                    raw = up.read()
                    text = importer.decode_upload(raw)
                    fname = up.filename.rsplit("/", 1)[-1][:80]
                    if how == "json" or fname.lower().endswith(".json") or text.lstrip().startswith(("{", "[")):
                        job = importer.new_job(cfg, "json", fname, data=text, us_dates=cfg.us_dates)
                    else:
                        job = importer.new_job(cfg, kind, fname, text=text, us_dates=cfg.us_dates)
            except ValueError as e:
                errors["import"] = str(e)
            else:
                return redirect(url_for("import_preview", token=job["token"]))
        return render_template("import.html", errors=errors, form=request.form, tab="more"), \
            (400 if errors else 200)

    @app.route("/import/<token>", methods=["GET", "POST"])
    def import_preview(token):
        try:
            job = importer.load_job(cfg, token)
        except KeyError:
            flash("That import has expired or was already done. Start again.")
            return redirect(url_for("import_start"))
        if request.method == "POST":
            f = request.form
            if f.get("mode") in ("skip", "update", "add"):
                job["mode"] = f["mode"]
            if f.get("dates") in ("us", "eu"):
                job["us_dates"] = f["dates"] == "us"
            if f.get("kind") in ("bakes", "recipes") and job["kind"] != "json":
                if f["kind"] != job["kind"]:
                    job["mapping"] = None
                    job["kind"] = f["kind"]
                else:
                    maps = [f.get(f"map_{i}", "ignore") for i in range(int(f.get("ncols", 0) or 0))]
                    if maps:
                        job["mapping"] = maps
            job["default_recipe"] = f.get("default_recipe", "")
            year = f.get("start_year", "").strip()
            job["start_year"] = int(year) if year.isdigit() and 1900 <= int(year) <= 2200 else None
            if f.get("dups_shown") == "1":
                job["force_lines"] = [int(x) for x in f.getlist("force_line") if x.isdigit()]
            importer.save_job(cfg, job)
            if f.get("action") == "cancel":
                importer.drop_job(cfg, token)
                flash("Import cancelled. Nothing was changed.")
                return redirect(url_for("import_start"))
            if f.get("action") == "confirm":
                if already_sent():
                    flash("That import was already done.")
                    return redirect(url_for("history"))
                pv = importer.build_preview(store, job)
                if not pv["can_import"]:
                    flash("Nothing to import yet: fix the problems shown below.")
                    return redirect(url_for("import_preview", token=token))
                counts, safety = store.apply_import(pv["actions"], who(), job["source"])
                importer.drop_job(cfg, token)
                mark_sent()
                done = ", ".join(f"{v} {k}" for k, v in counts.items() if v) or "nothing changed"
                saved(f"Imported: {done}. A backup from just before is saved as {safety}.")
                return redirect(url_for("history"))
            return redirect(url_for("import_preview", token=token))
        if job["kind"] == "auto":
            _, headers, _ = importer.read_table(job["text"] or "")
            job["kind"] = importer.guess_kind(headers)
            importer.save_job(cfg, job)
        pv = importer.build_preview(store, job)
        return render_template("import_preview.html", job=job, pv=pv,
                               recipe_names=store.recipe_names(), tab="more")

    # ----------------------------------------------------------------- errors

    @app.errorhandler(404)
    def not_found(e):
        return render_template("message.html", title="Not found",
                               message="That page doesn't exist (or was deleted)."), 404

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("message.html", title="Blocked",
                               message="That request came from another website, so it was refused."), 403

    @app.errorhandler(413)
    def too_big(e):
        return render_template("message.html", title="Too big",
                               message="That upload is over 4 MB."), 413

    return app


def _iso(s):
    try:
        return date.fromisoformat((s or "").strip()).isoformat()
    except ValueError:
        return None
