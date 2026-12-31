"""Cale un plan sur la map découverte : entrée près de ton point de départ, échelle libre.

Tout est en pixels de la mosaïque (demi-échelle). Deux passes : grossière au quart (tous les
décalages d'un coup), puis fine autour des meilleurs candidats.
"""
import cv2
import numpy as np

# mesuré sur de vraies parties : le bon plan se cale toujours entre 0,87 et 1,00 ; les faux, n'importe où
SCALES = np.linspace(0.84, 1.06, 8)
SIGMA = 4.0                           # tolérance entre un trait vu et un mur du plan
REVEAL = 90                           # rayon autour du trajet où la map est censée être dessinée
SEARCH = 170                          # distance maximale entre ton 1er point suivi et l'entrée
SEARCH_DOOR = 60   # quand ta porte d'entrée est connue, le plan se cale dessus
FINE = np.array([(x, y) for x in range(-8, 9, 2) for y in range(-8, 9, 2)], np.float32)


def observe(walls, start, path, reach=SEARCH):
    """Prépare la map vue (masque 0/1) : points de murs près du trajet, distances, zone révélée."""
    walls = walls.astype(np.uint8)
    near = np.zeros(walls.shape, np.uint8)
    line = np.array(path, np.int32)
    cv2.polylines(near, [line], False, 1, 2 * REVEAL)
    for point in (line[0], line[-1]):
        cv2.circle(near, (int(point[0]), int(point[1])), REVEAL, 1, -1)
    ys, xs = np.nonzero(walls & near)
    points = np.stack((xs, ys), axis=1).astype(np.float32)
    if len(points) > 1500:
        points = points[np.linspace(0, len(points) - 1, 1500).astype(int)]
    distance = cv2.distanceTransform(1 - walls, cv2.DIST_L2, 3)
    return {"points": points, "distance": distance, "near": near, "start": np.array(start, np.float32),
            "reach": reach}


def lookup(table, points, outside):
    x = np.rint(points[..., 0]).astype(np.int32)
    y = np.rint(points[..., 1]).astype(np.int32)
    ok = (x >= 0) & (y >= 0) & (x < table.shape[1]) & (y < table.shape[0])
    return np.where(ok, table[np.clip(y, 0, table.shape[0] - 1), np.clip(x, 0, table.shape[1] - 1)], outside)


def both(seen, layout, wall, entrance, scale, bases, explained=None):
    """Note de chaque position d'entrée : « traits vus expliqués » et « murs du plan retrouvés »."""
    if explained is None:
        in_plan = (seen["points"][None, ::2] - bases[:, None]) / scale + entrance
        explained = np.exp(-(lookup(layout.distance, in_plan, 1e3) * scale / SIGMA) ** 2).mean(axis=1)
    placed = wall[None] * scale + bases[:, None]
    revealed = lookup(seen["near"], placed, 0) > 0
    hit = np.exp(-(lookup(seen["distance"], placed, 1e3) / SIGMA) ** 2)
    found = (hit * revealed).sum(axis=1) / np.maximum(revealed.sum(axis=1), 1)
    return 2 * explained * found / np.maximum(explained + found, 1e-6)


def coarse(seen, wall, scale):
    """Meilleurs décalages (au quart de résolution) pour cette échelle : positions d'entrée candidates."""
    points = seen["points"] / 2
    start = seen["start"] / 2
    reach = seen["reach"] // 2
    low = np.floor(points.min(axis=0)).astype(int)
    size = np.ceil(points.max(axis=0)).astype(int) - low + 1
    seen_mask = np.zeros((size[1], size[0]), np.float32)
    ij = np.rint(points - low).astype(int)
    seen_mask[ij[:, 1], ij[:, 0]] = 1
    # champ du plan posé avec l'entrée sur le départ, débordant de `reach` de chaque côté
    field_low = low - reach
    field = np.ones((size[1] + 2 * reach, size[0] + 2 * reach), np.uint8)
    spots = np.rint(wall * scale / 2 + start - field_low).astype(int)
    inside = (spots >= 0).all(axis=1) & (spots[:, 0] < field.shape[1]) & (spots[:, 1] < field.shape[0])
    if not inside.any():
        return []
    field[spots[inside, 1], spots[inside, 0]] = 0
    field = np.exp(-(cv2.distanceTransform(field, cv2.DIST_L2, 3) * 2 / (SIGMA * 1.5)) ** 2).astype(np.float32)
    result = cv2.matchTemplate(field, seen_mask, cv2.TM_CCORR) / seen_mask.sum()
    out = []
    for _ in range(4):
        _, value, _, where = cv2.minMaxLoc(result)
        # décaler les points vus de +d revient à déplacer le plan de -d
        shift = np.array((reach - where[0], reach - where[1]), np.float32) * 2
        out.append((float(value), shift))
        cv2.circle(result, where, 8, 0, -1)
    return out


