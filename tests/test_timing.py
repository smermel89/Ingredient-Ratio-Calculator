"""v2.2.0: half-star ratings and step-by-step timing."""
import json
import re
import sqlite3
from datetime import datetime

import pytest

from conftest import post
from recipehelper import importer, timing
from recipehelper.storage import Store
from test_web import make_bread, store_of


# --------------------------------------------------------------- durations

@pytest.mark.parametrize("text,want", [
    ("30", (30, None)), ("30 min", (30, None)), ("1h30", (90, None)), ("1 h 30 min", (90, None)),
    ("90m", (90, None)), ("1.5 h", (90, None)), ("1,5 h", (90, None)), ("2 days", (2880, None)),
    ("1d 12h", (2160, None)), ("12-36 h", (720, 2160)), ("12–36h", (720, 2160)),
    ("12 to 36 hours", (720, 2160)), ("30 min - 1 h", (30, 60)), ("10-20", (10, 20)),
    ("3-2 h", (120, 180)), ("2h", (120, None)), ("45min", (45, None)),
])
def test_parse_duration(text, want):
    assert timing.parse_duration(text) == want


@pytest.mark.parametrize("text", ["", "abc", "5 x", "100 d", "1-2-3", "h"])
def test_parse_duration_rejects(text):
    with pytest.raises(ValueError):
        timing.parse_duration(text)


@pytest.mark.parametrize("lo,hi,want", [
    (30, None, "30 min"), (90, None, "1 h 30 min"), (1440, None, "1 d"), (2160, None, "1 d 12 h"),
    (720, 2160, "12–36 h"), (30, 60, "30 min – 1 h"), (60, 60, "1 h"),
])
def test_format_duration(lo, hi, want):
    assert timing.format_duration(lo, hi) == want


@pytest.mark.parametrize("lo,hi", [(30, None), (90, None), (720, 2160), (45, 75), (1440, 2880)])
def test_edit_text_parses_back(lo, hi):
    assert timing.parse_duration(timing.edit_text(lo, hi)) == (lo, hi)


# ------------------------------------------------------------ pasted steps

def test_parse_steps_text_forms():
    steps, problems = timing.parse_steps_text(
        "Autolyse - 30 min\n"
        "Fold x4 | 2 h | every 30 min\n"
        "1. Shape\t20 min\tgently\n"
        "- Cold proof - 12-36 h - in the fridge\n"
        "Pre-heat oven - 45 min\n"
        "Final proof 1h30\n"
        "Mix 2 doughs 30 min\n")
    assert problems == []
    assert [(s["name"], s["min"], s["max"], s["note"]) for s in steps] == [
        ("Autolyse", 30, None, ""), ("Fold x4", 120, None, "every 30 min"),
        ("Shape", 20, None, "gently"), ("Cold proof", 720, 2160, "in the fridge"),
        ("Pre-heat oven", 45, None, ""), ("Final proof", 90, None, ""), ("Mix 2 doughs", 30, None, "")]


def test_parse_steps_text_reports_lines_without_a_time():
    steps, problems = timing.parse_steps_text("Autolyse - 30 min\nRest\n\nBake | soon")
    assert [s["name"] for s in steps] == ["Autolyse"] and len(problems) == 2
    assert "Rest" in problems[0] and "Bake" in problems[1]


# ---------------------------------------------------------------- schedule

STEPS = [{"name": "Autolyse", "min": 30, "max": None, "note": ""},
         {"name": "Cold proof", "min": 720, "max": 2160, "note": "fridge"},
         {"name": "Bake", "min": 45, "max": None, "note": ""}]


def test_schedule_forwards_and_backwards():
    start = datetime(2026, 12, 20, 9, 0)
    f = timing.schedule(STEPS, start, "start")
    assert [r["start"] for r in f["rows"]] == [datetime(2026, 12, 20, 9, 0), datetime(2026, 12, 20, 9, 30),
                                               datetime(2026, 12, 20, 21, 30)]
    assert f["end"] == datetime(2026, 12, 20, 22, 15) and (f["total_min"], f["total_max"]) == (795, 2235)
    longest = timing.schedule(STEPS, start, "start", "max")
    assert longest["end"] == datetime(2026, 12, 21, 22, 15)
    b = timing.schedule(STEPS, datetime(2026, 12, 21, 19, 0), "end")
    assert b["end"] == datetime(2026, 12, 21, 19, 0) and b["start"] == datetime(2026, 12, 21, 5, 45)
    assert b["rows"][1]["range"] == "12–36 h"
    # going back with the longest times starts earlier
    assert timing.schedule(STEPS, datetime(2026, 12, 21, 19, 0), "end", "max")["start"] < b["start"]


