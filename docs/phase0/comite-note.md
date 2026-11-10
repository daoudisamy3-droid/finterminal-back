# Phase 0 — lot 11, le comité noté : ce qu'une affirmation peut nommer comme variable

Mesuré le **2026-11-10** vers 02:20 UTC, par le MCP FinTerminal (l'API de
production n'est pas joignable d'un script de session cloud). Les lectures sont
figées dans `docs/phase0/comite-note-mesures.json` ; la sonde les relit :

```
python -m scripts.measure_comite_note [--json <f>]
```

Test : `tests/test_measure_comite_note.py` verrouille la propriété qui commande
le lot (§1) et les nombres de ce document.

## 0. Ce que le lot demande, et la question qu'il ne pose pas

La cellule du lot 11 : chaque argument du haussier et du baissier devient une
**affirmation falsifiable** — variable, seuil, horizon, et l'outil FinTerminal
qui la tranchera — inscrite en ajout seul et **résolue par le code à
l'échéance**. La mécanique du lot 1, appliquée aux arguments.

Elle ne dit pas **quand** le code lit la variable. Deux lectures sont possibles :
à l'échéance, par un job qui fige la valeur ; ou plus tard, à la demande, en
relisant l'historique servi. Elles ne rendent le même verdict que si
l'historique servi ne se réécrit pas. **Il se réécrit**, et la mesure dit de
combien.

## 1. Un NIVEAU de cours dérive à chaque dividende ; un RENDEMENT TOTAL jamais

`ticker_ohlcv` sert en `1day`, `1week` et `1month` une clôture ajustée des
dividendes (`adjustment_rule.default = source_adj_close`, servi dans le
payload). Chaque détachement multiplie **toutes** les clôtures antérieures par
`1 - D/P`. Deux conséquences, l'une algébrique, l'autre mesurée :

- **le rapport de deux clôtures antérieures à un détachement ne bouge pas** : le
  facteur se simplifie. Un rendement relu sur la série servie est donc un
  rendement **total**, et il est le même quel que soit le jour où on le relit.
  Verrouillé par `test_a_total_return_read_on_the_adjusted_series_never_drifts` ;
- **un niveau, lui, baisse à chaque détachement postérieur.** Mesuré sur la
  série servie le 2026-11-10, écart entre la clôture servie et la clôture brute
  du même mois :

| titre | décembre 2024 | octobre 2025 | juillet 2026 |
|---|---:|---:|---:|
| RIO (USD) | **10,47 %** (52,73 servi, 58,90 brut) | 4,73 % | 2,06 % |
| EOG (USD) | **6,21 %** | 2,91 % | 0,62 % |
| AIXA.DE (EUR) | 1,49 % | 0,26 % | 0,00 % |
| MPWR (USD) | 1,29 % | 0,65 % | 0,15 % |

« RIO ≥ 55 $ fin décembre 2024 » était **vraie** (58,90 $ brut) et se lit
**fausse** aujourd'hui sur la série servie (52,73 $). Rien ne casse, aucune
erreur ne sort : le verdict change en silence au prochain dividende.

**Contrôle de la reconstitution** : la bougie d'août 2026 de RIO est servie
avec une ouverture à deux décimales (95,55), celle de juillet à quatorze
(90,58096939…) — la frontière entre brut et ajusté se voit dans le payload, au
mois du dernier détachement (2026-08-14), là où la sonde la place.

## 2. Rendement de PRIX ou rendement TOTAL : 23 fenêtres sur 192 changent de côté

Un seuil de rendement écrit sans dire lequel se tranche selon la série relue.
Fenêtres glissantes sur les bougies mensuelles complètes (décembre 2024 à
octobre 2025 → octobre 2026), horizons 3, 6 et 12 mois, seuils fixés AVANT la
mesure : −15 %, 0, +5 %, +10 %, +20 %.

| titre | fenêtres | basculées | écart total − prix, 6 mois | écart, 12 mois |
|---|---:|---:|---:|---:|
| RIO | 48 | **12** | 0 à 6,62 pts | 5,67 à 10,49 pts |
| EOG | 48 | **7** | 1,36 à 2,46 pts | 3,01 à 4,69 pts |
| AIXA.DE | 48 | 2 | 0 à 1,82 pt | 0,60 à 4,96 pts |
| MPWR | 48 | 2 | 0,22 à 0,66 pt | 0,79 à 2,02 pts |
| **total** | **192** | **23 (12 %)** | | |

**Le cas qui touche le lot de plein fouet** : RIO, juillet → octobre 2026,
**−13,59 % en rendement total, −15,37 % en prix**. Le baissier écrit au format
pre-mortem « la ligne a touché −15 % » : l'affirmation est vraie ou fausse
selon la série. MPWR basculerait aussi, dans l'autre sens et de 0,13 point
(−14,91 % contre −15,04 %).

L'écart n'est pas un bruit : il vaut le rendement du dividende de la fenêtre,
donc il est **systématique** sur les titres à dividende — RIO et EOG sont deux
des lignes du portefeuille réel.

### L'approximation, nommée

