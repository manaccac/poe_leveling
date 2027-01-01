"""Où est la sortie ? Compare ta map aux plans de la zone et n'affiche une flèche que si l'un d'eux est reconnu.

Deux niveaux : "reconnu" (une de tes parties ou un plan d'internet se détache : la flèche suit son chemin jusqu'à
la porte) et "muet" (rien de sûr : pas de flèche, une consigne courte). Les anciens niveaux « probable » et
« habitude » se trompaient le plus souvent. Positions en pixels de mosaïque (demi-échelle).
"""
import math
import sys
from pathlib import Path

import numpy as np

sys.path.append(str(Path(__file__).resolve().parent.parent))   # i18n, partagé avec le HUD

import croquis
import i18n
import issues
import itineraire
import votes

# rejeu de 42 parties avec comparer.judge : 0,28 à 0,35 donnent la même chose ; avance 0,05 : faux à The Climb
GOOD, LEAD = 0.35, 0.08   # plan d'internet : note minimale, avance sur le premier plan qui sort ailleurs
FEW, FEW_GOOD, PROVEN = 4, 0.55, {"1_1_6", "1_1_11_2"}   # peu de plans : la vraie map n'y est pas toujours (sauf zones vérifiées)
OWN_LEAD = 0.08           # une de tes parties : avance sur la première qui sort ailleurs
OWN_NEAR, OWN_FAR = 0.60, 0.48   # note minimale (comparer.judge) à moins, puis à plus de OWN_TURN de l'entrée
OWN_TURN = 250
# deux prisons différentes se ressemblent à 0,62 : avec moins de 3 layouts connus, ou si un autre colle aussi bien,
# il faut presque la même map
OWN_SURE, OWN_ALIKE = 0.80, 0.50
# même couloir : tu marches au même endroit que dans cette partie. Il faut au moins 2 layouts connus pour comparer.
LANE, LANE_PART, LANE_NOTE, LANE_LEAD = 40, 0.90, 0.65, 0.10
LANE_SURE = 0.70   # note demandée si une map qui sort ailleurs dépasse OWN_ALIKE
LANE_LEFT = (0.8, 60)   # sorti du couloir (part du trajet, distance actuelle) : ce n'est pas cette map-là
STREAK = OWN_STREAK = 2   # comparaisons d'affilée
MIN_WALK = 150            # avant, trop peu de map pour juger
SAME = 130                # deux sorties plus proches que ça sont la même (les deux portes de The Coast : 90)
ARRIVED = 70              # à cette distance de la sortie visée, tu y es
FORK = 40                 # deux chemins possibles qui divergent de plus que ça : on se tait


def gap(a, b):
    return abs((a - b + 180) % 360 - 180)


def own_leader(guide):
    """Nom de ta partie qui se détache clairement des autres layouts connus, ou None."""
    ranked = sorted(((guide.fits[l.name][0], l) for l in guide.own if l.name in guide.fits
                     and l.name not in guide.rejected), key=lambda r: -r[0])
    if guide.walk < MIN_WALK or not ranked:
        return None
    ends = lambda l: [np.array(e) - l.entrance for e in l.exits]
    apart = lambda k, l: min(np.linalg.norm(a - b) for a in ends(k) for b in ends(l)) > SAME
    best, layout = ranked[0]
    rival = next((score for score, other in ranked[1:] if apart(other, layout)), 0.0)
    part, away = guide.along.get(layout.name, (1.0, 0.0))
    # la tolérance ne vaut que pour la map déjà confirmée : une autre qui passe en tête refait tout le contrôle
    held = guide.own_streak >= OWN_STREAK and guide.own_name == layout.name
    if held and (part < LANE_LEFT[0] or away > LANE_LEFT[1]):
        return None
    if held:   # déjà confirmée : on s'y tient tant qu'elle reste devant
        return layout.name if best >= OWN_FAR - 0.02 and best - rival >= OWN_LEAD / 2 else None
    distinct = []
    for _, other in ranked:
        if all(apart(other, seen) for seen in distinct):
            distinct.append(other)
    same_way = lane_leader(guide, ranked, apart) if len(distinct) >= 2 else None
    if same_way:
        return same_way
    needed = OWN_SURE if len(distinct) < 3 or rival >= OWN_ALIKE else OWN_NEAR if guide.walk < OWN_TURN else OWN_FAR
    return layout.name if best >= needed and best - rival >= OWN_LEAD else None