def fit(seen, layout, around=None):
    """(score, échelle, position de l'entrée sur la map) du meilleur calage. Score entre 0 et 1.

    `around` : calage précédent (échelle, position) ; on ne cherche qu'autour, quatre fois plus vite."""
    nothing = (0.0, 1.0, seen["start"])
    if len(seen["points"]) < 80:
        return nothing
    entrance = np.array(layout.entrance, np.float32)
    ys, xs = np.nonzero(layout.walls)
    wall = np.stack((xs, ys), axis=1).astype(np.float32) - entrance
    dense = wall[np.linspace(0, len(wall) - 1, min(len(wall), 5000)).astype(int)]
    sparse = wall[np.linspace(0, len(wall) - 1, min(len(wall), 900)).astype(int)]
    candidates = []
    if around is not None:
        candidates = [(1.0, around[0], np.asarray(around[1], np.float32))]
    for scale in getattr(layout, "scales", SCALES) if around is None else ():
        peaks = coarse(seen, dense, scale)
        if not peaks:
            continue
        bases = np.array([seen["start"] + shift for _, shift in peaks], np.float32)
        notes = both(seen, layout, sparse, entrance, scale, bases, np.array([v for v, _ in peaks]))
        top = int(np.argmax(notes))
        candidates.append((float(notes[top]), float(scale), bases[top]))
    best = nothing
    for _, around_scale, center in sorted(candidates, key=lambda c: -c[0])[:4]:
        for scale in np.clip(around_scale * np.linspace(0.97, 1.03, 7), SCALES[0] * 0.97, SCALES[-1] * 1.03):
            bases = center + FINE
            notes = both(seen, layout, sparse, entrance, scale, bases)
            top = int(np.argmax(notes))
            if notes[top] > best[0]:
                best = (float(notes[top]), float(scale), bases[top])
    return best if best[0] == 0 else (judge(seen, layout, best[1], best[2]), best[1], best[2])


def judge(seen, layout, scale, base):
    """Note définitive d'un calage : tous les murs, et seulement ce que la partie enregistrée avait pu voir.

    fit() garde le meilleur de centaines d'essais sur peu de murs, ce qui flatte les mauvais plans."""
    entrance = np.array(layout.entrance, np.float32)
    ys, xs = np.nonzero(layout.walls)
    wall = (np.stack((xs, ys), axis=1)[::max(1, len(xs) // 4000)].astype(np.float32) - entrance) * scale + base
    revealed = lookup(seen["near"], wall, 0) > 0
    spots = (seen["points"] - base) / scale + entrance
    known = getattr(layout, "known", None)
    if known is not None:
        spots = spots[lookup(known, spots, 0) > 0]
    if revealed.sum() < 15 or len(spots) < 15:
        return 0.0
    found = float(np.exp(-(lookup(seen["distance"], wall[revealed], 1e3) / SIGMA) ** 2).mean())
    explained = float(np.exp(-(lookup(layout.distance, spots, 1e3) * scale / SIGMA) ** 2).mean())
    return 2 * explained * found / max(explained + found, 1e-6)


GRID = np.stack(np.meshgrid(np.arange(-8, 9, 2), np.arange(-8, 9, 2)), axis=-1).reshape(-1, 2).astype(np.float32)


def fit_own(seen, layout):
    """Comme fit(), pour une de tes parties : échelle 1 et entrée connues à quelques pixels, donc immédiat."""
    if len(seen["points"]) < 80:
        return 0.0, 1.0, seen["start"]
    entrance = np.array(layout.entrance, np.float32)
    ys, xs = np.nonzero(layout.walls)
    wall = np.stack((xs, ys), axis=1).astype(np.float32) - entrance
    wall = wall[np.linspace(0, len(wall) - 1, min(len(wall), 3000)).astype(int)]
    bases = seen["start"] + GRID
    notes = both(seen, layout, wall, entrance, 1.0, bases)
    top = int(np.argmax(notes))
    return judge(seen, layout, 1.0, bases[top]), 1.0, bases[top]
