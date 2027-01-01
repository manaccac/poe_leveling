"""Échange des parties entre joueurs par le serveur PoE Hub (voir CONTRAT-PARTAGE.md).

Désactivé par défaut ; envoi et réception se règlent séparément. En ligne de commande :

    python partage_layouts.py regler --url http://localhost:8080 --code LE_CODE --envoi oui --reception oui
    python partage_layouts.py synchroniser      (ou envoyer, recevoir, etat, supprimer)

Dans l'overlay : `en_fond()`, jamais d'appel réseau dans la boucle de jeu.
"""
import argparse
import base64
import binascii
import hashlib
import http.client
import json
import os
import re
import secrets
import struct
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).parent
SERVEUR = "https://poehub-serveur-krrf.onrender.com"   # serveur commun ; le code d'accès n'y est pas demandé
DEFAUTS = {"envoi": False, "reception": False, "url": SERVEUR, "code": "", "patch": "3.30", "jeton": ""}
GAME = "poe1"
ZONE = re.compile(r"[0-9]_[0-9A-Za-z_]{1,32}")
PATCH = re.compile(r"[0-9A-Za-z._-]{1,16}")
MAX_PNG_ENVOI, MAX_PNG_RECU = 200_000, 200 * 1024   # « 200 Ko » : prudent à l'envoi, large à la réception
MAX_SIDE, MAX_COORD = 4096, 4095
MAX_DOORS, MIN_PATH, MAX_PATH = 50, 5, 5000
LOT, MAX_LOT_OCTETS = 5, 7 * 1024 * 1024           # le serveur PoE Hub refuse les corps de plus de 8 Mo
PAGE, MAX_PAGES = 50, 100
BILANS_PAR_FOIS = 40        # noter une partie coûte un peu de calcul, et le jeu tourne
MAX_FLECHES = 2000
MAX_REPONSE = 40 * 1024 * 1024
GARDEES = 200           # parties reçues gardées par zone, les dernières arrivées
TIMEOUT = 90          # le serveur gratuit dort, puis traite lentement


class PasDeRedirection(urllib.request.HTTPRedirectHandler):
    """Une redirection emporterait le code d'accès et le jeton vers une autre adresse."""

    def redirect_request(self, *args):
        return None


HTTP = urllib.request.build_opener(PasDeRedirection)


# ─── Validation ───────────────────────────────────────────────────────────────

def exige(condition, raison):
    if not condition:
        raise ValueError(raison)


def point(p):
    exige(isinstance(p, list) and len(p) == 2 and all(type(v) is int and 0 <= v <= MAX_COORD for v in p), "coordonnées")
    return p


def texte(value):
    exige(value is None or isinstance(value, str) and len(value) <= 64, "zone voisine")
    return value


def valider(record, max_png=MAX_PNG_RECU):
    """(fiche au format de atlas/, octets du PNG) à partir d'un enregistrement du contrat. ValueError sinon."""
    exige(isinstance(record, dict), "enregistrement")
    ident, zone = record.get("id"), record.get("zone")
    exige(isinstance(ident, str) and re.fullmatch(r"[0-9a-f]{64}", ident), "id")   # sert de nom de fichier
    exige(isinstance(zone, str) and ZONE.fullmatch(zone), "zone")                  # sert de nom de dossier
    doors, path, encoded = record.get("doors"), record.get("path"), record.get("map_png")
    exige(isinstance(doors, list) and len(doors) <= MAX_DOORS, "portes")
    exige(isinstance(path, list) and MIN_PATH <= len(path) <= MAX_PATH, "trajet")
    exige(isinstance(encoded, str) and len(encoded) <= max_png * 4 // 3 + 4, "map trop grosse")
    try:
        png = base64.b64decode(encoded, validate=True)
    except binascii.Error:
        raise ValueError("map illisible")
    exige(len(png) <= max_png, "map trop grosse")
    exige(len(png) > 24 and png[:8] == b"\x89PNG\r\n\x1a\n" and png[12:16] == b"IHDR", "map illisible")
    width, height = struct.unpack(">II", png[16:24])   # avant de décoder : une petite image peut en cacher une énorme
    exige(0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE, "map trop grande")
    exige(cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE) is not None, "map illisible")
    visit = {"zone": zone, "venait_de": texte(record.get("came_from")), "parti_vers": texte(record.get("went_to")),
             "entree": point(record.get("entry")),
             "sortie": None if record.get("exit") is None else point(record["exit"]),
             "portes": [point(p) for p in doors], "trajet": [point(p) for p in path]}
    if record.get("waypoint") is True:
        visit["waypoint"] = True
    boss = record.get("boss")
    if boss is not None:
        exige(isinstance(boss, dict) and isinstance(boss.get("name"), str) and 0 < len(boss["name"]) <= 64, "boss")
        visit["boss"] = {"nom": boss["name"], "pos": point(boss.get("pos"))}
    return visit, png