def lane_leader(guide, ranked, apart):
    """Partie dont tu suis le même couloir depuis l'entrée, nettement mieux que les autres layouts, ou None."""
    part = lambda l: guide.along.get(l.name, (0.0, 1e9))
    order = sorted(((score * part(l)[0], score, l) for score, l in ranked), key=lambda r: -r[0])
    value, score, best = order[0]
    rival = next((v for v, _, other in order[1:] if apart(other, best)), 0.0)
    alike = max((s for _, s, other in order[1:] if apart(other, best)), default=0.0)   # prisons : tout se ressemble
    good = score >= (LANE_SURE if alike >= OWN_ALIKE else LANE_NOTE) and part(best)[0] >= LANE_PART and part(best)[1] < 60 and value - rival >= LANE_LEAD
    return best.name if good else None


def plan_leader(guide):
    """Plan d'internet qui se détache, ou None. Un plan seul dans sa zone ne prouve rien."""
    ranked = sorted(((guide.fits[l.name][0], l) for l in guide.plans if l.name in guide.fits
                     and l.name not in guide.rejected), key=lambda r: -r[0])
    if guide.walk < MIN_WALK or len(ranked) < 2:
        return None
    ends = lambda l: [(np.array(e) - l.entrance) * guide.fits[l.name][1] for e in l.exits]
    best, layout = ranked[0]
    if not layout.exits:
        return None
    same = lambda l: l.exits and all(min(np.linalg.norm(a - b) for b in ends(l)) < SAME for a in ends(layout))
    rival = next((score for score, other in ranked[1:] if not same(other)), 0.0)
    held = guide.leader == layout.name and guide.streak >= STREAK   # déjà reconnu : un peu de tolérance
    slack = 0.03 if held else 0.0
    good = FEW_GOOD if len(guide.plans) <= FEW and guide.zone not in PROVEN else GOOD
    return layout.name if best >= good - slack and best - rival >= LEAD - slack else None


def goal_of(guide, layout):
    """Sortie du plan posée sur ta map ; la plus loin de l'entrée s'il y en a plusieurs."""
    end = max(layout.exits, key=lambda e: np.linalg.norm(np.array(e) - layout.entrance))
    _, scale, base = guide.fits[layout.name]
    return np.asarray(base) + (np.array(end) - layout.entrance) * scale


def visit(guide, position, doors):
    """À appeler à chaque image : écarte les plans dont tu as atteint la sortie sans y voir de porte.

    Renvoie les noms écartés à l'instant. `doors` : portes vues, sauf celle d'entrée. Un plan recalé ailleurs
    depuis revient : c'est l'endroit qui était vide, pas forcément le plan qui était faux."""
    gone = []
    for layout in guide.layouts:
        if len(layout.exits) != 1 or layout.name not in guide.fits:
            continue
        goal = goal_of(guide, layout)
        if layout.name in guide.rejected:
            if np.linalg.norm(goal - guide.nothing[layout.name]) > 150:
                guide.rejected.discard(layout.name)
                guide.empty[layout.name] = 0
            continue
        if guide.fits[layout.name][0] >= CLOSE[1]:   # il colle : tu es au bon endroit, la porte n'est pas encore visible
            continue
        if np.linalg.norm(goal - position) < ARRIVED and not any(np.linalg.norm(d - goal) < 150 for d in doors):
            guide.empty[layout.name] = guide.empty.get(layout.name, 0) + 1
            if guide.empty[layout.name] >= 3:
                guide.rejected.add(layout.name)
                guide.nothing[layout.name] = goal
                gone.append(layout.name)
    return gone


def estimate(guide, position):
    """{"cap" (ou None), "niveau", "nom", "note", "but", "reste", "deja_vu", "arrive"} : quoi montrer maintenant.

    Si aucune map ne se détache, ou si tu es hors de son chemin : le vote de toutes les parties (votes.py)."""
    out = recognized(guide, position)
    return out if out["cap"] is not None else voted(guide, position) or out


