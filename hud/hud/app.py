"""HUD de leveling Path of Exile : fenêtre toujours au premier plan."""
import ctypes
import json
import sys
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

import recipes
import short
from gems import ACT_LEVEL, CHARACTERS, GEMS, Build, decode, label as gem_label, name as gem_name
from log import CANDIDATES, LogReader
from roster import Roster
from route import AREAS, NEW_CHARACTER_AREA, PASSIVES, QUESTS, Tracker, area_name, is_town, load_route, walk
from timer import RunTimer, clock

import i18n
from i18n import icone
from i18n.rendu import npc_name, quest_name, town_line

def sharing():
    """Le partage des parties de la flèche (chargé à la demande : il tire cv2)."""
    fleche = str(Path(__file__).resolve().parents[2] / "fleche")
    if fleche not in sys.path:
        sys.path.append(fleche)
    import partage_layouts
    return partage_layouts.PARTAGE


STATE_FILE = Path(__file__).resolve().parent.parent / "state.json"
BUILD_FILE = STATE_FILE.with_name("build.xml")
BLUE = "#7fb4ff"
BG, FG, DIM, GOLD, GREEN, RED = "#14110f", "#e8e0d0", "#8d857a", "#e0b354", "#8fce7a", "#e2735f"
WIDTH = 380
COMPACT_WIDTH = 290
MINI_WIDTH = 210
# Raccourcis globaux (codes de touches Windows), utilisables pendant que le jeu a le focus.
KEY_LOCK, KEY_COMPACT = 0x77, 0x78  # F8, F9
CARD = "#211b16"
# Couleur de la gemme (et donc de la châsse) selon son attribut.
GEM_COLORS = {"strength": "#ff6b5b", "dexterity": "#6fdc6f", "intelligence": "#62adff"}


