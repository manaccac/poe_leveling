"""Lecture des images Exile UI : murs, entrée (carré violet vide) et sorties (icônes de porte)."""
import json
import math

import cv2
import numpy as np

from minimap import ROOT

LAYOUTS = ROOT / "layouts"


def read(path):
    return cv2.imdecode(np.fromfile(path, np.uint8), 1)


def boxes(image):
    """Icônes carrées : [(nature, centre, rectangle)], nature = entrée, porte, point, autre ou option."""
    b, g, r = [image[..., i].astype(int) for i in range(3)]
    fills = {
        "violet": (b > 30) & (b < 75) & (r > 30) & (r < 75) & (g < 18) & (abs(b - r) < 14),
        "jaune": (b < 18) & (g > 30) & (g < 62) & (r > 30) & (r < 62),
        "gris": (b > 36) & (b < 60) & (abs(b - r) < 7) & (abs(g - r) < 7),
    }
    found = []
    for color, fill in fills.items():
        count, _, stats, _ = cv2.connectedComponentsWithStats(fill.astype(np.uint8), 8)
        for x, y, w, h, area in stats[1:count]:
            if not (26 <= w <= 64 and 26 <= h <= 64 and 0.7 < w / h < 1.4 and area > 0.3 * w * h):
                continue
            inside = image[y + 5:y + h - 5, x + 5:x + w - 5].astype(int)
            ib, ig, ir = inside[..., 0], inside[..., 1], inside[..., 2]
            orange = np.mean((ir > 170) & (ig > 60) & (ig < 160) & (ib < 90))
            bright = np.mean(inside.max(axis=2) > 110)
            if color == "gris":
                nature = "option"
            elif orange > 0.12:
                nature = "porte"
            elif color == "jaune":
                nature = "point"
            elif bright < 0.01:
                nature = "entrée"
            elif bright < 0.12:
                nature = "point"
            else:
                nature = "autre"
            found.append((nature, (int(x + w // 2), int(y + h // 2)), (int(x), int(y), int(w), int(h))))
    return found


def walls(image, icons=None):
    """Masque 0/1 des murs dessinés (blancs ou verts), sans le cadre ni les icônes."""
    b, g, r = [image[..., i].astype(int) for i in range(3)]
    mask = ((np.minimum(np.minimum(b, g), r) > 100) | ((g > 140) & (r < 140) & (b < 140))).astype(np.uint8)
    framed = image[:4].max(axis=(0, 2)).mean() > 100   # cadre dessiné au bord de l'image
    rim = 8 if framed else 1   # sans cadre, le contour de la map va parfois jusqu'au bord : le garder fermé
    mask[:rim] = mask[-rim:] = 0
    mask[:, :rim] = mask[:, -rim:] = 0
    for _, _, (x, y, w, h) in boxes(image) if icons is None else icons:
        mask[max(0, y - 6):y + h + 6, max(0, x - 6):x + w + 6] = 0
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    keep = np.maximum(stats[:, 2], stats[:, 3]) >= 14
    keep[0] = False
    return keep[labels].astype(np.uint8)


def pictures(image, icons):
    """Autres dessins encadrés, pris à tort pour des murs : [("coffre" ou "autre", rectangle)]."""
    light = (image.min(axis=2) > 90).astype(np.uint8)
    found = []
    # détache le cadre des murs, plus fins : petite puis grande ouverture
    for x, y, w, h, _ in [s for k in (2, 3) for s in cv2.connectedComponentsWithStats(
            cv2.morphologyEx(light, cv2.MORPH_OPEN, np.ones((k, k), np.uint8)), 8)[2][1:]]:
        if any(abs(x - i) < 25 and abs(y - j) < 25 for _, (i, j, _, _), *_ in found):
            continue
        if not (40 <= w <= 72 and 40 <= h <= 72 and 0.85 < w / h < 1.18):
            continue
        part = light[y:y + h, x:x + w]
        sides = (part[:5, 12:-12].max(axis=0), part[-5:, 12:-12].max(axis=0),
                 part[12:-12, :5].max(axis=1), part[12:-12, -5:].max(axis=1))
        if min(side.mean() for side in sides) < 0.9:
            continue
        if any(abs(x + w / 2 - i - k / 2) < 25 and abs(y + h / 2 - j - n / 2) < 25 for nature, _, (i, j, k, n) in icons if nature != "option"):
            continue
        b, g, r = [image[y + 5:y + h - 5, x + 5:x + w - 5, i].astype(int) for i in range(3)]
        brown = np.mean((r > 70) & (r - b > 25) & (r > g) & (g > b) & (r - g < 60))   # un crâne est plus clair
        pale = np.mean((r > 190) & (g > 160))
        found.append(("coffre" if brown > 0.15 and pale < 0.35 else "autre", (int(x), int(y), int(w), int(h)),
                      round(float(brown), 2), round(float(pale), 2)))
    # le coffre lui-même (44 px) quand son cadre touche un mur
    for x, y, w, h, area in cv2.connectedComponentsWithStats(cv2.morphologyEx(light, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)), 8)[2][1:]:
        if 42 <= w <= 47 and 42 <= h <= 47 and 590 <= area <= 670 and not any(
                abs(x - 8 - i) < 25 and abs(y - 8 - j) < 25 for _, (i, j, _, _), *_ in found):
            found.append(("coffre", (int(x) - 8, int(y) - 8, 60, 60)))
    return found


def waypoint(image):
    """(x, y, largeur, hauteur) de l'anneau bleu du waypoint, ou None s'il n'y en a pas exactement un."""
    b, g, r = [image[..., i].astype(int) for i in range(3)]
    blue = cv2.dilate(((b > 150) & (b - r > 50) & (g > 90)).astype(np.uint8), np.ones((7, 7)))
    count, _, stats, centers = cv2.connectedComponentsWithStats(blue, 8)
    found = [(*centers[i], stats[i][2], stats[i][3]) for i in range(1, count)
             if 34 <= stats[i][2] <= 75 and 24 <= stats[i][3] <= 60]
    return tuple(int(v) for v in found[0]) if len(found) == 1 else None


def drawn_route(image, icons):
    """Masque 0/1 du chemin dessiné sur le plan : flèches blanches épaisses, sinon routes orange."""
    b, g, r = [image[..., i].astype(int) for i in range(3)]
    ring = waypoint(image)
    hidden = [box for _, _, box in icons]
    if ring:
        hidden.append((ring[0] - ring[2] // 2, ring[1] - ring[3] // 2, ring[2], ring[3]))
    found = []
    for ink in (np.minimum(np.minimum(b, g), r) > 180, (r > 200) & (g > 70) & (g < 150) & (b < 70)):
        ink = ink.astype(np.uint8)
        ink[:8] = ink[-8:] = 0
        ink[:, :8] = ink[:, -8:] = 0
        for x, y, w, h in hidden:
            ink[max(0, y - 6):y + h + 6, max(0, x - 6):x + w + 6] = 0
        ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3)))   # les murs sont plus fins
        count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
        keep = (stats[:, 4] >= 35) & (np.maximum(stats[:, 2], stats[:, 3]) >= 12)
        keep[0] = False   # le fond
        length = 0.0
        for i in np.nonzero(keep)[0]:   # une flèche est allongée ; un crâne ou une lettre non
            (_, _), (w, h), _ = cv2.minAreaRect(np.argwhere(labels == i)[:, ::-1].astype(np.float32))
            ring_like = min(w, h) > 60 and stats[i, 4] < 0.15 * w * h and max(w, h) < 1.5 * min(w, h)   # cercle dessiné
            keep[i] = not ring_like and (max(w, h) >= 1.8 * min(w, h) or max(w, h) > 60)
            length += max(w, h) if keep[i] else 0
        found.append((int(stats[keep, 4].sum()), length, keep[labels].astype(np.uint8)))
    size, length, route = max(found, key=lambda one: one[0])
    # moins de 200 px en tout : une lettre ou un bout d'icône, pas un chemin
    return route if size >= 400 and length >= 200 else np.zeros(image.shape[:2], np.uint8)


def rotatable(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    circles = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT, 1.5, 400, param1=80, param2=90,
                               minRadius=250, maxRadius=310)
    return circles is not None


def targets(image, icons):
    """Objectifs de quête placés à coup sûr (fond violet) : {"crâne": centre, "quête": centre}, un seul de chaque."""
    found = {}
    for _, center, (x, y, w, h) in icons:
        inside = image[y + 4:y + h - 4, x + 4:x + w - 4].astype(int)
        b, g, r = inside[..., 0], inside[..., 1], inside[..., 2]
        if np.mean((r > 170) & (g > 60) & (g < 160) & (b < 90)) > 0.12:   # une porte
            continue
        kind = ("crâne" if np.mean((r > 170) & (g > 150) & (b > 90) & (b < 215) & (r - b > 25)) > 0.12
                else "quête" if np.mean((r > 150) & (g > 140) & (b < 90)) > 0.08 else None)
        edge = image[y + 4, x + 4].astype(int)
        if kind:   # fond jaune : lieu possible seulement ; deux crânes : on ne sait pas lequel est le bon
            found.setdefault(kind, []).append(center if edge[0] > 30 and edge[1] < 30 else None)
    return {kind: spots[0] for kind, spots in found.items() if len(spots) == 1 and spots[0]}


def doors(image):
    """Sorties placées à coup sûr (fond violet ou gris) : {"porte" | "porte+crâne" | "porte+quête" | "1" | "2" | "3": [centres]}."""
    b, g, r = [image[..., i].astype(int) for i in range(3)]
    found = {}
    for fill in ((b > 30) & (b < 75) & (r > 30) & (r < 75) & (g < 18) & (abs(b - r) < 14),
                 (b > 36) & (b < 60) & (abs(b - r) < 7) & (abs(g - r) < 7)):
        # le dessin d'une porte de boss coupe le fond en deux bandes : on les recolle
        fill = fill.astype(np.uint8)
        joined = cv2.morphologyEx(fill, cv2.MORPH_CLOSE, np.ones((25, 1), np.uint8))
        for x, y, w, h, area in [s for f in (fill, joined) for s in cv2.connectedComponentsWithStats(f, 8)[2][1:]]:
            if not (26 <= w <= 64 and 26 <= h <= 64 and 0.7 < w / h < 1.4 and area > 0.12 * w * h):
                continue
            center = (int(x + w // 2), int(y + h // 2))
            if any(math.dist(center, c) < 30 for spots in found.values() for c in spots):   # déjà lue
                continue
            ib, ig, ir = [image[y + 4:y + h - 4, x + 4:x + w - 4, i].astype(int) for i in range(3)]
            if np.mean((ir > 170) & (ig > 60) & (ig < 160) & (ib < 90)) > 0.08:
                skull = np.mean((ir > 170) & (ig > 150) & (ib > 90) & (ib < 215) & (ir - ib > 25)) > 0.06
                mark = np.mean((ir > 150) & (ig > 140) & (ib < 90)) > 0.04
                kind = "porte+crâne" if skull else "porte+quête" if mark else "porte"
            else:
                white = (np.minimum(np.minimum(ib, ig), ir) > 140).astype(np.uint8)
                spots = cv2.connectedComponentsWithStats(white, 8)[2][1:]
                if not 1 <= len(spots) <= 3 or spots[:, 4].max() > 60:
                    continue
                kind = str(len(spots))
            found.setdefault(kind, []).append(center)
    return found


def goals(icons):
    """Où aller : les portes ; sinon les objectifs numérotés ou possibles (violet à points, jaune) ; sinon le boss."""
    for wanted in ("porte", "point", "autre"):
        found = [center for nature, center, _ in icons if nature == wanted]
        if found:
            return found
    return []


def bearing(start, end):
    """Cap écran en degrés : 0 = droite, 90 = haut."""
    return math.degrees(math.atan2(start[1] - end[1], end[0] - start[0])) % 360


class Layout:
    """Un plan détaillé `<zone> N_M.jpg` (ou le croquis `N.jpg` s'il n'a pas de détail)."""

    def __init__(self, path, override=None, from_waypoint=False):
        self.path = path
        self.zone, name = path.stem.rsplit(" ", 1)
        self.name = name
        self.sketch = name.split("_")[0]        # croquis de départ auquel il appartient
        image = read(path)
        icons = boxes(image)
        self.icons = [box for _, _, box in icons]
        self.targets, self.doors = targets(image, icons), doors(image)
        self.walls = walls(image, icons)
        hidden = []
        for kind, (x, y, w, h), *_ in pictures(image, icons):
            hidden.append((x, y, w, h))
            if kind == "coffre":
                self.targets["coffre"] = (x + w // 2, y + h // 2)
        ring = waypoint(image)
        if ring:
            self.targets["waypoint"] = ring[:2]
        if ring:   # en jeu, le waypoint n'est pas un mur
            hidden.append((ring[0] - ring[2] // 2, ring[1] - ring[3] // 2, ring[2], ring[3]))
        for x, y, w, h in hidden:
            self.walls[max(0, y - 3):y + h + 3, max(0, x - 3):x + w + 3] = 0
        self.icons += hidden
        self.route = drawn_route(image, icons)
        self.walls[cv2.dilate(self.route, np.ones((5, 5), np.uint8)) > 0] = 0   # une flèche n'est pas un mur
        self.distance = cv2.distanceTransform(1 - self.walls, cv2.DIST_L2, 3)
        entries = [c for n, c, _ in icons if n == "entrée"]
        override = override or {}
        self.entrance = override.get("entree", entries[0] if len(entries) == 1 else None)
        # un grand cercle dessiné = plan d'orientation libre : on ne sait pas le caler
        self.exits = override.get("sorties", [] if rotatable(image) else goals(icons))
        if from_waypoint:   # tu arrives sur le waypoint : c'est lui le point de départ
            ring = waypoint(image)
            self.entrance = ring and ring[:2]
            if ring:
                x, y, w, h = ring
                self.walls[max(0, y - h // 2 - 2):y + h // 2 + 3, max(0, x - w // 2 - 2):x + w // 2 + 3] = 0
                self.distance = cv2.distanceTransform(1 - self.walls, cv2.DIST_L2, 3)


def overrides():
    path = ROOT / "directions.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def sketches(zone):
    """Croquis de départ d'une zone, dans l'ordre : {numéro: chemin}."""
    found = {}
    for path in LAYOUTS.glob(f"{zone} *.jpg"):
        name = path.stem.rsplit(" ", 1)[1]
        if path.stem.rsplit(" ", 1)[0] == zone and name.isdigit():
            found[name] = path
    return {key: found[key] for key in sorted(found, key=int)}


def layouts(zone, from_waypoint=False):
    """Plans de la zone avec un point de départ connu : l'entrée, ou le waypoint si tu arrives par là."""
    fixes = overrides()
    paths = [p for p in LAYOUTS.glob(f"{zone} *.jpg") if p.stem.rsplit(" ", 1)[0] == zone]
    detailed = {p.stem.rsplit(" ", 1)[1].split("_")[0] for p in paths if "_" in p.stem.rsplit(" ", 1)[1]}
    out = []
    for path in sorted(paths):
        name = path.stem.rsplit(" ", 1)[1]
        if "x" in name:   # page d'explications, pas un plan
            continue
        if name.isdigit() and name in detailed:
            continue
        layout = Layout(path, fixes.get(path.stem), from_waypoint)
        if layout.entrance is not None:
            out.append(layout)
    return out
