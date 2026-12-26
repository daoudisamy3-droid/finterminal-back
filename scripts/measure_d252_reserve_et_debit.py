# -*- coding: utf-8 -*-
"""D252 — C1 (saturation), C2 (etendue), C3 (cout et determinisme), C4 (yahoo).

Aucune lecture de la base de production : l'engine est construit sur une URL
factice, uniquement pour LIRE ses parametres de reserve.
"""
from __future__ import annotations

import ast
import pathlib
import time

print("=" * 72)
print("C1 — LA SATURATION")
print("=" * 72)

from sqlalchemy.ext.asyncio import create_async_engine

moteur = create_async_engine(
    "postgresql+asyncpg://u:p@localhost/x", pool_pre_ping=True, future=True
)
pool = moteur.pool
taille = pool.size()
debord = pool._max_overflow
attente = pool._timeout
print(f"  parametres REELLEMENT en vigueur (aucun n'est ecrit dans le depot) :")
print(f"    pool_size      = {taille}")
print(f"    max_overflow   = {debord}")
print(f"    pool_timeout   = {attente} s")
print(f"    connexions simultanees MAXIMUM = {taille + debord}")
print()
print("  Point de saturation, par duree de tenue :")
for duree, nom in ((0.05, "une requete SQL seule"),
                   (1.67, "/summary, 4 lignes (mesure du depot)"),
                   (5.0, "un appel Yahoo lent"),
                   (20.0, "le timeout du front")):
    print(f"    {nom:<42} {taille + debord:>2} requetes simultanees epuisent la reserve,"
          f" la suivante attend {attente} s puis echoue")
print()
print(f"  --> le critere C1 (cent) est {'FRANCHI' if taille + debord < 100 else 'TENU'} :"
      f" {taille + debord} < 100")

print()
print("=" * 72)
print("C2 — L'ETENDUE : les routes qui TIENNENT la session pendant du reseau")
print("=" * 72)

# Les services qui font du reseau, tels que les routes les nomment.
RESEAU = ("yfinance", "edgar", "fmp", "finnhub", "fred", "ecb", "twelvedata",
          "finra", "cftc", "fx", "portfolio", "risk", "eia")

routes = []
for chemin in sorted(pathlib.Path("app/routes").glob("*.py")):
    arbre = ast.parse(chemin.read_bytes().decode("utf-8"))
    for n in ast.walk(arbre):
        if not isinstance(n, (ast.AsyncFunctionDef, ast.FunctionDef)):
            continue
        src = ast.get_source_segment(chemin.read_bytes().decode("utf-8"), n) or ""
        if "Depends(get_db)" not in src:
            continue
        # Un `await` sur un service reseau, DANS le corps.
        attend = [s for s in RESEAU if f"{s}." in src or f'"{s}"' in src]
        awaits = sum(1 for x in ast.walk(n) if isinstance(x, ast.Await))
        routes.append((chemin.name, n.name, awaits, attend))

tenues = [r for r in routes if r[3]]
print(f"  routes avec `Depends(get_db)` : {len(routes)}")
print(f"  dont au moins un service RESEAU nomme dans le corps : {len(tenues)}")
print()
for f, nom, aw, svc in sorted(tenues, key=lambda r: -len(r[3]))[:14]:
    print(f"    {f:<16} {nom:<34} {aw:>2} await  {','.join(svc[:4])}")
print()
print(f"  --> le critere C2 : {len(tenues)} routes, "
      f"{'chantier de STRUCTURE (>10)' if len(tenues) > 10 else 'correctif local (<=10)'}")

print()
print("=" * 72)
print("C3 — LE COUT DE /dca/projection, ET SON DETERMINISME")
print("=" * 72)

import importlib
mod = None
for nom in ("app.services.dca_projection", "app.services.dca", "app.services.portfolio_dca"):
    try:
        mod = importlib.import_module(nom)
        print(f"  module : {nom}")
        break
    except ModuleNotFoundError:
        continue
if mod is None:
    print("  module de projection INTROUVABLE — a chercher a la main")
else:
    fns = [n for n in dir(mod) if "project" in n.lower() or "simul" in n.lower()]
    print(f"  fonctions candidates : {fns}")
    src = pathlib.Path(mod.__file__).read_text(encoding="utf-8")
    print(f"  `random` importe   : {'import random' in src or 'from random' in src}")
    print(f"  `numpy.random`     : {'np.random' in src or 'numpy.random' in src}")
    print(f"  graine figee (seed): {'seed' in src}")

print()
print("=" * 72)
print("C4 — YAHOO : nos appels contre les requetes REELLEMENT emises")
print("=" * 72)
src = pathlib.Path("app/services/yfinance_service.py").read_text(encoding="utf-8")
print(f"  `limiter` dans le service yfinance : {'limiter' in src.lower()}")
print(f"  appels a `yf.Ticker(` : {src.count('yf.Ticker(')}")
print(f"  session curl_cffi     : {'curl_cffi' in src or 'self.session' in src}")
