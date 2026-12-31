"""Recettes utiles en leveling, selon ce qui manque et la progression.

Recettes vendeur : https://maxroll.gg/poe/resources/vendor-recipes (mise à jour du 20 mars 2026), textes dans i18n/lang.
Recettes d'établi : data/exile-leveling/areas.json.
"""
import re
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))   # i18n, partagé avec la flèche

import i18n  # noqa: E402

# besoin -> début des noms de recettes d'établi
NEEDS = {
    "vitesse": ("Movement Speed",),
    "resists": ("All Resistances", "Elemental Resistances", "Double Resistances"),
    "degats": ("Physical Damage", "Spell Damage", "Elemental Damage", "Fire Damage", "Cold Damage",
               "Lightning Damage", "Chaos Damage", "Attack", "Damage over Time", "Vaal Skill", "Minions", "Traps"),
    "gemmes": (),
    "chasses": ("Socket",),
    "flasks": ("Flask", "Life and Mana", "Mana Regen"),
}


def texts(need):
    """(libellé du bouton, recettes vendeur)."""
    found = i18n.t("besoins")[need]
    return found["bouton"], found["vendeur"]


def bench(steps, need):
    """Recettes d'établi débloquées pour ce besoin, en ne gardant que le meilleur rang."""
    best = {}
    for step in steps:
        for name in step.recipes:
            if not name.startswith(NEEDS[need] or ("\0",)):
                continue
            match = re.match(r"(.*) - Rank (\d+)$", name)
            family, rank = (match[1], int(match[2])) if match else (name, 0)
            best[family] = max(rank, best.get(family, 0))
    return [i18n.t("rang", nom=i18n.game("recipes", family), rang=rank) if rank else i18n.game("recipes", family)
            for family, rank in best.items()]


def warning(act):
    """Kitava retire 30 % de résistances à la fin de l'acte 5 puis de l'acte 10."""
    if act in (5, 10):
        return i18n.t("kitava", acte=act)
    return None