Le brut n'est pas servi en `1month` : la sonde le reconstitue en remontant
depuis la dernière bougie, en prenant pour `P` la clôture brute du MOIS du
détachement et non celle de la veille. Erreur du second ordre (un rendement de
2 % sur un cours décalé de 10 % se trompe de 0,2 point de rendement). Elle ne
touche que le rendement de prix et les niveaux bruts ; **le rendement total
est exact**, il ne passe pas par la reconstitution.

## 3. Ce que chaque outil permet de trancher APRÈS COUP

Lu dans les descriptions servies des outils le 2026-11-10 (et non mesuré, sauf
la première ligne) :

| variable | outil | relisible plus tard ? | pourquoi |
|---|---|---|---|
| rendement total d'un titre | `ticker_ohlcv` `1day` | **oui, exact** — mesuré §1 | facteur simplifié ; échéance sur une séance CLOSE (`partial_candles.last`) |
| niveau de cours | `ticker_ohlcv` `1day` | **non** — mesuré §1 | dérive jusqu'à 10,47 % en 23 mois |
| rendement de prix | `ticker_ohlcv` `1hour` | non au-delà de 730 jours | seule granularité non ajustée des dividendes ; dernière barre de séance tronquée (15:30 à New York) |
| consensus EPS / CA | `ticker_estimate_revisions` | **oui**, depuis le 2026-09-06 | notre propre capture quotidienne ; **périmètre du job seulement**, `series: []` ailleurs |
| surprise de résultats | `ticker_earnings_surprises` | oui, datée par publication | deux formes sans clé commune selon `source` |
| objectif de cours | `ticker_price_target` | **non** | instantané sans date : à capturer à l'échéance |
| position courte | `ticker_short_interest` | oui, datée (`settlement_date`) | 11 à 25 jours de retard ; US seulement |
| série macro US | `macro_us_series` | **non** | dernière révision seulement, aucun millésime servi |

**Trois familles sur huit ne se relisent pas.** Pour elles, le job de
résolution doit lire **le jour de l'échéance** et figer la valeur, comme le
lot 1 fige le prix d'entrée — ou l'affirmation doit être refusée à la saisie.

## 4. Ce qui n'existe pas encore dans le dépôt

- **Aucune liste figée de risques.** La cellule veut que le « risque absent du
  dossier » exigé du baissier soit vérifié par le code (« son étiquette n'est
  pas dans la liste figée des risques »). `grep` sur `app/` : zéro liste,
  zéro taxonomie de risques. Lecture retenue par défaut, et c'est la seule qui
  ne demande aucun jugement de modèle : la liste figée est **celle du dossier**,
  inscrite en ajout seul AVANT que le baissier écrive ; le code vérifie
  l'appartenance littérale d'une étiquette, rien d'autre.
- **Aucune affirmation à noter** : le livre fictif du lot 1 porte **0**
  proposition (`/health` : `fund_valuation` en `no_rows`, `rows_expected.count`
  0 le 2026-11-10). Le seuil de 25 soldes de la cellule (repris du lot 1, erreur-
  type d'une proportion ≤ 10 points) ne sera pas atteint avant longtemps, et le
  classement Elo restera à poids nul jusque-là — c'est la bonne réponse, pas
  un défaut.

## 5. Ce que le lot 11 reçoit

1. **Une affirmation de cours s'écrit en RENDEMENT TOTAL, jamais en niveau.**
   `return_basis: "total"` dans l'affirmation, résolu sur la série servie : la
   seule lecture qui ne dépend pas du jour où on la relit. Un niveau
   (« ≥ 55 $ ») est refusé à la saisie — ou converti en rendement au cours de
   l'inscription, qui est connu à cet instant.
2. **Un pre-mortem « −15 % » se lit en rendement total aussi**, et le payload
   dit lequel : sur RIO, l'autre lecture inverse le verdict.
3. **Résolution à l'échéance pour les familles §3 qui ne se relisent pas**
   (objectif de cours, macro), par un job planifié, avec son seuil d'âge dans
   `/health` et son watchdog — les trois, ou rien. Les autres se tranchent à la
   demande.
4. **Découpage** :
   - **11a** — cette Phase 0 ;
   - **11b** — le registre : table en ajout seul, script local d'inscription
     (le modèle de `scripts/record_proposal.py`), garde qui refuse une variable
     hors catalogue, un niveau de cours, un horizon hors bornes ;
   - **11c** — la résolution et la notation : job, taux de réussite et Elo par
     agent, poids nul avant 25 soldes, inversion des rôles ;
   - **11d** — la liste figée de risques du dossier et la règle du baissier.

## 6. Ce que cette Phase 0 ne mesure pas

- l'ampleur des **révisions FRED** (aucun millésime n'est servi par le MCP) ;
- la stabilité des **probabilités filtrées** de l'axe stress d'une semaine sur
  l'autre (le modèle est réestimé à chaque calcul — à mesurer avant d'en faire
  une variable d'affirmation) ;
- les **places hors panel** : quatre titres, dont un hors US ; un titre coté en
  sous-unité (pence) suit une autre règle d'ajustement
  (`rebuilt_from_close_and_dividends`) que la sonde ne couvre pas.
