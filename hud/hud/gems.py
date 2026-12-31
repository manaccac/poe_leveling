"""Import d'un build Path of Building et placement des gemmes sur le trajet."""
import base64
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass

from route import DATA, QUESTS

import i18n


def _load(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


GEMS = _load("gems")
CHARACTERS = _load("characters")
ALIASES = {**_load("vaal-gem-lookup"), **_load("awakened-gem-lookup")}
# Niveau approximatif auquel commence chaque acte, pour ordonner les étapes nommées « Act N ».
ACT_LEVEL = {1: 1, 2: 13, 3: 23, 4: 33, 5: 38, 6: 45, 7: 50, 8: 55, 9: 60, 10: 64}


@dataclass
class Stage:
    title: str
    level: int      # niveau à partir duquel l'étape s'applique, None = pas une étape de leveling
    act: int        # renseigné si le titre parle d'actes
    groups: list    # [[identifiants de gemmes liées]]


def decode(text):
    """Accepte du XML, un code d'export PoB ou un lien pobb.in / pastebin."""
    text = text.strip()
    if link := re.match(r"https?://(?:www\.)?(pobb\.in|pastebin\.com)/(?:raw/)?([\w-]+)", text):
        url = (f"https://pobb.in/{link[2]}/raw" if link[1] == "pobb.in"
               else f"https://pastebin.com/raw/{link[2]}")
        request = urllib.request.Request(url, headers={"User-Agent": "leveling-hud"})
        with urllib.request.urlopen(request, timeout=10) as response:
            text = response.read(2_000_000).decode("utf-8").strip()
    if not text.startswith("<"):
        code = text.replace("-", "+").replace("_", "/")
        text = zlib.decompress(base64.b64decode(code + "=" * (-len(code) % 4))).decode("utf-8")
    return text


def resolve(gem_id):
    """Ramène une gemme Vaal / Awakened / transfigurée à celle qu'on peut obtenir en campagne."""
    gem_id = ALIASES.get(gem_id, gem_id)
    if gem_id not in GEMS or "Alt" in gem_id[-5:]:
        base = re.sub(r"Alt[XYZ]$", "", gem_id)
        gem_id = base if base in GEMS else gem_id
    return gem_id if gem_id in GEMS else None


def stage_start(title):
    """(niveau, acte) déduits du titre d'un jeu de gemmes PoB."""
    if m := re.search(r"\bacts?\s*(\d+)", title, re.I):
        act = min(int(m[1]), 10)
        return ACT_LEVEL[act], act
    if m := re.search(r"(?:lvl|level|niv)\.?\s*(\d+)", title, re.I) or re.match(r"\s*(\d+)", title):
        return int(m[1]), None
    return None, None


class Build:
    def __init__(self, xml):
        root = ET.fromstring(xml)
        info = root.find("Build")
        self.class_name = info.get("className", "")
        self.ascendancy = info.get("ascendClassName", "")
        bandit = info.get("bandit", "None")
        self.bandit = bandit if bandit in ("Alira", "Oak", "Kraityn") else "Kill"
        skills = root.find("Skills")
        sets = skills.findall("SkillSet") or [skills]
        self.stages = []
        for node in sets:
            groups = []
            for skill in node.findall("Skill"):
                ids = [i for g in skill.findall("Gem") if (i := resolve(g.get("gemId", "")))]
                if ids:
                    groups.append(ids)
            if groups:
                title = node.get("title") or ""   # nommée à l'affichage, dans la langue du moment
                level, act = stage_start(title)
                if len(sets) == 1:
                    level = 1
                self.stages.append(Stage(title, level, act, groups))

    def leveling_stages(self):
        stages = [s for s in self.stages if s.level is not None and s.level < 70]
        return sorted(stages or self.stages[:1], key=lambda s: s.level or 1)

    def current_stage(self, level, act):
        stages = self.leveling_stages()
        reached = [s for s in stages
                   if (s.act <= act if s.act else (s.level or 1) <= (level or 1))]
        return (reached or stages)[-1] if stages else None

    def plan(self, steps):
        """{uid d'étape: {"reward": [ids], "buy": {pnj: [ids]}}}, et les gemmes introuvables."""
        wanted = list(dict.fromkeys(
            gem for stage in self.leveling_stages() for group in stage.groups for gem in group))
        start = CHARACTERS.get(self.class_name, {})
        owned = {start.get("start_gem_id"), start.get("chest_gem_id")}

        def allowed(entry):
            return entry is not None and (not entry["classes"] or self.class_name in entry["classes"])

        plan, claimed, missing = {}, set(), []
        for gem in wanted:
            if gem in owned:
                continue
            reward = buy = None
            for index, step in enumerate(steps):
                for quest, offer in step.offers:
                    data = QUESTS.get(quest, {}).get("reward_offers", {}).get(offer, {})
                    if reward is None and (quest, offer) not in claimed and allowed(data.get("quest", {}).get(gem)):
                        reward = (index, step, (quest, offer))
                    vendor = data.get("vendor", {}).get(gem)
                    if buy is None and allowed(vendor):
                        buy = (index, step, vendor.get("npc") or data.get("quest_npc"))
                if reward:
                    break
            if reward and (buy is None or reward[0] <= buy[0]):
                claimed.add(reward[2])
                plan.setdefault(reward[1].uid, {"reward": [], "buy": {}})["reward"].append(gem)
            elif buy:
                plan.setdefault(buy[1].uid, {"reward": [], "buy": {}})["buy"].setdefault(buy[2], []).append(gem)
            else:
                missing.append(gem)
        return plan, missing


def name(gem_id):
    return i18n.game("gems", gem_id, GEMS[gem_id]["name"])


def label(gem_id):
    level = GEMS[gem_id].get("required_level", 1)
    return i18n.t("gemme_niveau", nom=name(gem_id), niveau=level) if level > 1 else name(gem_id)
