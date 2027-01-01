"""Flèche de direction en direct : montre où se trouve probablement la sortie de la zone.

Flèche verte : ta map est reconnue (une de tes parties, ou un plan d'internet), elle suit le chemin jusqu'à la porte.
Flèche orange : rien de reconnu, c'est la meilleure estimation. Toujours une phrase courte dessous (consignes.json).

Lecture seule : photographie la fenêtre du jeu et lit Client.txt. N'envoie ni touche ni clic.
`python direction.py` pour l'affichage, `python direction.py rejouer` pour tester sur les captures.
"""
import ctypes
import json
import math
import queue
import re
import sys
import threading
import time
import tkinter as tk
from pathlib import Path

import cv2
import numpy as np
from PIL import ImageGrab

sys.path.append(str(Path(__file__).resolve().parent.parent))   # i18n, partagé avec le HUD

import appris
import atlas
import barre_vie
import boss
import croquis
import ecran
import i18n
from i18n import icone, rendu
import quetes
import reglages_jeu
import dynamique
from guide import Guide
from capture_minimap import AREA, LOG, game_box, real_pixels, start_box
import issues
import morceaux
import partage_layouts
import positions
from minimap import MASKED, ROOT, borders, lines, unexplored

CENTER = np.array((960, 520))  # ton perso sur l'écran (ramené à 1920x1080, voir ecran.py)
WIDTH, HEIGHT, HOLE, TOP = 560, 76, "#010101", 974   # notre texte : au ras de la barre d'XP (1920x1080)
SIZE, PAD = 3000, 200          # mosaïque à demi-échelle
PANEL = 334                    # un panneau ouvert (inventaire, waypoint) décale tout l'écran d'autant
DOOR_FAR = 0.8                 # la sortie est au moins à 80 % de la plus petite distance entrée-sortie connue
DOOR_TRIES = 8                 # images à côté d'une porte avant de comprendre que ce n'est pas elle
JUMP, BESIDE = 300, 250        # saut de la map entre deux images, distance à la porte qui l'explique
LOST = 5                       # images de suite sans pouvoir te situer : plus de flèche
TRUST = 0.35                   # un trait reste s'il est revu dans au moins 35 % des images où il devrait l'être
AREAS = json.loads((ROOT / "areas.json").read_text(encoding="utf-8"))


def on_foot(before, zone):
    """Vrai si on passe d'une zone à sa voisine à pied (donc par une porte) ; sinon waypoint ou portail."""
    return before in AREAS.get(zone, {}).get("connection_ids", [])


ICON = cv2.imread(str(ROOT / "icone_waypoint.png"))
WAYPOINTS = [ICON[:, i:i + 19].min(axis=2) for i in (0, 19)]   # l'icône du jeu, sur deux fonds


def waypoint(image):
    """(centre de l'icône de waypoint sur la map, en coordonnées écran, ou None ; ressemblance)."""
    b, g, r = cv2.split(image)
    white = cv2.min(cv2.min(b, g), r)
    for x0, y0, x1, y1 in MASKED:
        white[y0:y1, x0:x1] = 0
    left, top = 260, 100   # le bord de l'écran ne sert à rien : l'icône y sera vue en approchant
    white = white[top:940, left:1660]
    # 46 parties : 0,62 au plus dans les zones sans waypoint, 0,8 à 1 quand l'icône est là
    match = np.maximum(*[cv2.matchTemplate(white, icon, cv2.TM_CCOEFF_NORMED) for icon in WAYPOINTS])
    _, score, _, (x, y) = cv2.minMaxLoc(match)
    return (np.array((x + 9 + left, y + 9 + top)), score) if score > 0.78 else (None, score)


def open_panel(image):
    """Décalage de l'écran dû au panneau ouvert : PANEL (à gauche), -PANEL (à droite) ou 0.

    Le bord d'un panneau est une ligne droite de haut en bas (1 864 images : 0,85 au moins avec, 0,45 au plus sans)."""
    shift = 0
    for middle, way in ((663 - view.marge, PANEL), (1257 + view.marge, -PANEL)):   # collé au bord du vrai écran
        if not 10 <= middle <= ecran.LARGEUR - 11:
            continue
        gray = cv2.cvtColor(image[200:900, middle - 10:middle + 11], cv2.COLOR_BGR2GRAY).astype(int)
        step = gray[:, 2:] - gray[:, :-2]
        if max((step > 6).mean(axis=0).max(), (step < -6).mean(axis=0).max()) > 0.65:
            shift += way
    return shift


DOOR = cv2.imread(str(ROOT / "icone_porte.png"), cv2.IMREAD_UNCHANGED)   # le dessin et, en 4e couche, ses pixels sûrs


def is_door(image, x, y):
    """Vrai si c'est le dessin exact de la porte, et non un décor orange.

    434 détections de 100 parties : 0,83 au moins pour les portes, 0,78 au plus pour le sol et les flammes."""
    height, width = DOOR.shape[:2]
    left, top = int(round(x - width / 2)), int(round(y - height / 2))
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            patch = image[max(0, top + dy):top + dy + height, max(0, left + dx):left + dx + width].astype(int)
            if patch.shape[:2] == (height, width) and np.mean(
                    np.abs(patch - DOOR[..., :3]).max(axis=2)[DOOR[..., 3] > 0] < 28) > 0.8:
                return True
    return False


def doors(image):
    """Centres des icônes orange de porte (coordonnées écran)."""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (7, 190, 140), (16, 225, 235))
    for x0, y0, x1, y1 in MASKED:
        mask[y0:y1, x0:x1] = 0
    _, _, stats, centers = cv2.connectedComponentsWithStats(mask, 8)
    return [centers[i] for i, (_, _, w, h, area) in enumerate(stats)
            if i and 6 <= w <= 16 and 9 <= h <= 20 and area >= 0.5 * w * h and is_door(image, *centers[i])]


def visible():
    """Partie de l'écran (demi-échelle) où un trait de map peut être lu."""
    mask = np.ones((1080, 1920), np.uint8)
    for x0, y0, x1, y1 in MASKED:
        mask[y0:y1, x0:x1] = 0
    mask[380:640, 820:1100] = 0
    left = int(CENTER[0]) - WIDTH // 2
    mask[TOP:TOP + HEIGHT, left:left + WIDTH] = 0   # notre flèche
    return cv2.resize(cv2.erode(mask, np.ones((9, 9))), None, fx=0.5, fy=0.5, interpolation=cv2.INTER_NEAREST) > 0


