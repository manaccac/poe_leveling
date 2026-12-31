"""Position des boss (prototype). Quand le boss de la zone parle pour la première fois, on note où tu es ;
sur une map reconnue comme une de ces parties, la flèche peut ensuite viser cet endroit.

`python boss.py <Client.txt>` retrouve aussi les positions de tes parties déjà filmées.
"""
import json
import re
import sys
import time
from pathlib import Path

import cv2
import numpy as np

import appris
import dynamique
import partage_layouts
from guide import Guide

ROOT = Path(__file__).parent
# le préfixe système évite le chat d'équipe, de guilde et privé, qui commencent par # % & $ @ ou <
LINE = re.compile(r"\[INFO Client \d+\] ([^#@$%&<\[\]:]+): ")


def names(leg):
    """Boss à tuer à cette étape."""
    return [s["nom"] for s in (leg or {}).get("faire", []) if s.get("type") == "tue" and s["nom"] != "Everything"]


def of_zone(zone):
    """Tous les boss à tuer dans cette zone, quelle que soit l'étape : le guide peut se tromper d'étape."""
    legs = json.loads((ROOT / "quetes.json").read_text(encoding="utf-8"))
    return list(dict.fromkeys(n for leg in legs if leg["zone"] == zone for n in names(leg)))


def heard(text, wanted):
    """Le boss de `wanted` qui parle dans ces lignes du journal, ou None."""
    for who in LINE.findall(text):
        who = who.split(",")[0].strip()
        for name in wanted:
            if who == name or who.endswith(" " + name):   # « Captain Arteri », « Merveil, the Siren »
                return name
    return None


class Memory:
    """Les parties de cette zone où la position de ce boss est connue (les tiennes puis celles reçues),
    comparées à la map en cours."""
    compare = Guide.compare_own

    def __init__(self, zone, name, folder=ROOT / "atlas", shared=None):
        self.name, self.own = name, []
        self.load(sorted((folder / zone).glob("*.json"), reverse=True), name, "moi-")
        settings = partage_layouts.PARTAGE.reglages()
        if shared is None and settings["reception"]:
            shared = partage_layouts.PARTAGE.recues
        if shared:
            recent = sorted((Path(shared) / zone).glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
            self.load(recent[:appris.SHARED_READ], name, "ami-", settings["patch"])
        self.fits, self.along, self.rejected = {}, {}, set()
        self.walk, self.own_name, self.own_streak = 0.0, None, 0

    def load(self, records, name, who, patch=None):
        for record in records:
            if len(self.own) >= appris.LATEST:
                return
            try:
                visit = json.loads(record.read_text(encoding="utf-8"))
                boss = visit.get("boss")
                if (record.stem in appris.DAMAGED or not boss or boss["nom"] != name
                        or patch and visit.get("patch") != patch or not appris.entry_known(visit)):
                    continue
                layout = appris.Learned(record, visit, [boss["pos"]], who)
            except (OSError, ValueError, KeyError, TypeError, IndexError, cv2.error):
                continue   # une partie reçue abîmée ne doit pas arrêter la flèche
            layout.way = None
            self.own.append(layout)

    def target(self, tracker):
        """Où serait le boss sur la mosaïque en cours (pixels écran), ou None si la map n'est pas reconnue."""
        snapshot = tracker.guide.snapshot(tracker) if self.own and tracker.guide and tracker.path else None
        if snapshot is None or not snapshot[3]:
            return None
        self.compare(snapshot)
        name = dynamique.own_leader(self)
        if not name:
            return None
        layout = next(l for l in self.own if l.name == name)
        _, scale, base = self.fits[name]
        return (np.asarray(base) + (np.array(layout.exits[0]) - layout.entrance) * scale) * 2


def backfill(log, atlas=ROOT / "atlas", films=ROOT / "films"):
    """Ajoute la position du boss aux parties filmées, d'après l'heure de sa première réplique."""
    wanted = {}
    for leg in json.loads((ROOT / "quetes.json").read_text(encoding="utf-8")):
        wanted.setdefault(leg["zone"], []).extend(names(leg))
    said = []   # (heure, ligne)
    with open(log, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if LINE.search(line):
                said.append((time.mktime(time.strptime(line[:19], "%Y/%m/%d %H:%M:%S")), line))
    found = []
    for film in films.glob("*/*.npz") if films.exists() else []:
        record = atlas / film.parent.name / f"{film.stem}.json"
        if film.stem.endswith("_photos") or not record.exists() or not wanted.get(film.parent.name):
            continue
        visit = json.loads(record.read_text(encoding="utf-8"))
        times = np.load(film)["places"][:, 0]
        if len(times) != len(visit["trajet"]):
            continue
        for at, line in said:
            if times[0] <= at <= times[-1] and (name := heard(line, wanted[film.parent.name])):
                visit["boss"] = {"nom": name, "pos": visit["trajet"][int(np.argmin(abs(times - at)))]}
                record.write_text(json.dumps(visit, ensure_ascii=False), encoding="utf-8")
                found.append((film.parent.name, name, record.stem))
                break
    return found


if __name__ == "__main__":
    for zone, name, stem in backfill(sys.argv[1]):
        print(zone, name, stem)
