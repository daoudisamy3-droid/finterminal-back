# D252 (F24, F53) — la session Postgres tenue pendant les appels réseau

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la mesure.

Mesuré le **2026-12-25**, par analyse de l'arbre syntaxique de tout `app/`
(pas par `grep` — voir plus bas pourquoi c'est le point le plus important de
cette fiche).

## Ce que l'audit annonçait

F24 et F53 du rapport du 2026-12-19 : « connexion Postgres gardée pendant les
appels SEC, Yahoo, BCE et Monte-Carlo ». Aucune ligne, aucun compte — les
numéros de ligne du rapport portent sur le commit `70fc5bd` et ne désignent
plus rien.

## Deux mesures, et la PREMIÈRE ÉTAIT FAUSSE PAR TROP D'ÉTROITESSE

**Première instrumentation** — routes prenant `Depends(get_db)` *et* émettant
un `await` sur l'attribut d'un service nommé :

| | |
|---|---:|
| routes prenant `Depends(get_db)` | **42** |
| dont celles appelant aussi le réseau | **1** |

La seule trouvée : `ticker.py::get_relative_valuation`.

J'ai failli m'arrêter là et écrire que l'audit décrivait un défaut large pour
un seul point réel. **C'était faux.**

**Seconde instrumentation** — en ajoutant les services lus par
`request.app.state` (la forme que les routes portefeuille emploient) :

**19 fonctions de plus**, soit **20 au total** :

```
routes/discovery.py::sector_fundamentals
routes/fund.py::get_fund_scorecard
routes/fund.py::get_fund_committee
routes/portfolio.py::get_performance
routes/portfolio.py::get_risk
routes/portfolio.py::_risk_positions
routes/portfolio.py::get_dca_projection
routes/portfolio.py::get_historical_stress
routes/portfolio.py::_dividend_inputs
routes/portfolio.py::get_dividends_by_country
routes/portfolio.py::get_capital_gains
routes/portfolio.py::get_dividends_calendar
routes/ticker.py::get_relative_valuation
… (7 autres, le relevé complet est reproductible par le script ci-dessous)
```

### La leçon de méthode, et elle vaut au-delà de ce lot

Trois instruments successifs ont rendu **0**, **1**, puis **20**. Les deux
premiers ne mesuraient pas moins bien : ils mesuraient **autre chose**.

1. Un balayage des `async with … session` doublés d'un `await` sur un service :
   **0 résultat**. Parce que FastAPI ne tient pas la session dans un `async
   with` à l'intérieur de la route — il la tient par la DÉPENDANCE, pour toute
   la durée de la requête.
2. Un balayage des routes `Depends(get_db)` dont le corps `await`ait un service
   nommé : **1 résultat**. Parce que les services arrivent par un tuple
   (`fmp, _, yfsvc = services`) ou par `request.app.state`, pas sous leur nom.
3. L'arbre syntaxique, en acceptant les deux formes d'accès : **20**.

**Un relevé qui rend zéro n'est pas une absence de défaut, c'est souvent une
absence de mesure.** Le dépôt documente déjà ce travers sur ses compteurs
d'outils MCP, où un croisement destiné à écarter le bruit a perdu un compteur
qu'il ne connaissait pas. Ici le motif a perdu dix-neuf fonctions pour la même
raison : il ne cherchait qu'une des deux façons d'atteindre un service.

## Reproduire la mesure

```python
import ast
from pathlib import Path

trouves = []
for f in sorted(Path("app").rglob("*.py")):
    try:
        arbre = ast.parse(f.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        continue
    for n in ast.walk(arbre):
        if not isinstance(n, (ast.AsyncFunctionDef, ast.FunctionDef)):
            continue
        src = ast.unparse(n)
        tient = ("Depends(get_db)" in src or "AsyncSession" in src
                 or "async with engine.connect()" in src)
        if tient and "app.state" in src and "await" in src:
            trouves.append(f"{f}::{n.name}")
print(len(trouves), trouves)
```

## Ce que la correction demandera, et pourquoi elle n'est pas dans ce volet

Fermer la session **avant** l'appel réseau, puis la rouvrir si besoin — c'est
la méthode déjà appliquée au F10 de D249 sur `/health`, où la mesure a montré
2 connexions simultanées ramenées à 1.

Mais ici il s'agit de **vingt fonctions**, dont douze du module portefeuille,
qui est adossé à `transactions` — **la seule table non reconstructible du
dépôt**, sans migration et sans sauvegarde automatique. Y toucher à la hâte,
en fin de session, pour gagner des connexions de pool sur un service à un seul
utilisateur, serait un mauvais arbitrage. Le lot est donc nommé, mesuré et
laissé ouvert, avec son relevé reproductible — c'est-à-dire la partie du
travail qui se perd le plus facilement entre deux sessions.
