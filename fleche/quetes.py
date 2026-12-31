"""Étapes de quête de chaque zone, dans l'ordre du trajet exile-leveling (HeartofPhos, licence MIT).

`python quetes.py <dossier du HUD>` écrit quetes.json ; `Quest` suit où tu en es d'après les zones où tu entres.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.append(str(ROOT.parent))   # i18n, partagé avec le HUD

import i18n  # noqa: E402
from i18n import rendu  # noqa: E402

AREAS = json.loads((ROOT / "areas.json").read_text(encoding="utf-8"))
LONG = 62   # caractères qui tiennent sur la ligne


def touch(one, other):
    """Vrai si on passe d'une zone à l'autre à pied."""
    return any(b in AREAS.get(a, {}).get("connection_ids", []) for a, b in ((one, other), (other, one)))


def act_of(area):
    found = re.match(r"[12]_(\d+)_", area)
    return int(found[1]) if found else None


RUSH_KILLS = {"Hailrake", "The Dweller of the Deep", "Captain Fairgraves", "General Gravicius", "Abberath",
              "Ryslatha", "Gruthkul", "Gemling Legionnaires",
              "Yugul", "Shakari", "Garukhan",
              "Vilenta"}   # facultatifs (voir hud/route.py)


class Quest:
    def __init__(self):
        self.legs = json.loads((ROOT / "quetes.json").read_text(encoding="utf-8"))
        try:   # l'étape survit à une relance de l'overlay
            self.at = json.loads(STATE.read_text(encoding="utf-8"))["etape"]
        except (OSError, ValueError, KeyError):
            self.at = None
        self.exits = {}   # zone -> toutes les zones où le trajet sort à pied depuis elle
        for i, leg in enumerate(self.legs):
            if to_town(leg):   # où aller une fois en ville
                then = next((other["zone"] for other in self.legs[i + 1:] if "town" not in other["zone"]), None)
                leg["puis"] = None if then in (None, "Labyrinth_Airlock") else then
            if self.next(i):
                self.exits.setdefault(leg["zone"], set()).add(self.next(i))

    def next(self, i):
        """Zone où l'étape `i` sort à pied, ou None (waypoint, retour en ville)."""
        on_foot = self.legs[i]["mode"] == "sortie" and i + 1 < len(self.legs)
        return self.legs[i + 1]["zone"] if on_foot else None

    def books(self, town):
        """« parle à Bestel : livre (+1 passif) » en arrivant dans cette ville, ou None."""
        if self.at is None:
            return None
        legs = [self.legs[self.at]] if to_town(self.legs[self.at]) else []
        legs += [leg for leg in self.legs[self.at + 1:self.at + 2] if leg["zone"] == town]
        return books_line([name for leg in legs for name in leg.get("livres", [])])

    def town(self, zone):
        """Ce que le HUD dit de faire dans cette ville (il sait quel perso tu joues), ou None."""
        try:
            plan = json.loads(HUD.read_text(encoding="utf-8"))["ville"]
            return plan if plan["zone"] == zone else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def going(self, zone):
        """Sortie voulue par la quête si la zone en a plusieurs, sinon None. À appeler après `enter`."""
        if self.at is None or self.legs[self.at]["zone"] != zone or len(self.exits.get(zone, ())) < 2:
            return None
        return self.next(self.at)

    def follow(self, zone):
        """Étape d'après le HUD (la référence : il se corrige avec ses flèches), ou None s'il n'a rien pour ici.

        Sauf quand l'étape en cours a un boss et que celle du HUD n'en a pas : il a sans doute décroché, on garde le boss."""
        before = self.at
        leg = self._follow(zone)
        try:
            rush = bool(json.loads(HUD.read_text(encoding="utf-8")).get("rush"))
        except (OSError, ValueError, AttributeError):
            rush = False
        skip = RUSH_KILLS | {"Everything"} if rush else {"Everything"}   # en rush, les boss facultatifs ne comptent pas
        kills = lambda step: [s for s in step["faire"] if s["type"] == "tue" and s["nom"] not in skip]
        if leg and before is not None and self.legs[before]["zone"] == zone and kills(self.legs[before]) and not kills(leg):
            self.at = before
            if rush:   # le boss reste à tuer, mais la suite est celle du HUD (à pied, sans retour en ville)
                return {"zone": zone, "faire": kills(self.legs[before]), "mode": leg["mode"], "vers": leg.get("vers")}
            return None
        return leg

    def _follow(self, zone):
        try:
            state = json.loads(HUD.read_text(encoding="utf-8"))
            suite = state["suite"]
            mode, then = suite["mode"], suite["vers"]
            if suite["zone"] != zone:
                return None
        except (OSError, ValueError, KeyError, TypeError):
            return None
        target = suite.get("cible")
        if target and self.ahead(zone, target):   # le HUD est resté sur un autre passage du jeu : il n'aide pas ici
            return None
        visited = set((state.get("progress_v3") or {}).get("visited") or [])
        for i, leg in enumerate(self.legs):
            if leg["zone"] == zone and leg["mode"] == mode and name_of(leg["vers"]) == name_of(then) and mode != "waypoint":
                self.at = i
                return leg
        if mode == "waypoint":
            return self.by_waypoint(zone, then, visited)
        if target and not touch(zone, target):   # le HUD dit « sors vers », mais aucune porte n'y mène
            for i, leg in enumerate(self.legs[:-1]):
                if leg["zone"] == zone and to_town(leg) and self.legs[i + 1]["zone"] == target:
                    self.at = i
                    return leg
            self.at = None
            return {"zone": zone, "faire": [], "mode": "ville", "vers": None, "puis": target}
        self.at = None
        return {"zone": zone, "faire": [], "mode": mode, "vers": then}

    def ahead(self, zone, target):
        """Vrai si le HUD vise un acte plus loin alors que le trajet n'y passe pas depuis cette zone :
        il est resté sur une ancienne progression (acte 1 rejoué, HUD à l'acte 2)."""
        here, there = act_of(zone), act_of(target)
        if not here or not there or there <= here or zone.endswith("town") or target.endswith("town") or touch(zone, target):
            return False
        return not any(act_of(later["zone"]) == there for i, leg in enumerate(self.legs) if leg["zone"] == zone
                       for later in self.legs[i + 1:i + 4])

    def by_waypoint(self, zone, then, visited):
        """Étape quand la suite se rejoint par waypoint. Le HUD ne dit que la suite : garde ce qui reste à faire ici."""
        goes = lambda i: i < len(self.legs) and name_of(self.legs[i]["zone"]) == name_of(then)
        here = next((i for i, leg in enumerate(self.legs) if leg["zone"] == zone and goes(i + 1)), None)
        target = next((i for i in range(len(self.legs)) if goes(i) and (here is None or i > here)), None)
        first = None if target is None else self.first_new(target, visited)
        if first is not None:   # jamais allé là-bas : son waypoint n'est pas ouvert, il faut y aller à pied
            if self.legs[first - 1]["zone"] == zone:
                self.at = first - 1
                return self.legs[self.at]
            then = self.legs[first]["zone"]
        self.at = here
        if here is None and AREAS.get(zone, {}).get("has_waypoint") is False:
            return {"zone": zone, "faire": [], "mode": "ville", "vers": None, "puis": then}
        if here is None:
            return {"zone": zone, "faire": [], "mode": "waypoint", "vers": then}
        leg = self.legs[here]
        return {**leg, "puis": then} if to_town(leg) else {**leg, "mode": "waypoint", "vers": then}

    def first_new(self, target, visited):
        """Rang de la première zone jamais vue sur le chemin à pied vers l'étape `target`, ou None si elle est déjà ouverte."""
        zone = self.legs[target]["zone"]
        if not visited or zone in visited or "town" in zone:
            return None
        for i in range(target, 0, -1):   # dernière fois que le trajet y entre à pied
            if self.legs[i]["zone"] == zone and self.next(i - 1) == zone:
                while i > 1 and self.legs[i - 1]["zone"] not in visited and self.next(i - 2) == self.legs[i - 1]["zone"]:
                    i -= 1
                return i
        return None

    def enter(self, zone, before):
        """Étape du trajet qui correspond à cette zone, ou None."""
        leg = self._enter(zone, before)
        if leg:
            STATE.write_text(json.dumps({"etape": self.at}), encoding="utf-8")
        return leg

    def _enter(self, zone, before):
        if zone.endswith("town"):   # la ville ne fait pas avancer le trajet
            return None
        same = [i for i, leg in enumerate(self.legs) if leg["zone"] == zone]
        if not same:
            return None
        came = [i for i in same if i and self.legs[i - 1]["zone"] == before]
        if self.at in same and not came:   # retour dans la même zone (portail) : même étape
            return self.legs[self.at]
        pool = came or same
        last = -1 if self.at is None else self.at
        self.at = next((i for i in pool if i > last), pool[0])   # sinon un autre personnage : on reprend au début
        return self.legs[self.at]


