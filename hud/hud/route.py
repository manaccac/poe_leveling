"""Lecture du trajet (format exile-leveling) et suivi de la progression."""
import re
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))   # i18n, partagé avec la flèche

import i18n  # noqa: E402
from i18n.rendu import AREAS, DATA, FRAGMENT, QUESTS, area_name, hint, npc_name, quest_npc, render  # noqa: E402

# Quêtes qui donnent un passif (vérifié avec la sortie de /passives du jeu). 24 au total.
PASSIVES = {q: 1 for q in (
    "a1q7 a1q6 a1q9 a2q5 a2q7 a3q11 a3q9 a4q6 a5q3 a5q7 a6q3 a6q6 a6q7 "
    "a7q1 a7q9 a7q6 a8q6 a8q4 a8q7 a9q5 a9q2 a10q6").split()}
PASSIVES["a10q3"] = 2

NEW_CHARACTER_AREA = "1_1_1"


def is_town(area_id):
    return AREAS.get(area_id, {}).get("is_town_area", False)


@dataclass
class Step:
    """Une ligne du trajet. Tout se décide d'après `source` et les champs ; `text` ne sert qu'à l'affichage."""
    uid: tuple            # (acte, numéro de ligne) : stable quand les options changent
    act: int
    source: str           # ligne du trajet, indépendante de la langue
    target: str = None    # zone dans laquelle cette étape t'emmène
    logout: bool = False
    quest: str = None     # quête à passif rendue ici
    points: int = 0
    hint_sources: list = field(default_factory=list)
    offers: list = field(default_factory=list)  # (quête, offre) rendues ici
    recipes: list = field(default_factory=list)  # recettes d'établi prises ici
    required: bool = False  # objectif qu'on ne doit pas sauter
    crafting: bool = False
    quicksilver: bool = False

    @property
    def waypoint(self):
        """On y va par le waypoint."""
        return self.source.startswith("{waypoint|")

    @property
    def on_foot(self):
        return self.source.startswith("➞")

    @property
    def portal(self):
        return "{portal|" in self.source

    @property
    def hand_in(self):
        return self.source.startswith("Hand in ")

    @property
    def npcs(self):
        """PNJ (noms anglais) des quêtes citées, dans l'ordre."""
        quests = [body.split("|")[1:] for body in FRAGMENT.findall(self.source) if body.startswith("quest|")]
        return [npc for npc in map(quest_npc, quests) if npc]

    @property
    def npc(self):
        return npc_name(self.npcs[-1]) if self.npcs else None

    @property
    def recipe_names(self):
        return ", ".join(i18n.game("recipes", name) for name in self.recipes)

    def render(self, source=None, **how):
        """Texte affiché ; `source` : une variante de la ligne (mode compact)."""
        text = render(self.source if source is None else source, **how)
        if self.crafting:
            text = i18n.t("avec_recettes", texte=text, recettes=self.recipe_names)
        if self.quicksilver:
            text += i18n.t("suffixe_quicksilver")
        return text

    @property
    def text(self):
        return self.render()

    @property
    def hints(self):
        return [render(hint(raw)) for raw in self.hint_sources]


