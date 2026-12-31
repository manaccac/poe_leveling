"""Ce que la reconnaissance gagnerait avec le partage. SIMULATION : il n'y a qu'un seul vrai joueur.

Les instances sont réparties au hasard entre « moi » et un « ami » fictif. Mes visites sont rejouées (rejeu_guide) :
  seul    : avec mes visites précédentes seulement
  partage : plus les visites précédentes de l'ami, passées par le vrai chemin de réception
  tout    : toutes les visites précédentes sont à moi (ce qu'on a aujourd'hui), pour situer

    python mesurer_partage.py                rapide : parties seules, sans les plans d'internet, 5 répartitions
    python mesurer_partage.py --plans 1      complet : avec les plans d'internet (long)
"""
import argparse
import hashlib
import json
import os
import shutil
import tempfile
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

import appris
import croquis
import rejeu_guide
from partage_layouts import Partage, enregistrement

PART_AMI = 0.5
MODES = ("seul", "partage", "tout")
learned, damaged, layouts = appris.learned, appris.DAMAGED, croquis.layouts


def friend(name, split):
    """Vrai si cette visite est jouée par l'ami : une instance entière va du même côté (même map)."""
    seed = json.loads(Path(name).read_text(encoding="utf-8"))["instance"]
    return hashlib.sha256(f"{split}:{seed}".encode()).digest()[0] < 256 * PART_AMI


def calm():
    """Priorité basse : le jeu et l'overlay passent avant la mesure."""
    if os.name == "nt":
        import ctypes
        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetPriorityClass(ctypes.c_void_p(kernel.GetCurrentProcess()), 0x4000)


def play(job):
    name, split, mode, plans, box = job
    stem = Path(name).stem
    hidden = set() if mode == "tout" else {Path(f).stem for f in Path("atlas").glob("*/*.json") if friend(f, split)}
    shared = False
    if mode == "partage":
        shared = Path(tempfile.mkdtemp(dir=box))
        zone = Path(name).parent.name
        earlier = [f for f in sorted(Path(box, "recu", zone).glob("*.json"), key=os.path.getmtime)
                   if json.loads(f.read_text(encoding="utf-8"))["origine"] < stem
                   and json.loads(f.read_text(encoding="utf-8"))["split"] == split]
        (shared / zone).mkdir()
        for file in earlier:
            for suffix in (".json", "_carte.png"):
                shutil.copy2(file.with_name(file.stem + suffix), shared / zone)
    appris.DAMAGED = damaged | hidden
    appris.learned = lambda zone, before=None, going_to=None: learned(zone, before, going_to, shared=shared)
    croquis.layouts = layouts if plans else lambda *a: []
    _, _, _, rows = rejeu_guide.play(name)
    total = Counter(visites=1, moments=len(rows), avec_fleche=any(r["dit"] for r in rows))
    for row in rows:
        total.update(row)
    if mode == "partage":
        shutil.rmtree(shared, ignore_errors=True)
    return split, mode, total


def prepare(box, names, split):
    """Les visites de l'ami, comme elles arriveraient du serveur."""
    store = Partage(box)
    store.recues = Path(box, "recu")
    order = 0
    for name in names:   # dans l'ordre des visites
        file = Path(name)
        if not friend(name, split) or file.stem in damaged:
            continue
        try:
            record = enregistrement(file)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        record["id"] = hashlib.sha256(f"{split}:{record['id']}".encode()).hexdigest()
        folder = store.ranger(record, store.reglages()["patch"])
        card = folder / f"{record['id']}.json"
        card.write_text(json.dumps({**json.loads(card.read_text(encoding="utf-8")), "origine": file.stem, "split": split}),
                        encoding="utf-8")
        order += 1
        os.utime(card, (order, order))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--plans", action="store_true")
    parser.add_argument("repartitions", nargs="?", type=int, default=None)
    parser.add_argument("--processus", type=int, default=4)
    args = parser.parse_args()
    os.chdir(Path(__file__).parent)
    splits = range(args.repartitions or (1 if args.plans else 5))
    names = sorted(Path("atlas").glob("*/*.json"), key=lambda f: f.stem)
    names = [str(f) for f in names]
    box = tempfile.mkdtemp()
    columns = [("visites", "visites"), ("avec_fleche", "avec flèche"), ("moments", "moments"), ("dit", "flèche"),
               ("mien", "par une partie"), ("porte", "bonne porte"), ("faux_layout", "mauvaise porte"),
               ("cap", "cap à 45°"), ("suivi", "sens suivi")]
    print(f"SIMULATION (un seul vrai joueur), {'avec' if args.plans else 'sans'} les plans d'internet, "
          f"ami = {PART_AMI:.0%} des instances", flush=True)
    totals = {mode: Counter() for mode in MODES}
    with Pool(args.processus, initializer=calm) as pool:
        for split in splits:   # un résultat après chaque répartition : on peut arrêter quand on veut
            prepare(box, names, split)
            jobs = [(n, split, mode, args.plans, box) for n in names if not friend(n, split) for mode in MODES]
            here = {mode: Counter() for mode in MODES}
            for _, mode, total in pool.imap_unordered(play, jobs):
                here[mode].update(total)
            for mode in MODES:
                totals[mode].update(here[mode])
            for title, table in ((f"répartition {split}", here), (f"cumul de {split + 1}", totals)):
                print(f"\n{title}\n{'':8}" + "".join(f"{name:>16}" for _, name in columns))
                for mode in MODES:
                    print(f"{mode:8}" + "".join(f"{table[mode][key]:>16}" for key, _ in columns), flush=True)
    shutil.rmtree(box, ignore_errors=True)
