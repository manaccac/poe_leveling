"""Consignes en quelques mots, pour le mode compact. On raccourcit la ligne source, puis on la met en texte."""
import re
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))   # i18n, partagé avec la flèche

import i18n  # noqa: E402


def short(step):
    if step.crafting and step.recipes:
        return i18n.t("recette_courte", noms=re.sub(r" - Rank \d$", "", step.recipe_names))
    line = re.sub(r"^Find and [Kk]ill ", "Kill ", step.source)
    line = re.sub(r"^Find and help ", "Help ", line)
    # « Brutus, Lord Incarcerator » -> « Brutus »
    line = re.sub(r"^(Kill|Help) \{kill\|([^,{}]+), (?:the|of|Lord|God|Mother|Queen|High) [^,{}]+\}", r"\1 {kill|\2}", line)
    line = re.sub(r"^((?:Kill|Help) .+?), take .+$", r"\1", line)
    line = re.sub(r"^➞ .+?, (kill|get|take) ", lambda m: m[1].capitalize() + " ", line)
    return step.render(line).removeprefix("➞ ")


def lines(actions, returns=True):
    """Les actions d'une zone, les rendus de quêtes regroupés sur une ligne (`returns=False` : sans elle)."""
    result, people = [], []
    for step in actions:
        if step.source.startswith("{logout}"):
            continue
        if step.hand_in:
            if step.npc and step.npc not in people:
                people.append(step.npc)
            if step.quicksilver:
                result.append(i18n.t("court_quicksilver"))
        else:
            result.append(short(step))
    if people and returns:
        result.append(i18n.t("rendre_quetes", qui=", ".join(people)))
    return result