def voted(guide, position):
    """Comme estimate(), d'après l'emplacement de sortie élu, ou None si le vote n'est pas assez net."""
    choice = guide.vote.choix if getattr(guide, "vote", None) else None
    if choice is None or choice[1] < votes.SEUIL or guide.vote.suite < STREAK:
        return None
    for name in choice[0][:3]:   # le chemin de la partie la plus ressemblante qui passe près de toi
        layout = next(l for l in guide.own if l.name == name)
        if name in guide.rejected or name not in guide.fits or guide.fits[name][0] < getattr(guide, "vote_min", 0.0):
            continue
        _, scale, base = guide.fits[name]
        aim, off, left = itineraire.ahead((layout.way - layout.entrance) * scale + base, position)
        if off <= itineraire.OFF:
            goal = np.asarray(base) + (layout.way[-1] - layout.entrance) * scale
            return {"cap": croquis.bearing(position, aim), "niveau": "reconnu", "nom": f"vote {name}", "note": choice[1],
                    "but": goal, "reste": left, "deja_vu": False, "arrive": bool(np.linalg.norm(goal - position) < ARRIVED)}
    return None


def recognized(guide, position):
    """Comme estimate(), d'après la seule map qui se détache (une de tes parties, sinon un plan d'internet)."""
    own = own_leader(guide) if guide.own_streak >= OWN_STREAK else None
    plan = guide.leader if not own and guide.leader and guide.streak >= STREAK else None
    out = {"cap": None, "niveau": "muet", "nom": own or plan, "note": 0.0, "but": None, "reste": None,
           "deja_vu": bool(own), "arrive": False}
    layout = next((l for l in guide.layouts if l.name == (own or plan)), None)
    if layout is None or layout.name in guide.rejected or layout.name not in guide.fits:
        return out
    score, scale, base = guide.fits[layout.name]
    ways = guide.ways(layout)
    out.update(note=score)
    if not ways:
        return out
    steps = [itineraire.ahead((way - layout.entrance) * scale + base, position) for way in ways]
    caps = [croquis.bearing(position, aim) for aim, _, _ in steps]
    if any(off > itineraire.OFF for _, off, _ in steps) or any(gap(cap, caps[0]) > FORK for cap in caps):
        return out   # hors du chemin connu, ou deux chemins possibles
    out.update(niveau="reconnu", cap=caps[0])
    guide.held = layout.name
    if len(ways) == 1:
        goal = np.asarray(base) + (ways[0][-1] - layout.entrance) * scale
        out.update(but=goal, reste=steps[0][2], arrive=bool(np.linalg.norm(goal - position) < ARRIVED))
    return out


def detour(guide, position):
    """Cap vers le coffre sur le plan reconnu, ou None (déjà passé, trop loin de son chemin, ou plus près de la sortie)."""
    way = guide.quest_ways.get(guide.leader) if guide and guide.chest and guide.held == guide.leader else None
    if way is None or guide.leader not in guide.fits:
        return None
    layout = next(l for l in guide.plans if l.name == guide.leader)
    _, scale, base = guide.fits[guide.leader]
    aim, off, _ = itineraire.ahead((way[0] - layout.entrance) * scale + base, position)
    return None if off > itineraire.OFF else croquis.bearing(position, aim)


# Flèche orange. Réglages choisis sur nos parties ; vérifiés en réglant sans la zone testée.
VOTE = 15           # poids d'un plan : exp(VOTE x note)
STRAIGHT = 0.6      # poids du sens où tu avances déjà, face à l'ensemble des plans (1)
HINT = 0.6          # poids du côté donné par les guides (consignes.json)
STUCK, AVOID = 150, 0.2   # près d'un cul-de-sac déjà vu, une idée qui y ramène garde 20 % de son poids
CLOSE = (0.35, 0.55)   # entre ces notes du meilleur plan, la marche et les guides comptent de moins en moins
KEPT = 250             # une map déjà reconnue (verte) reste l'idée tant que tu es à moins de ça de son chemin


def onward(path, entrance=None):
    """Cap de tes derniers pas (positions en demi-échelle), ou depuis l'entrée au début, ou None."""
    for i in range(len(path) - 1, 0, -1):   # un saut (retour dans la zone, portail) n'est pas ton sens de marche
        if np.linalg.norm(np.asarray(path[i]) - path[i - 1]) > 150:
            path, entrance = path[i:], None
            break
    before = next((p for p in path[::-1] if np.linalg.norm(p - path[-1]) > 60), None) if len(path) else None
    if before is None and len(path) and entrance is not None and np.linalg.norm(path[-1] - entrance) > 20:
        before = entrance
    return None if before is None else croquis.bearing(before, path[-1])