def books_line(books):
    """« parle à Bestel : un livre (+1 passif) », ou None."""
    if not books:
        return None
    who = i18n.t("et_a").join(dict.fromkeys(map(rendu.npc_name, books)))
    return i18n.tn("parle_livres", len(books), qui=who)


STATE = ROOT / "quete_etat.json"
HUD = ROOT.parent / "hud" / "state.json"
# zones à plusieurs sorties : quelle icône du plan mène à quelle zone (vérifié à l'œil sur les plans)
ICONS = {
    "1_1_2": {"1_1_3": "porte", "1_1_2a": "porte+quête"},
    "1_1_4_1": {"1_1_5": "porte", "1_1_4_0": "porte+crâne"},
    "1_2_3": {"1_2_6_1": "1", "1_2_15": "2", "1_2_4": "3"},   # vérifié avec la carte du monde du jeu
    "1_2_7": {"1_2_9": "1", "1_2_12": "2"},
    "1_3_2": {"1_3_3_1": "1", "1_3_10_1": "2"},
    "1_3_13": {"1_3_15": "porte"},
    "1_3_15": {"1_3_17_1": "porte+quête", "1_3_18_1": "porte"},
    "1_5_3b": {"1_5_8": "porte"},
    "2_6_10": {"2_6_11": "porte+crâne", "2_6_12": "porte"},
    "2_7_2": {"2_7_3": "porte", "2_7_5_1": "porte+quête"},
    "2_7_8": {"2_7_10": "porte"},
    "2_9_3": {"2_9_5": "porte", "2_9_4": "porte+crâne"},
    "2_9_5": {"2_9_6": "porte+crâne", "2_9_7": "porte"},
}


