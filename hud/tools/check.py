"""Contrôles : trajet complet, suivi simulé, rejeu du vrai journal, écriture de TRAJET.md."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hud"))

from log import CANDIDATES, parse  # noqa: E402
from route import DATA, Tracker, area_name, hint, load_route  # noqa: E402
import i18n  # noqa: E402

i18n.choose(ui="fr", client="en")   # TRAJET.md est écrit en français

# 1. Toutes les variantes se chargent, total des passifs attendu.
for bandit, total in (("Kill", 24), ("Alira", 23), ("Oak", 23), ("Kraityn", 23)):
    for league in (True, False):
        steps = load_route(league, True, bandit)
        points = sum(s.points for s in steps if bandit == "Kill" or s.quest != "a2q7")
        assert points == total, (bandit, league, points)
        assert not any("{" in s.text or "{" in " ".join(s.hints) for s in steps)
print("variantes OK")

# 2. Indices non traduits.
untranslated = set()
for act in range(1, 11):
    for line in (DATA / f"act-{act}.txt").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("#sub ") and hint(line.strip()[5:]) == line.strip()[5:]:
            untranslated.add(line.strip()[5:])
print("indices non traduits :", untranslated or "aucun")

# 3. Parcours parfait : chaque zone du trajet devient la zone en cours.
steps = load_route()
tracker = Tracker(steps)
for i, leg in enumerate(tracker.legs[1:], 1):
    tracker.enter(leg.target)
    assert tracker.current == i, (i, leg.target, tracker.current)
    assert tracker.done == set(range(i)), (i, sorted(set(range(i)) - tracker.done))
print("parcours parfait OK :", len(tracker.legs), "zones")


def texts(tracker):
    return " / ".join(s.text for s in tracker.here_and_next()[0])


# Tidal Island avant les Mud Flats : les glyphes doivent quand même s'afficher.
tracker = Tracker(load_route())
for area in ("1_1_1", "1_1_town", "1_1_2", "1_1_2a", "1_1_town", "1_1_2"):
    tracker.enter(area)
assert tracker.here_and_next()[1].target == "1_1_3", tracker.here_and_next()[1].text
tracker.enter("1_1_3")
assert "Glyph" in texts(tracker), texts(tracker)
assert tracker.here_and_next()[1].target == "1_1_4_1"
print("glyphes OK :", texts(tracker))

# Deuxième récompense d'une quête : Frostblink vient de « Breaking Some Eggs » (acte 1).
from gems import Build as PobBuild  # noqa: E402
witch = PobBuild('<PathOfBuilding><Build className="Witch"/><Skills><Skill>'
                 '<Gem gemId="Metadata/Items/Gems/SkillGemFrostblink"/></Skill></Skills></PathOfBuilding>')
steps = load_route()
plan, _ = witch.plan(steps)
assert [s.act for s in steps if s.uid in plan] == [1], plan
print("Frostblink acte 1 OK")

# Une zone d'un autre personnage (acte 8, endgame) ne doit pas faire avancer le trajet.
tracker = Tracker(load_route())
for area in ("1_1_1", "1_1_town", "1_1_2"):
    tracker.enter(area)
before = tracker.snapshot()
for area in ("2_8_town", "2_8_2_2", "2_11_endgame_town", "1_2_town", "1_2_2", "1_2_3", "1_2_15"):
    tracker.enter(area)
assert tracker.snapshot() == before
assert not any("1_2_2a" == leg.target for leg in tracker.legs)
print("autre perso ignoré et The Den retiré OK")

# 4. Rejeu de toutes les campagnes du journal : objectifs jamais affichés sur place.
log = next((Path(p) for p in CANDIDATES if Path(p).exists()), None)
if log:
    events = [e for e in map(parse, log.open(encoding="utf-8", errors="replace")) if e]
    areas = [e[1][0] for e in events if e[0] == "area"]
    starts = [i for i, a in enumerate(areas) if a == "1_1_1"] + [len(areas)]
    for begin, end in zip(starts, starts[1:]):
        tracker = Tracker(load_route())
        shown, furthest = set(), 0
        for area in areas[begin:end]:
            if area.startswith("MapWorlds"):
                break
            tracker.enter(area)
            shown.add(tracker.current)
            furthest = max(furthest, tracker.current or 0)
        visited = set(areas[begin:end])
        silent = [leg for i, leg in enumerate(tracker.legs) if leg.required and leg.target in visited
                  and not any(tracker.legs[j].target == leg.target for j in shown if j is not None)]
        print(f"campagne : zone {furthest}/{len(tracker.legs) - 1}, "
              f"{len(silent)} zone(s) visitée(s) sans que leur objectif soit affiché",
              [area_name(leg.target) for leg in silent][:12])

# 5. Le trajet lisible.
out = ["# Trajet de leveling Path of Exile (bandits : tuer les trois, premier perso de la ligue)", "",
       "★ = passif de quête. Trajet basé sur HeartofPhos/exile-leveling (licence MIT).", ""]
act = 0
for number, step in enumerate(steps, 1):
    if step.act != act:
        act = step.act
        names = [f"{s.text}" for s in steps if s.act == act and s.points]
        out += ["", f"## Acte {act} ({sum(s.points for s in steps if s.act == act)} passif(s))", ""]
    star = f" **★ +{step.points}**" if step.points else ""
    out.append(f"{number}. {step.text}{star}")
    out += [f"   - {line}" for line in step.hints]
(ROOT / "TRAJET.md").write_text("\n".join(out) + "\n", encoding="utf-8")
print("TRAJET.md écrit")

# 6. Builds PoB locaux et chrono sur le vrai journal.
from gems import GEMS, Build  # noqa: E402
from timer import RunTimer, clock  # noqa: E402

for path in sorted((Path.home() / "Documents" / "Path of Building" / "Builds").glob("*.xml")):
    build = Build(path.read_text(encoding="utf-8"))
    plan, missing = build.plan(load_route(bandit=build.bandit))
    placed = sum(len(v["reward"]) + sum(map(len, v["buy"].values())) for v in plan.values())
    print(f"{path.name} : {build.class_name}, {placed} gemmes placées, introuvables :",
          [GEMS[g]["name"] for g in missing])
    print("   étapes :", [s.title for s in build.leveling_stages()])

if log:
    timer = RunTimer(log)
    timer.update()
    for run in timer.runs:
        print("run", run["character"], f"{run['date']:%d/%m}", "fini" if run["done"] else "",
              {a: clock(t) for a, t in run["splits"].items()})