def side_of(hint):
    """Angle du côté donné par la consigne (consignes.json), ou None."""
    return (hint or {}).get("cote")


def one_path(hint):
    return bool((hint or {}).get("unique"))


def sentence(hint):
    """Phrase de la consigne, dans la langue de l'interface, ou None."""
    return i18n.consigne(hint["zone"]) if hint else None


def dead_ends(path):
    """Endroits d'où tu es revenu sur tes pas (positions en demi-échelle)."""
    path = np.asarray(path, float)[-150:]
    if len(path) < 4:
        return []
    apart = np.linalg.norm(path[:, None] - path[None], axis=2)
    out = []
    for j in range(2, len(path) - 1):
        before, after = apart[j, :j] >= 80, apart[j, j + 1:] >= 80
        if (apart[:j, j + 1:][before][:, after] < 40).any():
            out.append(path[j])
    return out


def maybe(guide, path, entrance=None, hint=None):
    """(cap ou None, bloqué ?) quand rien n'est reconnu : plans encore possibles + côté des guides + sens de la marche.

    Un plan dont le chemin passe trop loin de toi ne compte plus : l'idée change toute seule.
    """
    if guide is None:
        return onward(path, entrance), False
    start = np.asarray(entrance if entrance is not None else path[0] if len(path) else (0.0, 0.0), float)
    here = path[-1] if len(path) else start
    ideas, kept, best = [], [], 0.0
    for layout in guide.layouts:
        ways = guide.known_ways.get(layout.name)   # calculés en arrière-plan
        if not ways or layout.name in guide.rejected:
            continue
        score, scale, base = guide.fits.get(layout.name, (0.0, 1.0 if hasattr(layout, "way") else 0.93, start))
        for way in ways:
            aim, off, _ = itineraire.ahead((way - layout.entrance) * scale + base, here)
            if np.linalg.norm(aim - here) <= 5:
                continue
            cap = croquis.bearing(here, aim)
            if off < itineraire.OFF:
                ideas.append((cap, math.exp(VOTE * score) / len(ways)))
                best = max(best, score)
            if layout.name == guide.held and score >= CLOSE[0] and off < KEPT:
                kept.append((cap, 1.0))
    doubt = 0.0 if kept else 1 - min(1.0, max(0.0, (best - CLOSE[0]) / (CLOSE[1] - CLOSE[0])))
    ideas = kept or ideas
    total = sum(weight for _, weight in ideas)
    ideas = [(cap, weight / total) for cap, weight in ideas]
    ideas += [(onward(path, entrance), STRAIGHT * doubt), (side_of(hint), HINT * doubt)]
    ideas = [(cap, weight) for cap, weight in ideas if cap is not None and weight > 0]
    ends = [croquis.bearing(here, e) for e in dead_ends([start, *path]) if 20 < np.linalg.norm(e - here) < STUCK]
    if not ideas:
        return onward(path, entrance), False
    first = blend(ideas)
    if kept:   # map reconnue : pour en sortir, il faut parfois repasser par un cul-de-sac
        ends = []
    cap = blend([(c, w * AVOID if any(gap(c, end) < 45 for end in ends) else w) for c, w in ideas])
    # « bloqué » seulement si la flèche allait vers ce cul-de-sac et a changé d'avis
    return cap, any(gap(first, end) < 45 for end in ends) and gap(first, cap) > 45


def blend(ideas):
    """Cap moyen de [(cap, poids)]."""
    x = sum(w * math.cos(math.radians(c)) for c, w in ideas)
    y = sum(w * math.sin(math.radians(c)) for c, w in ideas)
    return math.degrees(math.atan2(y, x)) % 360


SOON = 250   # reste à courir (demi-échelle) : environ 8 s à l'allure de nos 167 parties, chemin médian 630


def text(e, hint=None, cap=None, stuck=False, sortie=True):
    """Commentaire sous la flèche. `cap` : flèche orange (estimation). `sortie` : faux quand le but est un boss."""
    words = sentence(hint)
    if e and e["niveau"] == "reconnu":
        if e["arrive"] or not sortie or e.get("reste") is None:
            return i18n.t("sortie_la" if e["arrive"] else "sur")
        return i18n.t("chemin_loin" if e["reste"] > SOON else "chemin_bientot")
    if cap is None:
        return words or i18n.t("je_cherche")
    if stuck:
        return i18n.t("cul_de_sac")
    side = side_of(hint)
    if not words or (side is not None and gap(side, cap) > 60):   # la phrase dirait le contraire de la flèche
        return i18n.t("peut_etre_la")
    return i18n.t("peut_etre", indice=words)


