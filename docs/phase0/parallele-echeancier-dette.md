# Échéancier de remboursement de la dette — Phase 0

Mesuré le 12/12/2026. Ce document mesure, il ne décide pas.

Origine : `docs/phase0/parallele-veille-depots.md` §5 laisse `debt-maturities`
« non mesuré », en notant qu'il serait **déductible du XBRL déjà téléchargé**.
C'est la raison de le mesurer en premier : aucune source neuve, aucune clé,
aucun appel sortant de plus que ceux que `/fundamentals/long` fait déjà.

## 1. Les tags existent, en DEUX familles qu'on ne mélange jamais

Six tranches, sous `us-gaap:LongTermDebtMaturitiesRepaymentsOfPrincipal…` :

| tranche | suffixe « fixe » | suffixe « roulant » |
| --- | --- | --- |
| 12 mois | `InNextTwelveMonths` | `InRollingNextTwelveMonths` |
| an 2 → an 5 | `InYearTwo` … `InYearFive` | `InRollingYearTwo` … `InRollingYearFive` |
| au-delà | `AfterYearFive` | `AfterRollingYearFive` |

## 2. Relevé sur douze titres, toutes tranches au MÊME exercice

Faits annuels seuls (`10-K`, `10-K/A`, `20-F`, `40-F`), dépôt le plus récent
gagnant par tranche, puis l'exercice le plus récent qui porte un échéancier
complet.

| titre | fixe | exercice du fixe | roulant | exercice du roulant | exercices au total |
| --- | ---: | --- | ---: | --- | ---: |
| AAPL | **6/6** | 2026-09-26 | 0/6 | — | 14 |
| KEX | **6/6** | 2025-12-31 | 0/6 | — | 15 |
| RS | **6/6** | 2025-12-31 | 0/6 | — | 15 |
| JPM | **6/6** | 2022-12-31 | **4/6** | **2025-12-31** | 13 |
| ARDX | **6/6** | 2022-12-31 | 0/6 | — | 6 |
| EOG | 5/6 | **2023-12-31** | 0/6 | — | 16 |
| XOM | 4/6 | 2025-12-31 | 0/6 | — | 16 |
| TTAN | 3/6 | 2025-01-31 | 0/6 | — | 1 |
| RIO | 0/6 | — | 0/6 | — | 0 |
| CRWD | 0/6 | — | 0/6 | — | 0 |
| TMDX | 0/6 | — | 0/6 | — | 0 |
| MPWR | 0/6 | — | 0/6 | — | 0 |

**Huit titres sur douze servent un échéancier**, et les quatre zéros sont
expliqués, pas subis :

- **RIO** dépose en `ifrs-full` : les tags `us-gaap` n'existent pas chez lui.
  L'équivalent IFRS n'est pas mesuré ici.
- **CRWD, TMDX, MPWR** n'ont quasiment **aucune dette long terme** — CRWD ne
  porte que `LongTermDebtNoncurrent`, MPWR que `OtherLongTermDebtNoncurrent`,
  sur 450 et 518 tags `us-gaap` respectivement. **Pas de dette, pas
  d'échéancier** : un null honnête, jamais un zéro.

## 3. TROIS PIÈGES MESURÉS, et chacun reproduit un piège déjà connu du dépôt

### 3.1 Un échéancier est UN exercice — la règle de la courbe des taux

Première version de la sonde : « la dernière valeur de chaque tag ». Sur EOG
elle rendait les six tranches prises à **trois exercices différents** — 12 mois
daté `2023-12-31`, années 2 à 5 datées `2025-12-31`, au-delà daté
**`2018-12-31`**. L'« échéancier » obtenu n'existe dans **aucun bilan déposé**.

C'est mot pour mot la règle de `/macro/us/curve` : *une courbe est UNE séance*,
chaque maturité prise à cette date exacte, jamais la valeur d'une autre séance.
Ici : **toutes les tranches au même `end`, ou la tranche est absente.**

### 3.2 Les deux familles se contredisent — JPM, 34,3 contre 105,4 Md$

JPM est le seul titre du panel à porter les deux familles, et elles ne disent
pas la même chose à la même tranche :

| tranche | fixe (exercice 2022) | roulant (exercice **2025**) |
| --- | ---: | ---: |
| an 2 | 40,1 Md$ | 55,8 Md$ |
| **an 3** | **34,3 Md$** | **105,4 Md$** |
| an 4 | 32,5 Md$ | 31,4 Md$ |
| an 5 | 22,8 Md$ | 39,8 Md$ |

Le roulant est **trois ans plus frais** que le fixe. Les deux doivent donc être
lus, le plus frais servi, **et la famille nommée dans le payload** — un
échéancier dont on ignore la famille est un échéancier qu'on ne peut pas
comparer. Les mélanger fabriquerait une chimère.

### 3.3 Le plus récent exercice COMPLET n'est pas le plus récent exercice

EOG a 16 exercices d'historique et son dernier échéancier complet est daté
**2023-12-31**, quand ses séries de fondamentaux vont jusqu'en 2025. JPM : fixe
en 2022 alors que son roulant est en 2025. ARDX : 2022.

