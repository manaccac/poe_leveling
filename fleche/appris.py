"""Tes parties (et celles des autres joueurs) comme plans : le jeu réutilise les mêmes layouts, et une map enregistrée est à la bonne échelle."""
import json
from pathlib import Path

import cv2
import numpy as np

import itineraire
import partage_layouts
import positions
import quetes
from consignes import AREAS, side

ROOT = Path(__file__).parent
LATEST = 40   # parties gardées par zone, les plus récentes (20 ms chacune)
# parties reçues : au-delà, elles coûtent trop de temps ou de mémoire pendant le jeu (les tiennes : 103 points, 1,3 Mpx au plus)
SHARED_POINTS, SHARED_LENGTH, SHARED_PIXELS, SHARED_READ = 1000, 30000, 4_000_000, 120
ALIKE_EXIT, ALIKE_GAP, ALIKE_PART = 40, 30, 0.90   # deux parties quasi identiques : même sortie, même trajet


class Learned:
    """Une partie enregistrée, avec les mêmes attributs qu'un croquis.Layout."""
    scales = np.array([0.98, 1.0, 1.02])
    own = True

    def __init__(self, record, visit, exits, who="moi-"):
        self.zone, self.name = visit["zone"], who + record.stem
        self.sketch, self.exits = self.name, exits
        self.entrance = np.array(visit["entree"], float)
        seen = (cv2.imdecode(np.fromfile(record.with_name(record.stem + "_carte.png"), np.uint8), 0) > 128).astype(np.uint8)
        near = np.zeros(seen.shape, np.uint8)   # loin de ton trajet, ce sont surtout des effets
        cv2.polylines(near, [np.array([visit["entree"]] + visit["trajet"], np.int32)], False, 1, 180)
        self.walls = seen & near
        self.known = np.zeros(seen.shape, np.uint8)   # ce que cette partie avait vraiment pu dessiner
        cv2.polylines(self.known, [np.array([visit["entree"]] + visit["trajet"], np.int32)], False, 1, 150)
        self.walk = itineraire.dense(np.array([visit["entree"]] + visit["trajet"], float) - self.entrance)
        # les autres portes que l'entrée ; depuis le waypoint, aucune n'est l'entrée
        entry = None if visit.get("waypoint") else visit["entree"]
        self.doors = [np.array(p, float) - self.entrance for p in visit["portes"] if p != entry]
        self.distance = cv2.distanceTransform(1 - self.walls, cv2.DIST_L2, 3)
        self.way = way_of(visit, exits[0])


JUMP = 150            # la map a été perdue entre deux points : on ne sait pas ce qu'il y a entre
# pas d'icône de porte à l'arrivée (vu sur au moins deux parties à pied) : on part de là où tu apparais
SANS_PORTE = {"1_1_8", "2_6_8",   # Prisoner's Gate
              "1_2_1",            # The Southern Forest
              "1_3_7"}            # The Battlefront
# le waypoint est à côté de l'arrivée à pied : les parties des deux départs servent pour les deux (mesuré sur 43 parties)
MEME_DEPART = {"1_2_1"}     # The Southern Forest
ARENAS = {"1_1_7_2", "2_6_7_2"}   # la porte de sortie mène à une arène dans la même zone, la map saute ensuite


QUEST_EXITS = quetes.Quest().exits   # zone -> où le trajet des quêtes sort à pied


def only_way(zone, came_from, going):
    """Vrai si `going` est la seule suite de cette zone, sur la carte du monde en arrivant de `came_from` ou d'après
    les quêtes : même un cul-de-sac est alors la bonne sortie."""
    links = set(AREAS.get(zone, {}).get("connection_ids", []))
    return bool(came_from) and links == {came_from, going} or QUEST_EXITS.get(zone) == {going}


def town_exit(zone, going):
    """Vrai si la suite de la route part à pied de cette zone vers la ville (The Southern Forest, City of Sarn…)."""
    return "town" in (going or "") and QUEST_EXITS.get(zone) == {going}


def exits_of(visit, going_to=None):
    """[la porte vers la suite de la route], ou [] si cette partie ne la montre pas.

    `going_to` : la sortie voulue par la quête, dans les zones qui en ont plusieurs."""
    entry = np.array(visit["entree"], float)
    going, walk = visit["parti_vers"] or "", np.array(visit["trajet"], float)
    doors = [p for p in visit["portes"] if np.linalg.norm(np.array(p) - entry) > 150]
    if visit["zone"] in ARENAS:
        for before, after in zip(walk, walk[1:]):
            near = [p for p in doors if np.linalg.norm(before - p) < 80]
            if near and np.linalg.norm(after - before) > JUMP:
                return near[:1]
        return []
    if going_to and going != going_to and going and "town" not in going and not (going_to == "1_1_3" and side(going)):
        return []   # cette partie est sortie ailleurs
    # vers la ville à pied : même venu de la ville (zone refaite), tant qu'on n'est pas ressorti par où on est entré
    home = town_exit(visit["zone"], going) and bool(visit["sortie"]) and np.linalg.norm(entry - visit["sortie"]) > 150
    if visit["sortie"] and going and (home or "town" not in going and going != visit["venait_de"] and (
            not side(going) or going == going_to or only_way(visit["zone"], visit["venait_de"], going))):
        close = [p for p in doors if np.linalg.norm(np.array(p) - visit["sortie"]) < 60]
        return close[:1] or [visit["sortie"]]
    if visit["zone"] == "1_1_2" and doors and going_to in (None, "1_1_3"):   # The Mud Flats est la porte de gauche (vérifié sur une partie)
        return [min(doors)]
    return []


