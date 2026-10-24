# Phase 0 — plans de cession 10b5-1 sur le signal insiders

**Mesuré le 2026-10-24.** edgartools **5.49.0**, yfinance **0.2.66**, base
`finterminal-back@580ac52`.

Sonde : `scripts/measure_smart_money_10b5_1.py`, sept sous-mesures
positionnelles.

```
python -m scripts.measure_smart_money_10b5_1 ordre       --out <f> [--json <f>]
python -m scripts.measure_smart_money_10b5_1 form4       --out <f> [--json <f>]
python -m scripts.measure_smart_money_10b5_1 attribution --out <f> --from-json <f>
python -m scripts.measure_smart_money_10b5_1 impact      --out <f> [--json <f>]
python -m scripts.measure_smart_money_10b5_1 verdicts    --out <f> --from-json <f>
python -m scripts.measure_smart_money_10b5_1 forms35     --out <f> [--json <f>]
python -m scripts.measure_smart_money_10b5_1 yahoo       --out <f> [--json <f>]
```

`attribution` et `verdicts` sont **rejouables sans réseau** : elles relisent le
dump JSON de `form4` et d'`impact`. C'est ce qui permet de refaire l'arbitrage
du verdict sans retélécharger 276 dépôts.

**Décision adossée à ces mesures : `docs/smart-money-10b5-1.md`.**

### Ce qui borne la lecture de ces chiffres

- **Fenêtre glissante.** `form4`, `impact` et `forms35` sélectionnent les
  dépôts des N derniers jours. Un rejeu un autre jour rend d'autres comptes.
- **Le cap tronque, et les comptes par émetteur sont des PLANCHERS.** Sur CRWD
  (138 dépôts en fenêtre), DDOG (91) et MSFT (76), seuls les 40 plus récents
  sont lus. Le biais joue vers le sous-comptage, jamais vers la surestimation.
- **Deux tirages, pas un.** `form4` a été tiré deux fois le même jour. Le
  second a été **bridé par la SEC** — voir M8. Les comptes diffèrent, **les
  invariants non**.

---

## M1 — `ordre` : `EntityFilings` ne sait pas trier

| | mesuré |
|---|---|
| type de la collection | `EntityFilings` |
| expose `sort_by` | **False** |
| méthodes dont le nom contient « sort » | **aucune** |
| dépôts dans la fenêtre (CRWD, 180 j) | 138 |
| ordre natif décroissant | **True** (2026-10-23 → 2026-04-27) |

`_fetch_smart_money_sync` appelait `filings.sort_by([("filing_date",
"descending")])` dans un `try/except` muet, sous le commentaire « Tri DESC
explicite ». **L'appel levait `AttributeError` à chaque requête**, avalé en
`logger.debug`.

Le cap gardait quand même les dépôts récents, grâce au seul ordre natif —
**par chance, pas par garantie**. Si cet ordre changeait, le cap garderait les
plus **anciens**, et `window_days_effective` serait faux sans que rien ne le
dise.

**Corrigé** : tri par le code, avant le cap, sur des métadonnées déjà en main
(zéro appel réseau). Et la fixture `_FakeFilings` de `tests/test_edgar.py`
**exposait** un `sort_by` que la vraie classe n'a pas — elle rendait le défaut
invisible aux tests. Le nouveau test utilise une collection qui n'en a pas.

---

## M2 — `form4` : la case `<aff10b5One>` est-elle renseignée ?

8 émetteurs, fenêtre **180 j**, cap **40** dépôts par émetteur.

| sym | fenêtre | lus | err | True | False | None | open-mkt | omT | omF | omN |
|---|---|---|---|---|---|---|---|---|---|---|
| EOG | 45 | 40 | 0 | 1 | 39 | 0 | 4 | 1 | 3 | 0 |
| MPWR | 29 | 29 | 0 | 7 | 22 | 0 | 23 | 7 | 16 | 0 |
| CRWD | 138 | 40 | 0 | 29 | 11 | 0 | 34 | 29 | 5 | 0 |
| MSFT | 76 | 40 | 0 | 3 | 37 | 0 | 3 | 3 | 0 | 0 |
| NVDA | 38 | 38 | 0 | 8 | 30 | 0 | 10 | 4 | 6 | 0 |
| PLTR | 34 | 34 | 0 | 19 | 15 | 0 | 24 | 19 | 5 | 0 |
| DDOG | 91 | 40 | 0 | 30 | 10 | 0 | 39 | 30 | 9 | 0 |
| OXY | 15 | 15 | 0 | 0 | 15 | 0 | 1 | 0 | 1 | 0 |

