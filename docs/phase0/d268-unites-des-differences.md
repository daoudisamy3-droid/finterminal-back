# D268 — l'unité d'une DIFFÉRENCE n'est pas celle de ses termes

Mesuré le 2026-12-25. Deux familles de défauts, qui ne se corrigent pas de la
même façon.

## Étiquettes fausses, valeurs justes

Un écart de deux taux est en **points de pourcentage**, pas en pourcent. Mesuré
sur le payload de `/macro/us/curve` au **2026-12-22**, et la preuve tient **dans
ce payload seul** :

```
curves.as_of.nominal :  10Y = 5,02    2Y = 4,85    3M = 4,45     -> des POURCENTS
spreads              :  10Y_2Y = 0,17 = 5,02 − 4,85
                        10Y_3M = 0,57 = 5,02 − 4,45              -> des POINTS
```

Un seul champ `unit: "percent"` en tête couvrait les **deux** blocs. C'est une
contradiction entre deux champs servis — le seul type de défaut que la doctrine
du dépôt autorise à trancher sans hésiter.

Le mot existait déjà dans le vocabulaire du dépôt : `percentage_points`, employé
**une seule fois**, sur `SAHM_RULE` (`macro_extended.SERIES`). Ce lot en fait la
règle, dans un module unique — `app/services/unit_labels.py` — plutôt que quatre
chaînes écrites à la main.

Quatre chemins, le même défaut :

| site | ce qui était servi | ce qui est ajouté |
|---|---|---|
| `macro_extended.build_curve` | `unit: percent` pour les deux blocs | `curves_unit`, `spreads_unit` |
| `euro_curve` | `unit: percent_per_annum` idem | `curves_unit`, `spreads_unit` |
| `alfred_revisions` | `unit` de la série sur `revision = latest − first` | `revision_unit` |
| `routes/macro.py` | l'unité du **registre** quelle que soit `units` | `unit_served` |

Le dernier est le plus net : **le code portait déjà un commentaire qui le
reconnaissait** — « `units` (transformation FRED) peut changer l'unité servie :
`pc1` rend des % ». Le commentaire disait vrai, le champ non. `unit` reste
l'unité de la série (contrat inchangé) et `unit_served` dit celle des valeurs
réellement rendues. Un croisement que deux règles séparées auraient manqué :
`chg` sur un taux rend des **points**, parce que `chg` fait une différence.

**Rien n'est converti. Les valeurs ne bougent pas.** Le module nomme.

## Valeurs fausses — un « pourcentage d'un pourcentage »

`refinery_utilization` est un taux d'utilisation, **déjà en pourcent**, et sa
variation était servie en pourcent. Mesuré sur le relevé réel enregistré en §7
de `docs/phase0/eia-energy.md` (96,8 % contre 97,8 % la semaine d'avant et
93,3 % un an avant) :

| | servi (% d'un %) | juste (POINTS) | écart |
|---|---:|---:|---:|
| `change_1w` | −1,02 % | **−1,00** | 0,0225 |
| `change_1y` | +3,75 % | **+3,50** | **0,2513** |

Le piège de la semaine est que les deux nombres **se ressemblent** (−1,02 contre
−1,0), donc l'erreur est presque invisible ; sur l'année elle vaut 0,25 point.

**Et le défaut de fond est pire que l'écart : un « % d'un % » dépend du
NIVEAU.** La même hausse de 1,0 point sort à **+1,67 %** depuis 60 %, **+1,25 %**
depuis 80 % et **+1,03 %** depuis 96,8 % — le même mouvement physique sous trois
chiffres, donc un chiffre qui n'est **pas comparable avec lui-même dans le
temps**.

Correctif : la règle du dépôt, `build_enriched_indicator(is_rate_like=True)`,
appliquée sur un troisième chemin — la variation relative sort `null` avec
`rate_like_change_is_in_points`, la variation **absolue** est servie. La
condition se dérive de `metric.unit`, **jamais d'une seconde liste** à tenir en
phase (leçon du registre de `macro_extended` et des trois dictionnaires de
`fred.py`). `refinery_utilization` est la seule des dix métriques en pourcent.

**Et `change_1y` était calculé puis JETÉ** (`_, change_1y_pct, ... = _change(...)`).
Mettre la relative à `null` sans elle aurait laissé la ligne sans aucune
variation d'un an : le vide à la place d'un chiffre faux, quand le chiffre juste
était déjà là.

## Vérifications — et la leçon, qui s'est répétée

- `tests/test_d268_unites_des_differences.py` — **46 tests**.
- **Défis, et ce qu'ils ont trouvé :**
  - reposer le « % d'un % » → **1 test tombe** ;
  - rejeter à nouveau `change_1y` → **1** ;
  - `is_percent_like` par sous-chaîne → **1** (`percentage_points` contient le
    mot « percent » et serait pris pour un pourcentage) ;
  - retirer `unit_served` de la route → **0 d'abord**. La fonction pure était
    verrouillée, **son câblage non**. Quatre tests de route écrits ensuite, le
    même défi en fait tomber **4** ;
  - retirer les unités par bloc de la courbe US → **0 d'abord**, mon test lisant
    le **code source** et non le payload. Réécrit sur `build_curve` avec les
    valeurs réelles du 2026-12-22, le défi en fait tomber **1**.
- **C'est la deuxième fois dans la même journée** (après D275) qu'un défi révèle
  un test qui n'éprouve pas le correctif. La forme du piège change — fonctions
  d'aide écrites dans le test, puis lecture du code source, puis absence de test
  de câblage — le fond non : *un test qui ne tombe pas quand on repose le défaut
  ne teste pas le correctif.*
- `-k "d268 or macro or curve or euro or alfred or revision or eia or energy"` →
  **534 passed**.
- **Un faux pas à noter** : j'ai employé `git checkout app/routes/macro.py` pour
  défaire un défi, ce qui a effacé **tout** mon travail sur ce fichier, pas
  seulement le défi. Repéré par un `grep` de contrôle, réécrit. Un défi se défait
  par la copie de sauvegarde qu'on a prise avant, jamais par `git checkout`.
