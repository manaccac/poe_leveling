"""Quel personnage joue, et où il en est.

On ne change de personnage qu'en passant par l'écran de sélection (évènement « screen » du journal) : entre deux
passages c'est le même, à coup sûr. Après un passage on devine, et on corrige avec ce qui arrive ensuite :
  1. la ville où l'on arrive (celle où ce perso était) ;
  2. les zones faites (elles collent à l'avancement d'un perso et pas d'un autre) ;
  3. le niveau : traverser des zones bien au-dessus de lui sans monter d'un niveau, ce n'est pas lui ;
  4. son nom, dès une montée de niveau ou une mort : là c'est certain.
Quand on se trompait, les zones déjà lues sont retirées au mauvais perso et rejouées sur le bon.
"""
import copy

from route import AREAS, NEW_CHARACTER_AREA, area_act, is_town

KEPT = 20      # personnages mémorisés, les plus récents
OTHERS = 500   # noms des autres joueurs retenus : ce ne sont jamais les tiens
CHECKED = 3    # zones de campagne regardées pour confirmer un choix
REACH = 8      # changements de zone devant toi qui comptent comme « la suite »
OUTLEVELED, GAP = 4, 6   # zones d'au moins GAP niveaux au-dessus, sans montée : le perso choisi n'est pas le bon


def home(area):
    """Ville où le jeu te remet quand tu reviens sur ce perso, ou None (map, hideout)."""
    if is_town(area):
        return area
    return AREAS.get(area, {}).get("parent_town_area_id") if area_act(area) else None


def reached(profile):
    """Acte le plus avancé de ce personnage (1 pour un perso sans avancement)."""
    return max((uid[0] for uid in (profile["progress"] or {}).get("done", [])), default=1)