**Totaux : 276 dépôts lus, 0 erreur.**

| | mesuré |
|---|---|
| case **renseignée** | **276 / 276 = 100,00 %** (97 `True`, 179 `False`, **0 `None`**) |
| case renseignée **sur le périmètre du signal** (dépôts à transactions open-market) | **138 / 138 = 100,00 %** (93 `True`, 45 `False`) |

### Le coût, et c'est le chiffre qui dissout le mur

| | n | médiane | p90 | max | **somme** |
|---|---|---|---|---|---|
| lecture du drapeau — **le surcoût réel du lot** | 276 | 0,000001 s | 0,000001 s | 0,000009 s | **0,0003 s** |
| `filing.obj()` — **déjà payé** par le signal existant | 276 | 0,097 s | 0,284 s | 0,484 s | 43,07 s |

**0,3 milliseconde cumulée sur 276 dépôts, et zéro appel réseau.** Le drapeau
est un attribut de l'objet que la route construit déjà. La jointure entre
`/insiders` (10,6 s) et `/ownership-filings` (5,9 s) n'a pas été refusée :
elle est **sans objet**.

### Le scan de footnotes sous-détecte

**22 désaccords** entre la case officielle et `detect_10b5_1_plan` appliqué aux
notes de bas de page. Ils vont **tous dans le même sens** : case `True`, scan
`False`. Le scan rate des plans que la case déclare ; jamais l'inverse.

