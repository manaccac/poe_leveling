"""Note chaque plan d'une zone contre la map découverte (la décision est dans dynamique.py)."""
import threading
import time

import cv2
import numpy as np

import appris
import comparer
import croquis
import dynamique
import itineraire
import quetes
import votes

cv2.setNumThreads(2)   # ne pas prendre tous les cœurs au jeu


NEAR_DOOR = 100   # une porte vue à moins de ça de la sortie d'un plan est sans doute celle-là


class Guide:
    """Plans d'une instance de zone. Les positions sont en pixels de mosaïque (demi-échelle)."""

    def __init__(self, zone, before=None, from_waypoint=False, going_to=None):
        self.zone = zone
        self.from_waypoint = from_waypoint
        # chaque partie est calée sur son départ : porte d'entrée ou waypoint, jamais l'un pour l'autre
        self.own = appris.learned(zone, before, going_to, from_waypoint=from_waypoint)
        # vérifié pour les arrivées à pied, et au waypoint là où les deux départs se confondent
        self.vote = votes.Vote(self.own) if self.own and (not from_waypoint or zone in appris.MEME_DEPART) else None
        # même sens mais plusieurs layouts : le vote ne suit qu'une partie dont la map ressemble à la tienne
        # (Southern Forest : les vertes à côté suivaient des maps notées 0,32 à 0,38 ; les justes rejouées, 0,41 et plus)
        self.vote_min = 0.4 if zone in appris.MEME_DEPART else 0.0
        self.plans = croquis.layouts(zone, from_waypoint)        # plans d'internet : plusieurs secondes par comparaison
        # la quête veut une sortie précise : les plans ne visent qu'elle, ou rien du tout s'ils ne la montrent pas
        self.going_to, self.unsure = going_to, False   # `unsure` : je ne sais pas laquelle des sorties est la bonne
        icon = quetes.ICONS.get(zone, {}).get(going_to)
        if going_to:
            self.unsure = icon != "porte"
            for layout in self.plans:
                spots = layout.doors.get(icon, []) if icon else layout.exits if len(layout.exits) > 1 else []
                layout.exits = spots if len(spots) == 1 or not icon else []
        self.generation = None
        self.empty = {}         # plan -> images passées à sa sortie sans porte
        self.nothing = {}       # plan écarté -> endroit où il mettait sa sortie
        self.rejected = set()   # plans dont la sortie n'existait pas là où ils la mettaient
        self.busy = self.own_busy = False
        self.done = self.spent = 0.0
        self.exit_ways = {}     # plan -> ses chemins de l'entrée aux sorties
        self.quest = None       # étape de quête à faire avant la sortie, tant que tu n'y es pas passé
        self.quest_ways = {}    # plan -> chemin jusqu'à cet objectif
        self.chest = False      # détour par le coffre encore à faire
        self.aimed = None       # genre du dernier objectif demandé par `retarget`
        self.goals = {}         # plan -> position de l'objectif
        self.reset()
        threading.Thread(target=lambda: [self.ways(l) for l in self.layouts if l.exits], daemon=True).start()

    @property
    def known_ways(self):
        return self.quest_ways if self.quest else self.exit_ways

    def expects(self, door, entrance):
        """Un plan met-il la sortie près de cette porte (demi-échelle) ? None si aucun plan ne peut le dire."""
        told = None
        for layout in self.plans:
            if not layout.exits or len(layout.exits) > 2 or layout.name in self.rejected:
                continue
            _, scale, base = self.fits.get(layout.name, (0.0, 0.93, entrance))
            told = bool(told) or any(np.linalg.norm((np.array(e) - layout.entrance) * scale + base - door) < NEAR_DOOR
                                     for e in layout.exits)
        return told

    def retarget(self, wanted):
        """L'étape de quête a changé : oublie l'ancien objectif."""
        self.quest, self.chest, self.quest_ways, self.goals = None, False, {}, {}
        self.aimed = wanted and wanted[0]
        self.aim_at(wanted)

    def aim_at(self, wanted):
        """Vise d'abord l'objectif `wanted` (icône, étape) si tous les plans utilisables le montrent."""
        plans = [l for l in self.plans if l.exits]
        if not wanted or not plans or not all(wanted[0] in l.targets for l in plans):
            return
        for layout in plans:
            spot = layout.targets[wanted[0]]
            if wanted[0] != "waypoint" and any(np.hypot(spot[0] - e[0], spot[1] - e[1]) < 60 for e in layout.exits):
                return   # l'objectif est déjà la destination
            way = itineraire.through(layout.walls, layout.icons, layout.entrance, spot, crossing=0, route=layout.route)
            if way is None:
                return
            self.quest_ways[layout.name], self.goals[layout.name] = [way], np.array(spot, float)
        if wanted[0] == "coffre":   # facultatif : un détour, seulement quand la map est reconnue
            self.chest = True
        else:
            self.quest = wanted[1]

    def passed_goal(self, position):
        """À appeler à chaque image : l'objectif est fait quand tu y es passé, d'après le plan le mieux calé."""
        fits = [(self.fits[l.name], l) for l in self.plans if l.name in self.fits and l.name in self.goals]
        if (self.quest or self.chest) and fits:
            (score, scale, base), layout = max(fits, key=lambda f: f[0][0])
            goal = np.asarray(base) + (self.goals[layout.name] - layout.entrance) * scale
            # l'icône du coffre est posée à côté de sa pièce : on compte large
            if score > 0 and np.linalg.norm(goal - position) < dynamique.ARRIVED * (1.6 if self.chest else 1):
                self.quest, self.chest = None, False

    def ways(self, layout):
        """Chemins du plan jusqu'à ses sorties possibles, [] si on n'en est pas sûr."""
        if layout.name not in self.exit_ways:
            if hasattr(layout, "way"):
                ways = [layout.way]
            else:
                ways = [itineraire.through(layout.walls, layout.icons, layout.entrance, e, route=layout.route)
                        for e in layout.exits] if len(layout.exits) <= 2 else []
            self.exit_ways[layout.name] = [] if any(w is None for w in ways) else ways
        return self.exit_ways[layout.name]

    def reset(self):
        self.fits = {}          # nom du plan -> (note, échelle, position de l'entrée)
        self.along = {}         # ta partie -> (part de ton trajet dans son couloir, distance actuelle au couloir)
        self.walk = 0.0         # éloignement maximal du départ lors de la dernière comparaison
        self.held = None        # dernière map reconnue (flèche verte)
        self.leader, self.streak = None, 0   # plan d'internet en tête, et depuis combien de comparaisons
        self.rounds = 0         # comparaisons faites avec les plans d'internet
        self.own_name = None    # ta partie en tête à la dernière comparaison
        self.own_streak = 0     # comparaisons d'affilée où une de tes parties se détache
        if getattr(self, "vote", None):
            self.vote.reset()
        self.compared = self.own_compared = 0   # points du trajet lors des dernières comparaisons

    @property
    def layouts(self):
        return self.own + self.plans

    def snapshot(self, tracker):
        ys, xs = np.nonzero(tracker.canvas)
        if not len(xs) or not tracker.path:
            return None
        path = np.array(tracker.path) / 2
        if tracker.entrance is not None:  # la porte d'arrivée : point de calage, et ses murs comptent
            path = np.vstack([tracker.entrance / 2, path])
        low = np.maximum(0, np.minimum((xs.min(), ys.min()), path.min(axis=0)) - 10).astype(int)
        high = (np.maximum((xs.max(), ys.max()), path.max(axis=0)) + 10).astype(int)
        walls = (tracker.canvas[low[1]:high[1], low[0]:high[0]] > 0).copy()
        return walls, path - low, low, tracker.entrance is not None

    def compare_own(self, snapshot):
        walls, path, low, door = snapshot
        self.walk = float(np.linalg.norm(path - path[0], axis=1).max())
        # sans la porte d'entrée, le calage exact est impossible, sauf là où le jeu n'en montre pas : on cale sur ton départ
        zone = getattr(self, "zone", None)
        here = zone in appris.SANS_PORTE and (zone in appris.MEME_DEPART or not self.from_waypoint)
        if not door and not here:
            return
        seen = comparer.observe(walls, path[0], path, comparer.SEARCH_DOOR)
        fits, mine, rows = {}, itineraire.dense(path), []
        vote = getattr(self, "vote", None)   # boss.Memory n'en a pas
        for layout in self.own:
            score, scale, base = comparer.fit_own(seen, layout)
            fits[layout.name] = (score, scale, base + low)
            away = np.linalg.norm(mine[:, None] - (layout.walk + base)[None], axis=2).min(axis=1)
            self.along[layout.name] = (float(np.mean(away < dynamique.LANE)), float(away[-1]))
            if vote:
                rows.append(votes.mesurer(seen, layout, base, mine, away, score))
        self.fits = {**self.fits, **fits}
        now = dynamique.own_leader(self)
        self.own_streak = 0 if not now else self.own_streak + 1 if now == self.own_name else 1
        self.own_name = now
        if vote:
            vote.voter(rows, self.walk, now if self.own_streak >= dynamique.OWN_STREAK else None)

    def compare_plans(self, snapshot):
        walls, path, low, door = snapshot
        self.walk = float(np.linalg.norm(path - path[0], axis=1).max())
        seen = comparer.observe(walls, path[0], path, comparer.SEARCH_DOOR if door else comparer.SEARCH)
        fits = {}
        for layout in self.plans:
            old = self.fits.get(layout.name) if self.rounds % 4 else None   # recherche complète une fois sur quatre
            score, scale, base = comparer.fit(seen, layout, old and (old[1], old[2] - low))
            fits[layout.name] = (score, scale, base + low)
        self.fits = {**self.fits, **fits}
        self.rounds += 1
        now = dynamique.plan_leader(self)
        if now:   # chemin calculé ici, en arrière-plan
            self.ways(next(l for l in self.plans if l.name == now))
        self.streak = 0 if not now else self.streak + 1 if now == self.leader else 1
        self.leader = now

    def compare(self, snapshot):
        self.compare_own(snapshot)
        if self.own_streak < dynamique.OWN_STREAK:
            self.compare_plans(snapshot)

    def update(self, tracker):
        """Lance en arrière-plan les comparaisons utiles : tes parties souvent, les plans d'internet de temps en temps."""
        if tracker.generation != self.generation:  # map repartie de zéro : anciens calages faux
            self.generation = tracker.generation
            self.reset()
        points = len(tracker.path)
        own = self.own and not self.own_busy and points > self.own_compared
        plans = (self.plans and not self.busy and points > self.compared
                 and time.time() - self.done >= (0 if self.streak < 2 else 1.5)   # tant que rien n'est sûr : sans attendre
                 and self.own_streak < dynamique.OWN_STREAK)
        snapshot = self.snapshot(tracker) if own or plans else None
        if snapshot is None:
            return
        if own:
            self.own_busy, self.own_compared = True, points
            threading.Thread(target=self._run, args=(self.compare_own, snapshot, "own_busy"), daemon=True).start()
        if plans:
            self.busy, self.compared = True, points
            threading.Thread(target=self._run, args=(self.compare_plans, snapshot, "busy"), daemon=True).start()

    def _run(self, work, snapshot, flag):
        begin = time.time()
        try:
            work(snapshot)
        finally:
            if flag == "busy":
                self.done = time.time()
                self.spent = self.done - begin   # noté dans direction.log
            setattr(self, flag, False)
