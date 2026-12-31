"""Chemin à suivre plutôt que cap à vol d'oiseau : le trajet d'une de tes parties, ou un passage entre les murs d'un plan.

Tout est en pixels du plan (demi-échelle pour tes parties).
"""
import heapq

import cv2
import numpy as np

CELL = 3
REVERSED = 50
CROSS = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
HOP = 130       # distance maximale entre la pointe d'une flèche dessinée et la queue de la suivante
ON_ROUTE = 0.1   # marcher sur le chemin dessiné coûte dix fois moins que chercher soi-même
JOIN = 35     # deux points de ton trajet plus proches que ça se touchent : les détours sautent
GAP = 13      # trous de contour refermés dans les plans
AHEAD = 110   # la flèche vise le point du chemin situé à cette distance devant toi
OFF = 130     # plus loin que ça du chemin : on ne sait plus te guider


def shortcut(points):
    """Ton trajet sans ses allers-retours : plus court chemin entre ses points."""
    points = np.asarray(points, float)
    n = len(points)
    dist = np.linalg.norm(points[:, None] - points[None], axis=2)
    cost, parent, heap = [np.inf] * n, [-1] * n, [(0.0, 0)]
    cost[0] = 0.0
    while heap:
        value, i = heapq.heappop(heap)
        if value > cost[i]:
            continue
        for j in range(n):
            if (abs(i - j) == 1 or dist[i, j] < JOIN) and value + dist[i, j] < cost[j]:
                cost[j], parent[j] = value + dist[i, j], i
                heapq.heappush(heap, (cost[j], j))
    way, node = [], n - 1
    while node >= 0:
        way.append(points[node])
        node = parent[node]
    return np.array(way[::-1])


def arrows(route):
    """[(queue, pointe)] des flèches dessinées : la pointe est le bout le plus large."""
    count, labels = cv2.connectedComponents(route.astype(np.uint8), connectivity=8)
    out = []
    for i in range(1, count):
        spots = np.argwhere(labels == i)[:, ::-1].astype(float)
        middle = spots.mean(axis=0)
        axis = np.linalg.svd(spots - middle, full_matrices=False)[2][0]
        along, across = (spots - middle) @ axis, (spots - middle) @ np.array((-axis[1], axis[0]))
        low, high = along.min(), along.max()
        width = lambda part: np.ptp(across[part]) if part.any() else 0.0
        # la pointe fait une dizaine de pixels de long
        first, last = width(along < low + 12), width(along > high - 12)
        ends = middle + axis * low, middle + axis * high
        out.append(ends if last >= first else ends[::-1])
    return out


def chain(route, start, end):
    """Chemin obtenu en suivant les flèches dessinées une à une, sans les allers-retours, ou None si ça ne mène pas à `end`."""
    left = arrows(route) if route is not None and route.any() else []
    here, end = np.asarray(start, float), np.asarray(end, float)
    way, best = [here], None
    while True:
        gap = np.linalg.norm(end - here)
        if gap <= HOP and len(way) > 1 and (best is None or gap < best[0]):
            best = (gap, len(way))
        if not left:
            break
        # le sens d'une flèche est parfois mal lu : à l'envers aussi, mais seulement si elle est nettement plus près
        cost, k, turned = min((np.linalg.norm(left[i][side] - here) + REVERSED * side, i, side)
                              for i in range(len(left)) for side in (0, 1))
        if cost > HOP:
            break
        tail, here = left.pop(k)[::-1 if turned else 1]
        way += [tail, here]
    if np.linalg.norm(end - way[0]) <= HOP and len(way) >= 7:   # la sortie touche l'entrée : il faut faire tout le tour
        best = (0, len(way))
    if best is None:
        return None
    return shortcut(dense(np.array([*way[:best[1]], end]), 12.0))