La case prime, et edgartools la fait primer aussi
(`TransactionSummary.has_10b5_1_plan` lit `aff10b5_one` d'abord). Comme elle
est renseignée à 100 %, le repli par footnotes n'est **jamais atteint** sur ce
panel — il n'est donc pas utilisé par le lot.

---

## M3 — `attribution` : document ou transaction ? *(rejouable sans réseau)*

La case est au niveau du **document**. La recopier sur chaque transaction est
une attribution, pas une lecture : il faut mesurer ce qu'elle suppose.

| dépôts à transactions open-market | **138** |
|---|---|
| une seule transaction | 42 (**30,4 %**) |
| plusieurs | 96 (**69,6 %**), dont 76 avec la case à `True` |
| **codes mélangés (P et S dans le même dépôt)** | **0** |
| codes présents quand la case est `True` | **`{'S': 93}`** |

**Deux invariants, et aucun n'était supposé :**

1. **Aucun dépôt ne mélange achats et ventes.** La case n'a donc jamais à
   arbitrer entre une vente programmée et un achat dans le même document.
2. **La case cochée tombe toujours sur un code `S`** — jamais sur un achat,
   93 fois sur 93.

C'est ce qui rend la recopie légitime. Le champ servi s'appelle quand même
`filing_10b5_1_plan` : il dit le niveau auquel la donnée est connue, parce
qu'**un nom servi est une affirmation** (règle payée par le lot #172).

---

## M4 — `impact` : quelle part des cessions est programmée ?

16 émetteurs, fenêtre 180 j, cap 40.

| sym | ventes | progr. | % tx | valeur vendue ($) | dont programmée ($) | % val | achats progr. |
|---|---|---|---|---|---|---|---|
| EOG | 4 | 1 | 25,0 % | 8 080 325 | 1 270 974 | 15,7 % | 0/0 |
| MPWR | 79 | 38 | 48,1 % | 233 016 828 | 79 506 380 | 34,1 % | 0/0 |
| CRWD | 468 | 453 | 96,8 % | 396 604 385 | 356 108 029 | 89,8 % | 0/0 |
| MSFT | 17 | 17 | **100 %** | 68 137 680 | 68 137 680 | 100 % | 0/0 |
| NVDA | 32 | 10 | 31,2 % | 1 378 179 465 | 21 105 430 | **1,5 %** | 0/0 |
| PLTR | 95 | 70 | 73,7 % | 263 300 581 | 138 144 279 | 52,5 % | 0/0 |
| DDOG | 287 | 274 | 95,5 % | 306 480 275 | 266 925 822 | 87,1 % | 0/0 |
| OXY | 0 | 0 | — | 0 | 0 | — | **0/1** |
| TWLO | 66 | 32 | 48,5 % | 477 613 646 | 27 308 173 | **5,7 %** | 0/0 |
| SNOW | 94 | 90 | 95,7 % | 507 588 041 | 485 446 759 | 95,6 % | 0/0 |
| ROKU | 50 | 49 | 98,0 % | 28 327 650 | 28 228 109 | 99,6 % | 0/0 |
| NET | 321 | 321 | **100 %** | 245 132 374 | 245 132 374 | 100 % | 0/0 |
| AAPL | 37 | 34 | 91,9 % | 183 043 346 | 96 302 623 | 52,6 % | 0/0 |
| GOOGL | 6 | 4 | 66,7 % | 6 298 504 | 232 894 | 3,7 % | 0/0 |
| META | 124 | 119 | 96,0 % | 108 676 254 | 106 958 036 | 98,4 % | 0/0 |
| AMZN | 62 | 62 | **100 %** | 403 749 972 | 403 749 972 | 100 % | 0/0 |

| | total |
|---|---|
| transactions de vente | **1 742**, dont **1 574 programmées = 90,4 %** |
| valeur vendue | **4 614 229 325 $**, dont **2 324 557 535 $ programmée = 50,4 %** |
| **achats programmés** | **0** (le seul achat du panel, sur OXY, ne l'est pas) |

**90 % des transactions pour 50 % de la valeur.** Les deux comptes ne se
déduisent pas l'un de l'autre, d'où **deux séries servies** et non une. NVDA
et TWLO sont les cas qui le montrent : 31,2 % et 48,5 % des transactions
programmées, pour 1,5 % et 5,7 % de la valeur. **Les grosses cessions sont
discrétionnaires.**

---

## M5 — `forms35` : Forms 3 et 5, fenêtre 730 j

Fenêtre **730 jours** — le maximum accepté par l'endpoint. Mesurer un
formulaire **annuel** sur 180 jours aurait été injuste envers lui ; sur
180 j, le compte des Form 5 est d'ailleurs **0**.

| sym | Form 3 | tx | Form 5 | tx | Form 4 |
|---|---|---|---|---|---|
| EOG | 1 | 0 | 0 | 0 | 167 |
| MPWR | 1 | 0 | 0 | 0 | 132 |
| CRWD | 0 | 0 | 0 | 0 | 298 |
| MSFT | 4 | 0 | 0 | 0 | 256 |
| NVDA | 5 | 0 | **2** | 4 | 190 |
| PLTR | 3 | 0 | 0 | 0 | 154 |
| DDOG | 2 | 0 | 0 | 0 | 300 |
| OXY | 1 | 0 | 0 | 0 | 66 |

| | total |
|---|---|
| Form 3 | **17**, portant **0** transaction open-market |
| Form 5 | **2**, sur **un seul** émetteur et **un seul** initié |
| Form 4 | **1 563** |
| poids du Form 5 dans le flux | **0,13 %** |

### Les champs d'anomalie du schéma ne sont pas exposés

Cherchés sur tout l'arbre d'edgartools 5.49 :

| champ XML | occurrences |
|---|---|
| `form3HoldingsReported` | **0** |
| `form4TransactionsReported` | **0** |
| `notSubjectToSection16` | **0** |
| `deemedExecutionDate` | **0** |
| `dateOfOriginalSubmission` | **0** |

Les lire imposerait de parser le XML à la main, à côté d'edgartools.

### Le retard de déclaration, lui, est à portée — et n'est PAS livré

Mesuré au passage sur les Form 4 **déjà lus** (fenêtre 180 j, 433
transactions), sans aucun appel de plus :

| écart `filing_date − transaction_date`, jours **calendaires** | n |
|---|---|
| 0 | 4 |
| 1 | 87 |
| 2 | 192 |
| 3 | 35 |
| 4 | 87 |
| 5 | 28 |

médiane **2**, p90 **4**, max **5**. **28 transactions (6,5 %)** au-delà de 4
jours calendaires. Le délai légal étant de **2 jours ouvrés**, un drapeau
honnête demanderait des jours **ouvrés** et non calendaires.

Non livré : la feuille nomme les Form 144, 3 et 5, **pas** le Form 4. Candidat
pour un lot suivant.

---

## M7 — `yahoo` : `netSharePurchaseActivity` tient-il sa promesse hors US ?

La fiche annonce « Synthèse prête à l'emploi, **utile hors US** ».

### Hors US — 7 sur 7 ne servent rien

| ticker | achats | ventes | statut |
|---|---|---|---|
| AIXA.DE | 0 / 0 tx | `<NA>` / 0 tx | **RIEN** |
| RIO.L | 0 / 0 tx | `<NA>` / 0 tx | **RIEN** |
| NVO | 0 / 0 tx | `<NA>` / 0 tx | **RIEN** |
| 6525.T | 0 / 0 tx | `<NA>` / 0 tx | **RIEN** |
| MC.PA | 0 / 0 tx | `<NA>` / 0 tx | **RIEN** |
| SAP.DE | 0 / 0 tx | `<NA>` / 0 tx | **RIEN** |
| VOXR.DE | — | — | **LÈVE** `AttributeError: 'NoneType' object has no attribute 'text'` |

La cause est structurelle : Yahoo **dérive** cette synthèse des Form 4 de la
SEC. Hors des États-Unis il n'y a pas de Form 4, donc il n'y a rien.

Et ces zéros sont des **absences déguisées** : `Trans = 0` et `Sales = <NA>` à
côté d'un `Purchases = 0`. Les servir dirait « aucun initié n'a acheté » là où
la vérité est « on ne sait pas ». Doctrine `null ≠ 0`.

### Sur US — un doublon qui ne compte pas la même chose

| ticker | achats Yahoo | ventes Yahoo |
|---|---|---|
| EOG | **83 987 / 36 tx** | 54 204 / 4 tx |
| MPWR | 42 594 / 6 tx | 114 669 / 22 tx |
| CRWD | 126 453 / 18 tx | 1 561 973 / 117 tx |

Comparé au payload servi par `/insiders` pour EOG, même jour, fenêtre 180 j
(= 6 mois) :

| EOG | Yahoo | `/insiders` |
|---|---|---|
| actions vendues | 54 204 | **54 204** |
| vendeurs / transactions | 4 | **4** |
| actions **achetées** | **83 987** | **0** |

Les ventes concordent **à l'action près** — c'est bien la même source en
amont. Les achats, non : Yahoo range les **attributions et les exercices
d'options** dans ses « achats », que l'invariant du signal exclut
explicitement (« seuls les trades open-market, codes P/S »).

Servir les deux mettrait **deux chiffres contradictoires d'achats nets
d'initiés dans le même onglet**.

---

## M6 — `verdicts` : ce que le drapeau déplacerait *(rejouable sans réseau SEC)*

**A** = le signal tel qu'il est servi. **B** = les ventes programmées retirées
du périmètre.

| sym | A — verdict | bps | B — verdict | bps | change |
|---|---|---|---|---|---|
| EOG | NEUTRE `routine_selling` | 0,93 | NEUTRE `routine_selling` | 0,78 | |
| MPWR | DISTRIBUTION `abnormal_selling` | 41,59 | DISTRIBUTION `abnormal_selling` | 27,40 | |
| CRWD | DISTRIBUTION `abnormal_selling` | 15,04 | NEUTRE `routine_selling` | 1,54 | **oui** |
| MSFT | NEUTRE `routine_selling` | 0,17 | NEUTRE **`no_market_trades`** | — | **oui** |
| NVDA | NEUTRE `routine_selling` | 2,71 | NEUTRE `routine_selling` | 2,66 | |
| PLTR | DISTRIBUTION `abnormal_selling` | 5,57 | NEUTRE `routine_selling` | 2,65 | **oui** |
| DDOG | DISTRIBUTION `abnormal_selling` | 31,65 | DISTRIBUTION `abnormal_selling` | 4,09 | |
| OXY | NEUTRE `insufficient_breadth` | — | NEUTRE `insufficient_breadth` | — | |
| TWLO | DISTRIBUTION `abnormal_selling` | 118,80 | DISTRIBUTION `abnormal_selling` | 112,00 | |
| SNOW | DISTRIBUTION `abnormal_selling` | 44,21 | NEUTRE `routine_selling` | 1,93 | **oui** |
| ROKU | DISTRIBUTION `abnormal_selling` | 12,04 | NEUTRE `routine_selling` | 0,04 | **oui** |
| NET | DISTRIBUTION `abnormal_selling` | 21,13 | NEUTRE **`no_market_trades`** | — | **oui** |
| AAPL | NEUTRE `routine_selling` | 0,36 | NEUTRE `routine_selling` | 0,17 | |
| GOOGL | NEUTRE `routine_selling` | 0,02 | NEUTRE `routine_selling` | 0,02 | |
| META | DISTRIBUTION `abnormal_selling` | 0,66 | NEUTRE `routine_selling` | 0,01 | **oui** |
| AMZN | NEUTRE `routine_selling` | 1,51 | NEUTRE **`no_market_trades`** | — | **oui** |

**VERDICTS CHANGÉS : 8 / 16.** Dont **6 `DISTRIBUTION` → `NEUTRE`** (CRWD,
PLTR, SNOW, ROKU, NET, META).

**Et trois émetteurs sortiraient en `no_market_trades`** — `MSFT`, `NET`,
`AMZN` — c'est-à-dire « aucun initié n'a échangé sur le marché », alors qu'ils
ont vendu **68,1 M$**, **245,1 M$** et **403,7 M$** sur la fenêtre. 100 % de
leurs ventes étant programmées, les retirer vide la liste.

**C'est le refus.** Les seuils (10 bps, 9 vendeurs) sont calibrés sur
61 tickers dont les ventes programmées étaient comptées : changer le
numérateur sans recalibrer déplace le verdict en silence. Et fabriquer une
absence est pire qu'un verdict discutable, parce qu'une absence ne se voit
pas.

---

## M8 — le second tirage, et ce qu'il apprend

`form4` a été tiré **deux fois le même jour**. Le second a été bridé par le
débit de la SEC :

| | tirage propre | second tirage |
|---|---|---|
| dépôts lus | 276 | 236 |
| **erreurs de parse** | **0** | **12** (CRWD 1, PLTR 11) |
| émetteurs à 0 dépôt | 0 | **1** (DDOG) |
| dépôts exploitables | 276 | 224 |
| **case renseignée** | **100 %** | **100 %** |
| dépôts à open-market | 138 | 90 |
| **case renseignée sur ce périmètre** | **100 %** | **100 %** |
| **codes mélangés** | **0** | **0** |
| **codes quand la case est `True`** | **`S` ×93** | **`S` ×59** |
| `filing.obj()` le plus lent | 0,48 s | **40,19 s** |

**Les comptes bougent, les invariants non.** C'est sur les invariants — case
toujours renseignée, jamais de codes mélangés, jamais d'achat coché — que le
lot s'appuie, et ils sont confirmés par deux tirages indépendants.

**Le `filing.obj()` à 40,19 s est une confirmation en direct** de ce que la
doctrine du dépôt écrit déjà : *« edgartools n'est pas bornable de
l'extérieur — ne pas supposer qu'un appel finit vite parce qu'il finit vite
d'habitude. »* C'est précisément pourquoi
`OWNERSHIP_HARD_TIMEOUT_SECONDS` existe à côté de `PARSE_BUDGET_SECONDS`.

**Vu en passant** : edgartools avertit qu'un Form 4 sans document XML rendra
`DataObjectError` en **6.0** là où il rend `None` aujourd'hui. Vérifié — les
deux chemins tombent sur le même `failed += 1` dans `_fetch_smart_money_sync`.
Rien à corriger, mais à savoir avant la montée de version.
