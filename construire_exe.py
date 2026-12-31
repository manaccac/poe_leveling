"""Fabrique dist/PoELeveling/. Relancer après une modification : tes parties et réglages de dist/ sont gardés.

`python construire_exe.py amis` fabrique dist/PoELeveling-amis.zip, sans rien de personnel."""
import ast
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AMIS = sys.argv[1:] == ["amis"]
BUILD, CIBLE = ROOT / "build", ROOT / "dist" / ("amis/PoELeveling" if AMIS else "PoELeveling")
# pas pour les amis : tes parties, les captures et les notes de mise au point
PERSONNEL = ("fleche/atlas/", "fleche/atlas_apercu", "fleche/exemple_atlas", "fleche/the_ledge", "hud/apercu",
             "hud/STATS", "hud/TRAJET", "hud/tools/", "fleche/Lancer", "hud/Lancer")

sources = [p for d in ("hud/hud", "fleche", "i18n") for p in (ROOT / d).glob("*.py") if not p.name.startswith(("test_", "mesurer", "rejeu"))]
locaux = {p.stem for p in sources} | {"i18n"}
modules = set()
for p in sources:
    for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            modules |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.level == 0:
            modules |= {n.module} | ({f"{n.module}.{a.name}" for a in n.names} if n.module in ("PIL", "tkinter", "ctypes") else set())
modules = sorted(m for m in modules if m.split(".")[0] not in locaux)

commande = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--windowed", "--name", "PoELeveling",
            "--distpath", str(BUILD / "dist"), "--workpath", str(BUILD / "work"), "--specpath", str(BUILD)]
for m in modules:
    commande += ["--hidden-import", m]
subprocess.run(commande + [str(ROOT / "lanceur.py")], check=True)

if AMIS:
    shutil.rmtree(CIBLE, ignore_errors=True)   # toujours à neuf : rien d'un essai précédent
CIBLE.mkdir(parents=True, exist_ok=True)
shutil.rmtree(CIBLE / "_internal", ignore_errors=True)
shutil.copytree(BUILD / "dist" / "PoELeveling", CIBLE, dirs_exist_ok=True)
suivis = subprocess.run(["git", "ls-files", "-z", "hud", "fleche", "i18n"], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8").split("\0")
for nom in filter(None, suivis):
    if AMIS and nom.startswith(PERSONNEL):
        continue
    arrivee = CIBLE / "app" / nom
    if nom.startswith("fleche/atlas/") and arrivee.exists():
        continue
    arrivee.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / nom, arrivee)
if AMIS:
    shutil.copy2(ROOT / "LISEZ-MOI.txt", CIBLE)
    shutil.copy2(ROOT / "reglages-map.png", CIBLE)
    print("Prêt :", shutil.make_archive(str(ROOT / "dist" / "PoELeveling-amis"), "zip", CIBLE.parent))
else:
    print("Prêt :", CIBLE / "PoELeveling.exe")