def enregistrement(record):
    """Partie de atlas/<zone>/ au format du contrat : ni nom de zone, ni instance, ni affichages."""
    visit = json.loads(record.read_text(encoding="utf-8"))
    exige(not visit.get("prive"), "lecture douteuse")   # reste chez toi
    png = record.with_name(record.stem + "_carte.png").read_bytes()
    out = {"id": hashlib.sha256(f"{visit['zone']}{visit['instance']}".encode("utf-8") + png).hexdigest(),
           "zone": visit["zone"], "came_from": visit["venait_de"], "went_to": visit["parti_vers"],
           "entry": visit["entree"], "exit": visit["sortie"], "doors": visit["portes"][:MAX_DOORS],
           "path": visit["trajet"], "map_png": base64.b64encode(png).decode("ascii")}
    if visit.get("waypoint"):
        out["waypoint"] = True
    boss = visit.get("boss")
    if boss and all(type(v) is int and 0 <= v <= MAX_COORD for v in boss["pos"]):
        out["boss"] = {"name": boss["nom"], "pos": boss["pos"]}
    valider(out, MAX_PNG_ENVOI)
    return out


# ─── Fichiers ─────────────────────────────────────────────────────────────────

def ecrire(path, data):
    """Écriture atomique : l'overlay peut lire pendant que le fil de partage écrit."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temp.write_bytes(data)
    os.replace(temp, path)


def ecrire_json(path, value):
    ecrire(path, json.dumps(value, ensure_ascii=False).encode("utf-8"))


class Partage:
    """Réglages, file d'envoi et parties reçues rangés sous `racine` (le dossier fleche/, sauf dans les tests)."""

    def __init__(self, racine=ROOT):
        self.racine = Path(racine)
        self.config = self.racine / "partage.json"
        self.suivi = self.racine / "partage_etat.json"
        self.atlas = self.racine / "atlas"
        self.recues = self.racine / "atlas_partage"
        self.verrou = threading.RLock()

    # -- réglages --------------------------------------------------------------------
    def reglages(self):
        """Fichier absent ou illisible : tout reste désactivé."""
        try:
            saved = json.loads(self.config.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            saved = {}
        saved = saved if isinstance(saved, dict) else {}
        out = {k: saved[k] if type(saved.get(k)) is type(v) else v for k, v in DEFAUTS.items()}
        out["patch"] = out["patch"] if PATCH.fullmatch(out["patch"]) else DEFAUTS["patch"]
        return out

    def regler(self, **changes):
        with self.verrou:
            if self.config.exists():   # ne pas écraser (et perdre le jeton) un fichier abîmé à la main
                exige(isinstance(json.loads(self.config.read_text(encoding="utf-8-sig")), dict), "partage.json illisible")
            out = self.reglages()
            for key, value in changes.items():
                if value is None:
                    continue
                if key == "url":
                    value = value.strip().rstrip("/")
                    exige(not value or re.fullmatch(r"https?://[\w.\-\[\]:]+(/[\w./\-]*)?", value), "adresse invalide")
                if key == "code":
                    exige(value.isascii() and value.isprintable(), "code d'accès sans accent")
                if key == "patch":
                    exige(PATCH.fullmatch(value), "patch invalide")
                out[key] = value
            if not re.fullmatch(r"[0-9a-f]{32}", out["jeton"]):
                out["jeton"] = secrets.token_hex(16)
            ecrire_json(self.config, out)
            return out

    # -- réseau ----------------------------------------------------------------------
    def requete(self, reglages, method, path, body=None):
        headers = {"X-Install-Token": reglages["jeton"], "User-Agent": "PoEHub"}
        if reglages["code"]:   # serveur entre amis
            headers["X-PoeHub-Code"] = reglages["code"]
        if body is not None:
            body, headers["Content-Type"] = json.dumps(body).encode("utf-8"), "application/json"
        request = urllib.request.Request(reglages["url"] + "/api/v1/layouts" + path, body, headers, method=method)
        with HTTP.open(request, timeout=TIMEOUT) as response:
            data = response.read(MAX_REPONSE + 1)
        exige(len(data) <= MAX_REPONSE, "réponse trop grosse")
        return json.loads(data) if data.strip() else {}

    def pret(self, sens):
        """Réglages complets si ce sens (« envoi » ou « reception ») est activé, sinon None."""
        r = self.reglages()
        if not (r[sens] and r["url"]):
            return None
        return r if re.fullmatch(r"[0-9a-f]{32}", r["jeton"]) else self.regler()

    # -- envoi -----------------------------------------------------------------------
    def etat(self):
        try:
            saved = json.loads(self.suivi.read_text(encoding="utf-8"))
        except FileNotFoundError:
            saved = {}
        # illisible : ValueError, on n'envoie rien plutôt que de renvoyer ce que tu avais supprimé
        return {"file": [], "envoyes": {}, "exclus": [], "curseurs": {}, **saved}

    def parties(self):
        """Clés « zone/nom » de tes parties, sauf les abîmées."""
        try:
            damaged = set(json.loads((self.racine / "abimees.json").read_text(encoding="utf-8"))["parties"])
        except FileNotFoundError:
            damaged = set()
        return [f"{f.parent.name}/{f.stem}" for f in sorted(self.atlas.glob("*/*.json"), key=lambda f: f.stem)
                if f.stem not in damaged]

    def remplir_file(self, etat, url):
        """Ajoute à la file locale les parties jamais envoyées à ce serveur."""
        sent, mine = etat["envoyes"].setdefault(url, {}), self.parties()
        skip = set(etat["exclus"]) | set(sent)
        waiting = [k for k in etat["file"] if k in set(mine) and k not in skip]
        etat["file"] = waiting + [k for k in mine if k not in skip and k not in set(waiting)]

    def prochain_lot(self, etat, patch):
        """[(clé, patch, enregistrement)] de tête de file, tous du même patch. Les parties illisibles sortent de la file."""
        batch, size, wanted = [], 0, None
        for key in list(etat["file"]):
            record = self.atlas / f"{key}.json"
            try:
                made = enregistrement(record)
                own = json.loads(record.read_text(encoding="utf-8")).get("patch") or patch
                exige(isinstance(own, str) and PATCH.fullmatch(own), "patch")
            except (OSError, ValueError, KeyError, TypeError):
                etat["file"].remove(key)   # illisible ou hors limites : revue au prochain envoi (peut-être en cours d'écriture)
                continue
            weight = len(made["map_png"]) + len(json.dumps(made["path"])) + 2000
            if batch and (own != wanted or len(batch) == LOT or size + weight > MAX_LOT_OCTETS):
                break
            batch.append((key, made))
            size, wanted = size + weight, own
        return batch, wanted

    def envoyer(self):
        """{"envoyees", "doublons", "refusees", "en_attente", "erreur"}. Ce qui n'est pas parti reste dans la file."""
        out = {"envoyees": 0, "doublons": 0, "refusees": 0, "en_attente": 0, "erreur": None}
        with self.verrou:
            r = self.pret("envoi")
            if not r:
                out["erreur"] = "envoi désactivé"
                return out
            etat, url = self.etat(), r["url"]
            self.remplir_file(etat, url)
            ecrire_json(self.suivi, etat)
            while etat["file"] and self.reglages()["envoi"]:
                batch, patch = self.prochain_lot(etat, r["patch"])
                if not batch:
                    break
                try:
                    reply = self.requete(r, "POST", "", {"format": 1, "game": GAME, "patch": patch,
                                                         "records": [made for _, made in batch]})
                    accepted, duplicates = int(reply["accepted"]), int(reply["duplicates"])
                    rejected = {x["id"]: str(x.get("reason"))[:200] for x in reply["rejected"]}
                except urllib.error.HTTPError as error:
                    out["erreur"] = "code d'accès refusé" if error.code == 401 else f"erreur {error.code} du serveur"
                    if error.code in (400, 413):   # ce lot ne doit pas bloquer les suivants à jamais
                        keys = [key for key, _ in batch]
                        etat["file"] = [k for k in etat["file"] if k not in keys] + keys
                    break
                except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException) as error:
                    out["erreur"] = f"serveur injoignable ou réponse illisible : {error}"
                    break
                for key, made in batch:
                    reason = rejected.get(made["id"])
                    etat["envoyes"][url][key] = made["id"] if reason is None else f"refusé : {reason}"
                    etat["file"].remove(key)
                out["envoyees"] += accepted
                out["doublons"] += duplicates
                out["refusees"] += len(rejected)
                ecrire_json(self.suivi, etat)
            ecrire_json(self.suivi, etat)
            out["en_attente"] = len(etat["file"])
        return out

    # -- bilans : ce que la flèche a affiché, pour le tableau de bord public ---------
    def bilan(self, key, journal):
        """Bilan d'une partie envoyée : heure, sortie, flèches notées. Ni nom de zone, ni instance, ni minute."""
        import notation   # ici seulement : tout le reste du partage s'en passe
        record = self.atlas / f"{key}.json"
        visit = json.loads(record.read_text(encoding="utf-8"))
        card = cv2.imdecode(np.fromfile(record.with_name(record.stem + "_carte.png"), np.uint8), cv2.IMREAD_GRAYSCALE)
        read = notation.lire_partie(visit, card, journal.get(record.stem, []))
        arrows = lambda rows: [[int(v) for v in row] for row in rows[:MAX_FLECHES]]
        out = {"played": record.stem[:11], "kind": read["genre"], "moments": int(read["moments"]),
               "fixed": read["corrige"], "exit": read["sortie"],
               "green": arrows(read["fleches"]), "orange": arrows(read["oranges"])}
        if read["corrige"]:
            out["path"] = read["trajet"]
        return out

    def envoyer_bilans(self):
        """{"envoyes", "en_attente", "erreur"} : les bilans des parties déjà sur le serveur qui n'en ont pas."""
        out = {"envoyes": 0, "en_attente": 0, "erreur": None}
        with self.verrou:
            r = self.pret("envoi")
            if not r:
                out["erreur"] = "envoi désactivé"
                return out
            etat, url = self.etat(), r["url"]
            done = set(etat.setdefault("bilans", {}).setdefault(url, []))
            waiting = [(key, ident) for key, ident in etat["envoyes"].get(url, {}).items()
                       if key not in done and re.fullmatch(r"[0-9a-f]{64}", str(ident))]
            if waiting:
                import notation
                journal = notation.oranges_du_journal(self.racine / "direction.log", self.atlas)
            todo = waiting[-BILANS_PAR_FOIS:]
            for start in range(0, len(todo), 20):
                batch, keys = [], []
                for key, ident in todo[start:start + 20]:
                    try:
                        batch.append({"id": ident, **self.bilan(key, journal)})
                    except Exception:   # partie effacée ou illisible : on n'y reviendra pas
                        pass
                    keys.append(key)
                try:
                    reply = self.requete(r, "POST", "/bilans", {"records": batch}) if batch else {"accepted": 0}
                    out["envoyes"] += int(reply["accepted"])
                except urllib.error.HTTPError as error:
                    out["erreur"] = f"erreur {error.code} du serveur"
                    break
                except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as error:
                    out["erreur"] = f"serveur injoignable ou réponse illisible : {error}"
                    break
                etat["bilans"][url] += keys
                ecrire_json(self.suivi, etat)
            out["en_attente"] = len(waiting) - len([k for k, _ in waiting if k in set(etat["bilans"][url])])
        return out

    # -- réception -------------------------------------------------------------------
    def ranger(self, record, patch):
        visit, png = valider(record)
        folder = self.recues / visit["zone"]
        ecrire(folder / f"{record['id']}_carte.png", png)
        ecrire_json(folder / f"{record['id']}.json", {**visit, "patch": patch})   # la fiche en dernier
        return folder

    def recevoir(self):
        """{"recues", "ecartees", "erreur"}. Le curseur avance page par page : on reprend là où on s'est arrêté."""
        out = {"recues": 0, "ecartees": 0, "erreur": None}
        with self.verrou:
            r = self.pret("reception")
            if not r:
                out["erreur"] = "réception désactivée"
                return out
            etat, key = self.etat(), f"{r['url']}|{r['patch']}"
            cursor, touched = etat["curseurs"].get(key, 0), set()
            for _ in range(MAX_PAGES):
                query = urllib.parse.urlencode({"game": GAME, "patch": r["patch"], "cursor": cursor, "limit": PAGE})
                try:
                    reply = self.requete(r, "GET", "?" + query)
                    records, after = reply["records"], reply["next_cursor"]
                    exige(isinstance(records, list) and type(after) is int and after >= 0, "réponse")
                    for record in records[:PAGE]:
                        try:
                            touched.add(self.ranger(record, r["patch"]))
                            out["recues"] += 1
                        except ValueError:
                            out["ecartees"] += 1
                except urllib.error.HTTPError as error:
                    out["erreur"] = "code d'accès refusé" if error.code == 401 else f"erreur {error.code} du serveur"
                    break
                except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as error:
                    out["erreur"] = f"serveur injoignable ou réponse illisible : {error}"
                    break
                if not records or after == cursor:
                    break
                cursor = etat["curseurs"][key] = after
                ecrire_json(self.suivi, etat)
            for folder in touched:
                for old in sorted(folder.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)[GARDEES:]:
                    old.unlink(missing_ok=True)
                    old.with_name(old.stem + "_carte.png").unlink(missing_ok=True)
        return out

    def synchroniser(self):
        out = {}
        for name, work in (("envoi", self.envoyer), ("bilans", self.envoyer_bilans), ("reception", self.recevoir)):
            try:
                out[name] = work()
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:   # disque, fichier abîmé
                out[name] = {"erreur": f"{type(error).__name__} : {error}"}
        return out

    # -- suppression -----------------------------------------------------------------
    def supprimer(self):
        """Efface tes envois du serveur, coupe l'envoi, et ne renverra jamais les parties déjà là. -> erreur ou None"""
        with self.verrou:
            r = self.reglages()
            if not (r["url"] and r["jeton"]):
                return "le partage n'a jamais été activé ici : rien à effacer"
            self.regler(envoi=False)   # avant la requête : rien ne doit repartir derrière
            try:
                self.requete(r, "DELETE", "/mine")
            except urllib.error.HTTPError as error:
                return "code d'accès refusé" if error.code == 401 else f"erreur {error.code} du serveur"
            except (OSError, ValueError, http.client.HTTPException) as error:
                return f"serveur injoignable ou réponse illisible : {error}"
            etat = self.etat()
            etat["exclus"] = sorted(set(etat["exclus"]) | set(self.parties()))
            etat["file"], etat["envoyes"], etat["bilans"] = [], {}, {}
            ecrire_json(self.suivi, etat)
        return None