def steady(previous, cap):
    """Tourne vers le nouveau cap sans sauter."""
    if previous is None or gap(previous, cap) > 90:
        return cap
    a, b = math.radians(previous), math.radians(cap)
    return math.degrees(math.atan2(0.5 * math.sin(a) + 0.5 * math.sin(b),
                                   0.5 * math.cos(a) + 0.5 * math.cos(b))) % 360


AGREE = 0.7   # part des plans qui doivent aller du même côté pour montrer une flèche sans map reconnue


WEAK = 0.3    # note sous laquelle un plan ne vaut plus rien contre ta marche (946 moments rejoués : 43 % justes)


def idea(guide, path, entrance=None, hint=None, walls=None):
    """(cap ou None, bloqué ?) quand la map n'est pas reconnue. None : pas d'info fiable, on affiche « ? ».

    Une flèche seulement si un plan colle assez bien, ou si presque tous vont du même côté (rejeu de 38 parties :
    58 % vers la sortie, contre 37 % pour ce qu'on cache). Les murs vus corrigent la direction.
    `walls` : murs de la mosaïque (demi-échelle).
    """
    if guide is None:
        return None, False
    # parti du waypoint : bon 25 fois sur 35 après ce bout de chemin, au hasard (14 sur 30) avant
    if guide.from_waypoint and (len(path) < 2 or max(np.linalg.norm(p - path[0]) for p in path) < MIN_WALK):
        return None, False
    if (hint or {}).get("fixe") and not guide.from_waypoint:   # zone à plan unique : sa sortie ne bouge pas
        layout = next((l for l in guide.plans if len(l.exits) == 1), None)
        if layout is not None:
            start = np.asarray(entrance if entrance is not None else path[0] if len(path) else (0.0, 0.0), float)
            here = np.asarray(path[-1] if len(path) else start, float)
            goal = start + (np.asarray(layout.exits[0], float) - layout.entrance) * (1.0 if hasattr(layout, "way") else 0.93)
            if np.linalg.norm(goal - here) > 75:
                cap = croquis.bearing(here, goal)
                seen = None if walls is None else issues.corridor(walls, here, cap)
                return (cap if seen is None else seen), False
    cap, stuck = maybe(guide, path, entrance, hint)
    if cap is None:
        return None, False
    start = np.asarray(entrance if entrance is not None else path[0] if len(path) else (0.0, 0.0), float)
    here = np.asarray(path[-1] if len(path) else start, float)
    votes, best = [], 0.0
    for layout in guide.layouts:
        ways = guide.known_ways.get(layout.name)
        if not ways or layout.name in guide.rejected:
            continue
        score, scale, base = guide.fits.get(layout.name, (0.0, 1.0 if hasattr(layout, "way") else 0.93, start))
        for way in ways:
            aim, off, _ = itineraire.ahead((way - layout.entrance) * scale + base, here)
            if np.linalg.norm(aim - here) <= 5:
                continue
            if off < itineraire.OFF:
                votes.append((croquis.bearing(here, aim), math.exp(VOTE * score) / len(ways)))
                best = max(best, score)
            if layout.name == guide.held and score >= CLOSE[0] and off < KEPT:
                best = 1.0
    if votes and best < WEAK:   # un plan mal reconnu ne te renvoie pas en arrière
        forward = onward(path, entrance)
        if forward is not None and gap(forward, cap) > 60:
            return None, False
    seen = cap if walls is None else issues.corridor(walls, here, cap)
    if best >= CLOSE[1]:   # un plan colle : un trait mal lu ne doit pas le faire taire
        return (cap if seen is None else seen), stuck
    side = side_of(hint)
    if not votes and side is not None and gap(side, cap) <= 45:   # aucun plan : le côté habituel des guides
        return seen, stuck
    agree = sum(w for c, w in votes if gap(c, cap) <= 45)
    if not votes or agree < AGREE * sum(w for _, w in votes):
        # un seul chemin : continuer dans ton sens est juste 2 fois sur 3 (The Ledge, The Climb)
        forward = onward(path, entrance) if one_path(hint) else None
        if forward is None or walls is None:
            return None, False
        return issues.corridor(walls, here, forward), False
    return seen, stuck
