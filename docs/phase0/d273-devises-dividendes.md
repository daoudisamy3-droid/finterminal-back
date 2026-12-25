# D273 — trois devises se rencontrent dans le rapport reçu / brut

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Mesures du **2026-12-25**, inscrites par l'audit des unités
(`docs/phase0/audit-unites-2026-12-25.md`).

## 1. Le triangle, et le côté qui manquait

Le rapprochement des dividendes et la fiche fiscale divisent un **reçu** par un
**brut dû**. Trois devises entrent dans ce seul quotient :

| terme | d'où il vient | sa devise |
|---|---|---|
| `received_native` | la transaction `DIVIDEND` saisie | celle du **paiement** |
| `currency` servie | les ordres `BUY`/`SELL` de la ligne | celle de l'**ordre** |
| `gross_due_native` | montant par action × quantité détenue | celle de la **cotation** |

`tax_sheet` comparait **déjà** le paiement à l'ordre
(`reason: "currency_mismatch"`), et ce test est juste. Mais `gross` ne vient
d'aucun des deux : il vient de la **cotation**. Quand les ordres et le paiement
s'accordent et que la cotation est en pence, l'ancien test **passe**, et le
rapport sort faux d'un facteur **exactement 100** — donc parfaitement plausible.

## 2. Ce que le portefeuille d'aujourd'hui dit

Mesuré en production le 2026-12-25 sur `/portfolio/tax-sheet`, quatre dividendes
jugés :

| ticker | ISIN | `currency` | `received_over_gross` | `proves_no_french_levy` |
|---|---|---|---:|---|
| RIO | US7672041008 | USD | 0,9782 | vrai |
| AIXA | DE000A0WMPJ6 | EUR | 0,7323 | faux |
| VOXR | CA92919F1036 | USD | 0,7239 | faux |
| EOG | US26875P1012 | USD | 0,8277 | vrai |

**Les trois devises coïncident sur les quatre lignes.** Le contrôle ne change
donc **aucun chiffre servi** aujourd'hui : il garantit qu'il n'en changera pas en
silence. C'est la raison d'être d'une dette latente.

Le seuil qui bascule le verdict est `threshold: 0,814`. Un rapport faux d'un
facteur 100 le franchit ou le manque selon le sens, et dans les deux cas
`proves_no_french_levy` devient une affirmation sans fondement.

## 3. Ce qui est fait

### a. La devise de cotation est LUE, sans appel réseau de plus

`load_quote_currencies` lit `get_info(...)["currency"]` — la **même** lecture que
`committee_pass`, sous le TTL `profile` de 7 jours, chargée en parallèle des
deux autres cartes dans `_dividend_inputs`. La devise d'une cotation ne change
pas d'une semaine à l'autre ; quand elle change, c'est que la place a changé,
donc le reste de la ligne aussi.

**Jamais la chaîne vide.** Comparée à une autre chaîne vide, elle serait un
accord : deux sources muettes se confirmeraient l'une l'autre. C'est `null ≠ 0`
appliqué à une devise.

### b. Le statut du couple est SERVI, rien n'est converti

`app/services/currency_compare.py`, cinq statuts :

| statut | sens |
|---|---|
| `match` | les deux coïncident, le rapport est sans unité |
| `quote_is_a_minor_unit_of_order_currency` | pence contre livres — facteur **100** |
| `order_is_a_minor_unit_of_quote_currency` | l'inverse |
| `currency_mismatch` | deux devises sans rapport d'échelle connu |
| `unknown` | l'une des deux n'est pas servie — **ce n'est PAS un accord** |

**Seul `match` autorise le rapport.** Rien n'est converti : laquelle des deux
unités est la bonne ne se déduit pas de l'écart, et appliquer un facteur 100 au
jugé reviendrait à décider pour la source.

**L'ORDRE DES TESTS DANS `compare` PORTE LA CORRECTION.** L'égalité insensible à
la casse est testée **après** les sous-unités. Dans l'autre ordre, `GBp` contre
`GBP` sortirait `match` et le facteur 100 passerait en silence : une minuscule
est tout ce qui sépare un penny d'une livre. Le défi n°1 le montre — six tests
tombent.