def test_schedule_with_no_steps():
    t = datetime(2026, 12, 20, 9, 0)
    s = timing.schedule([], t)
    assert s["rows"] == [] and s["start"] == t and s["end"] == t


def test_when_text_round_trip():
    dt = timing.parse_when("2026-12-20 09:05")
    assert timing.when_text(dt) == "2026-12-20T09:05"
    assert timing.format_when(dt) == "Sun Dec 20, 9:05 am"
    assert timing.format_when(dt, dt) == "9:05 am"
    with pytest.raises(ValueError):
        timing.parse_when("tomorrow")


# ------------------------------------------------------------------ storage

def test_steps_saved_updated_undone(store):
    rid = store.create_recipe("Baguette", 2, {"flour": 250}, "t", steps=STEPS)
    assert [(s["name"], s["min"], s["max"]) for s in store.recipe(rid)["steps"]] == [
        ("Autolyse", 30, None), ("Cold proof", 720, 2160), ("Bake", 45, None)]
    store.update_recipe(rid, "Baguette", 2, {"flour": 250}, "t", steps=[STEPS[0]])
    assert len(store.recipe(rid)["steps"]) == 1
    store.update_recipe(rid, "Baguette", 2, {"flour": 250}, "t")        # steps=None leaves them
    assert len(store.recipe(rid)["steps"]) == 1
    store.update_recipe(rid, "Baguette", 2, {"flour": 250}, "t", steps=[])
    assert store.recipe(rid)["steps"] == []
    store.undo_last("t")
    assert len(store.recipe(rid)["steps"]) == 1
    store.undo_last("t")
    assert store.recipe(rid)["steps"] == [] or len(store.recipe(rid)["steps"]) == 1


def test_deleting_removes_steps_and_undo_brings_them_back(store):
    rid = store.create_recipe("Baguette", 2, {"flour": 250}, "t", steps=STEPS)
    aid = store.create_attempt(rid, {"date": "2026-12-01", "amounts": {"flour": 250},
                                     "steps": [{"name": "Autolyse", "min": 30, "max": None, "note": "wet hands",
                                                "start": "2026-12-01T09:00", "took": 35}]}, "t")
    store.delete_recipe(rid, "t")
    with store.conn() as c:
        assert c.execute("SELECT COUNT(*) FROM steps").fetchone()[0] == 0
    store.undo_last("t")
    r = store.recipe_by_name("Baguette")
    assert len(r["steps"]) == 3
    a = store.attempts_for_recipe(r["id"])[0]
    assert a["steps"][0]["took"] == 35 and a["steps"][0]["start"] == "2026-12-01T09:00"
    store.delete_attempt(a["id"], "t")
    with store.conn() as c:
        assert c.execute("SELECT COUNT(*) FROM steps WHERE owner = 'bake'").fetchone()[0] == 0


def test_bake_steps_saved_and_edited(store):
    rid = store.create_recipe("Baguette", 2, {"flour": 250}, "t", steps=STEPS)
    aid = store.create_attempt(rid, {"date": "2026-12-01", "amounts": {"flour": 250}}, "t")
    assert store.attempts_for_recipe(rid)[0]["steps"] == []
    a = store.attempts_for_recipe(rid)[0]
    a = dict(a, steps=[{"name": "Bake", "min": 45, "max": None, "note": "steam", "start": None, "took": 50}])
    store.update_attempt(aid, a, "t")
    assert store.attempts_for_recipe(rid)[0]["steps"][0]["took"] == 50
    store.undo_last("t")
    assert store.attempts_for_recipe(rid)[0]["steps"] == []


def test_upgrade_from_schema_3_adds_the_steps_table(cfg):
    s = Store(cfg)
    s.init()
    rid = s.create_recipe("Bread", 2, {"flour": 500, "water": 350}, "t")
    with s.conn() as c:
        c.execute("DROP TABLE steps")
        c.execute("PRAGMA user_version = 3")
    s2 = Store(cfg)
    s2.init()
    assert "pre-migrate-v4" in [b["reason"] for b in s2.list_backups()]
    with s2.conn() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 4
    assert s2.recipe(rid)["steps"] == []
    s2.update_recipe(rid, "Bread", 2, {"flour": 500, "water": 350}, "t", steps=STEPS)
    assert len(s2.recipe(rid)["steps"]) == 3