# Mode rush : on ne garde que ce qui fait avancer. Acte 1 vérifié sur une vraie partie ; pour les actes 2 à 10,
# seuls les détours qui ne donnent qu'une récompense (passif, gemme, lab) sont retirés.
# (première ligne, dernière ligne) comprises ; "a\nb" : la coupe commence à a seulement si b suit
RUSH_CUTS = (
    # acte 2 : Chamber of Sins, Fellshrine et Crypt
    ("➞ {enter|1_2_6_1}", "Kill {kill|Fidelitas"), ("Hand in {quest|a2q6}", "Hand in {quest|a2q5}"),
    ("{waypoint|1_1_town}\nHand in {quest|a1q9}", "Hand in {quest|a1q9}"),
    # acte 3 : Catacombs, Library
    ("➞ {enter|1_3_6}", "{waypoint|1_3_5}"), ("➞ {enter|1_3_17_1}", "{waypoint|1_3_15}"),
    # acte 4 : Deshret et le lab
    ("{waypoint|1_4_town}\nHand in {quest|a4q6}", "{waypoint|1_4_3_3}"),
    # acte 5 : The Reliquary
    ("➞ {enter|1_5_7}", "{waypoint|1_5_3b}"),
    # acte 6 : Twilight Strand, Abberath, The Wetlands
    ("➞ {enter|2_6_1}", "Hand in {quest|a6q4}"), ("➞ {arena|Valley of the Fire Drinker}", "{waypoint|2_6_8}"),
    ("➞ {enter|2_6_11}", "{waypoint|2_6_10}"),
    # acte 8 : Bath House et High Gardens
    ("{waypoint|2_8_6}\n➞ {enter|2_8_5}", "Hand in {quest|a8q4}"),
    # acte 9 : The Oasis, Garukhan
    ("{waypoint|2_9_3}", "Hand in {quest|a9q5|a9q5}"), ("➞ {arena|Shrine of the Winds}", "{waypoint|2_9_8}"),
    # acte 10 : trial de The Ossuary, Vilenta, lab
    ("➞ {enter|2_10_9}", "{logout}"), ("{waypoint|2_10_7}\nFind and kill {kill|Vilenta}", "Get {crafting|3_Labyrinth_boss_3}"),
)
RUSH_ACT1 = (("➞ {enter|1_1_4_1}", "➞ {enter|1_1_5}"),          # (entrée gardée, entrée suivante gardée)
             ("➞ {enter|1_1_7_1}", "➞ {enter|1_1_7_2}"),
             ("➞ {arena|The Warden's Quarters}", "{waypoint|1_1_8}"),
             ("➞ {enter|1_1_11_1}", "➞ {enter|1_1_11_2}"))
RUSH_DROP = ("Chemist's Strongbox", "{kill|Captain Fairgraves}", "{trial}", "{ascend", "{crafting", "Labyrinth_Airlock",
             "Platinum Bust", "{quest|a3q11}", "{kill|General Gravicius}", "{quest|a3q8}", "Free {quest_text|Deshret}",
             "{quest_text|Miasmeter}", "{quest|a5q3}", "{quest_text|Silver Locket}", "{quest|a7q5}",
             "{quest_text|Kishara's Star}", "{kill|Gruthkul", "{quest|a7q1}", "{quest|a7q9}", "{quest|a7q6}",
             "{quest_text|Ankh of Eternity}", "{arena|Resurrection Site}", "{kill|Tolman}", "{kill|Gemling Legionnaires}",
             "{quest|a8q6}", "{quest|a8q7}", "{quest_text|The Storm Blade}", "{quest|a9q3}", "{quest|a9q5|a9q5_offer}")


def rush_route(steps):
    out, until, cut = [], None, None
    for i, step in enumerate(steps):
        if cut:
            cut = None if step.source.startswith(cut) else cut
            continue
        if until and step.source.startswith(until[1]):
            if until[1] == "{waypoint|1_1_8}":
                step = replace(step, source="➞ {enter|1_1_8}")
            until = None
        elif until:
            continue
        pair = step.source + "\n" + (steps[i + 1].source if i + 1 < len(steps) else "")
        last = next((end for start, end in RUSH_CUTS if pair.startswith(start)), None)
        if last:
            cut = None if step.source.startswith(last) else last
            continue
        if not any(word in step.source for word in RUSH_DROP):
            out.append(step)
        until = next((c for c in RUSH_ACT1 if step.source.startswith(c[0])), until)
    return out