class State:
    def __init__(self):
        self.data = {"league_start": True, "library": True, "bandit": "Kill", "uid": None,
                     "offset": None, "area": None, "area_level": None, "character": None,
                     "level": None, "quest_points": {}, "progress_v3": None, "x": 12, "y": 90, "log_path": None,
                     "links": True, "stage": None, "needs": ["vitesse"],
                     "locked": True, "compact": True, "mini": False, "rush": False}
        if STATE_FILE.exists():
            try:
                self.data.update(json.loads(STATE_FILE.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass

    def save(self):
        STATE_FILE.write_text(json.dumps(self.data, indent=1), encoding="utf-8")


def screen_scale(root):
    """1 sur un écran 1080p, 1,33 en 2K, 2 en 4K ; au moins l'agrandissement choisi dans Windows."""
    return max(1.0, root.winfo_screenheight() / 1080, root.winfo_fpixels("1i") / 96)


class Hud:
    scale = 1.0

    def __init__(self):
        self.state = State()
        d = self.state.data
        self.tracker = Tracker(load_route(d["league_start"], d["library"], d["bandit"], d.get("rush")))
        path = d["log_path"] or next((p for p in CANDIDATES if Path(p).exists()), CANDIDATES[0])
        self.timer = RunTimer(path)
        self.timer.update()
        self.build = None
        if BUILD_FILE.exists():
            try:
                self.build = Build(BUILD_FILE.read_text(encoding="utf-8"))
            except Exception:  # fichier abîmé : on démarre sans build
                pass
        self.plan_gems()
        saved = d.get("roster")
        self.roster = Roster(self.tracker, saved)
        # Sans personnages mémorisés, tout le journal est relu : chacun retrouve son avancement.
        self.reader = LogReader(path, (d["offset"] or 0) if saved else 0)
        self.apply(self.reader.read())

        self.root = tk.Tk()
        self.scale = screen_scale(self.root)
        self.root.tk.call("tk", "scaling", self.scale * 96 / 72)   # toutes les polices suivent
        self.root.title("PoE Leveling HUD")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.92)
        self.root.configure(bg=BG, highlightbackground=GOLD, highlightthickness=1)
        self.root.geometry(f"+{d['x']}+{d['y']}")
        self.build_header()
        self.clock = tk.Label(self.root, bg=BG, fg=FG, font=("Consolas", 10), anchor="w")
        self.clock.pack(fill="x", padx=10, pady=(4, 0))
        self.body = tk.Frame(self.root, bg=BG)
        self.body.pack(fill="both", padx=10, pady=(0, 8))
        self.build_tab()
        self.draw()
        self.no_focus_steal()
        self.apply_lock()
        self.keys_down = set()
        self.watch_keys()
        self.root.after(500, self.poll)
        self.tick()

    # --- données -----------------------------------------------------------
    def apply(self, events):
        d = self.state.data
        for kind, value in events:
            if kind == "area":
                d["area"], d["area_level"] = value
            self.roster.feed(kind, value)
            if kind == "passive":
                done = self.roster.current["quest_points"] if self.roster.current else {}
                self.roster.catch_up(lambda quest: done.get(quest_name(quest), 0) >= PASSIVES[quest])
        self.follow_character()

    def follow_character(self):
        """Nom, niveau et passifs affichés : ceux du personnage actif."""
        profile = self.roster.current or {}
        self.state.data.update(character=profile.get("name"), level=profile.get("level"),
                               quest_points=profile.get("quest_points", {}))

    def plan_gems(self):
        self.gem_plan, self.gem_missing = self.build.plan(self.tracker.steps) if self.build else ({}, [])

    def tick(self):
        current = self.timer.current(datetime.now())
        if current:
            act, act_time, total = current
            best = self.timer.best(act)
            text = i18n.t("chrono", acte=act, temps=clock(act_time))
            if best:
                text += i18n.t("chrono_record", temps=clock(best))
            self.clock.config(text=i18n.t("chrono_total", texte=text, temps=clock(total)),
                              fg=RED if best and act_time > best else FG)
        else:
            self.clock.config(text=i18n.t("chrono_attente"), fg=DIM)
        self.root.after(1000, self.tick)

    def poll(self):
        self.timer.update()
        events = self.reader.read()
        if events:
            self.apply(events)
            self.draw()
        self.root.after(500, self.poll)

    def persist(self):
        self.state.data.pop("uid", None)
        self.state.data.pop("progress", None)  # ancien format, parfois décalé
        self.state.data.pop("progress_v2", None)
        area = self.state.data["area"]
        self.state.data.update(progress_v3=self.tracker.snapshot(), offset=self.reader.offset, suite=self.next_exit(),
                               roster=self.roster.snapshot(),
                               ville=self.tracker.town_plan(area) if area and is_town(area) else None)
        self.state.save()

    def next_exit(self):
        """La suite affichée, pour que la flèche dise la même chose."""
        area = self.state.data["area"]
        move = self.tracker.next_move(area, from_here=True) if area else None
        if not move:
            return None
        via, _, leg = move
        walking = not via and not leg.travel.waypoint
        return {"zone": area, "cible": leg.target if walking else None,
                "mode": "sortie" if walking else "waypoint", "vers": via or leg.target}

    # --- interface ---------------------------------------------------------
    def build_header(self):
        bar = tk.Frame(self.root, bg="#241d17")
        bar.pack(fill="x")
        self.title = tk.Label(bar, bg="#241d17", fg=GOLD, font=("Segoe UI Semibold", 11), anchor="w")
        self.title.pack(side="left", fill="x", expand=True, padx=8)
        for text, command in (("✕", self.quit), ("☰", self.menu), ("▶", lambda: self.step(1)),
                              ("◀", lambda: self.step(-1))):
            tk.Button(bar, text=text, command=command, bg="#241d17", fg=FG, bd=0, width=3,
                      activebackground=BG, activeforeground=GOLD).pack(side="right")
        for widget in (bar, self.title):
            widget.bind("<Button-1>", self.grab)
            widget.bind("<B1-Motion>", self.drag)

    def grab(self, event):
        self.offset_x = event.x_root - self.root.winfo_x()
        self.offset_y = event.y_root - self.root.winfo_y()

    def drag(self, event):
        x, y = event.x_root - self.offset_x, event.y_root - self.offset_y
        self.state.data.update(x=x, y=y)
        self.root.geometry(f"+{x}+{y}")
        self.place_tab()

    @property
    def width(self):
        d = self.state.data
        return round(self.scale * (MINI_WIDTH if d.get("mini") else COMPACT_WIDTH if d["compact"] else WIDTH))

    # --- clics traversants -------------------------------------------------
    def build_tab(self):
        """Petite languette toujours cliquable, à côté du HUD."""
        self.tab = tk.Toplevel(self.root, bg=GOLD)
        self.tab.overrideredirect(True)
        self.tab.attributes("-topmost", True)
        self.lock_button = tk.Button(self.tab, command=self.toggle_lock, bg="#241d17", fg=FG, bd=0, width=3,
                                     activebackground=BG)
        self.lock_button.pack(padx=1, pady=1)
        self.size_button = tk.Button(self.tab, command=self.toggle_compact, bg="#241d17", fg=FG, bd=0, width=3,
                                     activebackground=BG)
        self.size_button.pack(padx=1, pady=(0, 1))

    def place_tab(self):
        """À gauche du HUD, ou à droite s'il touche le bord gauche de l'écran."""
        self.root.update_idletasks()
        x, y = self.state.data["x"], self.state.data["y"]
        width = self.tab.winfo_reqwidth()
        left = x - width if x >= width else x + self.root.winfo_reqwidth()
        self.tab.geometry(f"+{left}+{y}")

    @staticmethod
    def window_handle(window):
        return ctypes.windll.user32.GetParent(window.winfo_id())

    def set_style(self, window, bit, enabled):
        self.root.update_idletasks()
        user32 = ctypes.windll.user32
        hwnd = self.window_handle(window)
        style = user32.GetWindowLongW(hwnd, -20)
        user32.SetWindowLongW(hwnd, -20, style | bit if enabled else style & ~bit)

    def apply_lock(self):
        locked = self.state.data["locked"]
        self.set_style(self.root, 0x00080000 | 0x00000020, locked)  # WS_EX_LAYERED | WS_EX_TRANSPARENT
        if not locked:
            self.root.attributes("-alpha", 0.92)  # le style « layered » vient d'être retiré : on le remet
        else:
            self.root.attributes("-alpha", 0.85)
        self.lock_button.config(text="🔒" if locked else "🔓", fg=FG if locked else GOLD)

    def toggle_lock(self):
        self.state.data["locked"] = not self.state.data["locked"]
        self.apply_lock()
        self.state.save()

    def toggle_compact(self):
        """F9 : détaillé, compact, mini, puis de nouveau détaillé."""
        d = self.state.data
        d["compact"], d["mini"] = (False, False) if d.get("mini") else (True, d["compact"])
        self.draw()

    def watch_keys(self):
        for key, action in ((KEY_LOCK, self.toggle_lock), (KEY_COMPACT, self.toggle_compact)):
            if ctypes.windll.user32.GetAsyncKeyState(key) & 0x8000:
                if key not in self.keys_down:
                    self.keys_down.add(key)
                    action()
            else:
                self.keys_down.discard(key)
        self.root.after(50, self.watch_keys)

    def label(self, text, color=FG, size=10, bold=False, indent=0, top=0):
        font = ("Segoe UI Semibold" if bold else "Segoe UI", size)
        tk.Label(self.body, text=text, bg=BG, fg=color, font=font, justify="left", anchor="w",
                 wraplength=self.width - indent).pack(fill="x", padx=(indent, 0), pady=(top, 0))

    def show_step(self, step, bullet, color=FG, size=10):
        self.label(f"{bullet} {step.text}", color, size, indent=0)
        if step.points:
            self.label(i18n.tn("passifs", step.points), GOLD, 9, True, indent=16)
        for line in step.hints:
            self.label(line, DIM, 9, indent=16)
        gems = self.gem_plan.get(step.uid)
        if gems:
            if gems["reward"]:
                self.label(i18n.t("en_recompense", gemmes=", ".join(map(gem_label, gems["reward"]))), BLUE, 9, True, 16)
            for npc, ids in gems["buy"].items():
                self.label(i18n.t("acheter_gemmes", pnj=npc_name(npc), gemmes=", ".join(map(gem_label, ids))), BLUE, 9, indent=16)

    def draw(self):
        d = self.state.data
        for child in self.body.winfo_children():
            child.destroy()
        here, following, after = self.tracker.here_and_next()
        act = (following or here[0]).act if (following or here) else 10
        self.title.config(text=i18n.t("titre", acte=act, faits=self.tracker.points_done(),
                                      total=sum(s.points for s in self.tracker.steps)))

        if d.get("mini"):
            self.clock.pack_forget()
            self.draw_mini(here)
            self.finish_draw()
            return
        if not self.clock.winfo_manager():
            self.clock.pack(fill="x", padx=10, pady=(4, 0), before=self.body)

        zone = area_name(d["area"]) if d["area"] else i18n.t("zone_inconnue")
        self.label(f"📍 {zone}", FG, 12, True, top=6)
        here_area = d["area"]
        if profile := self.roster.current:
            who = i18n.t("personnage", nom=profile["name"] or i18n.t("perso_sans_nom"), niveau=profile["level"] or "?")
            self.label(who + (i18n.t("perso_devine") if self.roster.doubt else ""), GOLD if self.roster.doubt else DIM, 9)
        if here_area and is_town(here_area) and (words := town_line(self.tracker.town_plan(here_area))):
            self.label("🧭 " + words, GREEN, 12, True, top=4)
        if here_area in AREAS and AREAS[here_area].get("has_waypoint") and not is_town(here_area):
            if self.tracker.waypoint_needed(here_area):
                self.label(i18n.t("waypoint_a_prendre"), RED, 10, True)
            else:
                self.label(i18n.t("waypoint_ici"), DIM, 9)
        level, area_level = d["level"], d["area_level"]
        if level and d["area"] in AREAS and not is_town(d["area"]):
            safe = 3 + level // 16
            gap = level - area_level
            verdict = i18n.t("xp_pleine" if abs(gap) <= safe else "trop_haut" if gap > 0 else "trop_bas")
            self.label(i18n.t("niveaux", toi=level, zone=area_level, verdict=verdict),
                       GREEN if abs(gap) <= safe else RED, 9)
        if not i18n.log_supported():
            self.label(i18n.t("journal_non_lu"), RED, 9)

        if not here and not following:
            self.label(i18n.t("campagne_finie"), GREEN, 12, True, top=8)
        if d["compact"]:
            self.draw_short(here)
        elif here:
            self.label(i18n.t("a_faire_ici"), GOLD, 9, True, top=8)
            for step in here:
                self.show_step(step, "•")
        if not d["compact"]:
            self.draw_path()
        if not d["compact"]:
            self.draw_next_gems(here)
            self.draw_links(act)
            self.draw_recipes(act)
        elif warn := recipes.warning(act):
            self.label("⚠ " + warn, RED, 9, top=4)
        self.draw_missed()
        self.finish_draw()

    def finish_draw(self):
        d = self.state.data
        self.size_button.config(text="▣" if d["compact"] else "▁")
        self.place_tab()
        self.persist()

    def draw_mini(self, here):
        """Mode mini : au plus deux choses à faire et où aller, en petit."""
        area = self.state.data["area"]
        if area and is_town(area) and (words := town_line(self.tracker.town_plan(area))):
            self.label("🧭 " + words, GREEN, 9, True, top=2)
            return
        for line in short.lines(here)[:2]:
            self.label(f"• {line}", FG, 8)
        if points := sum(step.points for step in here):
            self.label(i18n.tn("passifs", points), GOLD, 8, True)
        if move := self.tracker.next_move(area):
            self.label(f"➜ {short.short(move[2].travel)}", GREEN, 9, True, top=2)

    def draw_short(self, here):
        """Mode compact : quoi faire ici, puis la prochaine étape. Rien d'autre."""
        # De retour en ville après un logout : ce qui précède est déjà fait.
        logout = next((i for i, step in enumerate(here) if step.logout), None)
        if logout is not None and self.state.data["area"] and is_town(self.state.data["area"]):
            here = here[logout + 1:]
        for line in short.lines(here):
            self.label(f"• {line}", FG, 10, top=2)
        points = sum(step.points for step in here)
        if points:
            self.label(i18n.tn("passifs", points), GOLD, 9, True, indent=12)
        self.draw_short_gems(here)
        if move := self.tracker.next_move(self.state.data["area"]):
            via, index, leg = move
            if via:
                self.label(i18n.t("waypoint_si_pris", zone=area_name(via)), GOLD, 11, True, top=8)
            self.draw_on_foot(via or (self.tracker.far(self.state.data["area"], index) and leg.target))
            text = short.short(leg.travel)
            todo = short.lines(leg.actions, returns=False)
            if todo:
                text = i18n.t("avec_recettes", texte=text, recettes=f"{todo[0][0].lower()}{todo[0][1:]}")
            self.label(f"➜ {i18n.t('puis') if via else ''}{text}", GREEN, 11, True, top=2 if via else 8)
            arrow = next((h for raw, h in zip(leg.travel.hint_sources, leg.travel.hints) if "{dir|" in raw), None)
            if arrow:
                self.label(arrow, DIM, 9, indent=16)

    def draw_on_foot(self, goal):
        """Depuis la ville : le chemin à pied, au cas où le waypoint n'est pas activé."""
        path = walk(self.state.data["area"], goal) if goal and is_town(self.state.data["area"]) else []
        if len(path) > 4:
            path = path[:2] + ["…"] + path[-2:]
        if path:
            self.label(i18n.t("sinon_a_pied", chemin=" → ".join(path)), DIM, 9, indent=16)

    def draw_short_gems(self, here):
        """Deux listes : ce qui est offert par la quête, puis ce qu'il faut acheter."""
        rewards, buys = [], {}
        for step in here:
            planned = self.gem_plan.get(step.uid)
            if not planned:
                continue
            giver = step.npc or step.text
            rewards += [(gem, giver) for gem in planned["reward"]]
            for npc, ids in planned["buy"].items():
                buys.setdefault(npc, []).extend(ids)
        if rewards:
            self.label(i18n.t("recompense"), GREEN, 9, True, top=6)
            card = self.card()
            for gem, giver in rewards:
                self.gem_row(card, gem, giver, DIM)
        for npc, ids in buys.items():
            self.label(i18n.t("acheter_chez", pnj=npc_name(npc)), GOLD, 9, True, top=6)
            card = self.card()
            for gem in ids:
                self.gem_row(card, gem, "", DIM)

    def draw_path(self):
        """La suite du trajet, dans l'ordre : où aller, comment, et quoi y faire."""
        upcoming = self.tracker.upcoming(4)
        if not upcoming:
            return
        self.label(i18n.t("ensuite"), GOLD, 9, True, top=8)
        for number, (index, leg) in enumerate(upcoming, 1):
            if leg.travel.waypoint:
                text = leg.travel.render(waypoint="prends_waypoint")
            elif leg.travel.source.startswith("➞ "):
                text = i18n.t("va_a", etape=leg.travel.render(leg.travel.source.removeprefix("➞ ")))
            else:
                text = leg.travel.text
            first = number == 1
            if first and (via := self.tracker.waypoint_first(self.state.data["area"], index)):
                self.label(i18n.t("dabord_waypoint", zone=area_name(via)), GOLD, 10, True)
                self.draw_on_foot(via)
            self.label(f"{number}. {text}", GREEN if first else FG, 11 if first else 10, first)
            if first:
                for line in leg.travel.hints:
                    self.label(line, DIM, 9, indent=16)
            for step in leg.actions:
                self.label(f"• {step.text}", FG if first else DIM, 9, indent=16)
            if (not leg.travel.waypoint and not is_town(leg.target)
                    and self.tracker.waypoint_needed(leg.target, index)):
                self.label(i18n.t("active_waypoint"), GOLD, 9, True, indent=16)

    def draw_recipes(self, act):
        d = self.state.data
        self.label(i18n.t("il_me_manque"), GOLD, 9, True, top=8)
        grid = tk.Frame(self.body, bg=BG)
        grid.pack(fill="x")
        for number, need in enumerate(recipes.NEEDS):
            text = recipes.texts(need)[0]
            active = need in d["needs"]
            tk.Button(grid, text=text, command=lambda n=need: self.toggle_need(n), bd=0, font=("Segoe UI", 9),
                      bg=GOLD if active else "#241d17", fg=BG if active else FG,
                      activebackground=GOLD).grid(row=number // 3, column=number % 3, sticky="ew", padx=1, pady=1)
        for column in range(3):
            grid.columnconfigure(column, weight=1, uniform="need")
        for need in d["needs"]:
            text, vendor = recipes.texts(need)
            self.label(text, FG, 9, True, top=4)
            for line in vendor:
                self.label(f"• {line}", FG, 9, indent=8)
            unlocked = recipes.bench(self.tracker.done_steps() if d["league_start"] else self.tracker.steps, need)
            if unlocked:
                self.label(i18n.t("a_l_etabli", recettes=", ".join(unlocked)), GREEN, 9, indent=8)
        if warn := recipes.warning(act):
            self.label("⚠ " + warn, RED, 9, top=4)

    def toggle_need(self, need):
        needs = self.state.data["needs"]
        needs.remove(need) if need in needs else needs.append(need)
        self.draw()

    def gem_sources(self):
        """{gemme: (index d'étape, étape, pnj ou None si récompense, nom de la quête)}."""
        sources = {}
        for index, step in enumerate(self.tracker.steps):
            planned = self.gem_plan.get(step.uid)
            if not planned:
                continue
            entries = [(g, None) for g in planned["reward"]]
            entries += [(g, npc) for npc, ids in planned["buy"].items() for g in ids]
            for gem, npc in entries:
                quest = next((q for q, offer in step.offers
                              if any(gem in QUESTS[q]["reward_offers"].get(offer, {}).get(kind, {})
                                     for kind in ("quest", "vendor"))), None)
                sources[gem] = (index, step, npc, quest_name(quest) if quest else "")
        return sources

    def gem_row(self, parent, gem, status, status_color, prefix="", bold=False):
        row = tk.Frame(parent, bg=parent["bg"])
        row.pack(fill="x", padx=6)
        color = GEM_COLORS.get(GEMS[gem].get("primary_attribute"), FG)
        font = ("Segoe UI Semibold" if bold else "Segoe UI", 10 if bold else 9)
        if prefix:
            tk.Label(row, text=prefix, bg=row["bg"], fg=DIM, font=font).pack(side="left")
        tk.Label(row, text="⬤", bg=row["bg"], fg=color, font=("Segoe UI", 8)).pack(side="left")
        tk.Label(row, text=gem_name(gem).removesuffix(" Support"), bg=row["bg"], fg=FG,
                 font=font).pack(side="left", padx=(3, 0))
        tk.Label(row, text=status, bg=row["bg"], fg=status_color,
                 font=("Segoe UI Semibold", 9)).pack(side="right")

    def card(self):
        frame = tk.Frame(self.body, bg=CARD)
        frame.pack(fill="x", pady=(3, 0), ipady=2)
        return frame

    def draw_next_gems(self, here):
        if not self.build:
            return
        upcoming = sorted(((source, gem) for gem, source in self.gem_sources().items()
                           if not self.tracker.is_done(source[0])), key=lambda item: item[0][0])
        if not upcoming:
            return
        now = {step.uid for step in here}
        # Tout ce qui se prend maintenant, puis au moins les trois suivantes.
        count = max(3, sum(source[1].uid in now for source, _ in upcoming))
        self.label(i18n.t("prochaines_gemmes"), GOLD, 9, True, top=8)
        for (_, step, npc, quest), gem in upcoming[:count]:
            card = self.card()
            is_now = step.uid in now
            self.gem_row(card, gem, i18n.t("maintenant") if is_now else i18n.t("acte", acte=step.act),
                         GOLD if is_now else DIM, bold=True)
            how = i18n.t("acheter_a", pnj=npc_name(npc)) if npc else i18n.t("recompense_gratuite")
            level = GEMS[gem].get("required_level", 1)
            detail = f"{how} · {i18n.t('apres_quete', nom=quest)}"
            if level > 1:
                detail += f" · {i18n.t('a_poser', niveau=level)}"
            tk.Label(card, text=detail, bg=CARD, fg=DIM, font=("Segoe UI", 9), anchor="w", justify="left",
                     wraplength=self.width - 30).pack(fill="x", padx=(20, 6))

    def gem_status(self, gem, sources, level):
        start = CHARACTERS.get(self.build.class_name, {})
        owned = gem in (start.get("start_gem_id"), start.get("chest_gem_id"))
        source = sources.get(gem)
        if owned or (source and self.tracker.is_done(source[0])):
            required = GEMS[gem].get("required_level", 1)
            return (i18n.t("niveau_court", niveau=required), DIM) if level and required > level else ("✔", GREEN)
        if source:
            by = npc_name(source[2]) if source[2] else i18n.t("quete")
            return i18n.t("gemme_acte", acte=source[1].act, source=by), DIM
        return (i18n.t("drop_echange"), RED) if gem in self.gem_missing else ("—", DIM)

    def draw_links(self, act):
        d = self.state.data
        if not self.build or not d["links"]:
            return
        level = 1 if d["area"] == NEW_CHARACTER_AREA else d["level"]
        # Un niveau bien au-dessus de l'acte vient d'un autre personnage : on l'ignore.
        if not level or level > ACT_LEVEL[act] + 20:
            level = ACT_LEVEL[act]
        chosen = next((s for s in self.build.stages if s.title == d["stage"]), None)
        stage = chosen or self.build.current_stage(level, act)
        if not stage:
            return
        suffix = i18n.t("choisi_a_la_main") if chosen else ""
        self.label(i18n.t("mes_liens", etape=stage.title or i18n.t("gemmes"), suffixe=suffix), GOLD, 9, True, top=8)
        sources = self.gem_sources()
        for group in stage.groups:
            card = self.card()
            # La gemme active en tête, ses supports en dessous.
            ordered = sorted(group, key=lambda g: GEMS[g].get("is_support", False))
            for number, gem in enumerate(ordered):
                support = GEMS[gem].get("is_support", False)
                self.gem_row(card, gem, *self.gem_status(gem, sources, level),
                             prefix="   └ " if support and number else "", bold=not support)

    def import_build(self, source):
        try:
            if source == "file":
                folder = Path.home() / "Documents" / "Path of Building" / "Builds"
                path = filedialog.askopenfilename(initialdir=folder, filetypes=[(i18n.t("build_pob"), "*.xml")])
                if not path:
                    return
                xml = Path(path).read_text(encoding="utf-8")
            else:
                xml = decode(self.root.clipboard_get())
            build = Build(xml)
        except Exception as error:
            messagebox.showerror(i18n.t("import_pob"), i18n.t("build_illisible", erreur=error))
            return
        BUILD_FILE.write_text(xml, encoding="utf-8")
        self.build = build
        self.reload(bandit=build.bandit, stage=None)

    def remove_build(self):
        BUILD_FILE.unlink(missing_ok=True)
        self.build = None
        self.reload(stage=None)

    def show_times(self):
        window = tk.Toplevel(self.root, bg=BG)
        window.title(i18n.t("mes_temps"))
        window.attributes("-topmost", True)
        runs = [r for r in self.timer.runs if r["splits"]][-6:]
        rows = [[i18n.t("colonne_acte")] + [f"{r['character'] or '?'}\n{r['date']:%d/%m}" for r in runs] + [i18n.t("record")]]
        for act in range(1, 11):
            times = [r["splits"].get(act) for r in runs] + [self.timer.best(act)]
            rows.append([str(act)] + [clock(t) if t is not None else "–" for t in times])
        for y, row in enumerate(rows):
            for x, text in enumerate(row):
                tk.Label(window, text=text, bg=BG, fg=GOLD if y == 0 else FG, padx=8,
                         font=("Consolas", 10)).grid(row=y, column=x)

    def draw_missed(self):
        """Passifs absents du dernier /passives alors que le trajet les a dépassés."""
        points = self.state.data["quest_points"]
        if not points:
            return
        if not i18n.log_supported():
            return
        missed = [quest_name(s.quest) for s in self.tracker.done_steps()
                  if s.quest and s.quest != "a2q7"
                  and points.get(quest_name(s.quest), 0) < PASSIVES[s.quest]]
        if missed:
            self.label(i18n.t("passifs_manquants", quetes=", ".join(missed)), RED, 9, top=6)

    def step(self, delta):
        self.tracker.move(delta)
        self.draw()

    def toggle_sharing(self):
        """Envoi et réception des parties : désactivés tant que tu n'as pas dit oui."""
        on = not sharing().reglages()["envoi"]
        if on and not messagebox.askyesno(i18n.t("menu_partage"), i18n.t("partage_explication")):
            return
        try:
            sharing().regler(envoi=on, reception=on)
        except (OSError, ValueError) as error:
            messagebox.showerror(i18n.t("menu_partage"), str(error))

    def offer_sharing(self):
        """Au premier lancement : propose le partage. Oui ou non, la réponse est gardée et on ne redemande pas."""
        if sharing().config.exists():
            return
        yes = messagebox.askyesno(i18n.t("menu_partage"), i18n.t("partage_accueil"), parent=self.root)
        try:
            sharing().regler(envoi=yes, reception=yes)
        except (OSError, ValueError) as error:
            messagebox.showerror(i18n.t("menu_partage"), str(error), parent=self.root)

    def reload(self, **changes):
        progress = self.tracker.snapshot()
        d = self.state.data
        d.update(changes)
        self.tracker = Tracker(load_route(d["league_start"], d["library"], d["bandit"], d.get("rush")))
        self.tracker.restore(progress)
        self.roster.tracker = self.tracker
        self.plan_gems()
        self.draw()

    def jump(self, act):
        self.tracker.jump_to_act(act)
        self.draw()

    def menu(self):
        d = self.state.data
        menu = tk.Menu(self.root, tearoff=0)
        acts = tk.Menu(menu, tearoff=0)
        for act in range(1, 11):
            acts.add_command(label=i18n.t("acte", acte=act), command=lambda a=act: self.jump(a))
        menu.add_cascade(label=i18n.t("menu_aller_acte"), menu=acts)
        for key, text in (("league_start", "menu_premier_perso"), ("library", "menu_library"), ("rush", "menu_rush")):
            mark = "✔" if d.get(key) else "✘"
            menu.add_command(label=f"{mark} {i18n.t(text)}", command=lambda k=key: self.reload(**{k: not d.get(k)}))
        mark = "✔" if sharing().reglages()["envoi"] else "✘"
        menu.add_command(label=f"{mark} {i18n.t('menu_partage')}", command=self.toggle_sharing)
        bandits = tk.Menu(menu, tearoff=0)
        for value in ("Kill", "Alira", "Oak", "Kraityn"):
            mark = "● " if d["bandit"] == value else "   "
            text = i18n.t("menu_tuer_trois") if value == "Kill" else i18n.t("menu_aider", nom=npc_name(value))
            bandits.add_command(label=mark + text, command=lambda v=value: self.reload(bandit=v))
        menu.add_cascade(label=i18n.t("menu_bandits"), menu=bandits)
        menu.add_separator()
        pob = tk.Menu(menu, tearoff=0)
        pob.add_command(label=i18n.t("menu_presse_papiers"), command=lambda: self.import_build("clipboard"))
        pob.add_command(label=i18n.t("menu_fichier"), command=lambda: self.import_build("file"))
        if self.build:
            pob.add_command(label=i18n.t("menu_retirer"), command=self.remove_build)
        menu.add_cascade(label=i18n.t("menu_importer"), menu=pob)
        if self.build:
            stages = tk.Menu(menu, tearoff=0)
            stages.add_command(label=i18n.t("menu_auto"), command=lambda: self.reload(stage=None))
            for stage in self.build.stages:
                stages.add_command(label=stage.title or i18n.t("gemmes"), command=lambda t=stage.title: self.reload(stage=t))
            menu.add_cascade(label=i18n.t("menu_etape_gemmes"), menu=stages)
            mark = "✔" if d["links"] else "✘"
            menu.add_command(label=f"{mark} {i18n.t('menu_liens')}", command=lambda: self.reload(links=not d["links"]))
        if len(self.roster.profiles) > 1:
            people = tk.Menu(menu, tearoff=0)
            order = sorted(range(len(self.roster.profiles)), key=lambda i: -self.roster.profiles[i]["seen"])
            for i in order[:8]:
                profile = self.roster.profiles[i]
                mark = "● " if i == self.roster.active else "   "
                who = i18n.t("personnage", nom=profile["name"] or i18n.t("perso_sans_nom"), niveau=profile["level"] or "?")
                people.add_command(label=mark + who, command=lambda i=i: self.choose_character(i))
            menu.add_cascade(label=i18n.t("menu_personnage"), menu=people)
        menu.add_command(label=i18n.t("mes_temps"), command=self.show_times)
        menu.add_command(label=i18n.t("menu_nouveau"), command=self.restart)
        menu.add_separator()
        languages = tk.Menu(menu, tearoff=0)
        for code, name in i18n.languages().items():
            mark = "● " if i18n.ui() == code else "   "
            languages.add_command(label=mark + name, command=lambda c=code: self.set_language(ui=c))
        menu.add_cascade(label=i18n.t("menu_langue"), menu=languages)
        game = tk.Menu(menu, tearoff=0)
        for code, (name, known) in i18n.client_languages().items():
            mark = "● " if i18n.client() == code else "   "
            text = name if known else i18n.t("journal_inconnu", nom=name)
            game.add_command(label=mark + text, command=lambda c=code: self.set_language(client=c))
        menu.add_cascade(label=i18n.t("menu_langue_jeu"), menu=game)
        menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def choose_character(self, index):
        self.roster.choose(index)
        self.follow_character()
        self.draw()

    def set_language(self, **codes):
        """Enregistré dans reglages.json : la flèche le relit toute seule."""
        i18n.choose(**codes, save=True)
        self.draw()

    def restart(self):
        self.tracker.reset()
        if self.roster.current:
            self.roster.current.update(name=None, level=None, quest_points={}, approx=False)
        self.follow_character()
        self.draw()

    def no_focus_steal(self):
        """Cliquer sur le HUD ne doit pas retirer le focus au jeu."""
        for window in (self.root, self.tab):
            self.set_style(window, 0x08000000, True)  # WS_EX_NOACTIVATE

    def quit(self):
        self.persist()
        self.root.destroy()


if __name__ == "__main__":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    hud = Hud()
    hud.root.after(800, hud.offer_sharing)
    tray = icone.Icone(hud.root, hud.quit)
    hud.root.bind("<Destroy>", lambda event: event.widget is hud.root and tray.stop())   # fermé par ✕
    hud.root.mainloop()