def test_json_export_and_import_round_trip_steps(store, cfg, tmp_path):
    rid = store.create_recipe("Baguette", 2, {"flour": 250, "water": 175}, "t", steps=STEPS)
    store.create_attempt(rid, {"date": "2026-12-01", "amounts": {"flour": 250, "water": 175}, "rating": 4.5,
                               "steps": [{"name": "Cold proof", "min": 720, "max": 2160, "note": "21 h",
                                          "start": "2026-12-01T21:00", "took": 1260}]}, "t")
    data = store.export_data()
    assert data["schema_version"] == 4
    assert data["recipes"][0]["steps"][1] == {"name": "Cold proof", "min_minutes": 720,
                                              "max_minutes": 2160, "note": "fridge"}
    bake = data["recipes"][0]["bakes"][0]
    assert bake["rating"] == 4.5 and bake["steps"][0]["started"] == "2026-12-01T21:00"
    other = Store(type(cfg)(data_dir=str(tmp_path / "other"), timezone="America/New_York"))
    other.init()
    job = importer.new_job(other.cfg, "json", "test", data=json.dumps(data))
    pv = importer.build_preview(other, job)
    assert pv["errors"] == [] and pv["counts"]["add"] == 2
    other.apply_import(pv["actions"], "t", "test")
    r = other.recipe_by_name("Baguette")
    assert [(s["name"], s["min"], s["max"], s["note"]) for s in r["steps"]] == \
        [(s["name"], s["min"], s["max"], s["note"]) for s in STEPS]
    b = other.attempts_for_recipe(r["id"])[0]
    assert b["rating"] == 4.5 and b["steps"][0]["took"] == 1260 and b["steps"][0]["min"] == 720


def test_json_import_reports_bad_steps(store):
    bad = {"app": "recipehelper", "schema_version": 4, "recipes": [
        {"name": "X", "servings": 2, "ingredients": [{"name": "flour", "per_serving": 100}],
         "steps": [{"name": "Rest", "duration": "soon"}]}]}
    pv = importer.build_preview(store, importer.new_job(store.cfg, "json", "t", data=json.dumps(bad)))
    assert pv["counts"]["error"] == 1 and "Rest" in pv["rows"][0]["reason"]
    hand = {"app": "recipehelper", "schema_version": 4, "recipes": [
        {"name": "Y", "servings": 2, "ingredients": [{"name": "flour", "per_serving": 100}],
         "steps": [{"name": "Rest", "duration": "1h30"}, {"name": "Proof", "duration": "12-36 h"}]}]}
    pv = importer.build_preview(store, importer.new_job(store.cfg, "json", "t", data=json.dumps(hand)))
    assert pv["errors"] == [] and [(s["min"], s["max"]) for s in pv["actions"][0]["data"]["steps"]] == \
        [(90, None), (720, 2160)]


def test_older_json_without_steps_still_imports(store):
    old = {"app": "recipehelper", "schema_version": 3, "recipes": [
        {"name": "Z", "servings": 2, "ingredients": [{"name": "flour", "per_serving": 100}]}]}
    pv = importer.build_preview(store, importer.new_job(store.cfg, "json", "t", data=json.dumps(old)))
    assert pv["errors"] == [] and pv["counts"]["add"] == 1


# ---------------------------------------------------------------- half stars

def test_half_star_ratings_are_stored_filtered_and_averaged(client, app):
    rid = make_bread(client)
    for d, r in (("2026-11-01", "4.5"), ("2026-11-02", "4"), ("2026-11-03", "3.5")):
        assert post(client, "/bakes/new", {"recipe": rid, "date": d, "amt_0": "1000", "rating": r}).status_code == 302
    atts = store_of(app).attempts_for_recipe(rid)
    assert [a["rating"] for a in atts] == [4.5, 4, 3.5] and type(atts[1]["rating"]) is int
    page = client.get(f"/recipes/{rid}").get_data(as_text=True)
    assert "4.0★" in page and 'aria-label="4.5 out of 5"' in page and 'class="half"' in page
    html = client.get("/list?view=bakes&min_rating=4.5").get_data(as_text=True)
    assert "1 bake" in html
    html = client.get("/list?view=bakes&min_rating=4").get_data(as_text=True)
    assert "2 bakes" in html
    assert "4.5★" in client.get(f"/bakes/new?recipe={rid}").get_data(as_text=True)