def load_route(league_start=True, library=True, bandit="Kill", rush=False):
    library = library and not rush
    defines = {f"BANDIT_{bandit.upper()}"}
    if league_start:
        defines.add("LEAGUE_START")
    if library:
        defines.add("LIBRARY")

    steps = []
    zone = None
    for act in range(1, 11):
        stack = []
        lines = (DATA / f"act-{act}.txt").read_text(encoding="utf-8").splitlines()
        for number, raw in enumerate(lines):
            line = raw.strip()
            if line.startswith("#ifdef ") or line.startswith("#ifndef "):
                directive, name = line.split()
                stack.append((name in defines) == (directive == "#ifdef"))
            elif line == "#endif":
                stack.pop()
            elif not line or not all(stack) or line.startswith("#section"):
                continue
            elif line.startswith("#sub "):
                if steps:
                    steps[-1].hint_sources.append(line[5:].strip())
            else:
                line = re.sub(r"\s+#.*$", "", line)
                step = Step((act, number), act, line)
                for body in FRAGMENT.findall(line):
                    kind, *args = body.split("|")
                    if kind in ("kill", "quest_text", "quest", "trial", "ascend"):
                        step.required = True
                    if kind in ("enter", "waypoint") and args:
                        step.target = args[0]
                        zone = args[0]
                    elif kind == "crafting":
                        step.recipes = AREAS.get(args[0] if args else zone, {}).get("crafting_recipes", [])
                        step.crafting = True
                    elif kind == "logout":
                        step.logout = True
                    elif kind == "quest":
                        step.offers.append((args[0], args[1] if len(args) > 1 else args[0]))
                        if args[0] in PASSIVES and (len(args) == 1 or args[1] == args[0]):
                            step.quest, step.points = args[0], PASSIVES[args[0]]
                steps.append(step)
    if rush:
        steps = rush_route(steps)
    add_second_rewards(steps)
    for step in steps:
        if ("a1q5", "a1q5") in step.offers:
            step.quicksilver = True
    return steps


def add_second_rewards(steps):
    """Certaines quêtes ont une deuxième offre (ex. a1q4b) rendue en même temps que la première."""
    named = {offer for step in steps for _, offer in step.offers}
    for step in steps:
        for quest, offer in list(step.offers):
            if quest == offer:
                step.offers += [(quest, extra) for extra in QUESTS.get(quest, {}).get("reward_offers", {})
                                if extra not in named and not extra.endswith("_tencent")]


def walk(start, goal):
    """Noms des zones à traverser à pied de start à goal (chemin le plus court)."""
    if start not in AREAS or goal not in AREAS or start == goal:
        return []
    queue, seen = [[start]], {start}
    while queue:
        path = queue.pop(0)
        for area_id, area in AREAS.items():
            if area_id not in seen and (area_id in AREAS[path[-1]]["connection_ids"]
                                        or path[-1] in area["connection_ids"]):
                if area_id == goal:
                    return [area_name(a) for a in path[1:] + [goal]]
                seen.add(area_id)
                queue.append(path + [area_id])
    return []


def area_act(area_id):
    match = re.match(r"[12]_(\d+)_", area_id)
    return min(int(match[1]), 10) if match else None


@dataclass
class Leg:
    """Un changement de zone et tout ce qu'il y a à faire une fois arrivé."""
    target: str           # None pour la toute première zone
    act: int
    travel: Step = None
    actions: list = field(default_factory=list)
    indexes: list = field(default_factory=list)

    @property
    def required(self):
        return any(s.required for s in self.actions + ([self.travel] if self.travel else []))

    @property
    def uid(self):
        return (self.travel or self.actions[0]).uid


