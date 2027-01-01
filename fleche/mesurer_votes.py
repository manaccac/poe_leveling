"""Apprend et mesure le vote (votes.py) en rejouant les parties avec le vrai Guide.

Chaque visite est rejouée avec toutes les autres parties de sa zone, sauf celles de la même instance. Les mesures
affichées viennent toujours de poids appris sans la zone testée ; --ecrire garde ceux appris sur tout.

    python mesurer_votes.py --parties CHEMIN/atlas --recues CHEMIN/atlas_partage [--ecrire]
"""
import os
os.environ.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")   # avant numpy : un cœur par processus
import argparse
import json
import random
import types
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np

import appris
import croquis
import dynamique
import votes
from guide import Guide
from mesurer_partage import calm

PAR_ZONE = 25        # visites rejouées dans les zones très jouées (les plus récentes)
HINTS = json.loads((Path(__file__).parent / "consignes.json").read_text(encoding="utf-8"))
_zone = {}


def library(folders, zone):
    """Parties utilisables de la zone, les plus récentes d'abord, puis les reçues."""
    if (folders, zone) not in _zone:
        _zone.clear()
        out = []
        for folder, who in zip(folders, ("moi-", "ami-")):
            for record in sorted((Path(folder) / zone).glob("*.json"), reverse=True) if folder else ():
                if record.stem in appris.DAMAGED:
                    continue
                visit = appris.lire(record)
                layout = appris.usable(record, visit, None, who)
                if layout:
                    layout.visit, layout.record = visit, record
                    layout.instance = str(visit.get("instance") or record.stem)
                    out.append(layout)
        _zone[folders, zone] = out
    return _zone[folders, zone]


def others(layouts, mine):
    """Ce que la flèche chargerait sur une map neuve : 40 parties au plus, les reçues sans répétition."""
    out = []
    for layout in layouts:
        if len(out) < appris.LATEST and layout.instance != mine.instance and not (
                layout.name.startswith("ami-") and any(appris.alike(layout, other) for other in out)):
            out.append(layout)
    return out


def play(job):
    """Moments d'une visite : flèche actuelle, et pour chaque emplacement ses indices, sa flèche et s'il est le bon."""
    cv2.setNumThreads(1)
    folders, zone, name = job
    layouts = library(folders, zone)
    mine = next(l for l in layouts if l.name == name)
    known = others(layouts, mine)
    if not known:
        return None
    appris.learned = lambda *a, **k: list(known)
    guide, tables = Guide(zone), []
    for layout in guide.layouts:
        if layout.exits:
            guide.ways(layout)
    guide.vote.model = None
    vote = guide.vote.voter
    guide.vote.voter = lambda *a: tables.append(vote(*a))
    walls = (cv2.imdecode(np.fromfile(mine.record.with_name(mine.record.stem + "_carte.png"), np.uint8), 0) > 128).astype(np.uint8)
    walls = np.pad(walls, ((0, 400), (0, 400)))   # l'image est rognée au plus près ; en jeu la mosaïque a de la marge
    walk, entry, goal = np.array(mine.visit["trajet"], float), mine.entrance, np.array(mine.exits[0], float)
    groups, pending, rows = guide.vote.groups, None, []
    for i in range(1, len(walk)):
        here = walk[i]
        seen = np.zeros(walls.shape, np.uint8)
        cv2.polylines(seen, [np.vstack([entry, walk[:i + 1]]).astype(np.int32)], False, 1, 180)
        shot = guide.snapshot(types.SimpleNamespace(canvas=walls & seen, path=list(walk[:i + 1] * 2), entrance=entry * 2))
        if shot is None:
            continue
        guide.compare_own(shot)
        if pending and i >= pending[0]:
            guide.compare_plans(pending[1])
            pending = None
        if not pending and guide.plans and guide.own_streak < dynamique.OWN_STREAK:
            pending = (i + (2 if guide.rounds % 4 else 5), shot)
        if np.linalg.norm(here - goal) < 75:
            if zone in appris.ARENAS:
                break
            continue
        after = next((q for q in walk[i + 1:] if np.linalg.norm(q - here) > 60), None)
        if after is None or not tables:
            continue
        sure = dynamique.recognized(guide, here)["cap"]
        guess = None if sure is not None else dynamique.idea(guide, list(walk[:i + 1]), entry, HINTS.get(zone), walls & seen)[0]
        arrows, good = [], []
        for j in range(groups.max() + 1):
            inside = sorted(np.nonzero(groups == j)[0], key=lambda k: -guide.fits[known[k].name][0])
            guide.vote.choix, guide.vote.suite = ([known[k].name for k in inside], 1.0), dynamique.STREAK
            arrow = dynamique.voted(guide, here)
            arrows.append(arrow and arrow["cap"])
            good.append(any(np.linalg.norm(known[k].exits[0] - known[k].entrance + guide.fits[known[k].name][2] - goal) < dynamique.SAME
                            for k in inside))
        rows.append((tables[-1], np.array(good), arrows, sure, guess, croquis.bearing(here, goal), croquis.bearing(here, after)))
    return zone, mine.instance, rows