def test_half_star_edit_form_keeps_the_rating(client, app):
    rid = make_bread(client)
    aid = int(post(client, "/bakes/new", {"recipe": rid, "date": "2026-11-01", "amt_0": "1000",
                                          "rating": "2.5"}).headers["Location"].rsplit("/", 1)[1])
    html = client.get(f"/bakes/{aid}/edit").get_data(as_text=True)
    assert 'value="2.5" checked' in html


def test_other_ratings_are_ignored(client, app):
    rid = make_bread(client)
    post(client, "/bakes/new", {"recipe": rid, "date": "2026-11-01", "amt_0": "1000", "rating": "4.3"})
    assert store_of(app).attempts_for_recipe(rid)[0]["rating"] is None


def test_database_accepts_half_stars_and_rejects_out_of_range(store):
    rid = store.create_recipe("Bread", 2, {"flour": 500}, "t")
    store.create_attempt(rid, {"date": "2026-11-01", "amounts": {"flour": 500}, "rating": 1.5}, "t")
    with pytest.raises(sqlite3.IntegrityError):
        with store.conn() as c:
            c.execute("UPDATE attempts SET rating = 5.5")


# ---------------------------------------------------------------- web pages

def recipe_form(**extra):
    d = {"name": "Baguette", "servings": "2", "ing_name": ["flour", "water"], "ing_amount": ["500", "350"]}
    d.update(extra)
    return d


def test_recipe_form_saves_step_rows_and_pasted_steps(client, app):
    r = post(client, "/recipes/new", recipe_form(
        step_name=["Autolyse", "", "Cold proof"], step_time=["30 min", "", "12-36 h"],
        step_note=["", "", "fridge"], steps_paste="Bake - 45 min - steam\nCool 20 min"))
    assert r.status_code == 302
    rid = int(r.headers["Location"].rsplit("/", 1)[1])
    steps = store_of(app).recipe(rid)["steps"]
    assert [(s["name"], s["min"], s["max"], s["note"]) for s in steps] == [
        ("Autolyse", 30, None, ""), ("Cold proof", 720, 2160, "fridge"),
        ("Bake", 45, None, "steam"), ("Cool", 20, None, "")]
    page = client.get(f"/recipes/{rid}").get_data(as_text=True)
    assert "12–36 h" in page and "Work out times" in page and "Start to finish" in page
    assert "Timing" in client.get(f"/recipes/{rid}/card").get_data(as_text=True)
    edit = client.get(f"/recipes/{rid}/edit").get_data(as_text=True)
    assert 'value="12–36 h"' in edit and 'value="Autolyse"' in edit


def test_recipe_form_step_errors_are_shown_and_nothing_is_saved(client, app):
    r = post(client, "/recipes/new", recipe_form(step_name=["Autolyse", "Proof"], step_time=["30 min", "ages"],
                                                  step_note=["", ""]))
    assert r.status_code == 400 and b"isn&#39;t a time" in r.data
    r = post(client, "/recipes/new", recipe_form(step_name=["", ""], step_time=["30 min", ""], step_note=["", ""]))
    assert r.status_code == 400 and b"Add the step&#39;s name" in r.data
    r = post(client, "/recipes/new", recipe_form(steps_paste="Autolyse - 30 min\nRest"))
    assert r.status_code == 400 and b"Rest" in r.data and b"Autolyse - 30 min" in r.data
    assert store_of(app).health()["recipes"] == 0


def test_editing_a_recipe_keeps_and_changes_steps(client, app):
    rid = int(post(client, "/recipes/new", recipe_form(step_name=["Autolyse"], step_time=["30"], step_note=[""]))
              .headers["Location"].rsplit("/", 1)[1])
    s = store_of(app)
    rev = s.recipe(rid)["rev"]
    post(client, f"/recipes/{rid}/edit", dict(recipe_form(step_name=["Autolyse", "Bake"],
                                                           step_time=["30", "45"], step_note=["", ""]), rev=rev))
    assert [x["name"] for x in s.recipe(rid)["steps"]] == ["Autolyse", "Bake"]
    post(client, f"/recipes/{rid}/edit", dict(recipe_form(), rev=s.recipe(rid)["rev"]))
    assert s.recipe(rid)["steps"] == []


