"""Changement de personnage et destination en ville, sur des journaux rejoués : `python tests/test_persos.py`."""
import json
import tempfile
from pathlib import Path

import capture  # faux Tk et chemins
import i18n
import roster
import route
from i18n.rendu import town_line
from log import LogReader, parse

i18n.choose(ui="fr", client="en")
LEGS = route.Tracker(route.load_route()).legs
HEAD = "2026/12/31 10:00:00 1 abc "
TOWN3, TOWN7 = "1_3_town", "2_7_town"


def zone(area):
    level = route.AREAS.get(area, {}).get("level", 1)
    return f'{HEAD}[DEBUG Client 1] Generating level {level} area "{area}" with seed 1'


def screen():
    return HEAD + "[INFO Client 1] [SCENE] Set Source [(unknown)]"


def level_up(name, level):
    return f"{HEAD}[INFO Client 1] : {name} (Witch) is now level {level}"


def arrivals(area):
    """Indices du trajet où l'on arrive dans cette zone."""
    return [i for i, leg in enumerate(LEGS) if leg.target == area]


def campaign(name, last):
    """Un perso neuf qui suit le trajet jusqu'à l'étape `last`, en montant de niveau avec les zones."""
    lines, level = [screen(), zone(route.NEW_CHARACTER_AREA)], 1
    for leg in LEGS[:last + 1]:
        if not leg.target:
            continue
        lines.append(zone(leg.target))
        reached = route.AREAS.get(leg.target, {}).get("level", 1)
        if reached > level and not route.is_town(leg.target):
            level = reached
            lines.append(level_up(name, level))
    return lines


class Game:
    def __init__(self):
        self.roster = roster.Roster(route.Tracker(route.load_route()))

    def play(self, *lines):
        for line in lines:
            if event := parse(line):
                self.roster.feed(*event)

    @property
    def name(self):
        return self.roster.current["name"]

    @property
    def at(self):
        return self.roster.tracker.current

    def town(self, area):
        return town_line(self.roster.tracker.town_plan(area))


# Perso acte 3 (Alpha), perso acte 7 (Bravo), puis allers-retours par l'écran de sélection.
game = Game()
alpha, bravo = arrivals(TOWN3)[0], arrivals(TOWN7)[0]
game.play(*campaign("Alpha", alpha))
assert (game.name, game.at) == ("Alpha", alpha), (game.name, game.at)
words = {"Alpha": game.town(TOWN3)}
game.play(*campaign("Bravo", bravo))
assert (game.name, game.at) == ("Bravo", bravo), (game.name, game.at)
assert len(game.roster.profiles) == 2
words["Bravo"] = game.town(TOWN7)
assert words["Alpha"] != words["Bravo"] and all(words.values()), words
for name, town, step in (("Alpha", TOWN3, alpha), ("Bravo", TOWN7, bravo)) * 2:
    game.play(screen(), zone(town))
    assert (game.name, game.at, game.roster.doubt) == (name, step, False), (name, game.name, game.at, game.roster.doubt)
    assert game.town(town) == words[name]
print("acte 3 ↔ acte 7 OK :", words)

# Un nouveau perso : certain dès sa première zone, et les autres ne bougent pas.
game.play(screen(), zone(route.NEW_CHARACTER_AREA))
assert (game.name, game.at, game.roster.doubt, len(game.roster.profiles)) == (None, 0, False, 3)
game.play(zone(LEGS[1].target), level_up("Charlie", 2))
assert (game.name, game.at) == ("Charlie", 1), (game.name, game.at)
game.play(screen(), zone(TOWN7))
assert (game.name, game.at) == ("Bravo", bravo)
print("nouveau perso OK")

# Les messages des joueurs du groupe ne changent pas de perso.
game.play(HEAD + "[INFO Client 1] : Zulu has joined the area.", level_up("Zulu", 90),
          HEAD + "[INFO Client 1] : Zulu has been slain.")
