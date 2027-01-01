"""Atlas personnel : une fiche par zone traversée (carte explorée, entrée, sortie prise, destination)."""
import json
import time

import cv2
import numpy as np

import partage_layouts
import positions
from minimap import ROOT

FOLDER = ROOT / "atlas"


def save(tracker, zone, came_from, went_to, seed, walked_out, names, folder=FOLDER):
    """Enregistre la visite qui se termine. La sortie n'est connue que si tu es parti à pied."""
    if len(tracker.path) < 5:
        return None
    ys, xs = np.nonzero(tracker.canvas)
    walk = np.array(tracker.path) // 2  # le trajet peut dépasser les traits vus
    low = np.maximum(0, np.minimum((xs.min(), ys.min()), walk.min(axis=0)) - 30).astype(int)
    high = (np.maximum((xs.max(), ys.max()), walk.max(axis=0)) + 30).astype(int)
    corner = low
    crop = tracker.canvas[low[1]:high[1], low[0]:high[0]]

    def local(point):  # pixels écran de la mosaïque -> pixels de l'image enregistrée
        return (np.asarray(point) / 2 - corner).astype(int).tolist()

    visit = {
        "zone": zone, "nom": names.get(zone, {}).get("name"), "instance": seed,
        "patch": partage_layouts.PARTAGE.reglages()["patch"],   # celui réglé au moment de la visite
        "venait_de": came_from, "parti_vers": went_to, "destination": names.get(went_to, {}).get("name"),
        "entree": local(tracker.entrance if tracker.entrance is not None else tracker.path[0]),
        "sortie": local(tracker.path[-1]) if walked_out and tracker.blind < 5 else None,
        "portes": [local(door) for door in tracker.confirmed],
        "trajet": [local(point) for point in tracker.path],
        "affichages": [[local(point), sketch, usual] for point, sketch, usual, _ in tracker.shown],
        "oranges": [[local(point), cap] for point, _, _, cap in tracker.shown if cap is not None],
    }
    # un portail vers la ville, ou une position perdue en quittant la zone : la sortie reste inconnue
    if visit["sortie"]:
        doors = visit["portes"] + [local(door) for door, _ in getattr(tracker, "doors", [])]
        if positions.portail(went_to, visit["sortie"], doors) or positions.perdue(visit["sortie"], doors, crop):
            visit["sortie"] = None
    # map jamais affichée, ou mal suivie : la partie reste chez toi, elle tromperait les autres
    frames = getattr(tracker, "frames", 0)
    if len(tracker.path) < 0.5 * frames or getattr(tracker, "unseen", 0) >= 10 and not getattr(tracker, "proven", True):
        visit["prive"] = True
    if not getattr(tracker, "walked", True):
        visit["waypoint"] = True   # partie commencée sur le waypoint : sert aux prochaines arrivées par là
    if getattr(tracker, "boss", None):   # là où tu étais quand il a parlé
        visit["boss"] = {"nom": tracker.boss[0], "pos": local(tracker.boss[1])}
    where = folder / zone
    where.mkdir(parents=True, exist_ok=True)
    stem = where / f"{time.strftime('%Y%m%d-%H%M%S')}_{seed}"
    cv2.imwrite(f"{stem}_carte.png", (crop * 255).astype(np.uint8))
    picture = cv2.cvtColor((crop * 170).astype(np.uint8), cv2.COLOR_GRAY2BGR)
    cv2.polylines(picture, [np.array(visit["trajet"], np.int32)], False, (0, 200, 255), 2)
    cv2.circle(picture, visit["entree"], 14, (0, 255, 0), -1)  # vert : entrée
    if visit["sortie"]:
        cv2.circle(picture, visit["sortie"], 14, (0, 0, 255), -1)  # rouge : sortie prise
    cv2.imwrite(f"{stem}.png", picture)
    stem.with_name(stem.name + ".json").write_text(json.dumps(visit, ensure_ascii=False), encoding="utf-8")
    return stem