def lire(record):
    return nettoyer(json.loads(record.read_text(encoding="utf-8")), record)


def nettoyer(visit, record):
    """La fiche d'une partie, les sauts de position réparés et une sortie douteuse oubliée."""
    if visit.get("zone") not in ARENAS:   # dans une arène, un vrai saut de la map peut ressembler à un panneau
        shift = positions.decalages(visit["trajet"])
        if shift.any():
            if visit["entree"] == visit["trajet"][0]:
                visit["entree"] = (np.array(visit["entree"]) + shift[0]).tolist()
            if visit["sortie"]:
                visit["sortie"] = (np.array(visit["sortie"]) + shift[-1]).tolist()
            visit["trajet"] = (np.array(visit["trajet"]) + shift).tolist()
    sortie, doors = visit["sortie"], visit["portes"]
    if sortie and not positions.porte_pres(sortie, doors):
        card = record.with_name(record.stem + "_carte.png")
        portal = not town_exit(visit.get("zone"), visit["parti_vers"]) and positions.portail(visit["parti_vers"], sortie, doors)
        if portal or card.exists() and positions.perdue(
                sortie, doors, cv2.imdecode(np.fromfile(card, np.uint8), 0) > 128):
            visit["sortie"] = None
    return visit


def sure_doors(zone):
    """Vrai si, dans tes parties de cette zone, toute porte vue loin de l'entrée était la sortie (au moins une fois).

    None si aucune partie ne permet de le dire. The Fellshrine Ruins montre des icônes orange qui ne sont pas des sorties. Upper Prison : portes intérieures, gérées à part."""
    good = 0
    for record in (ROOT / "atlas" / zone).glob("*.json"):
        visit = lire(record)
        going = visit["parti_vers"] or ""
        if record.stem in DAMAGED or not visit["portes"] or visit["portes"][0] != visit["entree"] or not visit["sortie"] or "town" in going or going == visit["venait_de"]:
            continue
        for door in visit["portes"]:
            if np.linalg.norm(np.array(door) - visit["entree"]) < 150 or np.linalg.norm(np.array(door) - visit["trajet"][0]) < 150:
                continue
            if np.linalg.norm(np.array(door) - visit["sortie"]) < 60:
                good += 1
            elif zone not in ARENAS:
                return False
    return True if good else None


def lone_door(zone):
    """Vrai si, dans cette zone, la seule porte vue en plus de l'entrée s'est presque toujours révélée la sortie.

    Compte tes parties et celles reçues. Mesuré : The Mud Flats 11 sur 11, The Coast 2 sur 7."""
    good = bad = 0
    for folder in ("atlas", "atlas_partage"):
        for record in (ROOT / folder / zone).glob("*.json"):
            visit = lire(record)
            going = visit["parti_vers"] or ""
            if record.stem in DAMAGED or visit.get("waypoint") or not entry_known(visit) or not visit["sortie"] \
                    or not going or not town_exit(zone, going) and ("town" in going or going == visit["venait_de"]):
                continue
            doors = [p for p in visit["portes"] if np.linalg.norm(np.array(p) - visit["entree"]) > 300]
            if len(doors) == 1:
                right = np.linalg.norm(np.array(doors[0]) - visit["sortie"]) < 60
                good, bad = good + right, bad + (not right)
    return zone not in ARENAS and good >= (2 if zone in SANS_PORTE else 3) and bad * 8 <= good


def way_of(visit, end):
    """Chemin de l'entrée à cette sortie, détours enlevés, ou None si la map a été perdue en route."""
    walk = np.array(visit["trajet"], float)
    stop = int(np.argmin(np.linalg.norm(walk - np.array(end, float), axis=1)))
    if np.linalg.norm(walk[stop] - end) > JUMP:
        return None
    way = itineraire.shortcut([visit["entree"], *walk[:stop + 1], end])
    return way if np.linalg.norm(np.diff(way, axis=0), axis=1).max() <= JUMP + 50 else None


