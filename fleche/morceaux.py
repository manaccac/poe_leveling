"""Signal de doute : des morceaux de map déjà vus contredisent-ils la flèche verte ?

Un carré autour de toi est cherché dans tes anciennes maps de la zone ; chaque endroit ressemblant vote pour la direction
que tu as suivie ensuite. Rejeu de tes parties : flèche contredite juste 45 fois sur 100, contre 87 sinon.
Comme flèche à part entière, les morceaux ne font pas mieux que l'orange actuelle : ils ne servent qu'à douter.
"""
import json
import math
import threading
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

import appris
import croquis
import dynamique

HALF = 120        # moitié du côté d'un morceau, en pixels de la mosaïque (demi-échelle)
FAT = np.ones((5, 5), np.uint8)
ALIKE, AGREE, MANY = 0.5, 0.5, 3     # meilleure ressemblance, accord des votes, nombre de votes
APART = 45        # degrés : au-delà, les morceaux contredisent la flèche
NEAR = 150        # un avis calculé plus loin que ça de toi ne compte plus
LAST = 50         # parties les plus récentes comparées (0,65 s pour 46)


@lru_cache(maxsize=200)
def prior(record):
    """(map bordée, trajet coupé à la sortie, sortie) d'une partie, ou None si elle ne montre pas la sortie."""
    try:
        visit = json.loads(record.read_text(encoding="utf-8"))
        if not visit["portes"] or visit["portes"][0] != visit["entree"]:
            return None
        exits = appris.exits_of(visit)
        if not exits:
            return None
        png = record.with_name(record.stem + "_carte.png")
        seen = (cv2.imdecode(np.fromfile(png, np.uint8), 0) > 128).astype(np.uint8)
        goal = np.array(exits[0], float)
        walk = np.array(visit["trajet"], float)
        walk = walk[: int(np.argmin(np.linalg.norm(walk - goal, axis=1))) + 1]
    except (OSError, ValueError, KeyError, TypeError, cv2.error):
        return None
    world = cv2.copyMakeBorder(cv2.dilate(seen, FAT), HALF, HALF, HALF, HALF, cv2.BORDER_CONSTANT)
    return world.astype(np.float32), np.vstack([walk, goal]), goal


def votes(records, patch):
    """[(cap, ressemblance)] des endroits des anciennes maps qui ressemblent au carré autour de toi."""
    if patch.shape != (2 * HALF, 2 * HALF) or patch.sum() < 150:
        return []
    patch = cv2.dilate(patch, FAT).astype(np.float32)
    out = []
    for record in records:
        known = prior(record)
        if known is None:
            continue
        world, path, goal = known
        if world.shape[0] < patch.shape[0] or world.shape[1] < patch.shape[1]:
            continue
        found = np.nan_to_num(cv2.matchTemplate(world, patch, cv2.TM_CCOEFF_NORMED), posinf=0, neginf=0)
        for _ in range(2):
            _, score, _, (x, y) = cv2.minMaxLoc(found)
            if score < 0.2:
                break
            found[max(0, y - HALF):y + HALF, max(0, x - HALF):x + HALF] = 0
            spot = np.array([x, y], float)      # la bordure compense le demi-morceau
            gaps = np.linalg.norm(path - spot, axis=1)
            j = int(np.argmin(gaps))
            if gaps[j] > 200 or np.linalg.norm(spot - goal) < 60:
                continue
            ahead = next((p for p in path[j:] if np.linalg.norm(p - spot) > 180), goal)
            out.append((croquis.bearing(spot, ahead), float(score)))
    return out


def opinion(found):
    """Direction sur laquelle les morceaux s'accordent, ou None."""
    if len(found) < MANY or max(score for _, score in found) < ALIKE:
        return None
    weights = [math.exp(8 * score) for _, score in found]
    x = sum(w * math.cos(math.radians(cap)) for (cap, _), w in zip(found, weights))
    y = sum(w * math.sin(math.radians(cap)) for (cap, _), w in zip(found, weights))
    return None if math.hypot(x, y) / sum(weights) < AGREE else math.degrees(math.atan2(y, x)) % 360


class Doubt:
    """Calcule l'avis des morceaux à côté de la boucle, sur la dernière position demandée."""

    def __init__(self, folder):
        self.folder, self.busy, self.last = Path(folder), False, None

    def look(self, zone, canvas, here):
        x, y = int(here[0]), int(here[1])
        if x < HALF or y < HALF:
            return
        patch = (canvas[y - HALF:y + HALF, x - HALF:x + HALF] > 0).astype(np.uint8)   # copie : la mosaïque bouge
        records = sorted((self.folder / zone).glob("*.json"), key=lambda f: f.stem)[-LAST:]
        self.last = (zone, np.array(here, float), opinion(votes(records, patch)))

    def _run(self, *args):
        try:
            self.look(*args)
        finally:
            self.busy = False

    def against(self, zone, canvas, here, cap):
        """Vrai si le dernier avis, pris près d'ici, contredit `cap`. Relance un calcul pour l'image suivante."""
        if not self.busy:
            self.busy = True
            threading.Thread(target=self._run, args=(zone, canvas, np.array(here, float)), daemon=True).start()
        last = self.last
        if last is None or last[0] != zone or last[2] is None or np.linalg.norm(last[1] - here) > NEAR:
            return False
        return dynamique.gap(last[2], cap) > APART
