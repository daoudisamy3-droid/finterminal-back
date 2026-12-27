# D291 — cinq routes tiennent leur connexion pendant le réseau : critères posés AVANT la mesure

**Poussé avant toute mesure.** D290 a rendu la connexion Postgres de huit routes
avant leur appel réseau, et nommé cinq qu'une ligne dans la route ne suffisait
pas à libérer : `get_benchmark` (**20,27 s** de bout en bout à froid en
production), `get_performance`, `get_relative_valuation` (**39,17 s**),
`sector_fundamentals` (6,46 s) et `get_sizing`. La file dit pourquoi : la
session part DANS la fonction qui fait le réseau, ou la base est lue APRÈS lui.

La durée de bout en bout mesurée par D290 ne dit pas **combien** d'appels réseau
partent pendant que la connexion est prise, ni lesquels. C'est ce que ce lot
mesure d'abord.

## La mesure

`python -m scripts.measure_d291_connexion_pendant_reseau` appelle les cinq
fonctions de route **hors réseau**, avec une session-sonde et des doublures de
réseau qui ne font que noter, à chaque appel, **si la session tient à ce
moment-là une connexion**. Une `AsyncSession` prend une connexion à sa première
requête et la garde jusqu'à `close()` : la sonde suit exactement cette règle
(tenue après `execute`, rendue après `close`).

Sont comptés comme « réseau » : yfinance, le change, la BCE, le service de
risque (qui lit des séries de cours), EDGAR (cadres, correspondance CIK, cœur
de valorisation, pairs) et le cache Redis. La sortie se fige dans
`docs/phase0/d291-connexion-pendant-reseau-avant.json` puis `-apres.json`.

## Les quatre critères

### C1 — combien d'appels réseau partent avec une connexion tenue ?

**Décision posée d'avance** : après le correctif, **zéro** sur les cinq routes.
Une seule route au-dessus de zéro et elle sort du lot, nommée avec la raison.

**Réfutation possible** : si une route est déjà à zéro AVANT tout correctif, la
file l'a mal classée et on ne la touche pas (une ligne ajoutée sans effet mesuré
est une ligne de trop).

### C2 — la correction change-t-elle ce qui est SERVI ?

**Mesure** : l'empreinte sha256 du payload de chaque route, avant et après, sur
les mêmes doublures et le même jour.

**Décision posée d'avance** : un seul octet de différence et le correctif est
faux.

### C3 — une doublure de test doit-elle être réécrite ?

Même critère que C4 de D290, repris tel quel : si un seul test existant doit
être réécrit pour accommoder le correctif, c'est le correctif qu'on revoit.

### C4 — une lecture faite APRÈS un appel réseau peut-elle être remontée ?

Pour chaque lecture placée après le réseau : soit elle se remonte en tête (lire
tout, puis appeler), soit elle dépend d'un résultat du réseau. Dans le second
cas, la connexion est reprise pour cette seule lecture **et rendue aussitôt** —
ce qui compte est qu'aucun appel réseau ne parte pendant qu'elle est prise, pas
que la base soit lue une seule fois.

## Les résultats (mesurés le 2026-12-27, après la pose des critères)

| route | appels réseau avec connexion tenue, AVANT | APRÈS | lectures avant → après |
|---|---:|---:|---|
| `get_benchmark` | **41 / 41** | **0 / 41** | 4 → 2 |
| `get_performance` | **70 / 70** | **0 / 70** | 4 → 2 |
| `get_relative_valuation` | **11 / 11** | **0 / 11** | 3 → 3 |
| `sector_fundamentals` | 10 / 18 | **0 / 18** | 2 → 2 |
| `get_sizing` | 7 / 8 | **0 / 8** | 2 → 2 |

Gels : `d291-connexion-pendant-reseau-avant.json` (code de `main` à `eff4038a`)
et `-apres.json`.

**C1 — tenu** : zéro sur les cinq routes. Aucune n'était déjà à zéro, donc
aucune n'a été touchée sans effet mesuré.

**C2 — tenu, après une correction de la MESURE et non du code.** Le premier
passage donnait une empreinte différente pour `/performance`. Rejoué deux fois
sur le MÊME code à trois secondes d'écart : seul `computed_at` change, c'est
l'heure du calcul. La sonde l'écarte désormais de l'empreinte et le dit ; les
cinq payloads sont alors identiques octet pour octet avant et après. Le relevé
et la session rendent aussi le même payload de `/benchmark` sur le portefeuille
réel du 2026-08-23 (`tests/test_d291_connexion_pendant_reseau.py`).

**C3 — tenu** : aucun test existant réécrit (669 passés sur les fichiers qui
touchent ces routes, D290 et D252 compris).

**C4 — deux lectures ne se remontent pas, et c'est la mesure qui l'a dit.**

- `/benchmark` et `/performance` : les deux seules lectures de leur pile
  (`transactions`, puis `universe` pour le bloc sectoriel de `/summary`) se
  remontent en tête. Un relevé (`PortfolioReads`) les fait AVANT le réseau, la
  route rend sa connexion, et le service lit le relevé au lieu de la base —
  **ses méthodes ne changent pas**. Effet de bord mesuré : `transactions` était
  relue TROIS fois par appel, elle l'est une fois.
- `/sizing` : la file la disait contrainte par l'ordre. **La mesure corrige la
  file** : la lecture tardive (`universe`, après le risque) ne tenait AUCUN appel
  réseau — c'étaient les 7 plans de splits de `_risk_positions`, lus AVANT la
  fermeture de D290, qui partaient connexion tenue. La connexion est maintenant
  rendue dans `_risk_positions`, entre la lecture et les splits, ce qui corrige
  aussi `/risk` et `/dca/projection` qui l'appellent.
- `/relative-valuation` et `/markets/sector-fundamentals` : le secteur de chaque
  émetteur dépend des CIK que les cadres SEC renvoient, il ne se lit pas avant
  eux. La connexion est reprise pour cette seule lecture et rendue aussitôt
  (dans `_sector_distributions`) ; la route de valorisation relative rend la
  sienne après les pairs et le secteur, avant le cœur EDGAR.

## Ce que ce lot ne fera pas

- **Aucune écriture, aucune migration, aucun changement de contrat d'API.**
- Pas de réécriture de `get_db` ni de retrait de `Depends(get_db)` : c'est la
  couture par laquelle les tests substituent leur session (D252, D290).
- Pas de mesure en production : la sonde dit si une connexion est tenue PENDANT
  un appel réseau, pas combien de temps ; la durée réelle se relit au MCP après
  déploiement, comme D290 l'a fait.