PARTAGE = Partage()
_fil = None
_fil_verrou = threading.Lock()


def en_fond():
    """Pour l'overlay : échange dans un fil à part, un seul à la fois. Ne fait rien si tout est désactivé."""
    global _fil
    with _fil_verrou:
        r = PARTAGE.reglages()
        if (r["envoi"] or r["reception"]) and not (_fil and _fil.is_alive()):
            _fil = threading.Thread(target=PARTAGE.synchroniser, daemon=True)
            _fil.start()
        return _fil


def main(argv=None, partage=PARTAGE):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Partage des parties (désactivé par défaut).")
    parser.add_argument("commande", choices=["etat", "regler", "envoyer", "recevoir", "synchroniser", "supprimer"])
    parser.add_argument("--url")
    parser.add_argument("--code")
    parser.add_argument("--patch")
    parser.add_argument("--envoi", choices=["oui", "non"])
    parser.add_argument("--reception", choices=["oui", "non"])
    args = parser.parse_args(argv)
    try:
        if args.commande == "regler":
            partage.regler(url=args.url, code=args.code, patch=args.patch,
                           envoi=args.envoi and args.envoi == "oui",
                           reception=args.reception and args.reception == "oui")
        if args.commande in ("regler", "etat"):
            r, etat = partage.reglages(), partage.etat()
            sent = etat["envoyes"].get(r["url"], {})
            print(f"envoi {'oui' if r['envoi'] else 'non'} | réception {'oui' if r['reception'] else 'non'}"
                  f" | serveur {r['url'] or '(aucun)'} | code {'réglé' if r['code'] else 'absent'} | patch {r['patch']}")
            print(f"parties à toi : {len(partage.parties())} | en file : {len(etat['file'])}"
                  f" | parties traitées pour ce serveur : {len(sent)} | reçues : {len(list(partage.recues.glob('*/*.json')))}")
            return 0
        if args.commande == "supprimer":
            error = partage.supprimer()
            print(error or "tes envois sont effacés du serveur ; l'envoi est désactivé")
            return 1 if error else 0
        results = partage.synchroniser() if args.commande == "synchroniser" else {
            args.commande: partage.envoyer() if args.commande == "envoyer" else partage.recevoir()}
        for name, result in results.items():
            print(name, ", ".join(f"{k} : {v}" for k, v in result.items() if v is not None))
        return 1 if any(x.get("erreur") and "désactivé" not in x["erreur"] for x in results.values()) else 0
    except (OSError, ValueError) as error:
        print(f"erreur : {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
