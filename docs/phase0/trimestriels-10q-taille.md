# R2-2 — servir le témoin trimestriel 10-Q : profondeur et entité

Mesuré le 2026-11-23 depuis le pilote local, sur l'archive `companyfacts.zip`
de la SEC (lue le même jour pour R2-0) :

    python -m scripts.measure_trimestriels_10q_taille --archive mesures/companyfacts.zip

Sortie : `docs/phase0/trimestriels-10q-taille.json`. Le module mesuré est
`app/services/xbrl_quarters.py` tel que R2-1 l'a livré, plus la coupe
(`limit_depth`) et la fusion (`merge_reporting_entity`) de R2-2.

## 1. La profondeur servie

Les vingt émetteurs des panels de R2-0 et R2-0b, payload au format SERVI
(JSON compact, comme Starlette), cinq concepts :

| fins de trimestre par concept | pire cas (octets) | titre |
|---|---|---|
| 8 | 11 419 | MSFT |
| 12 | 16 899 | MSFT |
| 20 | 27 862 | MSFT |
| 40 | 54 779 | MSFT |
| 80 | 99 570 | MSFT |
| historique entier | 99 419 | MSFT (73 fins) |

L'historique le plus long du panel compte **74 fins** (CAT, EOG, HD, JNJ, JPM,
NUE, VZ). **Décision : 12 par défaut (trois ans, 17 Ko au pire), 80 au plus**
— 80 couvre l'historique entier de chacun sous le plafond MCP de 200 Ko.
La coupe se fait après le cache : le jeu caché reste entier, `counts` se
recompte sur la fenêtre servie et `quarter_ends_available` dit ce qui reste
derrière.

Pourquoi une route à part et pas un bloc de `/fundamentals/long` : ce payload
est relu par `/quality`, `/dcf`, `/valuation-bands` et `/shareholder-returns`,
et l'historique entier du témoin y aurait ajouté jusqu'à 100 Ko. Côté MCP, le
témoin passe par `ticker_fundamentals_long(period="quarters_10q")`, comme le
TTM par `period="ttm"` : même famille, aucun outil de plus, aucun compteur
`list_tools()` à déplacer.

## 2. XOM : deux entités, et il faut les deux

Le CIK de `company_tickers.json` pour XOM est la holding (`0002115436`). Elle
ne porte aucun rapport annuel, d'où la substitution par `cik_resolution` pour
`/fundamentals/long` (`0000034088`). Pour les trimestres, ni l'un ni l'autre
ne suffit :

| entité | fins de trimestre (`revenues`) | plus récentes |
|---|---|---|
| `0002115436` (holding, table) | 4 | 2026-09-30, 2026-06-30, et leurs comparatifs 2025 |
| `0000034088` (Exxon Mobil Corporation) | 37 | 2026-03-31, puis jusqu'à 2017 |
| fusion | **39** | 2026-09-30 (113 164 M$, holding), 2026-06-30 (holding), 2026-03-31 (85 138 M$, ancienne entité) |

Servir la table seule taisait l'historique ; servir l'entité substituée
taisait les deux derniers trimestres. **Fusion**, sur le modèle de l'index des
dépôts (`docs/cik-cinq-familles.md`) : la table garde chaque fin qu'elle
porte, l'autre comble, chaque point porte son `cik`. Les valeurs communes aux
deux entités, tous concepts confondus : **6 comparées, 6 concordantes, 0
contradiction**. Une seule contradiction et rien n'est fusionné
(`not_merged_reason: "overlap_contradicted"`) : la preuve de la résolution
porte sur les rapports annuels, ce recoupement-ci est le seul qui porte sur
les trimestres servis.

Comptes du témoin fusionné, `revenues` : 30 trimestres déclarés, 9 quatrièmes
trimestres nommés à `null`, 0 refus d'échelle, 0 cumul.

## 3. Ce que ça ne fait pas

- La fusion ne se déclenche que quand le CIK de la table ne porte aucun
  rapport annuel (la règle de `cik_resolution`, inchangée). CLBK et DMRC, les
  deux autres substitutions connues, passent par le même chemin ; leurs gels
  de test ne portent que leurs derniers faits, la fusion n'y est donc vérifiée
  que sur sa forme.
- Le cache est celui des fondamentaux (7 jours) : un 10-Q déposé hier peut
  attendre jusqu'à une semaine, comme l'annuel.
- Aucun TTM, aucun quatrième trimestre, aucune croissance : R2-0 et R2-0b
  l'ont refusé sur mesure.
