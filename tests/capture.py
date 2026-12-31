"""Tout ce que l'overlay affiche, sans ouvrir de fenêtre : le HUD (faux Tk), la ligne dorée et les consignes.

Sert à comparer le français d'aujourd'hui à celui d'avant le multilingue (francais_avant.json.gz).
"""
import json
import sys
import tempfile
import types
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "hud" / "hud"), str(ROOT / "fleche")]

import app  # noqa: E402
import direction  # noqa: E402
import dynamique  # noqa: E402
import gems  # noqa: E402
import quetes  # noqa: E402
import recipes  # noqa: E402
import roster  # noqa: E402
import route  # noqa: E402
import short  # noqa: E402

SHOWN = []


class Widget:
    def __init__(self, parent=None, **options):
        self.options = options
        if "text" in options:
            SHOWN.append(options["text"])

    def __getitem__(self, key):
        return self.options.get(key, "")

    def config(self, **options):
        if "text" in options:
            SHOWN.append(options["text"])

    def add_command(self, label=None, command=None):
        SHOWN.append(label)

    def add_cascade(self, label=None, menu=None):
        SHOWN.append(label)

    def winfo_children(self):
        return []

    def __getattr__(self, name):
        return lambda *a, **k: 0


app.tk = types.SimpleNamespace(Label=Widget, Frame=Widget, Button=Widget, Menu=Widget, Toplevel=Widget)


class Timer:
    runs = [{"splits": {1: 600, 2: 900}, "character": None, "date": datetime(2026, 1, 2)}]

    def __init__(self, current):
        self.value = current

    def current(self, now):
        return self.value

    def best(self, act):
        return 500 if act < 3 else None


def build():
    """Une Witch qui veut beaucoup de gemmes : récompenses, achats et introuvables."""
    offered = []
    for quest in route.QUESTS.values():
        for offer in quest["reward_offers"].values():
            offered += list(offer.get("quest", {}))[:2] + list(offer.get("vendor", {}))[:2]
    wanted = list(dict.fromkeys(offered))[::2]
    groups = lambda ids: "".join(
        "<Skill>" + "".join(f'<Gem gemId="{g}"/>' for g in ids[i:i + 4]) + "</Skill>" for i in range(0, len(ids), 4))
    return gems.Build('<PathOfBuilding><Build className="Witch"/><Skills>'
                      f'<SkillSet title="Act 1">{groups(wanted[:12])}</SkillSet>'
                      f'<SkillSet>{groups(wanted)}</SkillSet></Skills></PathOfBuilding>')


def take():
    out = SHOWN[:]
    SHOWN.clear()
    return out


def hud(league=True, library=True, bandit="Kill"):
    self = app.Hud.__new__(app.Hud)
    data = {"league_start": league, "library": library, "bandit": bandit, "area": None, "area_level": None,
            "level": None, "character": None, "quest_points": {}, "links": True, "stage": None,
            "needs": list(recipes.NEEDS), "compact": False, "x": 0, "y": 0}
    self.state = types.SimpleNamespace(data=data)
    self.tracker = route.Tracker(route.load_route(league, library, bandit))
    self.roster = roster.Roster(self.tracker)
    self.build = build()
    self.plan_gems()
    self.root = self.body = self.title = self.size_button = self.clock = Widget()
    self.timer = Timer(None)
    self.place_tab = self.persist = lambda: None
    return self


def capture():
    out = {}
    for league, library, bandit in ((True, True, "Kill"), (False, False, "Alira")):
        steps = route.load_route(league, library, bandit)
        out[f"trajet {league} {library} {bandit}"] = [[s.text, list(s.hints), short.short(s if hasattr(s, "source") else s.text)] for s in steps]

    folder = Path(tempfile.mkdtemp())
    quetes.STATE, quetes.HUD = folder / "etat.json", folder / "hud.json"
    say = getattr(quetes, "say", str)
    described = lambda leg: [quetes.line(leg), quetes.to_town(leg), quetes.to_waypoint(leg),
                             (w := quetes.wanted(leg)) and [w[0], say(w[1])]]
    quest = quetes.Quest()
    out["quetes"] = [described(leg) for leg in quest.legs]
    out["livres"] = []
    for i, leg in enumerate(quest.legs):
        quest.at = i
        out["livres"].append([quest.books(f"1_{act}_town") or quest.books(f"2_{act}_town") for act in range(1, 11)])

    for league in (True, False):
        self = hud(league, league)
        data, tracker = self.state.data, self.tracker
        screens, follow = [], []
        for i, leg in enumerate(tracker.legs):
            town = route.AREAS.get(leg.target, {}).get("parent_town_area_id") or leg.target
            for area in dict.fromkeys((leg.target, town)):
                for visited in (True, False):
                    tracker.reset()
                    tracker.skip_to(i)
                    tracker.visited = {l.target for l in tracker.legs[:i + 1]} if visited else set()
                    data.update(area=area, area_level=route.AREAS.get(area, {}).get("level", 1),
                                level=1 + i // 5, quest_points={"Enemy at the Gate": 1} if i % 7 == 0 else {})
                    for compact in (True, False):
                        data["compact"] = compact
                        self.draw()
                        screens.append(take())
                    suite = self.next_exit()
                    quetes.HUD.write_text(json.dumps({"suite": suite, "progress_v3": tracker.snapshot()}),
                                          encoding="utf-8")
                    follower = quetes.Quest()
                    follower.at = None
                    found = follower.follow(area)
                    follow.append(found and [*described(found), follower.going(area)])
        out[f"ecrans {league}"], out[f"suivi {league}"] = screens, follow

    self = hud()
    self.menu()
    self.show_times()
    for current in (None, (1, 30, 30), (2, 1000, 1700)):
        self.timer = Timer(current)
        self.tick()
    out["menus"] = take()

    hints = json.loads((ROOT / "fleche" / "consignes.json").read_text(encoding="utf-8"))
    out["consignes"] = {}
    for zone in sorted(set(route.AREAS)):
        guide = types.SimpleNamespace(zone=zone, unsure=False, plans=[], from_waypoint=False)
        hint = direction.consigne(guide, hints, None)
        if not hint:
            continue
        side = dynamique.side_of(hint)
        out["consignes"][zone] = [side, dynamique.text(None, hint), dynamique.text(None, hint, side or 0),
                                  dynamique.text(None, hint, ((side or 0) + 90) % 360),
                                  getattr(dynamique, "one_path", lambda h: "un seul chemin" in h)(hint)]
    out["fleche"] = [direction.label(a) for a in range(0, 360, 20)] + [
        dynamique.text(None, None), dynamique.text(None, None, 0), dynamique.text(None, None, 0, True),
        dynamique.text({"niveau": "reconnu", "arrive": True}), dynamique.text({"niveau": "reconnu", "arrive": False})]
    return json.loads(json.dumps(out, ensure_ascii=False))
