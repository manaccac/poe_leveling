"""Vote sur l'emplacement de la sortie : candidats, mémoire, prudence, et branchement dans la flèche."""
import json
import tempfile
import types
from pathlib import Path

import numpy as np

import appris
import dynamique
import votes


def party(name, end, zone="1_1_2"):
    """Fausse partie : un couloir droit de l'entrée à `end`."""
    way = np.linspace((500.0, 500.0), np.array(end, float), 20)
    return types.SimpleNamespace(name=name, entrance=np.array((500.0, 500.0)), exits=[tuple(end)], way=way, own=True)


a, b, c = party("a", (1100, 500)), party("b", (1120, 530)), party("c", (500, 1100))

# deux sorties voisines font un seul emplacement
groups = votes.regrouper([np.array(l.exits[0]) - l.entrance for l in (a, b, c)])
assert groups.tolist() == [0, 0, 1]
assert votes.avance(np.array((0.9, 0.5, 0.4))).round(2).tolist() == [0.4, -0.4, -0.5]
assert votes.avance(np.array((0.9,))).tolist() == [0.9]

# (note, couloir, écart, expliqués, trouvés, traversés, points, distance à la sortie annoncée)
good, twin, bad = (0.8, 1.0, 5, 0.8, 0.8, 0.0, 900, 400), (0.7, 1.0, 9, 0.7, 0.7, 0.0, 900, 400), (0.3, 0.4, 150, 0.3, 0.3, 0.1, 900, 400)
table, memory = votes.candidats(groups, [good, twin, bad], 300, None, None)
assert table.shape == (2, len(votes.NOMS)) and np.isfinite(table).all()
# ajouter une partie qui sort au même endroit ne réduit pas l'avance de cet emplacement
alone, _ = votes.candidats(np.array([0, 1]), [good, bad], 300, None, None)
lead = votes.NOMS.index("avance note")
assert table[0, lead] >= alone[0, lead] > 0 > table[1, lead]
# la mémoire amortit un retournement d'un instant
later, _ = votes.candidats(groups, [bad, bad, good], 300, memory, None)
assert later[0, votes.NOMS.index("mémoire 1")] > 0 > later[0, lead]

# les chances et « map inconnue » font 1
chance = votes.chances((np.zeros(len(votes.NOMS)), np.ones(len(votes.NOMS)), np.zeros(len(votes.NOMS) + 1)), table)
assert np.allclose(chance, 1 / 3)

# votes nets d'affilée : comptés pour un même emplacement, remis à zéro dès qu'il change ou que le vote faiblit
strong = np.zeros(len(votes.NOMS) + 1)
strong[0] = 20   # ne regarde que la note
poll = votes.Vote([a, b, c], (np.full(len(votes.NOMS), 0.5), np.ones(len(votes.NOMS)), strong))
suites = []
for rows in ([good, twin, bad], [good, twin, bad], [bad, bad, good], [bad, bad, bad], [bad, bad, good]):
    poll.voter(rows, 300)
    suites.append(poll.suite)
assert suites == [1, 2, 1, 0, 1], suites
poll.reset()
assert poll.suite == 0 and poll.choix is None

# les réglages livrés se lisent ; abîmés ou d'une autre version : pas de vote, pas d'erreur
model = votes.charger()
assert model is not None
there, box = votes.__file__, Path(tempfile.mkdtemp())
try:
    votes.__file__ = str(box / "votes.py")
    assert votes.charger() is None
    for broken in ("{", "[]", json.dumps({"noms": ["autre"], "moyennes": [0], "ecarts": [1], "poids": [0, 0]})):
        (box / "votes.json").write_text(broken, encoding="utf-8")
        assert votes.charger() is None
    mute = votes.Vote([a, b, c])
    mute.voter([good, twin, bad], 300)
    assert mute.choix is None
finally:
    votes.__file__ = there

# dans la flèche : elle suit le chemin de l'emplacement élu, seulement si le vote est net
origin = np.array((500.0, 500.0))
guide = types.SimpleNamespace(own=[a, b, c], layouts=[a, b, c], rejected=set(), own_streak=0, own_name=None, leader=None, streak=0,
                              walk=300.0, along={}, fits={l.name: (0.5, 1.0, origin) for l in (a, b, c)},
                              vote=types.SimpleNamespace(choix=(["a", "b"], votes.SEUIL + 0.01), suite=1))
here = np.array((700.0, 505.0))
assert dynamique.estimate(guide, here)["cap"] is None   # un seul vote net ne suffit pas
guide.vote.suite = 2
out = dynamique.estimate(guide, here)
assert out["niveau"] == "reconnu" and out["nom"] == "vote a" and dynamique.gap(out["cap"], dynamique.croquis.bearing(here, (1100, 500))) < 5
assert np.allclose(out["but"], (1100, 500)) and not out["arrive"]
assert dynamique.estimate(guide, np.array((1060.0, 500.0)))["arrive"]
guide.rejected = {"a"}   # sa sortie était vide : on passe à la suivante
assert dynamique.estimate(guide, here)["nom"] == "vote b"
guide.rejected = {"a", "b"}
assert dynamique.estimate(guide, here)["cap"] is None
guide.rejected = set()
assert dynamique.estimate(guide, np.array((500.0, 900.0)))["cap"] is None   # trop loin de son chemin
guide.vote.choix = (["a", "b"], votes.SEUIL - 0.01)
assert dynamique.estimate(guide, here)["cap"] is None
guide.vote = None   # départ au waypoint : pas de vote
assert dynamique.estimate(guide, here)["cap"] is None

# avec de vraies parties : le vrai Guide vote, l'oublie quand la map repart de zéro, et s'abstient au waypoint
import guide as guides
real = appris.learned("1_1_2")
if len(real) >= 2:
    live = guides.Guide("1_1_2")
    mine = live.own[0]
    visit = json.loads((appris.ROOT / "atlas" / "1_1_2" / (mine.name[4:] + ".json")).read_text(encoding="utf-8"))
    path = np.array([visit["entree"]] + visit["trajet"][:12], float)
    for _ in range(3):
        live.compare_own((mine.walls, path, np.array((0, 0)), True))
    names, chance = live.vote.choix
    assert mine.name in names and 0 < chance <= 1
    live.reset()
    assert live.vote.choix is None and live.vote.memory is None
    assert guides.Guide("1_1_2", from_waypoint=True).vote is None

# une partie sortie vers un cul-de-sac sert si c'est la seule suite ; aux carrefours, seulement si la quête y va
def run(zone, came_from, going):
    return {"zone": zone, "entree": [500, 500], "trajet": [[500, 500], [900, 500]], "sortie": [900, 500],
            "portes": [[500, 500], [900, 500]], "venait_de": came_from, "parti_vers": going}


assert appris.exits_of(run("1_2_6_1", "1_2_3", "1_2_6_2")) == [[900, 500]]    # Chamber of Sins 1 -> 2
assert appris.exits_of(run("1_2_9", "1_2_7", "1_2_10")) == [[900, 500]]       # Western Forest -> Weaver
assert appris.exits_of(run("1_2_6_1", "1_2_3", "1_2_3")) == []                # ressorti par où on est entré
assert appris.exits_of(run("1_2_3", "1_2_2", "1_2_4")) == []                  # carrefour, destination inconnue
assert appris.exits_of(run("1_2_3", "1_2_2", "1_2_4"), "1_2_4") == [[900, 500]]
print("vote OK")