def learn(visits, rounds=400, keep=3e-3):
    """Poids qui donnent le plus de chances au bon emplacement, ou à « inconnue » quand aucun n'est bon."""
    tables, good, owner, weight = [], [], [], []
    for _, _, rows in visits:
        for row in rows:
            owner += [len(weight)] * len(row[0])
            tables.append(row[0])
            good.append(row[1])
            weight.append(len(rows) ** -0.5)
    table, good, owner, weight = np.vstack(tables), np.concatenate(good), np.array(owner), np.array(weight) / sum(weight)
    mean, spread = table.mean(axis=0), table.std(axis=0)
    spread[spread < 1e-4] = 1
    x = np.column_stack([(table - mean) / spread, np.ones(len(table))])
    w, m, v = (np.zeros(x.shape[1]) for _ in range(3))
    solvable = np.bincount(owner, good, len(weight)) > 0
    for t in range(1, rounds + 1):
        power = np.exp(np.clip(x @ w, -30, 30))
        chance = power / (np.bincount(owner, power, len(weight)) + 1)[owner]
        right = np.where(good, power / np.maximum(np.bincount(owner, power * good, len(weight))[owner], 1e-12), 0) * solvable[owner]
        slope = x.T @ ((chance - right) * weight[owner]) + keep * w
        m, v = 0.9 * m + 0.1 * slope, 0.999 * v + 0.001 * slope ** 2
        w = w - 0.05 * (m / (1 - 0.9 ** t)) / (np.sqrt(v / (1 - 0.999 ** t)) + 1e-9)
    return mean, spread, w


def report(visits, models):
    """Flèche actuelle contre flèche avec vote : bonne si à 60° du sens pris ensuite."""
    def line(title, results):
        a = np.vstack(results)
        shown, right, sure, sure_right, place = a.sum(axis=0)
        print(f"{title:12} sûre {sure / len(a):5.1%} (juste {sure_right / max(1, sure):5.1%}) | toutes {shown / len(a):5.1%}"
              f" | bon sens {right / len(a):5.1%} | mauvais sens {(shown - right) / len(a):5.1%}"
              f" | visites avec flèche sûre {sum(r[:, 2].any() for r in results)}/{len(results)}")
    before, after, votes_only = [], {s: [] for s in (0.5, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9)}, {}
    for zone, _, rows in visits:
        cells, streak = {None: [], **{s: [] for s in after}}, {s: (None, 0) for s in after}
        for table, good, arrows, sure, guess, _, onward in rows:
            chance = votes.chances(models[zone], table)
            best = int(chance.argmax())
            right = lambda cap: int(cap is not None and dynamique.gap(cap, onward) <= 60)
            for s in cells:
                if s is not None:   # comme Vote.voter : votes nets d'affilée pour le même emplacement
                    place, count = streak[s]
                    streak[s] = best, 0 if chance[best] < s else count + 1 if best == place else 1
                green = sure if sure is not None or s is None or streak[s][1] < dynamique.STREAK else arrows[best]
                cap = green if green is not None else guess
                cells[s].append((cap is not None, right(cap), green is not None, right(green), 0))
        before.append(np.array(cells[None], int))
        for s in after:
            after[s].append(np.array(cells[s], int))
    line("sans vote", before)
    for s in after:
        line(f"vote {s}", after[s])
    groups = defaultdict(list)
    for i, (_, instance, _) in enumerate(visits):
        groups[instance].append(i)
    draw, groups, gains = random.Random(0), list(groups.values()), []
    for _ in range(1000):
        chosen = [i for _ in groups for i in draw.choice(groups)]
        size = sum(len(before[i]) for i in chosen)
        gains.append([100 * sum(after[votes.SEUIL][i][:, c].sum() - before[i][:, c].sum() for i in chosen) / size for c in (1, 3)])
    low, high = np.percentile(gains, [2.5, 97.5], axis=0)
    print(f"seuil {votes.SEUIL}, gain à 95 % : bon sens {low[0]:+.1f} à {high[0]:+.1f} points, flèche sûre et juste {low[1]:+.1f} à {high[1]:+.1f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--parties", default=str(appris.ROOT / "atlas"))
    parser.add_argument("--recues", default="")
    parser.add_argument("--ecrire", action="store_true")
    parser.add_argument("--processus", type=int, default=6)
    args = parser.parse_args()
    folders, jobs = (args.parties, args.recues), []
    for zone in sorted(p.name for p in Path(args.parties).iterdir()):
        found = library(folders, zone)
        if len({l.instance for l in found}) > 1:
            jobs += [(folders, zone, l.name) for l in (found[:PAR_ZONE] if len(found) > appris.LATEST else found)]
    with Pool(args.processus, initializer=calm) as pool:
        visits = [r for r in pool.imap(play, jobs, chunksize=1) if r and r[2]]
    zones = sorted({zone for zone, _, _ in visits})
    print(len(visits), "visites,", sum(len(rows) for _, _, rows in visits), "moments,", len(zones), "zones")
    report(visits, {zone: learn([v for v in visits if v[0] != zone]) for zone in zones})
    if args.ecrire:
        mean, spread, weights = learn(visits)
        rounded = lambda values: [round(float(v), 5) for v in values]
        (Path(__file__).parent / "votes.json").write_text(json.dumps(
            {"noms": votes.NOMS, "moyennes": rounded(mean), "ecarts": rounded(spread), "poids": rounded(weights)},
            ensure_ascii=False, indent=1), encoding="utf-8")
