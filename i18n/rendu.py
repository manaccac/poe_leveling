"""Met en texte une ligne du trajet (format exile-leveling) dans la langue choisie.

La ligne source est la donnée : verbes anglais fixes et fragments {genre|identifiant}. On décide toujours d'après
elle, jamais d'après le texte affiché.
"""
import json
import re
from pathlib import Path

import i18n

DATA = Path(__file__).resolve().parent.parent / "hud" / "data" / "exile-leveling"
AREAS = json.loads((DATA / "areas.json").read_text(encoding="utf-8"))
QUESTS = json.loads((DATA / "quests.json").read_text(encoding="utf-8"))
FRAGMENT = re.compile(r"\{([^{}]+)\}")


def area_name(area_id):
    if area_id.startswith("Hideout"):
        return "Hideout"
    return i18n.game("areas", area_id, AREAS.get(area_id, {}).get("name", area_id))


def quest_name(quest_id):
    return i18n.game("quests", quest_id, QUESTS.get(quest_id, {}).get("name", quest_id))


def quest_npc(args):
    """Nom anglais du PNJ à qui on rend cette quête, ou None."""
    offer = args[1] if len(args) > 1 else args[0]
    return QUESTS.get(args[0], {}).get("reward_offers", {}).get(offer, {}).get("quest_npc")


def npc_name(name):
    return i18n.game("npcs", name)


def arrow(angle):
    return i18n.section("fleches").get(str(angle % 360), f"{angle}°")


def fragment(body, waypoint="waypoint_vers"):
    kind, *args = body.split("|")
    if kind in ("enter", "area"):
        return area_name(args[0])
    if kind == "waypoint":
        return i18n.t(waypoint, zone=area_name(args[0])) if args else i18n.t("waypoint")
    if kind == "quest":
        npc, name = quest_npc(args), quest_name(args[0])
        return i18n.t("quete_de", nom=name, pnj=npc_name(npc)) if npc else i18n.t("quete_seule", nom=name)
    if kind == "dir":
        return arrow(int(args[0]))
    if kind == "portal":
        return i18n.t("le_portail" if args[0] == "use" else "un_portail")
    if kind == "ascend":
        return i18n.t("labyrinth", difficulte=args[0])
    if kind in ("waypoint_get", "logout", "trial", "crafting"):
        return i18n.t("fragment_" + kind)
    if kind == "kill" and args == ["Everything"]:
        return i18n.t("tous_les_monstres")
    return i18n.game("names", args[0]) if args else kind


def connector(text):
    for english, local in i18n.section("connecteurs"):
        text = text.replace(english, local)
    return text


def hint(raw):
    """Indice du trajet : phrase entière traduite, sinon motif, sinon l'anglais. Les fragments restent à rendre."""
    found = i18n.section("indices")
    if found and raw in found:
        return found[raw]
    for pattern, replacement in i18n.section("motifs_indices"):
        if re.match(pattern, raw):
            return re.sub(pattern, replacement, raw)
    return raw


def town_line(plan):
    """« voir Bestel · Waypoint → The Coast » : ce qu'il reste à faire en ville (Tracker.town_plan), ou ""."""
    parts = []
    if plan["pnj"]:
        parts.append(i18n.t("voir_pnj", qui=", ".join(map(npc_name, plan["pnj"]))))
    if plan["mode"]:
        key = "waypoint_vers" if plan["mode"] == "waypoint" else "sors_vers"
        way = i18n.t(key, zone=area_name(plan["vers"]))
        if plan["puis"]:
            way += " " + i18n.t("puis_vers", zone=area_name(plan["puis"]))
        parts.append(way)
    return " · ".join(parts)


def render(line, waypoint="waypoint_vers"):
    # Un portail seul (après un boss) sert à rentrer en ville.
    if line.strip() == "{portal|use}":
        return i18n.t("rentrer_par_portail")
    line = line.replace("Bring King", "Brine King")  # coquille de la source
    line = re.sub(r"(\d+)x\{", r"\1 × {", line)
    parts = FRAGMENT.split(line)  # indices pairs : texte, impairs : fragments
    text = "".join(fragment(p, waypoint) if i % 2 else connector(p) for i, p in enumerate(parts))
    return text.strip()