def name_of(zone):
    """Nom anglais : deux zones de même nom (actes 1 et 6) comptent comme la même suite."""
    return AREAS.get(zone, {}).get("name", zone)


def wanted(leg):
    """(icône à chercher sur le plan, étape) pour le premier objectif de la zone, ou None."""
    for step in (leg or {}).get("faire", []):
        source = step.get("source", "")
        if step["type"] == "tue" and step["nom"] != "Everything":
            return "crâne", step
        if step["type"] == "etendard" or source.startswith(("Find and take ", "Take ", "Get ")) and "{waypoint" not in source:
            return "quête", step
        if "Strongbox" in source:
            return "coffre", step
    return None


def to_waypoint(leg):
    """Vrai si l'étape finit au waypoint de la zone, et non à une sortie."""
    return bool(leg) and leg["mode"] == "waypoint"


def to_town(leg):
    """Vrai si l'étape finit par un portail ou une déconnexion."""
    return bool(leg) and leg["mode"] == "ville"


def key(leg):
    """Ce que dit l'étape, sans la langue : sert à voir qu'elle a changé."""
    if not leg:
        return None
    return json.dumps([leg["faire"], leg["mode"], name_of(leg.get("vers")), leg.get("puis"), leg.get("livres")], sort_keys=True)


def say(step):
    """Une étape en quelques mots, dans la langue de l'interface."""
    kind = step["type"]
    if kind == "tue":
        name = step["nom"]
        return i18n.t("tue", nom=i18n.t("tous_les_monstres") if name == "Everything" else i18n.game("names", name))
    if kind == "aide":
        return i18n.t("aide", nom=rendu.npc_name(step["nom"]))
    if kind != "etape":
        return i18n.t(kind)
    source = step["source"]
    for prefix, order in i18n.section("imperatifs"):
        if source.startswith(prefix):
            text = order + rendu.render(source[len(prefix):])
            break
    else:
        text = rendu.render(source)
    return text.split(",")[0].replace(" × ", " ")