def inside(walls, icons, start, end, room=2):
    """Chemin qui ne traverse aucun mur et ne passe jamais dehors, ou None si le dessin ne le permet pas.

    Les icônes cachent un bout de map : on peut passer dessous, mais ça coûte cher. `room` : pixels par case."""
    height, width = walls.shape
    boxes = np.zeros(walls.shape, np.uint8)
    for x, y, w, h in icons:
        boxes[max(0, y - 6):y + h + 6, max(0, x - 6):x + w + 6] = 1
    shape = (height // room, width // room)
    cells = lambda mask: mask[:shape[0] * room, :shape[1] * room].reshape(shape[0], room, shape[1], room).max(axis=(1, 3)) > 0
    under = cells(boxes)
    # le contour a parfois des trous : on les bouche de plus en plus pour trouver l'extérieur ; les murs restent fins
    for gap, closed_doors in ((1, True), (3, True), (5, True), (1, False), (3, False)):
        wall = walls.astype(np.uint8) & (1 - boxes)
        thick = cv2.dilate(wall, np.ones((gap, gap), np.uint8)) if gap > 1 else wall
        rim = thick if closed_doors else cv2.dilate(wall, np.ones((GAP, GAP), np.uint8))
        free = np.pad(1 - (rim | boxes), 1, constant_values=1).astype(np.uint8)
        _, regions = cv2.connectedComponents(free, connectivity=4)
        beyond = (regions == regions[0, 0])[1:-1, 1:-1].astype(np.uint8)
        if not closed_doors:   # l'extérieur va jusqu'au pied des murs, sans les traverser
            for _ in range(GAP // 2 + 2):
                beyond = cv2.dilate(beyond, np.ones((3, 3), np.uint8)) & (1 - cv2.dilate(wall, CROSS))
        outside = cells(beyond)
        shut = cells(thick) & ~under
        if closed_doors:
            shut |= outside
        far = cv2.distanceTransform((~shut).astype(np.uint8), cv2.DIST_L2, 3)
        price = np.where(under, 6.0, 1 + 3 / (1 + far)) + (0 if closed_doors else 12 * outside)
        way = cheapest(price, shut, start, end, room)
        if way is None:
            continue
        if not closed_doors:   # contour ouvert : un chemin qui passe surtout dehors ne vaut rien
            spots = (dense(way) // room).astype(int)
            spots = spots[(spots[:, 1] < shape[0]) & (spots[:, 0] < shape[1])]
            if outside[spots[:, 1], spots[:, 0]].mean() > 0.15:
                continue
        return way
    return None


def cheapest(price, shut, start, end, room):
    """Plus court chemin entre deux points du plan sans passer par les cases fermées, ou None."""
    rows, columns = price.shape
    cell = lambda p: (min(rows - 1, max(0, int(p[1] // room))), min(columns - 1, max(0, int(p[0] // room))))
    first, last = cell(start), cell(end)
    price, shut = price.tolist(), shut.tolist()
    cost, parent, heap = {first: 0.0}, {first: None}, [(0.0, first)]
    while heap:
        value, node = heapq.heappop(heap)
        if node == last:
            break
        if value > cost[node]:
            continue
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            y, x = node[0] + dy, node[1] + dx
            if not (0 <= y < rows and 0 <= x < columns) or shut[y][x]:
                continue
            if dy and dx and (shut[node[0]][x] or shut[y][node[1]]):   # pas entre deux murs qui se touchent
                continue
            new = value + (1.41 if dy and dx else 1.0) * price[y][x]
            if new < cost.get((y, x), np.inf):
                cost[(y, x)], parent[(y, x)] = new, node
                heapq.heappush(heap, (new, (y, x)))
    if last not in parent:
        return None
    way, node = [], last
    while node is not None:
        way.append(((node[1] + 0.5) * room, (node[0] + 0.5) * room))
        node = parent[node]
    way = way[::-1]
    return np.array(way[:-1:6] + [tuple(end)], float)


def through(walls, icons, start, end, crossing=2, route=None):
    """Chemin entre les murs d'un plan, de l'entrée à la sortie, ou None. Au large des murs de préférence.

    Les traits des plans ont des trous et des fentes : un mur ou l'extérieur coûte cher au lieu d'être interdit,
    et un chemin qui traverse vraiment un mur est refusé.
    """
    followed = chain(route, start, end)
    if followed is not None:
        return followed
    if route is None or not route.any():
        for room in (2, 1):   # certains passages ne font que quelques pixels
            strict = inside(walls, icons, start, end, room)
            if strict is not None:
                return strict
    small = (walls.shape[1] // CELL, walls.shape[0] // CELL)
    wall = cv2.resize(walls.astype(np.uint8) * 255, small, interpolation=cv2.INTER_AREA) > 60
    drawn = route is not None and route.any()
    if drawn:   # chemin dessiné par l'auteur du plan : on le suit, et même un mur fin compte
        thin = cv2.dilate(walls.astype(np.uint8), np.ones((3, 3), np.uint8))[:small[1] * CELL, :small[0] * CELL]
        wall = thin.reshape(small[1], CELL, small[0], CELL).max(axis=(1, 3)) > 0
        for x, y in (start, end):   # l'icône de départ ou d'arrivée peut toucher un mur
            y, x = int(y // CELL), int(x // CELL)
            wall[max(0, y - 9):y + 10, max(0, x - 9):x + 10] = False
        near = cv2.dilate(route.astype(np.uint8), np.ones((9, 9), np.uint8))
        near = cv2.resize(near * 255, small, interpolation=cv2.INTER_AREA) > 60
        wall &= ~near
    closed = cv2.dilate(walls.astype(np.uint8), np.ones((GAP, GAP), np.uint8))
    holes = np.zeros(walls.shape, np.uint8)      # les icônes effacées laissent des trous dans le contour
    for x, y, w, h in icons:
        holes[max(0, y - 8):y + h + 8, max(0, x - 8):x + w + 8] = 1
    outside = np.pad(closed | holes, 1).astype(np.uint8)
    cv2.floodFill(outside, None, (0, 0), 2)      # l'extérieur : ce qu'on atteint depuis le bord
    outside = cv2.resize((outside[1:-1, 1:-1] == 2).astype(np.uint8) * 255, small, interpolation=cv2.INTER_AREA) > 128
    room = cv2.distanceTransform((~wall).astype(np.uint8), cv2.DIST_L2, 3)
    price = 1 + 2 / (1 + room) + 60 * wall + 12 * outside
    if drawn:
        price = np.where(near, ON_ROUTE, price)
        outside = outside & ~near
        price = price + 50 * outside   # le chemin dessiné ne sort jamais de la map
    cell = lambda p: (min(small[1] - 1, max(0, int(p[1] // CELL))), min(small[0] - 1, max(0, int(p[0] // CELL))))
    first, last = cell(start), cell(end)
    cost, parent, heap = {first: 0.0}, {first: None}, [(0.0, first)]
    while heap:
        value, node = heapq.heappop(heap)
        if node == last:
            break
        if value > cost[node]:
            continue
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            y, x = node[0] + dy, node[1] + dx
            if not (0 <= y < small[1] and 0 <= x < small[0]):
                continue
            new = value + (1.41 if dy and dx else 1.0) * float(price[y, x])
            if new < cost.get((y, x), np.inf):
                cost[(y, x)], parent[(y, x)] = new, node
                heapq.heappush(heap, (new, (y, x)))
    way, node = [], last
    while node is not None:
        way.append(node)
        node = parent[node]
    crossed = sum(bool(wall[c]) for c in way)
    if crossed > crossing or sum(bool(outside[c]) for c in way) > 0.15 * len(way):
        return None
    way = [((x + 0.5) * CELL, (y + 0.5) * CELL) for y, x in way[::-1]]
    return np.array(way[:-1:5] + [tuple(end)], float)


def dense(points, step=6.0):
    """Le même trajet avec un point tous les `step` pixels."""
    points = np.asarray(points, float)
    along = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    at = np.arange(0, along[-1] + 1, step)
    return np.stack([np.interp(at, along, points[:, k]) for k in (0, 1)], axis=1)


def ahead(way, position, distance=AHEAD):
    """(point à viser, écart au chemin, longueur restante) depuis ta position."""
    way, position = np.asarray(way, float), np.asarray(position, float)
    a, b = way[:-1], way[1:]
    side = b - a
    length = np.linalg.norm(side, axis=1)
    t = np.clip(((position - a) * side).sum(axis=1) / np.maximum(length ** 2, 1e-6), 0, 1)
    gaps = np.linalg.norm(a + side * t[:, None] - position, axis=1)
    # à égalité (boucle qui repasse au même endroit), le tronçon le plus avancé
    k = int(np.nonzero(gaps <= gaps.min() + 12)[0][-1])
    left = float(length[k] * (1 - t[k]) + length[k + 1:].sum())
    rest, aim = distance, way[-1]
    here = a[k] + side[k] * t[k]
    for q in way[k + 1:]:
        step = float(np.linalg.norm(q - here))
        if step >= rest:
            aim = here + (q - here) * rest / step
            break
        rest -= step
        here = q
    return aim, float(gaps[k]), left