def test_timing_page_forwards_and_backwards(client, app):
    rid = int(post(client, "/recipes/new", recipe_form(
        step_name=["Autolyse", "Cold proof", "Bake"], step_time=["30 min", "12-36 h", "45 min"],
        step_note=["", "", ""])).headers["Location"].rsplit("/", 1)[1])
    base = f"/recipes/{rid}/timing"
    assert client.get(base).status_code == 200 and b"Work out times" in client.get(base).data
    html = client.get(base + "?go=1&mode=start&when=2026-12-20T09:00").get_data(as_text=True)
    assert "ready" in html and "10:15 pm" in html and "between 10:15 pm" in html
    html = client.get(base + "?go=1&mode=end&when=2026-12-21T19:00").get_data(as_text=True)
    assert "Start Mon Dec 21, 5:45 am" in html or "5:45 am" in html
    html = client.get(base + "?go=1&mode=start&when=2026-12-20T09:00&use=max").get_data(as_text=True)
    assert "Dec 21" in html and "10:15 pm" in html
    html = client.get(base + "?go=1&when=nonsense").get_data(as_text=True)
    assert "isn&#39;t a date and time" in html
    empty = make_bread(client)
    assert b"no timing steps yet" in client.get(f"/recipes/{empty}/timing").data


def test_bake_form_starts_from_the_recipes_steps_and_saves_timing(client, app):
    rid = int(post(client, "/recipes/new", recipe_form(
        step_name=["Autolyse", "Cold proof"], step_time=["30 min", "12-36 h"], step_note=["", ""]))
        .headers["Location"].rsplit("/", 1)[1])
    form = client.get(f"/bakes/new?recipe={rid}").get_data(as_text=True)
    assert 'value="Autolyse"' in form and "planned 12–36 h" in form and 'type="datetime-local"' in form
    r = post(client, "/bakes/new", {
        "recipe": rid, "date": "2026-12-01", "amt_0": "500", "amt_1": "350", "rating": "4.5",
        "bstep_name": ["Autolyse", "Cold proof", "Extra"], "bstep_plan": ["30 min", "12-36 h", ""],
        "bstep_start": ["2026-12-01T09:00", "", ""], "bstep_took": ["35 min", "20 h", ""],
        "bstep_note": ["wet hands", "", ""]})
    assert r.status_code == 302
    aid = int(r.headers["Location"].rsplit("/", 1)[1])
    steps = store_of(app).attempts_for_recipe(rid)[0]["steps"]
    assert [(s["name"], s["start"], s["took"], s["min"], s["max"], s["note"]) for s in steps] == [
        ("Autolyse", "2026-12-01T09:00", 35, 30, None, "wet hands"),
        ("Cold proof", None, 1200, 720, 2160, "")]
    page = client.get(f"/bakes/{aid}").get_data(as_text=True)
    assert "Timing" in page and "35 min" in page and "20 h" in page and "5 min longer" in page
    assert "within the range" in page and "wet hands" in page
    edit = client.get(f"/bakes/{aid}/edit").get_data(as_text=True)
    assert 'value="2026-12-01T09:00"' in edit and 'value="20 h"' in edit
    post(client, f"/bakes/{aid}/edit", {"date": "2026-12-01", "amt_0": "500", "amt_1": "350",
                                        "rev": store_of(app).attempts_for_recipe(rid)[0]["rev"],
                                        "bstep_name": ["Autolyse"], "bstep_start": [""],
                                        "bstep_took": ["40 min"], "bstep_note": [""], "bstep_plan": ["30 min"]})
    assert [(s["name"], s["took"]) for s in store_of(app).attempts_for_recipe(rid)[0]["steps"]] == [("Autolyse", 40)]


def test_bake_timing_errors(client, app):
    rid = make_bread(client)
    base = {"recipe": rid, "date": "2026-12-01", "amt_0": "1000"}
    r = post(client, "/bakes/new", dict(base, bstep_name=["Proof"], bstep_took=["12-36 h"], bstep_start=[""],
                                        bstep_note=[""], bstep_plan=[""]))
    assert r.status_code == 400 and b"not a range" in r.data
    r = post(client, "/bakes/new", dict(base, bstep_name=["Proof"], bstep_took=["lots"], bstep_start=[""],
                                        bstep_note=[""], bstep_plan=[""]))
    assert r.status_code == 400
    r = post(client, "/bakes/new", dict(base, bstep_name=["Proof"], bstep_took=[""], bstep_start=["soon"],
                                        bstep_note=[""], bstep_plan=[""]))
    assert r.status_code == 400 and b"date and time" in r.data
    assert store_of(app).health()["bakes"] == 0