class Roster:
    def __init__(self, tracker, saved=None):
        self.tracker = tracker
        self.profiles = (saved or {}).get("profiles", [])
        self.active = (saved or {}).get("active")
        self.clock = max((p["seen"] for p in self.profiles), default=0)
        self.others = list((saved or {}).get("autres", []))
        self.guessed = None       # nom inconnu pris pour le tien, tant qu'un de tes noms connus ne le dément pas
        # segment : ce qui est arrivé depuis le dernier écran de sélection, tant que le perso n'est pas certain
        self.pending = False      # l'écran de sélection vient de passer : perso pas encore choisi
        self.named = bool((saved or {}).get("named"))
        self.areas, self.before = [], None
        self.above = set()        # zones trop hautes pour le perso choisi, sans montée de niveau
        self.doubt = bool((saved or {}).get("doubt"))
        if self.current:
            self.load()

    # --- profils -----------------------------------------------------------
    @property
    def current(self):
        if self.active is not None and self.active < len(self.profiles):
            return self.profiles[self.active]
        return None

    def new(self, **known):
        self.clock += 1
        profile = {"name": None, "cls": None, "level": None, "town": None, "area": None, "quest_points": {},
                   "progress": None, "approx": False, "seen": self.clock, **known}
        self.profiles.append(profile)
        if len(self.profiles) > KEPT:
            oldest = min(range(len(self.profiles) - 1), key=lambda i: self.profiles[i]["seen"])
            del self.profiles[oldest]
        return len(self.profiles) - 1

    def load(self):
        """Met le suivi à l'avancement du personnage actif."""
        self.tracker.reset()
        if self.current["progress"]:
            self.tracker.restore(self.current["progress"])

    def save(self):
        if self.current:
            self.current["progress"] = self.tracker.snapshot()

    def snapshot(self):
        self.save()
        return {"profiles": self.profiles, "active": self.active, "named": self.named, "doubt": self.doubt,
                "autres": self.others[-OTHERS:]}

    def select(self, index):
        self.save()
        self.active = index
        self.load()

    def take(self, index):
        """Attribue le segment en cours à ce personnage (et le retire à celui d'avant)."""
        if self.before is not None and self.current:
            self.save()
            if self.before["created"]:
                del self.profiles[self.active]
                index -= index > self.active
            else:
                self.profiles[self.active] = self.before["profile"]
            self.active = None
        created = index is None
        if created:
            index = self.new(approx=True)
        self.select(index)
        self.before = {"created": created, "profile": copy.deepcopy(self.current)}
        for area in self.areas:
            self.walk(area)

    def choose(self, index):
        """Choix à la main dans le menu : il est certain."""
        self.take(index)
        self.pending, self.named, self.doubt = False, True, False

    # --- évènements --------------------------------------------------------
    def feed(self, kind, value):
        if kind == "screen":
            self.save()
            self.pending, self.named, self.areas, self.before, self.guessed = True, False, [], None, None
        elif kind == "area":
            self.area(*value)
        elif kind == "joined":   # quelqu'un arrive dans ta zone : ce n'est pas toi
            if value not in self.others:
                self.others.append(value)
        elif kind == "level":
            name, cls, level = value
            if name not in self.others and self.identify(name, level):
                self.current.update(cls=cls, level=level)
                self.above = set()
        elif kind == "death":
            if value not in self.others and any(p["name"] == value for p in self.profiles):
                self.identify(value)
        elif kind == "passives_start" and self.current:
            self.current["quest_points"] = {}
        elif kind == "passive" and self.current:
            self.current["quest_points"][value[0]] = value[1]

    def area(self, area, area_level=None):
        if area == NEW_CHARACTER_AREA:
            self.save()
            blank = self.current and not self.current["name"] and self.current["area"] == NEW_CHARACTER_AREA
            if not blank:   # un perso tout neuf, sans aucun doute
                self.active = None
                self.select(self.new(level=1))
            self.pending, self.doubt, self.areas, self.before = False, False, [], None
            self.walk(area)
            return
        if self.current is None:
            self.pending = True
        if self.pending:
            self.pending = False
            index, self.doubt = self.guess(area)
            self.areas, self.before = [], None
            self.take(index)
            self.above = set()
        if self.before is not None:
            self.areas.append(area)
        self.walk(area)
        if not self.named and self.before is not None:
            self.check()
            self.check_level(area, area_level)

    def guess(self, area):
        """(personnage probable ou None pour un inconnu, y a-t-il un doute ?) à l'arrivée sur cette zone."""
        recent = sorted(range(len(self.profiles)), key=lambda i: -self.profiles[i]["seen"])
        town = home(area)
        matches = [i for i in recent if town and self.profiles[i]["town"] == town]
        if not matches and area_act(area) and not is_town(area):
            matches = [i for i in recent if self.fit(self.profiles[i], [area])]
        if not matches:
            return None, True
        # la même ville ne suffit pas : un perso de l'acte 6 repassé à l'acte 1 ne doit pas passer devant un perso de l'acte 1
        matches = [i for i in matches if reached(self.profiles[i]) == area_act(area)] or matches
        # celui que tu jouais d'abord : le plus souvent c'est une déconnexion pour rentrer en ville
        return (self.active if self.active in matches else matches[0]), len(matches) > 1

    def walk(self, area):
        """Fait avancer le personnage actif."""
        profile = self.current
        act = area_act(area)
        if profile["approx"]:   # avancement inconnu : on se place d'après la zone
            if "endgame" in area:
                self.tracker.skip_to(len(self.tracker.legs))
                profile["approx"] = False
            elif act and is_town(area):
                self.tracker.jump_to_act(act)
            elif act:
                self.tracker.jump_to_area(area)
                profile["approx"] = False
        else:
            self.leap(area, act)
        self.tracker.enter(area)
        profile["area"] = area
        profile["town"] = home(area) or profile["town"]
        self.clock += 1
        profile["seen"] = self.clock
        if area == NEW_CHARACTER_AREA:
            profile.update(level=1, quest_points={})

    def leap(self, area, act):
        """Plusieurs actes plus loin sans écran de sélection : c'est bien ce perso, le trajet le suit.

        (Le suivi seul ignorerait ces zones, les croyant venues d'un autre personnage.)"""
        legs = self.tracker.legs
        furthest = max(self.tracker.done | {self.tracker.current or 0})
        if not act or furthest >= len(legs) or act <= legs[furthest].act:
            return
        if "endgame" in area:
            self.tracker.skip_to(len(legs))
        elif next((i for i, leg in enumerate(legs) if leg.act == act), 0) - furthest > REACH:
            if is_town(area):
                self.tracker.jump_to_act(act)
            else:
                self.tracker.jump_to_area(area)

    def fit(self, profile, areas):
        """À quel point ces zones sont la suite de ce personnage."""
        self.tracker.reset()
        if profile["progress"]:
            self.tracker.restore(profile["progress"])
        legs, at = self.tracker.legs, self.tracker.current
        at = len(legs) - 1 if at is None else at
        ahead = {legs[i].target for i in self.tracker.pending() if at < i <= at + REACH} | {legs[at].target}
        score = 0
        for area in areas:
            if not area_act(area) or is_town(area):
                continue
            if area in ahead:
                score += 3     # la suite de ce perso
            elif area in self.tracker.visited:
                score += 2     # un retour sur ses pas
            elif area_act(area) == legs[at].act:
                score += 1
        if self.current:
            self.load()
        return score

    def check(self):
        """Les premières zones après un choix : un autre personnage les explique-t-il mieux ?"""
        zones = [a for a in dict.fromkeys(self.areas) if area_act(a) and not is_town(a)]
        if not zones or len(zones) > CHECKED:
            return
        mine = self.fit(self.before["profile"], zones)
        scores = [(self.fit(p, zones), p["seen"], i) for i, p in enumerate(self.profiles) if i != self.active]
        best = max(scores, default=(0, 0, None))
        if best[0] >= mine + 2:
            self.doubt = False
            self.take(best[2])
        elif not mine and len(zones) >= 2 and not self.before["created"]:
            self.doubt = True
            self.take(None)     # personne ne colle : un perso jamais vu
        elif mine >= 3 * len(zones) and len(zones) >= 2:
            self.doubt = False

    def check_level(self, area, area_level):
        level = self.current["level"]
        if level and area_level and area_act(area) and not is_town(area) and area_level >= level + GAP:
            self.above.add(area)
        if len(self.above) >= OUTLEVELED:
            self.above, self.doubt = set(), True
            self.take(None)

    def identify(self, name, level=None):
        """Le journal cite ce nom : bascule sur ce perso. Renvoie False si le nom n'est pas le tien."""
        profile = self.current
        if profile is None:
            return False
        if profile["name"] == name:
            self.named, self.doubt = name != self.guessed, False
            return True
        if self.named:
            return False   # perso déjà certain : c'est un autre joueur
        known = next((i for i, p in enumerate(self.profiles) if p["name"] == name), None)
        guessed = False
        if known is not None:
            self.take(known)
        elif not (profile["name"] is None and (level is None or profile["approx"] or profile["level"] in (None, level - 1))):
            self.take(None)
            guessed = True   # peut-être un joueur du groupe jamais croisé
        self.current["name"] = name
        self.guessed = name if guessed else None
        self.named, self.doubt = not guessed, False
        return True

    def catch_up(self, quests_done):
        """Perso inconnu : /passives dit quelles quêtes sont faites, on avance au moins jusque-là."""
        if not self.current or not self.current["approx"]:
            return
        done = [i for i, leg in enumerate(self.tracker.legs)
                if any(s.quest and quests_done(s.quest) for s in leg.actions)]
        if done and self.tracker.current is not None and max(done) > self.tracker.current:
            self.tracker.skip_to(max(done))