def trials_wanted():
    """Faux si le HUD dit que les trials sont déjà faits (option « Premier perso de la ligue » décochée) ou en mode rush."""
    try:
        state = json.loads(HUD.read_text(encoding="utf-8"))
        return state.get("league_start", True) and not state.get("rush")   # en rush, pas de trial
    except (OSError, ValueError, AttributeError):
        return True


def line(leg):
    """« tue X, puis The Ledge », ou None."""
    if not leg:
        return None
    # le coffre est facultatif : la flèche n'en parle que si elle sait où il est
    trials = trials_wanted()
    todo, last = [say(s) for s in leg["faire"]
                  if "Strongbox" not in s.get("source", "") and (trials or s.get("type") != "fais_trial")], []
    if to_town(leg):
        books = leg.get("livres") or []   # récompense de quête : un livre qui donne un point de passif
        last = [i18n.t("tp_ou_deco")]
        if books:
            last.append(i18n.tn("livres_de", len(books), qui=", ".join(dict.fromkeys(map(rendu.npc_name, books)))))
        if leg.get("puis"):
            last.append(rendu.area_name(leg["puis"]))
    elif leg["mode"]:
        zone = rendu.area_name(leg["vers"])
        last = [i18n.t("sors_vers" if leg["mode"] == "sortie" else "waypoint_pour", zone=zone)]
        if leg["mode"] == "sortie" and name_of(leg["vers"]) == "The Brine King's Reef":   # en bateau, pas de porte
            last = [i18n.t("bateau", pnj=rendu.npc_name("Weylam"), zone=zone)]
    for kept in range(len(todo), 0, -1):   # trop long : les premières étapes, puis « … »
        text = " → ".join([*todo[:kept], *(["…"] if kept < len(todo) else []), *last])
        if len(text) <= LONG:
            break
    else:
        text = " → ".join([*todo[:1], *last])
    return text or None


def simple(step):
    """L'étape du trajet en données pour la ligne dorée, ou None si elle ne sert pas à se diriger."""
    source = step.source
    areas = [name_of(body.split("|")[1]) for body in rendu.FRAGMENT.findall(source) if body.startswith(("enter|", "area|"))]
    if "The Den" in source or "The Den" in areas:   # facultatif : le joueur veut aller droit à la suite
        return None
    if "Deshret's Seal" in source:   # le sceau se brise en ville, avec l'étendard laissé par Voll
        return {"type": "etendard"}
    if source.startswith(("Hand in ", "{logout}", "Talk to ", "Get {crafting", "{portal|use}", "Select ", "Take {portal")):
        return None
    if "{trial}" in source:
        return {"type": "fais_trial"}
    if "{ascend|" in source:
        return {"type": "fais_lab"}
    if "Clarissa" in source and source.startswith("Help"):
        return {"type": "aide", "nom": "Clarissa"}
    if kill := re.search(r"[Kk]ill \{kill\|([^{}]+)\}", source):
        name = kill[1]
        return {"type": "tue", "nom": re.split(r"," if name.startswith("The ") else r" the | & |,", name)[0].strip()}
    return {"type": "etape", "source": source}


def main(home):
    sys.path.insert(0, str(home / "hud"))
    import route
    legs = route.Tracker(route.load_route()).legs
    out = []
    for i, leg in enumerate(legs):
        after = legs[i + 1] if i + 1 < len(legs) else None
        back = any(s.logout or s.source == "{portal|use}" for s in leg.actions)
        mode, then = None, None
        if back:
            mode = "ville"
        elif after:
            mode, then = "waypoint" if after.travel.waypoint else "sortie", after.target
        books = [name for s in leg.actions if s.quest for name in s.npcs for _ in range(s.points)]
        out.append({**({"livres": books} if books else {}), "zone": leg.target,
                    "faire": [w for w in map(simple, leg.actions) if w], "mode": mode, "vers": then})
    (ROOT / "quetes.json").write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    print(len(out), "étapes")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