class Tracker:
    """Suit les zones faites une par une : un autre ordre ne fait jamais disparaître un objectif."""
    WINDOW = 12  # zones restantes dans lesquelles on cherche celle où tu viens d'entrer

    def __init__(self, steps):
        self.steps = steps
        self.legs = []
        for index, step in enumerate(steps):
            if step.target:
                self.legs.append(Leg(step.target, step.act, travel=step))
            else:
                if not self.legs:
                    self.legs.append(Leg(NEW_CHARACTER_AREA, step.act))
                self.legs[-1].actions.append(step)
            self.legs[-1].indexes.append(index)
        self.reset()

    def reset(self):
        self.done = set()     # zones terminées
        self.current = 0      # zone où tu es sur le trajet
        self.previous = None  # dernière zone visitée hors ville, pour se recaler
        self.visited = set()  # zones où ce perso est passé : seules elles peuvent avoir leur waypoint

    def pending(self):
        return [i for i in range(len(self.legs)) if i not in self.done and i != self.current]

    def arrive(self, index):
        if self.current is not None:
            self.done.add(self.current)
        self.current = index
        # Les simples passages déjà dépassés sont soldés, jusqu'au premier objectif pas encore fait.
        for i in range(index):
            if i not in self.done:
                if self.legs[i].required:
                    break
                self.done.add(i)

    def skip_to(self, index):
        self.done = set(range(index))
        self.current = index if index < len(self.legs) else None

    def enter(self, area_id):
        """Met à jour d'après la zone où tu entres. Renvoie True si quelque chose a changé."""
        if area_id == NEW_CHARACTER_AREA:
            self.reset()
            return True
        # Le journal ne dit pas quel perso joue : l'acte suivant ne compte qu'une fois arrivé au bout
        # de l'acte en cours. Sinon la zone vient d'un autre personnage.
        furthest = max(self.done | {self.current or 0})
        act = area_act(area_id)
        if act and act > self.legs[furthest].act:
            start = next((i for i, leg in enumerate(self.legs) if leg.act == act), 0)
            if start - furthest > 8:
                return False
        self.visited.add(area_id)
        previous = self.previous
        if not is_town(area_id):
            self.previous = area_id
        # Un acte d'avant, rejoué. Ses deux premières zones (The Coast, The Mud Flats…) suffisent : on le recommence par là.
        # Plus loin dans l'acte, il en faut deux qui se suivent, pour qu'un simple détour ne recule rien.
        if act and self.current is not None and act < self.legs[self.current].act and not is_town(area_id):
            zones = [(i, leg.target) for i, leg in enumerate(self.legs) if leg.act == act and not is_town(leg.target)
                     and leg.target != NEW_CHARACTER_AREA]
            replay = next((i for i, target in zones[:2] if target == area_id), None)
            if replay is None and previous and area_act(previous) == act:
                replay = next((i for (_, before), (i, target) in zip(zones, zones[1:])
                               if before == previous and target == area_id), None)
            if replay is not None:
                self.skip_to(replay)
                return True
        # Passer du boss d'un acte à la première zone du suivant : cet acte commence vraiment maintenant.
        # Tout ce qui y était coché venait d'un autre personnage.
        first = next((i for i, leg in enumerate(self.legs) if leg.target == area_id), 0)
        if (first and not is_town(area_id) and self.legs[first - 1].act < self.legs[first].act
                and previous == next((self.legs[i].target for i in range(first - 1, -1, -1)
                                      if not is_town(self.legs[i].target)), None)):
            # Les objectifs en retard des actes précédents restent en attente.
            self.done = {i for i in self.done if i < first}
            if self.current is not None and self.current < first:
                self.done.add(self.current)
            self.current = None
            self.arrive(first)
            return True
        if self.current is not None and self.legs[self.current].target == area_id:
            # Deux étapes de suite vers la même zone : seulement après un passage en ville demandé.
            following = self.current + 1
            if (following < len(self.legs) and self.legs[following].target == area_id
                    and any(s.logout or s.offers or s.portal for s in self.legs[self.current].actions)):
                self.arrive(following)
                return True
            return False
        before = (self.current, len(self.done))
        if act and not is_town(area_id):  # deux actes en arrière : on n'y retournera pas
            self.done.update(i for i, leg in enumerate(self.legs) if leg.act < act - 1 and i != self.current
                             and leg.target != "Labyrinth_Airlock")  # le Lab se fait souvent plus tard
        pending = self.pending()
        # On compte à partir de l'étape la plus avancée : les objectifs en retard ne bouchent pas la vue.
        furthest = max(self.done | {self.current or 0})
        reach = furthest + (3 if is_town(area_id) else self.WINDOW)  # en ville pour vendre : peu de marge
        matches = [i for i in pending if i <= reach and self.legs[i].target == area_id]
        if matches:
            # La prochaine occurrence devant toi, sinon la plus récente laissée en retard.
            ahead = [i for i in matches if i > (self.current or 0)]
            self.arrive(ahead[0] if ahead else matches[-1])
            return True
        # Décroché : deux zones d'affilée plus loin dans le trajet suffisent à se recaler.
        if previous and previous != area_id and not is_town(area_id):
            for rank, index in enumerate(pending):
                if (self.legs[index].target == area_id
                        and any(self.legs[i].target == previous for i in pending[max(0, rank - 3):rank])):
                    self.arrive(index)
                    return True
        return (self.current, len(self.done)) != before

    def move(self, delta):
        """Flèches : passer à l'étape suivante ou revenir à la précédente."""
        here = self.current if self.current is not None else len(self.legs) - 1
        self.skip_to(max(0, min(len(self.legs), here + delta)))

    def jump_to_act(self, act):
        self.skip_to(next((i for i, leg in enumerate(self.legs) if leg.act == act), 0))

    def jump_to_area(self, area_id):
        index = next((i for i, leg in enumerate(self.legs) if leg.target == area_id), None)
        if index is not None:
            self.skip_to(index)

    def snapshot(self):
        return {"rev": 2, "done": [self.legs[i].uid for i in sorted(self.done)],
                "current": None if self.current is None else self.legs[self.current].uid,
                "visited": sorted(self.visited)}

    def restore(self, snapshot):
        """Les uid restent valables quand les options du trajet changent."""
        def moved(uid):
            """Progression d'avant le déplacement d'Alira au 1er passage (lignes 41-58 de l'acte 2 : +8)."""
            act, line = uid
            old = not snapshot.get("rev") and act == 2 and 40 <= line <= 57
            return (act, line + 8 if old else line)

        done = {moved(u) for u in snapshot["done"]}
        current = moved(snapshot["current"]) if snapshot["current"] else None
        self.visited = set(snapshot.get("visited", []))
        self.done = {i for i, leg in enumerate(self.legs) if leg.uid in done}
        self.current = next((i for i, leg in enumerate(self.legs) if current and leg.uid >= current), None)

    def is_done(self, index):
        """Vrai si l'étape d'indice donné est derrière toi."""
        return any(index in self.legs[i].indexes for i in self.done)

    def done_steps(self):
        return [self.steps[i] for leg in sorted(self.done) for i in self.legs[leg].indexes]

    def here_and_next(self):
        """(actions à faire ici, étape qui change de zone, changement de zone d'après)."""
        here = self.legs[self.current].actions if self.current is not None else []
        ahead = [self.legs[i].travel for i in self.pending() if self.legs[i].travel]
        return here, ahead[0] if ahead else None, ahead[1] if len(ahead) > 1 else None

    def waypoint_needed(self, area_id, after=-1):
        """Vrai si le trajet te fait revenir plus tard dans cette zone par son waypoint."""
        return any(self.legs[i].target == area_id and self.legs[i].travel
                   and self.legs[i].travel.waypoint
                   for i in self.pending() if i > after)

    def upcoming(self, count):
        """Les prochains changements de zone, avec leur indice."""
        return [(i, self.legs[i]) for i in self.pending() if self.legs[i].travel][:count]

    def next_move(self, area_id, from_here=False):
        """(zone du waypoint à prendre d'abord ou None, indice, étape suivante).

        `from_here` (pour la flèche) : dans une zone du trajet, ce qui vient après elle ; les objectifs laissés en retard
        restent au pense-bête. Dans une zone hors du trajet (ou retirée par le mode rush) : None, rien à en dire."""
        upcoming = self.upcoming(len(self.legs))
        if from_here and not is_town(area_id):
            if self.current is None or self.legs[self.current].target != area_id:
                return None
            upcoming = [(i, leg) for i, leg in upcoming if i > self.current]
        if not upcoming:
            return None
        index, leg = upcoming[0]
        # Un waypoint sans rien à y faire : on l'annonce avec la zone où il mène, sur la même ligne.
        if (leg.travel.waypoint and not leg.actions and not is_town(leg.target)
                and len(upcoming) > 1):
            # Jamais passé dans cette zone : pas de waypoint possible, on donnera le chemin à pied.
            return (leg.target if leg.target in self.visited else None, *upcoming[1])
        return self.waypoint_first(area_id, index), index, leg

    def far(self, area_id, index):
        """Vrai si tu es en ville et que l'étape suivante n'est pas juste à côté."""
        leg = self.legs[index]
        if not index or area_id not in AREAS or not leg.travel.on_foot or not is_town(area_id):
            return False
        before = self.legs[index - 1]
        return not (area_id == before.target or leg.target in AREAS[area_id]["connection_ids"]
                    or area_id in AREAS[leg.target]["connection_ids"]
                    or any(s.portal for s in before.actions))

    def waypoint_first(self, area_id, index):
        """Zone du waypoint à prendre quand l'étape suivante n'est pas accessible à pied d'ici."""
        if not self.far(area_id, index):
            return None
        for previous in reversed(self.legs[:index]):
            if (previous.target in self.visited and AREAS.get(previous.target, {}).get("has_waypoint")
                    and not is_town(previous.target)):
                return previous.target
        return None

    def waypoint_back(self, area_id, index):
        """Passage spécial (porte, bateau, levier) loin de la ville : revenir d'abord par le waypoint le plus proche."""
        leg = self.legs[index]
        if (leg.travel.on_foot or area_id not in AREAS or leg.target in AREAS[area_id]["connection_ids"]
                or area_id in AREAS.get(leg.target, {}).get("connection_ids", [])):
            return None
        return next((previous.target for previous in reversed(self.legs[:index])
                     if previous.target in self.visited and not is_town(previous.target)
                     and AREAS.get(previous.target, {}).get("has_waypoint")), None)

    def town_plan(self, area_id):
        """En ville : les PNJ à voir d'abord, puis la prochaine destination hors de cette ville."""
        here = []
        if self.current is not None:
            leg = self.legs[self.current]
            here = leg.actions
            if leg.target != area_id:   # rentré par portail ou déconnexion : le reste se fait ici
                cut = [i for i, s in enumerate(here) if s.logout or s.source == "{portal|use}"]
                here = here[cut[-1] + 1:] if cut else []
        upcoming = self.upcoming(len(self.legs))
        while upcoming and upcoming[0][1].target == area_id:
            here = here + upcoming.pop(0)[1].actions
        people, books = [], []
        for step in here:
            talk = re.match(r"Talk to \{generic\|([^{}]+)\}", step.source)
            people += step.npcs if step.hand_in else [talk[1]] if talk else []
            books += [npc for npc in step.npcs for _ in range(step.points)] if step.quest else []
        plan = {"zone": area_id, "pnj": list(dict.fromkeys(people)), "livres": books, "mode": None, "vers": None,
                "puis": None}
        if not upcoming:
            return plan
        index, leg = upcoming[0]
        sail = re.match(r"Talk to \{generic\|([^{}]+)\}", leg.travel.source)   # départ par un PNJ de la ville
        if sail and sail[1] not in plan["pnj"]:
            plan["pnj"].append(sail[1])
        if leg.travel.waypoint:
            plan.update(mode="waypoint", vers=leg.target)
            # un waypoint sans rien à y faire : on annonce aussi la zone où il mène
            if not leg.actions and not is_town(leg.target) and len(upcoming) > 1 and upcoming[1][1].travel.on_foot:
                plan["puis"] = upcoming[1][1].target
        elif via := self.waypoint_first(area_id, index) or (not sail and self.waypoint_back(area_id, index)):
            plan.update(mode="waypoint", vers=via, puis=leg.target if leg.target != via else None)
        else:
            plan.update(mode="sortie", vers=leg.target)
        return plan

    def points_done(self):
        return sum(s.points for s in self.done_steps())
