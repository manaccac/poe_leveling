"""Vote des parties connues sur l'emplacement de la sortie, quand aucune ne se détache à elle seule.

Une zone n'a que quelques emplacements de sortie. Les parties qui sortent au même endroit forment un candidat ;
chaque candidat est noté (ressemblance, avance sur les autres, constance dans le temps), face à « map inconnue ».
Les poids (votes.json) sont appris sur nos parties par mesurer_votes.py."""
import json
from pathlib import Path

import numpy as np

import comparer

SEUIL = 0.80    # chance minimale du candidat. Rejeu de 179 visites : aussi fiable que la flèche verte
MEME = 100      # deux sorties plus proches que ça (demi-échelle) sont le même emplacement
TRAVERSE = 3    # un pas à moins de ça d'un trait passe à travers
COULOIR = 40
VIDE = 50       # passé à moins de ça de la sortie annoncée, sans être sorti
NOMS = ("note", "note x couloir", "couloir", "écart", "expliqués", "trouvés", "traversés", "points",
        "avance note", "avance note x couloir", "avance couloir", "mémoire 1", "mémoire 2", "mémoire 3",
        "avance 1 x loin", "avance 2 x loin", "mémoire 1 x loin", "mémoire 2 x loin", "note x loin", "couloir x loin",
        "habitude", "habitude x loin", "sortie vide", "sortie vide x loin", "déjà reconnue", "loin", "un",
        "note haute", "mémoire si ressemblant", "parties")


def charger():
    """(moyennes, écarts, poids), ou None : sans réglages valables, pas de vote."""
    try:
        saved = json.loads((Path(__file__).parent / "votes.json").read_text(encoding="utf-8"))
        model = tuple(np.array(saved[k], float) for k in ("moyennes", "ecarts", "poids"))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    sizes = tuple(len(part) for part in model)
    return model if saved.get("noms") == list(NOMS) and sizes == (len(NOMS), len(NOMS), len(NOMS) + 1) else None


def mesurer(seen, layout, base, mine, away, score):
    """Indices de ressemblance entre la map vue et une partie posée en `base` (voir `candidats`)."""
    base = np.asarray(base, float)
    empty = float(np.linalg.norm(mine - (np.array(layout.exits[0], float) - layout.entrance + base), axis=1).min())
    lane = float((away < COULOIR).mean())
    found = explained = 0.0
    count = 0
    if score > 0:
        if not hasattr(layout, "dots"):   # une fois par partie
            ys, xs = np.nonzero(layout.walls)
            dots = np.stack((xs, ys), axis=1).astype(np.float32) - layout.entrance.astype(np.float32)
            layout.dots = dots[::max(1, len(dots) // 4000)]
        placed = layout.dots + base
        placed = placed[comparer.lookup(seen["near"], placed, 0) > 0]
        spots = seen["points"] - base + layout.entrance
        spots = spots[comparer.lookup(layout.known, spots, 0) > 0]
        count = len(spots)
        close = lambda table, points: float(np.exp(-(comparer.lookup(table, points, 1e3) / comparer.SIGMA) ** 2).mean()) if len(points) else 0.0
        found, explained = close(seen["distance"], placed), close(layout.distance, spots)
    through = float((comparer.lookup(layout.distance, mine - base + layout.entrance, 1e3) < TRAVERSE).mean())
    steps = layout.walk + base
    steps = steps[comparer.lookup(seen["near"], steps, 0) > 0]
    if len(steps):
        through += float((comparer.lookup(seen["distance"], steps, 1e3) < TRAVERSE).mean())
    return score, lane, float(away[-1]), explained, found, through, count, empty


def regrouper(exits):
    """Numéro d'emplacement de chaque sortie (relative à l'entrée)."""
    places, out = [], []
    for spot in exits:
        near = next((i for i, place in enumerate(places) if np.linalg.norm(place - spot) < MEME), None)
        if near is None:
            places.append(spot)
            near = len(places) - 1
        out.append(near)
    return np.array(out, int)


def avance(values):
    """Écart de chaque candidat avec le meilleur des autres."""
    if len(values) < 2:
        return values.copy()
    order = np.sort(values)[::-1]
    return values - np.where(values == order[0], order[1], order[0])


def candidats(groups, rows, walk, memory, leader):
    """(indices par emplacement, nouvelle mémoire). `rows` : mesurer() de chaque partie. `leader` : emplacement déjà
    reconnu par les règles habituelles, ou None."""
    score, lane, away, explained, found, through, count, empty = np.asarray(rows, float).T
    n, far = groups.max() + 1, min(walk, 600) / 300
    main = np.zeros((n, 8))
    gone, known = np.zeros(n), np.zeros(n)
    for j in range(n):
        q = np.nonzero(groups == j)[0]
        main[j] = (score[q].max(), (score * lane)[q].max(), lane[q].max(), min(away[q].min(), 200) / 100,
                   explained[q].max(), found[q].max(), through[q].min() * 5, np.log1p(count[q].max()) / 8)
        gone[j] = (empty[q] < VIDE).mean()
    if leader is not None:
        known[leader] = 1
    lead = np.stack([avance(main[:, k]) for k in range(3)], axis=1)
    memory = lead.copy() if memory is None else 0.7 * memory + 0.3 * lead
    usual = np.log(np.bincount(groups, minlength=n) / len(groups) + 1e-3)
    one = np.ones(n)
    return np.column_stack([main, lead, memory, lead[:, :2] * far, memory[:, :2] * far, main[:, 0] * far, main[:, 1] * far,
                            usual, usual * far, gone, gone * far, known, one * far, one, np.maximum(main[:, 0] - 0.6, 0),
                            np.maximum(memory[:, 1], 0) * (main[:, 0] > 0.5), one * min(len(groups), 40) / 40]), memory


def chances(model, table):
    """Chance de chaque emplacement ; ce qui manque pour faire 1 est celle d'une map inconnue."""
    mean, spread, weights = model
    power = np.exp(np.clip(np.column_stack([(table - mean) / spread, np.ones(len(table))]) @ weights, -30, 30))
    return power / (1 + power.sum())


class Vote:
    """Le vote d'une instance de zone. `choix` : ([parties de l'emplacement retenu, la plus ressemblante d'abord], chance).
    `suite` : votes nets d'affilée pour ce même emplacement ; un seul ne suffit pas à montrer une flèche."""

    def __init__(self, layouts, model=None):
        self.layouts, self.model = layouts, model or charger()
        self.groups = regrouper([np.array(l.exits[0], float) - l.entrance for l in layouts])
        self.reset()

    def reset(self):
        self.memory, self.choix, self.place, self.suite = None, None, None, 0

    def voter(self, rows, walk, leader=None):
        """`leader` : nom de la partie déjà reconnue, ou None."""
        known = next((self.groups[i] for i, l in enumerate(self.layouts) if l.name == leader), None)
        table, self.memory = candidats(self.groups, rows, walk, self.memory, known)
        if self.model is None:
            return table
        chance = chances(self.model, table)
        best = int(chance.argmax())
        names = [self.layouts[i].name for i in sorted(np.nonzero(self.groups == best)[0], key=lambda i: -rows[i][0])]
        self.suite = 0 if chance[best] < SEUIL else self.suite + 1 if best == self.place else 1
        self.place, self.choix = best, (names, float(chance[best]))
        return table