Conséquence : **un panneau multi-titres ne se lit jamais « à aujourd'hui ».**
AAPL au 26/09/2026 et ARDX au 31/12/2022 dans le même tableau sont à près de
quatre ans d'écart. La date doit être portée PAR LIGNE, comme
`fiscal_period_end` l'est déjà dans le screener pour la même raison.

## 4. ET LE PIÈGE QUI A FAILLI ME FAIRE ÉCRIRE UNE CONTREVÉRITÉ

Ma première sonde rendait **XOM à 0/6** et j'étais à une phrase d'écrire
qu'Exxon ne publie pas son échéancier.

La cause : `get_cik("XOM")` rend **`0002115436` — « ExxonMobil Holdings
Corporation »**, une entité à **98 tags `us-gaap`** là où une major en porte
des milliers. Le ticker a changé d'entité en 2025, ce que `CLAUDE.md` documente
déjà pour `/governance` (réponse 200, `no_proxy_filed`).

**Le dépôt gère déjà ce défaut, et ma sonde le contournait.**
`EDGARService.resolve_reporting_cik` existe exactement pour ce cas — sa
docstring nomme XOM — et le vrai chemin `/fundamentals/long` sert bien
**`0000034088`**, le véritable Exxon Mobil Corporation. En appelant
`get_company_facts(symbole)` je lisais le CIK de la table, donc la coquille.

Une fois la substitution appliquée comme le service la fait, **XOM passe de
0/6 à 4/6 sur 16 exercices**.

> **La leçon vaut au-delà de cette famille : une Phase 0 qui court-circuite la
> résolution du service mesure autre chose que ce que le produit sert.** Le
> relevé doit passer par le même chemin que la route, ou il mesure le relevé.

## 4 bis. Relu en livrant (R65, 12/12/2026) — deux corrections et une borne

`python -m scripts.measure_echeancier_dette` (gel `echeancier-dette.json`, 21
titres US du panel, du portefeuille, de la watchlist et de leurs premiers pairs).

- **Deux noms du §1 étaient faux.** La famille roulante s'écrit
  `InNextRollingTwelveMonths` et `InRollingAfterYearFive`. Avec les bons noms
  JPM porte **6/6** au roulant 2025, pas 4/6.
- **Règle servie :** la date la plus récente portant au moins une tranche, une
  famille à la fois. Sur le panel, aucune date la plus récente ne porte une
  tranche isolée (le minimum est 3, TTAN).
- **Borne ajoutée, que le §3.3 n'avait pas vue :** ADI (dernier échéancier en
  2015), RGLD (2011), AXGN (2012) et COLL (2019) ont cessé de le déposer. « Le
  plus frais » aurait affiché une dette de 2011. À cinq ans les cinq tranches
  annuelles sont échues : `schedule_elapsed`, daté par `last_schedule_end`. Le
  plus ancien échéancier encore servi est celui d'ARDX (2023).

- **Les balises d'un émetteur peuvent être décalées, et le texte le montre.**
  EOG, 10-K 2025 : le texte dit 0 en 2026, 0 en 2027, 640 M$ en 2028, 0 en
  2029, 750 M$ en 2030 ; les balises placent ces cinq montants de `YearTwo` à
  `YearSix` (cette dernière maison, absente des companyfacts). Servies telles
  quelles, elles disent 640 M$ en 2029. XOM n'a pas non plus de première année
  et est juste (2027-2030, texte relu) : rien ne les distingue dans les
  companyfacts. **Un échéancier sans première année n'est donc pas servi**
  (`first_year_not_filed`). ARDX, TTAN, OXY et KEX relus au texte : fidèles.
  **Limite nommée :** un décalage qui garderait une première année passerait.

## 4 ter. Échéancier éteint (R66, 12/12/2026)

Critère écrit dans la sonde avant la lecture : ne retirer qu'un échéancier d'un
exercice **passé** quand le dernier bilan publie **0** de dette à long terme et
aucune part courante positive. Sur les 21 titres, trois échéanciers servis sont
en retard : **TTAN** (31/01/2025, bilan du 31/01/2026 à 0 $ : retiré,
`long_term_debt_zero_at_latest_close`), **OXY** (21,4 Md$ au bilan) et **ARDX**
(203 M$), tous deux conservés. Aucun échéancier à jour n'est touché.
**Limite nommée :** une dette éteinte mais absente des comptes (aucune balise)
laisse l'échéancier servi, un `null` n'étant pas un zéro.

## 5. Ce que ça permet, et ce que ça n'autorise pas

Servable sans aucune source neuve : l'échéancier est dans les companyfacts que
`/fundamentals/long` télécharge et cache déjà 7 jours.

Deux refus à porter dès l'écriture, par cohérence avec le reste du dépôt :

1. **Jamais de somme des tranches pour reconstituer un total.** C'est la règle
   déjà posée pour la dette courante (`debt_current`), où la somme des
   composantes dépasse le total publié dans 22,5 % des couples mesurés.
2. **Jamais de tranche reportée d'un autre exercice**, même voisine — §3.1.

Non mesuré, et nommé plutôt que supposé : l'équivalent `ifrs-full` (donc RIO et
tous les déposants IFRS), et la couverture sur le bulk des ~6 900 émetteurs.
