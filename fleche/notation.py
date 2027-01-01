"""Note les flèches affichées pendant une partie, contre le chemin pris jusqu'à la sortie (tableau de bord et partage)."""
import json
import re

def sortie_de(visit, sortie, carte):
    """« porte » : tu as quitté la zone en avançant. « retour » : demi-tour ou portail vers la ville, la suite de la
    route reste inconnue. « perdue » : la position enregistrée n'est nulle part sur la map. « inconnue » : pas partie à pied."""
    import numpy as np
    import positions
    going = visit["parti_vers"] or ""
    if sortie is None or not going:
        return "inconnue"
    if going == visit["venait_de"]:
        return "retour"
    if positions.portail(going, sortie, visit["portes"]):
        return "retour"
    if positions.perdue(sortie, visit["portes"], carte > 128):
        return "perdue"
    return "porte"


def chemin_vers(path, exit_):
    """Pour chaque point du trajet, le cap à suivre pour rejoindre la sortie sans les allers-retours ni les culs-de-sac."""
    import heapq
    import numpy as np
    import croquis
    import itineraire
    dense = itineraire.dense(np.vstack([path, exit_]).astype(float))
    gaps = np.linalg.norm(dense[:, None] - dense[None], axis=2)
    near = gaps < itineraire.JOIN
    for i in range(len(dense) - 1):
        near[i, i + 1] = near[i + 1, i] = True
    cost, parent = np.full(len(dense), np.inf), np.full(len(dense), -1)
    cost[-1], heap = 0.0, [(0.0, len(dense) - 1)]
    while heap:   # depuis la sortie
        value, i = heapq.heappop(heap)
        if value > cost[i]:
            continue
        for j in np.nonzero(near[i] & (value + gaps[i] < cost))[0]:
            cost[j], parent[j] = value + gaps[i, j], i
            heapq.heappush(heap, (float(cost[j]), int(j)))

    def toward(point):
        node = int(np.argmin(np.linalg.norm(dense - point, axis=1)))
        while parent[node] >= 0 and np.linalg.norm(dense[node] - point) <= 60:
            node = int(parent[node])
        return croquis.bearing(point, dense[node])

    return toward


def oranges_du_journal(journal, atlas):
    """Les flèches orange d'avant leur enregistrement dans les parties, relues dans direction.log : {partie: [...]}."""
    out, current, cap = {}, [], None
    try:
        lines = journal.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    for line in lines:
        what = line[9:]
        if what.startswith("zone "):
            current, cap = [], None
        elif found := re.match(r"affiché (\d+) peut-être", what):
            cap = int(found[1])
        elif what.startswith("traits "):
            if cap is not None and (found := re.search(r" pos \[(-?\d+), (-?\d+)\]", what)):
                current.append(((int(found[1]) // 2, int(found[2]) // 2), cap))
            cap = None
        elif found := re.match(r"atlas (\d{8}-\d{6}_\d+)", what):
            file = next(atlas.glob(f"*/{found[1]}.json"), None)
            if file and current:
                x, y = json.loads(file.read_text(encoding="utf-8"))["trajet"][0]
                out[found[1]] = [[[x + dx, y + dy], c] for (dx, dy), c in current]
            current = []
    return out


def lire_partie(visit, carte, oranges):
    """Trajet réparé, genre de sortie et flèches vertes et orange notées : [x, y, cap, note].

    note : 2 à moins de 30° du chemin vers la sortie, 1 à moins de 60°, 0 fausse, -1 impossible à noter."""
    import numpy as np
    import positions
    path = np.array(visit["trajet"])
    shift = positions.decalages(path)
    fixed = path + shift
    sortie = (np.array(visit["sortie"]) + shift[-1]).tolist() if visit["sortie"] else None
    kind = sortie_de(visit, sortie, carte)
    toward = chemin_vers(fixed, sortie) if kind == "porte" else None

    def noter(arrows):
        out, moments, index = [], 0, 0
        for position, cap in arrows:
            position = np.array(position)
            while index < len(path) - 1 and np.linalg.norm(path[index] - position) > 3:
                index += 1
            here = position + shift[index]
            note = -1
            if toward:
                if np.linalg.norm(np.array(sortie) - here) < 75:
                    continue   # déjà à la porte
                moments += 1
                if cap is not None:
                    gap = abs((cap - toward(here) + 180) % 360 - 180)
                    note = 2 if gap <= 30 else 1 if gap <= 60 else 0
            if cap is not None:
                out.append([*here.tolist(), cap, note])
        return out, moments

    shown, moments = noter([(point, cap) for point, cap, _ in visit.get("affichages") or []])
    orange, _ = noter(visit.get("oranges") or oranges)
    return {"trajet": fixed.tolist(), "sortie": sortie, "genre": kind, "corrige": bool(shift.any()),
            "fleches": shown, "oranges": orange, "moments": moments,
            "orange_mesuree": "oranges" in visit or bool(oranges)}