La table `MAJOR_OF` est une **table**, pas un `rstrip("p")` : `ILA` est l'agorot
de `ILS`, et aucune règle de chaîne ne relie les deux. Un test vérifie que ses
clés restent **exactement** celles de `total_return.MINOR_UNIT_CURRENCIES` — une
sous-unité ajoutée là-bas sans son unité majeure ici sortirait `mismatch`, soit
le bon défaut mais la mauvaise raison.

### c. Les lignes `DIVIDEND` entrent dans le jeu de devises

Elles en étaient **exclues**, et c'était le défaut : une ligne dont tous les
ordres sont en dollars mais dont le dividende a été crédité en euros sortait
étiquetée `USD`, sans rien pour le dire — alors que c'est précisément ce
montant-là que le rapport divise. Deux devises sur la ligne ⇒ `currency: null`,
on ne choisit pas.

**Et le revers mord aussi** : une colonne `currency` non remplie ne doit pas
fabriquer une seconde devise, sans quoi une ligne parfaitement homogène sortirait
refusée pour une donnée manquante.

### d. `recorded_pct_of_gross` est une FRACTION, et le nouveau nom le dit

AIXA sort à **0,732** sous un nom en `_pct`. C'est exactement la confusion que
**D269** a refusée **en entrée**, trouvée ici **en sortie**.
`recorded_fraction_of_gross` porte le même nombre sous son vrai nom ; l'ancien
reste servi, parce qu'un champ se déprécie et ne se supprime pas sous un
consommateur. Même arbitrage que les alias `_pct` de **D270**, dans l'autre sens.

### e. Un facteur 100 entre deux fournisseurs se NOMME

`close_verification` rapportait l'écart de deux clôtures en points de base. Deux
fournisseurs servant la même clôture dans deux unités donnent un écart énorme
mais **fini**, qui se lit comme un désaccord de prix de 99 % et envoie chercher
la panne chez un fournisseur qui n'a rien fait de mal.

**La signature est exacte et INDÉPENDANTE DU PRIX** :

| cas | écart |
|---|---:|
| `second = 100 × référence` | **+990 000 bps** |
| `second = référence / 100` | **−9 900 bps** |

Vérifié sur deux prix sans rapport — NEXT plc à 149,80 et AAPL à 274,31 — les
deux rendent exactement ces deux nombres.

Le verdict **reste `disagree`** : on ne déclare pas un accord sur deux nombres
différents. Seule la **cause** est nommée, par `unit_mismatch_factor_100`. La
tolérance est la **même** que celle du verdict, 1 bp : au-delà ce n'est plus un
facteur 100 exact, donc on n'a pas le droit de le dire. Un `unit_mismatch` posé
sur un vrai désaccord de prix enverrait chercher la panne au mauvais endroit,
c'est-à-dire reproduirait le défaut qu'il corrige.

## 4. Vérifications

**41 tests** (`tests/test_d273_devises_dividendes.py`). Neuf défis :

| défi | tests tombés |
|---|---:|
| casse testée avant les sous-unités | 6 |
| la chaîne vide passe pour une devise | 4 |
| `unknown` compte comme un accord | 3 |
| les `DIVIDEND` ressortent du jeu de devises | 1 |
| garde de la fiche retirée | 2 |
| garde de la fiche trop large (refuse tout) | 1 |
| `unit_mismatch` posé sur tout désaccord | 3 |
| tolérance du facteur 100 élargie à 1 % | 1 |
| le nouveau nom ne recopie pas le nombre | 1 |

Les défis **6** et **8** sont les contre-tests : une garde qui refuse tout, ou une
signature trop lâche, passeraient les autres sans rien prouver.

`-k "d273 or dividend or reconcil or tax_sheet or unrecorded or close_verif or
ipv or portfolio or fund or plan_division or mcp_data or mcp_socle"` →
**1 240 passed, 5 skipped**.

Un test du dépôt a cassé, et c'était le bon : `test_plan_divisions.py` épinglait
la signature à trois valeurs de `_dividend_inputs`. Mis à jour, et il protège
désormais la quatrième — en vérifiant qu'une source sans `currency` rend `None`
et **jamais** la chaîne vide.