def pair_doors(parties):
    """The Coast a deux portes voisines : si une partie n'a vu que la mauvaise, une autre du même layout le dit."""
    pairs = [(min(p.doors, key=lambda d: d[0]), max(p.doors, key=lambda d: d[0])) for p in parties if len(p.doors) == 2]
    pairs = [(good, wrong) for good, wrong in pairs if 60 < np.linalg.norm(good - wrong) < 120]
    for p in parties:
        end = np.array(p.exits[0], float) - p.entrance
        right = next((good for good, wrong in pairs if np.linalg.norm(end - wrong) < 15), None)
        if right is not None:
            p.exits = [tuple(right + p.entrance)]
            p.way = np.vstack([p.way[:-1], p.exits[0]])


DAMAGED = set(json.loads((ROOT / "abimees.json").read_text(encoding="utf-8"))["parties"])   # maps mélangées par un bug


def entry_known(visit):
    """Vrai si on sait par où tu es entré : sa porte a été vue (pas forcément la première), ou la zone n'en montre pas."""
    return visit["entree"] in visit["portes"] or visit["zone"] in SANS_PORTE and visit["entree"] == visit["trajet"][0]


def usable(record, visit, going_to, who="moi-", from_waypoint=False):
    """La partie comme plan, ou None : il faut être parti du même genre d'endroit (porte ou waypoint)
    et avoir un chemin jusqu'à la sortie."""
    if visit["zone"] in MEME_DEPART:
        entered_by_door = bool(visit.get("waypoint")) or entry_known(visit)
    elif from_waypoint:
        entered_by_door = bool(visit.get("waypoint"))
    else:
        entered_by_door = not visit.get("waypoint") and entry_known(visit)
    exits = exits_of(visit, going_to)
    if entered_by_door and exits:
        layout = Learned(record, visit, exits, who)
        if layout.way is not None:
            return layout
    return None


def alike(a, b):
    """Vrai si ces deux parties n'apportent rien l'une à l'autre."""
    out = lambda p: np.array(p.exits[0], float) - p.entrance
    if np.linalg.norm(out(a) - out(b)) > ALIKE_EXIT:
        return False
    covered = lambda p, q: np.mean(np.linalg.norm(p[:, None] - q[None], axis=2).min(axis=1) < ALIKE_GAP) >= ALIKE_PART
    return bool(covered(a.walk, b.walk) and covered(b.walk, a.walk))


def received(folder, zone, going_to, patch, mine, room, from_waypoint=False):
    """Jusqu'à `room` parties reçues, du même patch, qui ne répètent ni les tiennes ni entre elles."""
    out = []
    if room <= 0:
        return out
    files = sorted((Path(folder) / zone).glob("*.json"), key=lambda f: (f.stat().st_mtime, f.stem), reverse=True)
    for record in files[:SHARED_READ]:
        try:
            visit = json.loads(record.read_text(encoding="utf-8"))
            walk = np.array([visit["entree"]] + visit["trajet"], float)
            if (visit["zone"] != zone or visit.get("patch") != patch or len(walk) > SHARED_POINTS
                    or np.linalg.norm(np.diff(walk, axis=0), axis=1).sum() > SHARED_LENGTH):
                continue
            header = record.with_name(record.stem + "_carte.png").read_bytes()[16:24]
            if int.from_bytes(header[:4], "big") * int.from_bytes(header[4:], "big") > SHARED_PIXELS:
                continue
            layout = usable(record, nettoyer(visit, record), going_to, "ami-", from_waypoint)   # après les limites de taille
        except (OSError, ValueError, KeyError, TypeError, IndexError, cv2.error):
            continue   # une partie reçue ne doit jamais empêcher de charger la zone
        if layout and not any(alike(layout, other) for other in mine + out):
            out.append(layout)
            if len(out) == room:
                break
    return out


def learned(zone, before=None, going_to=None, shared=None, from_waypoint=False):
    """Parties utilisables comme plans (`before` : seulement celles d'avant ce nom, pour mesurer honnêtement).

    Les tiennes d'abord ; les parties reçues ne prennent que les places libres sous `LATEST`.
    `shared` : dossier des parties reçues, False pour aucune. Par défaut : atlas_partage/ si la réception est
    activée, et jamais quand on mesure (`before`)."""
    out = []
    for record in sorted((ROOT / "atlas" / zone).glob("*.json"), reverse=True):
        if before and record.stem >= before or record.stem in DAMAGED:
            continue
        layout = usable(record, lire(record), going_to, from_waypoint=from_waypoint)
        if layout:
            out.append(layout)
        if len(out) == LATEST:
            break
    settings = partage_layouts.PARTAGE.reglages()
    if shared is None and settings["reception"] and not before:
        shared = partage_layouts.PARTAGE.recues
    mine = len(out)
    if shared:
        out += received(shared, zone, going_to, settings["patch"], out, LATEST - mine, from_waypoint)
    if zone == "1_1_2" and going_to in (None, "1_1_3"):
        pair_doors(out)
        kept = out[:mine]
        for layout in out[mine:]:   # la porte corrigée peut avoir rendu deux parties reçues identiques
            if not any(alike(layout, other) for other in kept):
                kept.append(layout)
        out = kept
    return out