def test_bake_without_any_timing_is_unchanged(client, app):
    rid = make_bread(client)
    r = post(client, "/bakes/new", {"recipe": rid, "date": "2026-12-01", "amt_0": "1000"})
    assert r.status_code == 302
    page = client.get(r.headers["Location"]).get_data(as_text=True)
    assert "Timing" not in page


def test_step_rows_are_never_left_behind(client, app):
    rid = int(post(client, "/recipes/new", recipe_form(step_name=["A"], step_time=["5"], step_note=[""]))
              .headers["Location"].rsplit("/", 1)[1])
    post(client, f"/recipes/{rid}/delete")
    with store_of(app).conn() as c:
        assert c.execute("SELECT COUNT(*) FROM steps").fetchone()[0] == 0


def test_manage_plan_is_read_only(cfg, capsys, monkeypatch):
    from recipehelper import manage
    monkeypatch.setenv("DATA_DIR", cfg.data_dir)
    assert manage.main(["plan"]) == 0 and "will be created" in capsys.readouterr().out
    assert not __import__("os").path.exists(cfg.db_path)
    s = Store(cfg)
    s.init()
    with s.conn() as c:
        c.execute("DROP TABLE steps")
        c.execute("PRAGMA user_version = 3")
    assert manage.main(["plan"]) == 0 and "schema 3 -> 4" in capsys.readouterr().out
    with s.conn() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 3


def test_plan_by_one_ingredient_scales_everything_else(client, app):
    s = store_of(app)
    rid = s.create_recipe(
        "Discard crackers", 1,
        {"Sourdough discard": 227, "Flour": 113, "butter": 57, "Salt": 0.5, "Everything seasoning": 20}, "t",
        meta={"Sourdough discard": {"unit": "g"}, "Flour": {"unit": "g"}, "butter": {"unit": "g"},
              "Salt": {"unit": "tsp"}, "Everything seasoning": {"unit": "g"}})
    html = client.get(f"/recipes/{rid}/plan?go=1&mode=scale&scale_ing=Sourdough+discard&scale_amt=338"
                      ).get_data(as_text=True)
    for want in ("168.3 g", "84.87 g", "0.7445 tsp", "29.78 g"):
        assert want in html, want
    assert "338 g of Sourdough discard" in html
    html = client.get(f"/recipes/{rid}/plan?go=1&mode=scale&scale_ing=Nope&scale_amt=5").get_data(as_text=True)
    assert "Choose which ingredient" in html
    html = client.get(f"/recipes/{rid}/plan?go=1&mode=scale&scale_ing=Flour&scale_amt=0").get_data(as_text=True)
    assert "Amount" in html and 'id="result"' not in html


# ------------------------------------------------------------------ sharing

def test_share_recipe_as_text_and_file(client, app):
    rid = int(post(client, "/recipes/new", recipe_form(
        step_name=["Autolyse"], step_time=["30 min"], step_note=["wet hands"],
        method="Mix and rest.", link_url=["https://x.example/b"], link_label=["Source"])).headers["Location"]
        .rsplit("/", 1)[1])
    page = client.get(f"/recipes/{rid}").get_data(as_text=True)
    assert f"/recipes/{rid}/share.txt" in page and "Download for Recipe Helper" in page and "data-share=" in page
    r = client.get(f"/recipes/{rid}/share.txt")
    text = r.get_data(as_text=True)
    assert r.mimetype == "text/plain" and text.startswith("Baguette\n========")
    assert "- 500 g flour" in text and "1. Autolyse — 30 min (wet hands)" in text
    assert "Mix and rest." in text and "Source: https://x.example/b" in text
    d = client.get(f"/recipes/{rid}/share.txt?download=1")
    assert "attachment" in d.headers["Content-Disposition"] and ".txt" in d.headers["Content-Disposition"]
    j = client.get(f"/recipes/{rid}/share.json")
    data = json.loads(j.get_data(as_text=True))
    assert [x["name"] for x in data["recipes"]] == ["Baguette"] and data["recipes"][0]["bakes"] == []
    assert client.get("/recipes/999/share.txt").status_code == 404