assert (game.name, len(game.roster.profiles)) == ("Bravo", 3), (game.name, len(game.roster.profiles))
game.play(screen(), zone(TOWN7), level_up("Zulu", 91))   # croisé avant : toujours ignoré
assert (game.name, len(game.roster.profiles)) == ("Bravo", 3), (game.name, len(game.roster.profiles))
# Un ami jamais croisé peut tromper l'overlay, jusqu'à ta propre montée de niveau.
game.play(level_up("Yankee", 12))
game.play(level_up("Bravo", 60))
assert (game.name, game.at, len(game.roster.profiles)) == ("Bravo", bravo, 3), (game.name, game.at)
print("groupe ignoré OK")

# Deux persos dans la même ville : on le dit, puis la zone suivante corrige.
early, late = arrivals(TOWN3)[0], 66     # Late est bien plus loin dans l'acte 3, repassé en ville pour vendre
game = Game()
game.play(*campaign("Late", late), zone(TOWN3), *campaign("Early", early))
game.play(screen(), zone(TOWN3))
assert (game.name, game.roster.doubt) == ("Early", True), (game.name, game.roster.doubt)
onward = LEGS[late + 1].target
game.play(zone(onward))
assert (game.name, game.roster.doubt) == ("Late", False), (game.name, game.roster.doubt)
assert game.at == late + 1, game.at
early_profile = next(p for p in game.roster.profiles if p["name"] == "Early")
assert early_profile["area"] == TOWN3, early_profile["area"]   # la zone a été retirée au mauvais perso
print("même ville, corrigé par la zone OK")

# Même doute, levé par le nom à la montée de niveau.
game.play(screen(), zone(TOWN3))
game.play(screen(), zone(TOWN3))
wrong = game.name
other = "Early" if wrong == "Late" else "Late"
game.play(level_up(other, 40))
assert (game.name, game.roster.doubt) == (other, False), (game.name, game.roster.doubt)
print("même ville, corrigé par le nom OK")

# Aucune montée de niveau dans des zones bien trop hautes : ce n'est pas le perso choisi.
game = Game()
game.play(*campaign("Low", 5), screen())
high = [leg.target for leg in LEGS[bravo:] if leg.target and not route.is_town(leg.target)][:6]
game.play(*[zone(area) for area in high])
low = next(p for p in game.roster.profiles if p["name"] == "Low")
assert game.name is None and low["level"] < 10 and low["area"] not in high, (game.name, low)
assert LEGS[game.at].act >= 7, game.at
print("niveau incohérent OK")

# Fermer l'overlay puis le rouvrir : mêmes persos, même étape.
saved = json.loads(json.dumps(game.roster.snapshot()))
again = roster.Roster(route.Tracker(route.load_route()), saved)
assert (again.tracker.current, again.active, len(again.profiles)) == (game.at, game.roster.active, 2)
print("reprise OK")

# Un perso acte 6 repassé par la ville de l'acte 1, puis on prend un perso de l'acte 1 (cas vu en jeu) : pas l'acte 6.
game = Game()
game.play(*campaign("Young", 4), *campaign("Old", arrivals("2_6_town")[0] + 2), zone("1_1_town"))
game.play(screen(), zone("1_1_town"))
assert game.name == "Young" and LEGS[game.at].act == 1, (game.name, game.at)
print("même ville, l'acte prime OK")

# Le HUD lui-même : journal lu sur disque, destination affichée en ville dans les trois langues.
folder = Path(tempfile.mkdtemp())
log = folder / "Client.txt"
log.write_text("\n".join(campaign("Alpha", alpha) + campaign("Bravo", bravo) + [screen(), zone(TOWN3)]) + "\n",
               encoding="utf-8")
hud = capture.hud()
hud.apply(LogReader(log).read())
assert hud.state.data["character"] == "Alpha" and hud.tracker.current == alpha, hud.state.data["character"]
hud.state.data["area"] = TOWN3
for code, person, way in (("fr", "👤 Alpha · niv. ", "🧭 "), ("en", "👤 Alpha · ", "🧭 "), ("es", "👤 Alpha · ", "🧭 ")):
    i18n.choose(ui=code)
    for compact in (True, False):
        hud.state.data["compact"] = compact
        capture.take()
        hud.draw()
        shown = [str(t) for t in capture.take()]
        assert any(t.startswith(person) for t in shown), (code, shown)
        assert way + town_line(hud.tracker.town_plan(TOWN3)) in shown, (code, shown)
print("HUD en ville OK")