VISIBLE = visible()
view, ALL_MASKED = ecran.Ecran(), list(MASKED)   # la fenêtre du jeu ; les zones d'interface d'un écran 16:9


def fit(box):
    """La fenêtre du jeu a changé de taille ou de place : tout s'y adapte."""
    global view, VISIBLE
    view = ecran.Ecran(box)
    MASKED[:] = view.caches(ALL_MASKED)   # la même liste sert dans minimap
    VISIBLE = visible()
    note(f"écran {box[2] - box[0]}x{box[3] - box[1]}, échelle {view.echelle:.2f}")


class Tracker:
    """Une zone : mosaïque des traits, trajet parcouru et portes repérées (en pixels de map)."""

    def __init__(self, walked=True):
        self.no_entry = False       # zone sans icône de porte à l'arrivée
        self.walked = walked        # entré par une porte, et non par waypoint
        self.generation = 0         # augmente à chaque remise à zéro de la mosaïque
        self.inner_doors = False    # zone à portes intérieures (ailleurs, un saut de la map est un retour par waypoint)
        self.guide = None           # comparaison avec les plans de la zone, pour cette instance
        self.aim = None             # dernière direction affichée, pour que la flèche ne saute pas
        self.taken = {}             # zone voisine -> (génération, porte prise pour y aller)
        self.step = None            # étape de quête visée par `guide`
        self.passed = {}            # porte -> images passées juste à côté sans la prendre
        self.shown = []             # (position, cap vert, ancien cap, cap orange), pour mesurer
        self.photos = []            # centre de l'écran de chaque image, pour régler la lecture
        self.restart()

    def restart(self):
        self.generation += 1
        self.shown = []
        self.canvas = np.zeros((SIZE, SIZE), np.float32)   # murs retenus
        self.hits = np.zeros((SIZE, SIZE), np.uint16)      # images où chaque trait a été vu
        self.looks = np.zeros((SIZE, SIZE), np.uint16)     # images où il aurait dû l'être, depuis la 1re fois
        self.edges = np.zeros((SIZE, SIZE), np.uint8)      # bords inexplorés (bleus) : images de suite où ils sont vus
        self.recent = []            # zones des 3 dernières images
        self.film = []              # (heure, position, traits vus) de chaque image, pour rejouer la partie
        self.offset = None          # coin de l'image courante dans la mosaïque (demi-échelle)
        self.path = []
        self.doors = []             # [position, nombre de fois vue]
        self.rings = []             # [position, nombre de fois vue] des icônes de waypoint
        self.boss = None            # (nom, position) quand le boss de la zone a parlé ou montré sa barre
        self.boss_seen = False      # sa barre de vie a été lue : la position est la bonne
        self.wants_trial, self.trial_done = False, False
        self.books = []             # [position, fois vue] des icônes « livre », cherchées dans les zones à trial
        self.confirmed = []         # portes sûres, dans l'ordre où elles l'ont été
        self.entrance = None        # porte d'arrivée : une fois trouvée, elle ne change plus
        self.aim_zone = None        # zone où la quête veut aller à pied, si on la connaît
        self.panel = 0              # décalage dû au panneau ouvert : 0, PANEL (à gauche) ou -PANEL (à droite)
        self.lost = 0
        self.missed = []            # dernières images qu'on n'a pas su placer
        self.proven = False         # map affichée à l'écran : sûr depuis qu'on a vu ses bords bleus deux images de suite
        self.edge, self.unseen = 0, 0   # bords bleus de l'image d'avant ; images de suite sans eux
        self.blind = 0              # images de suite où tu n'as pas pu être situé

    def place(self, soft):
        height, width = soft.shape
        if self.offset is None:
            self.offset = np.array(((SIZE - width) // 2, (SIZE - height) // 2))
            return True
        corner = self.offset - PAD
        window = self.canvas[corner[1]:corner[1] + height + 2 * PAD, corner[0]:corner[0] + width + 2 * PAD]
        if self.lost >= 3:
            ys, xs = np.nonzero(self.canvas)
            corner = np.maximum(0, (xs.min() - width // 2, ys.min() - height // 2))
            window = self.canvas[corner[1]:ys.max() + height, corner[0]:xs.max() + width]
        if window.shape[0] < height or window.shape[1] < width or corner.min() < 0:
            return False
        match = cv2.matchTemplate(window, soft, cv2.TM_CCORR)
        _, peak, _, where = cv2.minMaxLoc(match)
        x, y = where
        match[max(0, y - 25):y + 26, max(0, x - 25):x + 26] = 0
        other = float(match.max())   # meilleur calage ailleurs : s'il est presque aussi bon, on ne sait pas
        share = peak / max(1.0, min(float(soft.sum()), float(window.sum())))
        if soft.sum() < 1200 and (share < 0.5 or peak < 1.35 * other):   # peu de traits : un hasard suffit à tromper
            return False
        if not (share >= 0.4 and peak >= 1.08 * other or share >= 0.3 and peak >= 1.5 * other):
            return False
        self.offset = corner + np.array(where)
        return True

    def feed(self, image):
        """Ajoute une image ; renvoie True si elle a pu être recalée."""
        self.panel = open_panel(image)
        mask = lines(image)
        if self.panel > 0:     # rien de la map sous le panneau
            mask[:, :max(0, 670 - view.marge)] = 0
        elif self.panel < 0:
            mask[:, 1250 + view.marge:] = 0
        self.pixels = int(np.count_nonzero(mask))
        self.blind += 1
        shown = False
        if not self.proven and not self.panel:
            edge = int(np.count_nonzero(borders(image)))
            shown = self.proven = min(edge, self.edge) >= 130 and edge + self.edge >= 500
            self.edge, self.unseen = edge, self.unseen + 1 if edge < 130 else 0
        if self.pixels < 250:
            return False
        soft = cv2.resize(cv2.dilate(mask, np.ones((7, 7))), None, fx=0.5, fy=0.5)
        soft = (soft > 60).astype(np.float32)
        blue = unexplored(image, mask).astype(np.uint8) * 255
        blue = cv2.resize(cv2.dilate(blue, np.ones((5, 5))), None, fx=0.5, fy=0.5) > 60
        placed = self.place(soft)
        if not placed and shown:   # la map vient de s'afficher : ce qu'on suivait était du décor
            self.restart()
            placed = self.place(soft)
        if not placed:
            self.lost += 1
            self.missed = [*self.missed, image][-4:]
            # début de zone trop pauvre pour s'y recaler : on repart des dernières images, qui vont ensemble
            if self.lost < 4 or len(self.path) >= 6:
                return False
            again = self.missed
            self.restart()
            for one in again[:-1]:
                self.feed(one)
            if not self.place(soft):
                self.restart()
                self.place(soft)
        before = self.path[-1] if self.path and self.blind <= 2 else None   # position assez fraîche pour comparer
        self.lost = self.blind = 0
        self.missed = []
        x, y = self.offset
        height, width = soft.shape
        area = self.canvas[y:y + height, x:x + width]
        if area.shape != soft.shape:
            return False
        # sorts et monstres ne sont vus qu'une ou deux fois au même endroit : ils s'effacent
        place = np.s_[y:y + height, x:x + width]
        self.hits[place] += soft > 0
        hits = self.hits[place]
        self.looks[place] += (hits > 0) & (VISIBLE | (soft > 0))
        looks = self.looks[place]
        area[:] = (hits > 0) & ((looks <= 2) | (hits >= TRUST * looks))
        edges = self.edges[place]   # hors de l'écran, on garde le dernier état connu
        edges[:] = np.where(blue, np.minimum(cv2.dilate(edges, np.ones((5, 5))) + 1, 9), np.where(VISIBLE, 0, edges))
        self.recent.append(place)
        if len(self.recent) > 3:   # vu une seule fois, il y a plus de 3 images : un effet
            old = self.recent.pop(0)
            self.canvas[old][(self.hits[old] < 2)] = 0
            area[(soft > 0) & (hits < 2)] = 1   # ce qui vient d'apparaître reste provisoirement
        self.film.append((time.time(), int(x), int(y), cv2.imencode(".png", (soft * 100 + blue * 155).astype(np.uint8))[1]))
        origin = self.offset * 2
        self.path.append(self.standing(origin + CENTER, before))
        ring, alike = waypoint(image) if max((r[1] for r in self.rings), default=0) < 4 else (None, 0)
        if ring is not None:
            spot = origin + ring
            near = next((r for r in self.rings if np.linalg.norm(r[0] - spot) < 40), None)
            if near:
                near[0], near[1] = spot, near[1] + 1
            else:
                self.rings.append([spot, 2 if alike > 0.9 else 1])   # très net : une fois suffit
            if self.walked and len(self.path) <= 2 and np.linalg.norm(spot - self.path[0]) < 15:
                self.walked, self.entrance = False, None   # arrivé sur le waypoint, même depuis une zone voisine
        for center in books(image) if self.wants_trial else ():
            if on_character(center, self.panel):
                continue
            spot = origin + center
            near = next((b for b in self.books if np.linalg.norm(b[0] - spot) < 30), None)
            if near:
                near[0], near[1] = spot, near[1] + 1
            else:
                self.books.append([spot, 1])
        for center in doors(image):
            spot = origin + center
            for door in self.doors:
                if np.linalg.norm(door[0] - spot) < 25:
                    door[1] += 1
                    if door[1] == 3:
                        self.confirm(door[0])
                    break
            else:
                self.doors.append([spot, 1])
        return True

    def standing(self, center, before=None):
        """Ta position, si le centre de l'écran est en `center` : un panneau qui s'ouvre décale l'écran, pas ton perso."""
        return positions.debout(before, center, self.panel)

    def walls(self):
        """Vrais murs seulement : le trait bleu entoure ce que tu as exploré, il est ouvert."""
        return (self.canvas > 0) & (cv2.dilate((self.edges > 0).astype(np.uint8), np.ones((3, 3))) == 0)

    def confirm(self, door):
        """Une porte près du départ ou derrière toi est l'entrée ; devant toi, c'est une sortie."""
        self.confirmed.append(door)
        if not self.walked or self.entrance is not None or not self.path:
            return
        start = self.path[0]
        walk = max(self.path, key=lambda p: np.linalg.norm(p - start)) - start
        toward = door - start
        if np.linalg.norm(toward) <= 250 or np.linalg.norm(walk) < 100 or float(np.dot(walk, toward)) < 0:
            self.entrance = door

    @property
    def waypoint(self):
        """Position du waypoint, vu au moins deux fois au même endroit, ou None."""
        best = max(self.rings, key=lambda r: r[1], default=(None, 0))
        return best[0] if best[1] >= 2 else None

    def leave(self, entered):
        """Tu viens de sortir à pied vers `entered` : retient par quelle porte."""
        near = min(self.confirmed + [d[0] for d in self.doors], default=None,
                   key=lambda d: np.linalg.norm(d - self.path[-1])) if self.path else None
        if near is not None and np.linalg.norm(near - self.path[-1]) < BESIDE:
            self.taken[entered] = (self.generation, near)

    def door_to(self, zone):
        """Porte déjà prise d'ici vers `zone`, ou None."""
        generation, door = self.taken.get(zone, (None, None))
        return door if generation == self.generation else None

    def other_doors(self):
        """Portes vues au moins deux fois au même endroit, sauf ton entrée."""
        seen = self.confirmed + [spot for spot, count in self.doors if count == 2]
        # celles déjà prises vers une autre zone que la suite n'ont plus d'intérêt
        past = [door for zone, (turn, door) in self.taken.items() if turn == self.generation and self.aim_zone not in (None, zone)]
        seen = [d for d in seen if all(np.linalg.norm(d - p) > 100 for p in past)]
        start = self.start()
        return [d for d in seen if start is None or np.linalg.norm(d - start) > 300]

    def start(self):
        """D'où tu viens : la porte d'entrée, ou là où tu apparais quand la zone n'en montre pas (Prisoner's Gate)."""
        if self.entrance is None and self.no_entry and self.walked and self.path:
            return self.path[0]
        return self.entrance

    def jump(self):
        """Rang du 1er point après la dernière porte prise à l'intérieur de la zone (la map saute), ou 0."""
        for i in range(len(self.path) - 1, 0, -1) if self.inner_doors else ():
            before, after = self.path[i - 1], self.path[i]
            if np.linalg.norm(after - before) > JUMP and any(
                    np.linalg.norm(d - before) < BESIDE for d in self.other_doors()):
                return i
        return 0

    def exit_door(self, known=(), only=False):
        """Position de la porte visible qui est sans doute la sortie, ou None.

        `only` : la zone n'a qu'une suite, rester à côté de la porte ne prouve pas que ce n'est pas elle.

        La sortie est loin de l'entrée ; une porte bien plus proche que les sorties connues (`known` : distances
        entrée-sortie de tes parties, demi-échelle) mène à une zone annexe.
        """
        if self.start() is None or not self.path:
            return None
        here, doors, start = self.path[-1], self.other_doors(), self.start()
        since = self.jump()
        if since:   # tu as pris une porte intérieure : ni elle, ni celle par où tu arrives, ni ce qu'il y a derrière
            start, known = self.path[since], ()
            new = [d for d in doors if min(np.linalg.norm(d - p) for p in self.path[since:]) < 600
                   and np.linalg.norm(d - self.path[since - 1]) > BESIDE]
            taken = lambda d: np.linalg.norm(d - here) > 150 and min(np.linalg.norm(d - p) for p in self.path[since:]) < 60
            new = [d for d in new if not taken(d)]   # porte déjà franchie
            arrival = min(new, key=lambda d: np.linalg.norm(d - start), default=None)
            doors = [d for d in new if d is not arrival or np.linalg.norm(d - start) > BESIDE]
        far = lambda door: np.linalg.norm(door - start)
        found = []
        for door in doors:
            if known and far(door) / 2 < DOOR_FAR * min(known):
                continue
            key = tuple((door // 60).astype(int))
            close = np.linalg.norm(door - here) < 150
            if close:
                self.passed[key] = self.passed.get(key, 0) + 1
            if only or self.passed.get(key, 0) <= DOOR_TRIES:   # tu y es resté sans la prendre : ce n'est pas elle
                found.append(door)
            elif close:   # encore à côté : ne pas te renvoyer vers une autre
                return None
        return max(found, key=far) if found else None

    def direction(self):
        """(angle écran en degrés, 0 = droite, 90 = haut ; raison) ou None."""
        if not self.path:
            return None
        # les portes ne servent qu'à fixer l'entrée : les viser menait le plus souvent à côté
        start = self.path[0] if self.entrance is None else self.entrance
        far = max(self.path, key=lambda p: np.linalg.norm(p - start))
        if np.linalg.norm(far - start) < 100:
            return None
        vector, reason = far - start, i18n.t("oppose_entree")
        return math.degrees(math.atan2(-vector[1], vector[0])) % 360, reason


ARROWS = ["→", "↗", "↑", "↖", "←", "↙", "↓", "↘"]


def label(angle):
    sector = int((angle + 22.5) // 45) % 8
    return f"{ARROWS[sector]}  {i18n.t('directions')[sector]}"


WAYPOINT_FIRST = {"type": "waypoint_peut_etre"}


def consigne(guide, hints, leg):
    """Consigne des guides, ou None quand elle parle d'une autre sortie que celle de ton étape."""
    entry = None if guide.unsure or quetes.to_waypoint(leg) else hints.get(guide.zone)
    hint = None if entry is None else {"zone": guide.zone, **entry}
    side = dynamique.side_of(hint)
    caps = [croquis.bearing(l.entrance, e) for l in guide.plans if not guide.from_waypoint for e in l.exits]
    if side is not None and caps and all(dynamique.gap(side, cap) > 90 for cap in caps):
        return None   # aucun plan ne met de sortie de ce côté : la phrase est fausse
    return hint


def ends_here(leg):
    """Vrai si le but est dans la zone (un boss, puis la ville). Sans rien à y faire, le guide vise une zone plus loin :
    la flèche mène alors à la sortie, comme d'habitude."""
    return quetes.to_town(leg) and bool(leg["faire"])


def leads_to(guess, door, here):
    """Vrai si le chemin reconnu mène à cette porte et qu'elle est encore loin : on suit le chemin, pas la porte."""
    return bool(guess and guess["cap"] is not None and guess["but"] is not None
                and np.linalg.norm(door / 2 - guess["but"]) <= 150 and np.linalg.norm(door - here) > 150)


def hide_compass(image, angle):
    """Efface de la capture la flèche de la boussole (trait et pointe), et rien d'autre autour du perso."""
    x0, y0, x1, y1 = (np.array(compass(angle)) - ROSE / 2 + np.tile(CENTER, 2)).astype(int).tolist()
    cv2.line(image, (x0, y0), (x1, y1), (0, 0, 0), 44)


BOOK = cv2.imdecode(np.fromfile(ROOT / "icone_livre.png", np.uint8), 1)


def books(image):
    """Centres des icônes « livre » de la map. Sur tes parties, au-dessus de 0,85 c'est toujours elle."""
    scores = cv2.matchTemplate(image, BOOK, cv2.TM_CCOEFF_NORMED)
    height, width = BOOK.shape[:2]
    found = []
    for _ in range(4):
        _, best, _, (x, y) = cv2.minMaxLoc(scores)
        if best < 0.85:
            break
        found.append(np.array((x + width // 2, y + height // 2)))
        scores[max(0, y - height):y + height, max(0, x - width):x + width] = 0
    return found


def on_character(center, panel=0):
    """Vrai si ce point de l'écran est sur ton perso : ce qu'on y voit n'est pas une icône de la map."""
    dx, dy = center - CENTER - (panel, 0)
    return abs(dx) < 110 and -170 < dy < 90


def grab():
    box = game_box()
    if not box:
        return None
    if box != view.box:
        fit(box)
    image = view.lire(cv2.cvtColor(np.asarray(ImageGrab.grab(bbox=box, all_screens=True)), cv2.COLOR_RGB2BGR))
    # notre propre flèche apparaît sur la capture : on l'efface avant de lire la map
    left = CENTER[0] - WIDTH // 2
    image[TOP:TOP + HEIGHT, left:left + WIDTH] = 0
    if drawn is not None:
        hide_compass(image, drawn)
    return image


def note(message):
    with (ROOT / "direction.log").open("a", encoding="utf-8") as handle:
        handle.write(f"{time.strftime('%H:%M:%S')} {message}\n")


def last_area(back=1):
    """(zone, position dans le journal) de la dernière entrée de zone, ou de l'avant-dernière avec back=2."""
    begin = max(0, LOG.stat().st_size - 300_000)
    with LOG.open("rb") as handle:
        handle.seek(begin)
        found = list(re.finditer(rb'[^\n]*Generating level \d+ area "([^"]+)"', handle.read()))
    return (found[-back][1].decode(), begin + found[-back].start()) if len(found) >= back else (None, 0)


def one_way(zone, before):
    """Vrai si la zone n'a qu'une suite : toute porte qui n'est pas ton entrée est alors la bonne."""
    links = set(AREAS.get(zone, {}).get("connection_ids", []))
    return before in links and len(links) == 2


def watch(results):
    """Boucle de fond : zone courante d'après le journal, puis une image par seconde."""
    # les comparaisons de plans tournent à côté : sans ça, elles retardent de plusieurs secondes les premières images
    sys.setswitchinterval(0.0005)
    tracker, zone, before, saved = Tracker(), None, last_area()[0], 0.0
    doubt = morceaux.Doubt(ROOT / "atlas")
    offset = LOG.stat().st_size  # on attend la prochaine zone : il faut voir l'entrée
    if "relais" in sys.argv:     # relancé juste après un changement de zone : on la reprend depuis son début
        before, offset = last_area(2)[0], last_area()[1]
    trusted = False   # une porte vue dans cette zone est-elle forcément la sortie ?
    reliable = False  # et une porte seule, l'est-elle presque toujours ?
    known = {}  # (zone, graine) -> carte déjà explorée de cette instance
    visit = None  # (zone, d'où tu venais, instance) de la visite en cours
    hints = json.loads((ROOT / "consignes.json").read_text(encoding="utf-8"))
    quest, todo, leg, entered = quetes.Quest(), None, None, None
    spoken = i18n.ui()
    in_town = None   # (destination, livres) affichés en ville
    reader = barre_vie.Reader()
    partage_layouts.en_fond()   # dès le lancement : les parties des autres joueurs
    memory = None    # positions connues du boss de la zone (boss.Memory)
    note("démarrage")
    partage_layouts.en_fond()   # rien si le partage est désactivé
    while True:
        started = time.time()
        i18n.refresh()   # la langue se change depuis le HUD
        try:
            if i18n.ui() != spoken:   # la ligne dorée déjà écrite est dans l'ancienne langue
                spoken = i18n.ui()
                if entered:
                    todo = quetes.line(leg) if zone else quest.books(entered)
            with LOG.open("rb") as handle:
                handle.seek(offset)
                data = handle.read()
            data = data[:data.rfind(b"\n") + 1]
            offset += len(data)
            fresh = data.decode("utf-8", errors="replace")
            if b"Generating level" in data:
                found = AREA.match(data[data.rfind(b"Generating level"):])
                zone = found[1].decode() if found and b"town" not in found[1] else None
                entered = found[1].decode() if found else None
                if visit and not getattr(tracker, "mauvais", False):  # la zone qu'on quitte va dans l'atlas
                    left, came_from, seed = visit
                    if on_foot(left, entered):
                        tracker.leave(entered)
                    # portail ouvert juste après le boss : si sa barre n'a pas été lue, c'est là qu'il était
                    if (quetes.to_town(leg) and boss.names(leg) and tracker.boss is None and tracker.path
                            and tracker.blind < 5 and entered and "town" in entered):
                        tracker.boss = (boss.names(leg)[0], tracker.path[-1])
                    saved_as = atlas.save(tracker, left, came_from, entered, seed, on_foot(left, entered), AREAS)
                    note(f"atlas {saved_as.name if saved_as else 'visite trop courte'}")
                    partage_layouts.en_fond()
                    if saved_as and tracker.film:   # images de la partie : pour rejouer en conditions réelles
                        films = ROOT / "films" / left
                        films.mkdir(parents=True, exist_ok=True)
                        np.savez(films / f"{saved_as.name}_photos.npz", sizes=np.array([len(p) for p in tracker.photos]),
                                 data=np.concatenate([p.ravel() for p in tracker.photos]))
                        np.savez(films / f"{saved_as.name}.npz", places=np.array([f[:3] for f in tracker.film]),
                                 path=np.array(tracker.path), sizes=np.array([len(f[3]) for f in tracker.film]),
                                 data=np.concatenate([f[3].ravel() for f in tracker.film]))
                key = (entered, found[2]) if found else None
                visit = (zone, before, found[2].decode()) if zone else None
                if key not in known:
                    known[key] = Tracker(on_foot(before, entered))
                tracker = known[key]
                tracker.lost = 3 if tracker.path else 0  # de retour : on se recherche sur toute la carte
                leg = quest.enter(zone, before) if zone else None
                todo = quetes.line(leg) if zone else quest.books(entered)
                note(f"quête {todo}")
                in_town = None
                going_to = quest.going(zone) if zone else None
                if zone and (tracker.guide is None or tracker.guide.going_to != going_to):   # la quête change de sortie
                    tracker.guide = Guide(zone, from_waypoint=not tracker.walked, going_to=going_to)
                    tracker.guide.aim_at(quetes.wanted(leg))
                    tracker.step = quetes.key(leg)
                if zone and tracker.step != quetes.key(leg):   # autre étape, même sortie
                    tracker.step = quetes.key(leg)
                    tracker.guide.retarget(quetes.wanted(leg))
                hint = consigne(tracker.guide, hints, leg) if zone else None
                memory = None
                tracker.inner_doors = zone in appris.ARENAS
                tracker.no_entry = zone in appris.SANS_PORTE
                trusted = appris.sure_doors(zone) if zone else False
                reliable = bool(zone) and appris.lone_door(zone)
                note(f"zone {zone} vers {going_to} depuis {before} à pied {tracker.walked}")
                before = entered
                first = dynamique.idea(tracker.guide, [], None, hint)[0] if zone and tracker.guide and not tracker.path else None
                results.put((first, dynamique.text(None, hint, first) if zone else "", False, todo, bool(zone)))
            if not zone and entered and (plan := quest.town(entered)):   # où aller en sortant de la ville
                words = (rendu.town_line(plan), quetes.books_line(plan["livres"]))
                if words != in_town:
                    in_town = words
                    results.put((None, words[0], False, words[1], False))
            followed = quest.follow(zone) if zone else None
            if followed and quetes.key(followed) != quetes.key(leg):   # le HUD dit autre chose : on s'aligne sur lui
                leg, todo = followed, quetes.line(followed)
                note(f"quête d'après le HUD {todo}")
                going_to = quest.going(zone)
                if tracker.guide and tracker.guide.going_to != going_to:
                    tracker.guide = Guide(zone, from_waypoint=not tracker.walked, going_to=going_to)
                    tracker.guide.aim_at(quetes.wanted(leg))
                elif tracker.guide:
                    tracker.guide.retarget(quetes.wanted(leg))
                tracker.step = quetes.key(leg)
                hint = consigne(tracker.guide, hints, leg) if tracker.guide else None
            if zone:
                image = grab()
                if image is None:
                    note("jeu pas au premier plan")
                else:
                    walked = tracker.walked
                    wanted_trial = bool(leg) and {"type": "fais_trial"} in leg["faire"] and quetes.trials_wanted()
                    tracker.wants_trial = wanted_trial and not tracker.trial_done
                    wrong = reglages_jeu.probleme()
                    tracker.mauvais = bool(wrong) or getattr(tracker, "mauvais", False)   # partie jamais enregistrée
                    tracker.frames = getattr(tracker, "frames", 0) + 1
                    placed = tracker.feed(image)
                    if walked and not tracker.walked and tracker.guide:
                        note("arrivé par le waypoint")
                        tracker.guide = Guide(zone, from_waypoint=True, going_to=tracker.guide.going_to)
                        tracker.guide.aim_at(quetes.wanted(leg))
                    tracker.photos.append(cv2.imencode(".jpg", image[200:900, 420:1500], (cv2.IMWRITE_JPEG_QUALITY, 90))[1])
                    way = tracker.direction()
                    side, guess = None, None
                    if tracker.guide and tracker.path:
                        tracker.guide.passed_goal(tracker.path[-1] / 2)
                        tracker.guide.update(tracker)  # la comparaison tourne en arrière-plan
                        guess = dynamique.estimate(tracker.guide, tracker.path[-1] / 2)
                        others = tracker.other_doors()
                        for name in () if ends_here(leg) else dynamique.visit(   # un boss n'a pas de porte
                                tracker.guide, tracker.path[-1] / 2, [d / 2 for d in others]):
                            note(f"plan écarté {name} : pas de porte à sa sortie")
                        # parti du waypoint : vert seulement là où il se confond avec l'arrivée à pied, ailleurs pas assez vérifié
                        unsure = tracker.guide.from_waypoint and zone not in appris.MEME_DEPART
                        side = None if unsure or tracker.guide.quest else guess["cap"]
                        note(f"plan {guess['nom']} {guess['niveau']} note {guess['note']:.2f} "
                             f"moi {tracker.guide.own_streak} suite {tracker.guide.streak} tour {tracker.guide.rounds} en {tracker.guide.spent:.1f} s")
                    spans = [np.linalg.norm(np.array(e) - l.entrance) for l in tracker.guide.own for e in l.exits[:1]
                             ] if tracker.guide else []
                    inner = bool(tracker.jump())
                    # avant d'entrer dans une arène (Upper Prison), les portes visibles ne sont pas forcément le chemin
                    arena = zone in appris.ARENAS and not inner
                    only = trusted and not arena and one_way(zone, visit and visit[1])
                    # une seule suite, et aucune partie n'y a montré de fausse porte : on la montre, en orange
                    alone = trusted is None and one_way(zone, visit and visit[1])
                    if inner:   # porte intérieure prise : les plans ne montrent que la première partie
                        side = None
                    door, seen = tracker.exit_door(spans, only), None
                    # une seule porte en plus de l'entrée, dans une zone où ça n'a presque jamais trompé : avant tout plan
                    lone = reliable and not inner and door is not None and len(tracker.other_doors()) == 1
                    # zone à plusieurs portes : seulement une porte là où un plan met la sortie
                    if door is not None and not lone and not only and not alone and not inner and len(spans) < 1 and tracker.entrance is not None and (
                            tracker.guide.expects(door / 2, tracker.entrance / 2) is False):
                        door = None
                    if door is not None and only and side is not None and guess["but"] is not None and np.linalg.norm(
                            door / 2 - guess["but"]) > 150:   # une porte vue vaut mieux qu'un plan qui la met ailleurs
                        note("porte vue ailleurs que sur le plan")
                        side = None
                    text = dynamique.text(guess, hint, sortie=not ends_here(leg))
                    just_there = bool(guess and guess["niveau"] == "reconnu" and guess["arrive"])
                    first = tracker.guide.quest if tracker.guide else None   # objectif avant la sortie
                    ring, to_ring = tracker.waypoint, quetes.to_waypoint(leg)
                    if to_ring and first is None and ring is None and tracker.guide and tracker.guide.aimed != "waypoint":
                        tracker.guide.retarget(("waypoint", WAYPOINT_FIRST))   # pas encore vu : là où les plans le mettent
                        first = tracker.guide.quest
                    if to_ring and (first is None or first == WAYPOINT_FIRST):   # ni la sortie, ni une porte
                        side = door = None
                    tracker.aim_zone = quest.next(quest.at) if quest.at is not None and leg is quest.legs[quest.at] else None
                    planned = side   # le chemin du plan, avant qu'une porte vue ne prenne sa place
                    lone = lone and door is not None and not first and not ends_here(leg)
                    if lone:
                        side = None
                    known_door = tracker.door_to(quest.next(quest.at)) if quest.at is not None and leg is quest.legs[quest.at] else None
                    if known_door is not None and not first:   # tu es déjà passé par là dans cette map
                        side, door = None, known_door
                    agreed = planned is not None and door is not None and not first and leads_to(guess, door, tracker.path[-1])
                    if agreed:   # porte et plan d'accord : le chemin évite les murs, la porte seule non
                        side = planned
                    if side is None and door is not None and not first and (
                            known_door is not None or lone or not (tracker.guide and tracker.guide.unsure and not spans)):
                        here = tracker.path[-1]
                        seen = croquis.bearing(here, door)
                        if np.linalg.norm(door - here) > 150:   # contourne le mur s'il y en a un devant
                            free = issues.corridor(tracker.walls(), here / 2, seen)
                            seen = seen if free is None else free
                        just_there = np.linalg.norm(door - here) <= 150
                        text = i18n.t("sortie_la" if just_there else "porte_la_bas")
                        if only or known_door is not None or lone and len(AREAS.get(zone, {}).get("connection_ids", [])) <= 2:
                            side = seen
                        elif arena or len(set(AREAS.get(zone, {}).get("connection_ids", []))) > 2:   # porte intérieure, caverne ou zone annexe
                            text, just_there = i18n.t("porte_a_verifier"), False
                    if ends_here(leg) and just_there:   # le boss, pas une sortie
                        text = i18n.t("cest_ici")
                    chest = None if side is None or seen is not None else dynamique.detour(tracker.guide, tracker.path[-1] / 2)
                    if chest is not None:
                        side, text = chest, i18n.t("coffre_dabord")
                    if to_ring and ring is not None and (first is None or first == WAYPOINT_FIRST):
                        here = tracker.path[-1]
                        side, far = croquis.bearing(here, ring), np.linalg.norm(ring - here) > 150
                        if far:
                            free = issues.corridor(tracker.walls(), here / 2, side)
                            side = side if free is None else free
                        text = i18n.t("waypoint_la_bas" if far else "waypoint_la")
                    sure, show = side is not None, side
                    if not sure and seen is not None:
                        show = seen
                    elif not sure:   # flèche orange : la meilleure estimation, jamais présentée comme sûre
                        way_in = None if tracker.entrance is None else tracker.entrance / 2
                        show, stuck = dynamique.idea(tracker.guide, [p / 2 for p in tracker.path], way_in, hint,
                                                     tracker.walls())
                        if inner:
                            show, stuck = None, False
                        text = i18n.t("porte_suivante") if inner else dynamique.text(None, hint, show, stuck)
                        if first and show is not None:
                            text = quetes.say(first) if first == WAYPOINT_FIRST else i18n.t("dabord", but=quetes.say(first))
                        elif to_ring and (first is None or first == WAYPOINT_FIRST):
                            show, text = None, i18n.t("cherche_waypoint")
                    # flèche verte d'après un plan, contredite par des morceaux d'anciennes maps : orange
                    if sure and not agreed and guess and show == guess["cap"] and tracker.path and doubt.against(
                            zone, tracker.canvas, tracker.path[-1] / 2, show):
                        sure, text = False, dynamique.text(None, hint, show, False)
                        note("morceaux pas d'accord")
                    # sa barre de vie dit où il est mieux que sa première réplique, qui peut venir de loin
                    bosses = boss.names(leg) or boss.of_zone(zone)   # même si le guide s'est trompé d'étape
                    if bosses and tracker.path and not tracker.boss_seen:
                        read = reader.look(image, bosses, (zone, tracker.generation, tracker.path[-1]))
                        if read and read[1][:2] == (zone, tracker.generation):
                            tracker.boss, tracker.boss_seen = (read[0], read[1][2]), True
                            note(f"boss {read[0]} : barre de vie lue")
                    name = next(iter(boss.names(leg)), None)
                    if name and tracker.path and tracker.boss is None:
                        if memory is None or memory.name != name:
                            memory = boss.Memory(zone, name)
                        if boss.heard(fresh, [name]) and tracker.blind < LOST:
                            tracker.boss = (name, tracker.path[-1])
                            note(f"boss {name} entendu")
                        elif first is None and (spot := memory.target(tracker)) is not None:
                            # position apprise : jamais présentée comme sûre
                            here, near = tracker.path[-1], np.linalg.norm(spot - tracker.path[-1]) <= 150
                            side, seen, sure, show = None, None, False, croquis.bearing(here, spot)
                            if not near:
                                free = issues.corridor(tracker.walls(), here / 2, show)
                                show = show if free is None else free
                            text = i18n.t("boss_ici" if near else "vers_boss", nom=name)
                            note(f"boss {name} d'après {memory.own_name} à {np.linalg.norm(spot - here):.0f}")
                    if not name and tracker.path and tracker.boss is None and tracker.blind < LOST:
                        if said := boss.heard(fresh, bosses):   # appris, sans détourner la flèche
                            tracker.boss = (said, tracker.path[-1])
                            note(f"boss {said} entendu")
                    # le trial passe avant la sortie ; le livre n'est pas toujours lui, donc jamais en vert
                    seen_books = [b for b in tracker.books if b[1] >= 2]
                    if wanted_trial and not tracker.trial_done and seen_books and tracker.path:
                        here = tracker.path[-1]
                        spot = min(seen_books, key=lambda b: np.linalg.norm(b[0] - here))[0]
                        near = np.linalg.norm(spot - here) <= 150
                        side, seen, sure, show = None, None, False, croquis.bearing(here, spot)
                        if not near:
                            free = issues.corridor(tracker.walls(), here / 2, show)
                            show = show if free is None else free
                        text = i18n.t("trial_ici" if near else "vers_trial")
                        tracker.trial_done = np.linalg.norm(spot - here) <= 60   # tu y es : retour à la sortie
                    unknown = True   # sans flèche, on affiche « ? »
                    if leg and {"type": "tue", "nom": "Everything"} in leg["faire"]:   # rien à trouver
                        sure, show, text, unknown = False, None, i18n.t("tue_tout_zone"), False
                    if tracker.unseen >= 10 and not tracker.proven:
                        sure, show, text, unknown = False, None, i18n.t("map_cachee"), True
                    elif tracker.blind >= LOST:   # une vieille flèche ne vaut rien
                        sure, show, text, unknown = False, None, i18n.t("map_floue"), True
                    if wrong:   # map illisible avec ces réglages : on le dit au lieu de deviner
                        sure, show, unknown = False, None, True
                        text = i18n.t(f"reglage_{wrong[0]}", nom=wrong[1])
                    show = tracker.aim = None if show is None else dynamique.steady(tracker.aim, show)
                    side = show if sure else None
                    if placed and tracker.path:
                        tracker.shown.append((tracker.path[-1], None if side is None else round(side),
                                              way and round(way[0]), None if sure or show is None else round(show)))
                        note(f"affiché {None if show is None else round(show)} {'sûr' if sure else 'peut-être'} {text}")
                    note(f"traits {tracker.pixels} recalée {placed} points {len(tracker.path)} "
                         f"direction {(round(way[0]), way[1]) if way else None} "
                         f"pos {(tracker.path[-1] - tracker.path[0]).tolist() if tracker.path else None} "
                         f"portes {[(d[0] - tracker.path[0]).astype(int).tolist() for d in tracker.doors if d[1] >= 3] if tracker.path else []} "
                         f"entrée {(tracker.entrance - tracker.path[0]).astype(int).tolist() if tracker.entrance is not None else None}")
                    results.put((show, text, sure, todo, unknown))
                    if started - saved >= 10:  # dernière image gardée pour comprendre un échec
                        cv2.imwrite(str(ROOT / "derniere_image.png"), image)
                        if tracker.path:  # la map en cours, pour analyser un échec sans attendre la fin de zone
                            np.savez_compressed(ROOT / "derniere_carte.npz", zone=zone,
                                                walls=tracker.canvas > 0, path=np.array(tracker.path) / 2)
                        saved = started
        except Exception as error:  # la boucle ne doit jamais mourir en silence
            note(f"erreur {error!r}")
        time.sleep(max(0.1, 1.0 - (time.time() - started)))


KEY_QUIT = 0x79  # F10
ROSE, NEAR, FAR = 320, 80, 145   # boussole autour du perso : taille de la fenêtre, début et pointe de la flèche
drawn = None   # cap de la boussole à l'écran : la lecture de la map efface cette flèche de sa capture


def compass(angle):
    """Extrémités de la flèche dans la fenêtre boussole (90° = vers le haut) ; le centre reste libre pour voir ton perso."""
    dx, dy = math.cos(math.radians(angle)), -math.sin(math.radians(angle))
    half = ROSE / 2
    return half + dx * NEAR, half + dy * NEAR, half + dx * FAR, half + dy * FAR


def show():
    user32 = ctypes.windll.user32
    real_pixels()
    fit(start_box())
    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.attributes("-transparentcolor", HOLE)
    canvas = tk.Canvas(root, bg=HOLE, highlightthickness=0)
    canvas.pack()

    def click_through(window):
        """Clics traversants, sans prendre le focus au jeu."""
        hwnd = user32.GetParent(window.winfo_id())
        style = user32.GetWindowLongW(hwnd, -20)
        user32.SetWindowLongW(hwnd, -20, style | 0x00080000 | 0x00000020 | 0x08000000)

    root.update_idletasks()
    click_through(root)

    rose = tk.Toplevel(root)
    rose.overrideredirect(True)
    rose.attributes("-topmost", True)
    rose.attributes("-transparentcolor", HOLE)
    dial = tk.Canvas(rose, bg=HOLE, highlightthickness=0)
    dial.pack()

    def settle():
        """Met les deux fenêtres à la taille et à la place du jeu : le texte en bas, la boussole sur ton perso."""
        for window, inner, width, height, corner in (
                (root, canvas, WIDTH, HEIGHT, (CENTER[0] - WIDTH // 2, TOP)),
                (rose, dial, ROSE, ROSE, CENTER - ROSE // 2)):
            x, y = view.place(*corner)
            width, height = view.taille(width), view.taille(height)
            inner.config(width=width, height=height)
            window.geometry(f"{width}x{height}+{x}+{y}")

    settle()
    root.update_idletasks()
    click_through(rose)

    def draw(angle, message, sure=True, unknown=False, todo=None):
        global drawn
        canvas.delete("all")
        dial.delete("all")
        drawn = angle
        size = view.taille
        if angle is not None:
            for width, color in ((16, "#14110f"), (9, "#5dff5d" if sure else "#ffa030")):
                dial.create_line(*compass(angle), fill=color, width=size(width), arrow="last",
                                 arrowshape=(size(24), size(28), size(12)))
        dial.scale("all", 0, 0, view.echelle, view.echelle)
        # juste au-dessus de la barre d'XP, entre les fioles et les compétences : rien à cliquer là
        low, middle = size(HEIGHT - 2), size(WIDTH) / 2
        box = canvas.create_rectangle(0, 0, 0, 0, fill="#14110f", outline="#e0b354")
        words = f"?  {message}" if unknown else message
        items = [canvas.create_text(middle, low - size(19 if todo else 4), anchor="s", text=words, fill="#e8e0d0",
                                    width=size(WIDTH - 16), justify="center", font=("Segoe UI Semibold", -size(14)))]
        if todo:   # la flèche, puis les étapes de quête dans l'ordre
            items.append(canvas.create_text(middle, low - size(3), anchor="s", text=todo, fill="#e0b354",
                                            font=("Segoe UI Semibold", -size(12))))
        edges = [canvas.bbox(item) for item in items]
        canvas.coords(box, min(e[0] for e in edges) - size(8), min(e[1] for e in edges) - size(2),   # pas plus large que le texte
                      max(e[2] for e in edges) + size(8), low)

    last = [(None, i18n.t("fleche_prete")), {}]   # dernier affichage, à refaire si le jeu change de taille
    draw(*last[0])
    settled = [view]
    results = queue.Queue()
    threading.Thread(target=watch, args=(results,), daemon=True).start()

    tray = icone.Icone(root, root.destroy)

    def poll():
        while not results.empty():
            angle, message, sure, todo, unknown = results.get()
            last[:] = (angle, message or i18n.t("en_ville"), sure), dict(unknown=unknown, todo=todo)
            draw(*last[0], **last[1])
        if settled[0] is not view:
            settled[0] = view
            settle()
            draw(*last[0], **last[1])
        if user32.GetAsyncKeyState(KEY_QUIT) & 0x8000:
            tray.stop()
            root.destroy()
            return
        root.after(100, poll)

    poll()
    root.mainloop()


def replay():
    for zone in ("1_1_5", "1_1_6"):
        tracker, spent = Tracker(), []
        for path in sorted((ROOT / "captures").glob(f"{zone}__*.png")):
            image = cv2.imdecode(np.fromfile(path, np.uint8), 1)
            begin = time.time()
            ok = tracker.feed(image)
            spent.append(time.time() - begin)
            way = tracker.direction()
            print(path.stem.split("__")[-1], "recalée" if ok else "  -    ",
                  (label(way[0]) + " (" + way[1] + ")") if way else "…")
        print(zone, f"temps moyen par image {np.mean(spent):.2f} s")


if __name__ == "__main__":
    replay() if "rejouer" in sys.argv else show()