def test_share_bake_and_import_it_elsewhere(client, app, tmp_path):
    rid = make_bread(client)
    post(client, "/bakes/new", {"recipe": rid, "date": "2026-12-01", "amt_0": "1000", "amt_1": "700",
                                "rating": "4.5", "notes": "Great crumb", "changes": "More water"})
    post(client, "/bakes/new", {"recipe": rid, "date": "2026-12-05", "amt_0": "1000", "amt_1": "650"})
    aid = store_of(app).attempts_for_recipe(rid)[0]["id"]
    text = client.get(f"/bakes/{aid}/share.txt").get_data(as_text=True)
    assert "baked 2026-12-01" in text and "Rating: ★★★★½ (4.5 out of 5)" in text
    assert "Great crumb" in text and "More water" in text and "- 1000 g" in text
    assert "/bakes/%d/share.json" % aid in client.get(f"/bakes/{aid}").get_data(as_text=True)
    raw = client.get(f"/bakes/{aid}/share.json").get_data(as_text=True)
    data = json.loads(raw)
    assert len(data["recipes"]) == 1 and len(data["recipes"][0]["bakes"]) == 1
    from recipehelper.config import Config
    other = Store(Config(data_dir=str(tmp_path / "o"), timezone="America/New_York"))
    other.init()
    pv = importer.build_preview(other, importer.new_job(other.cfg, "json", "t", data=raw))
    assert pv["errors"] == [] and pv["counts"]["add"] == 2


# ----------------------------------------------- ingredients-across-the-top log

LOG_SHEET = (
    "Ingredient\tSourdough discard\tFlour \tButter \tSalt\tSeasoning\n"
    "Amount (g)\t224\t113\t57\t0.5\t20\n"
    "9/4\t283\t142.8\t72.0\t0.6\t25.3\n"
    "10/21\t203\t102.4\t51.7\t0.5\t18.1\n"
    "11/11\t325\t164.0\t82.7\t0.7\t29.0\n"
    "12/16\t448\t226.0\t114.0\t1.0\t40.0\n"
    "12/22\t300\t151\t76\t1\t27\n"
    "\t336\t169.5\t85.5\t0.75\t30\n"
    "9/27\t507\t255.8\t129.01\t1.13\t45.27\n"
    "\t230\t120\t60\t5\t\n"
    "1/1/25\t365\t190\t95\t\t\n"
    "3/7\t224\t113\t57\t3\t20\n")


def _log_preview(store, **job_kw):
    job = importer.new_job(store.cfg, "auto", "test", text=LOG_SHEET)
    job.update(default_recipe="Discard crackers", start_year=2024, **job_kw)
    return importer.build_preview(store, job)


def test_log_with_ingredients_across_the_top(store):
    pv = _log_preview(store)
    assert pv["errors"] == [] and pv["transposed"] and pv["kind"] == "bakes"
    assert pv["counts"]["add"] == 9          # 8 bakes + the new recipe
    recipes = [a for a in pv["actions"] if a["type"] == "recipe"]
    assert len(recipes) == 1
    rec = recipes[0]["data"]
    assert rec["name"] == "Discard crackers" and rec["servings"] == 1.0
    assert rec["ingredients"] == {"Sourdough discard": 224, "Flour": 113, "Butter": 57, "Salt": 0.5, "Seasoning": 20}
    assert rec["meta"]["Flour"]["unit"] == "g"
    bakes = [a["data"] for a in pv["actions"] if a["type"] == "bake"]
    assert len(bakes) == 8
    dates = sorted(b["date"] for b in bakes)
    assert dates[0] == "2024-09-04" and "2025-01-01" in dates and "2025-03-07" in dates
    first = next(b for b in bakes if b["date"] == "2024-09-04")
    assert first["amounts"]["Sourdough discard"] == 283 and first["amounts"]["Butter"] == 72.0
    assert first["units"]["Salt"] == "g"
    skipped = [r for r in pv["rows"] if r["status"] == "skip"]
    assert len(skipped) == 2 and all("no date" in r["reason"] for r in skipped)
    sparse = next(b for b in bakes if b["date"] == "2025-01-01")
    assert "Salt" not in sparse["amounts"] and sparse["amounts"]["Flour"] == 190


def test_log_across_the_top_needs_a_recipe_name_and_imports(store):
    job = importer.new_job(store.cfg, "auto", "test", text=LOG_SHEET)
    pv = importer.build_preview(store, job)
    assert pv["errors"] and "Recipe" in pv["errors"][0]
    pv = _log_preview(store)
    store.apply_import(pv["actions"], "t", "test")
    r = store.recipe_by_name("Discard crackers")
    assert r["ingredients"]["Flour"] == 113 and len(store.attempts_for_recipe(r["id"])) == 8
    again = _log_preview(store)
    assert again["counts"]["add"] == 0 and again["counts"]["skip"] >= 8


# ------------------------------------------------------- testing checklist

def test_checklist_page_list_and_ticks(client, app):
    page = client.get("/checklist")
    assert page.status_code == 200 and b"Testing checklist" in page.data
    assert "style-src 'self' 'unsafe-inline'" in page.headers["Content-Security-Policy"]
    assert "unsafe-inline" not in client.get("/").headers["Content-Security-Policy"]
    lst = json.loads(client.get("/test-checklist.json").get_data(as_text=True))
    ids = [i["id"] for g in lst["groups"] for i in g["items"]]
    assert len(ids) == len(set(ids)) > 10
    assert client.get("/checklist/results").get_json() == {}
    token = re.search(r'data-csrf="([^"]+)"', page.get_data(as_text=True)).group(1)
    entry = {"result": "pass", "note": "", "rev": 1, "version": "x", "by": "", "at": "2026-12-30T00:00:00Z"}
    r = client.post("/checklist/save", json={"id": "half-stars", "entry": entry})
    assert r.status_code == 400                                   # no token
    r = client.post("/checklist/save", json={"id": "half-stars", "entry": entry}, headers={"X-CSRF-Token": token})
    assert r.status_code == 200
    assert client.get("/checklist/results").get_json()["half-stars"]["result"] == "pass"
    bad = client.post("/checklist/save", json={"id": "Bad id", "entry": entry}, headers={"X-CSRF-Token": token})
    assert bad.status_code == 400
    bad = client.post("/checklist/save", json={"id": "share", "entry": {"result": "done"}},
                      headers={"X-CSRF-Token": token})
    assert bad.status_code == 400
    client.post("/checklist/save", json={"id": "half-stars", "entry": None}, headers={"X-CSRF-Token": token})
    assert client.get("/checklist/results").get_json() == {}


def test_checklist_file_has_no_results_and_matches_the_shared_rules():
    import os, shutil, subprocess
    here = os.path.dirname(os.path.dirname(__file__))
    js = os.path.join(here, "recipehelper", "static", "test-checklist.js")
    data = json.load(open(os.path.join(here, "recipehelper", "static", "test-checklist.json")))
    for g in data["groups"]:
        for i in g["items"]:
            assert not set(i) & {"done", "passed", "checked", "verified", "result", "status", "tested"}
    if shutil.which("node"):
        out = subprocess.run(["node", "-e", "const{validate}=require(process.argv[1]);"
                              "const e=validate(JSON.parse(require('fs').readFileSync(process.argv[2])));"
                              "if(e.length){console.error(e);process.exit(1)}", js,
                              os.path.join(os.path.dirname(js), "test-checklist.json")])
        assert out.returncode == 0


# ------------------------------------------------------- offline (read only)

def test_service_worker_route_and_cache_name(client):
    r = client.get("/sw.js")
    assert r.status_code == 200 and "javascript" in r.headers["Content-Type"]
    assert r.headers["Cache-Control"] == "no-cache" and r.headers["Service-Worker-Allowed"] == "/"
    body = r.get_data(as_text=True)
    assert "__CACHE__" not in body and 'var CACHE = "rh-' in body
    from recipehelper import __version__
    assert f"rh-{__version__}-" in body


def test_offline_lists_cover_every_page_and_skip_downloads(client):
    make_bread(client)
    assets = client.get("/offline/assets.json").get_json()
    assert any(u.startswith("/static/app.css") for u in assets) and "/manifest.webmanifest" in assets
    assert not any("test-checklist" in u for u in assets)
    pages = client.get("/offline/pages.json").get_json()
    assert "/" in pages and "/list" in pages and "/reports" in pages
    assert any(u.startswith("/recipes/") and u.endswith("/card") for u in pages)
    assert not any(u.startswith(("/export", "/backups", "/checklist", "/import", "/settings")) for u in pages)
    for u in pages:
        assert client.get(u).status_code == 200, u


def test_settings_shows_offline_status_line(client):
    html = client.get("/settings").get_data(as_text=True)
    assert 'id="offline-status"' in html and "offline.js" in client.get("/").get_data(as_text=True)
