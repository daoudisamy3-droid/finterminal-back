# Phase 0 — R11 : le taux sans risque euro des comptes en euros

Ligne **R11** de `docs/chantiers.md` (feuille « Taux sans risque euro pour les
lignes européennes », P2, Fiche ticker › Valorisation › Valeur intrinsèque ;
source annoncée par la feuille : « BCE courbe YC »).

**Ce protocole est commité et poussé AVANT toute lecture des séries.** Les
sections 0 à 4 ne bougent plus après ce commit ; la section 5 reçoit les
résultats.

## 0. D'où part la ligne

La note de la feuille dit « €STR utilisé pour la performance du portefeuille ;
pas encore comme taux d'actualisation sur la fiche titre ». **Elle est fausse
dans sa seconde moitié** : `app/services/dcf.py` (`RISK_FREE_BY_CURRENCY`)
sert déjà un taux euro aux comptes publiés en EUR — le 10 ans **allemand**
`IRLTLT01DEM156N` (taux long terme OCDE, relayé par FRED), et le commentaire du
module écarte à raison le €STR (maturité d'un jour) et l'agrégat zone euro
(moyenne d'émetteurs de signatures différentes).

Ce qui est relevé avant ce protocole, au MCP, le 2026-11-16 vers 12:35 UTC :

- `ticker_cost_of_capital("ASML")` (comptes en EUR) sert
  `risk_free_rate.value_percent` **3,4695** avec `observation_date`
  **2026-09-01** et `frequency: monthly` — une MOYENNE MENSUELLE de septembre,
  servie le 16 novembre ;
- le même payload écrit `spot_inputs: ["sovereign_10y_of_the_day", …]` dans
  `value_creation_spread.bases.wacc` : **c'est faux pour l'euro** ;
- `macro_eu_curve()` sert le Bund 10 ans de la **Bundesbank, quotidien**, à
  **3,43** au 2026-11-13 (`source_last_date` 2026-11-16) — le client
  `app/services/bundesbank.py` existe déjà (back `#174`) ;
- `ticker_cost_of_capital("AIXA.DE")` sort en **404 `out_of_coverage`** : le
  coût du capital exige dix exercices datés de leur dépôt SEC. **AIXA n'est
  donc pas atteinte par R11**, quelle que soit la série retenue : la feuille
  promet une chose que ce lot ne peut pas tenir, et c'est écrit ici.

La question de R11 n'est donc pas « ajouter un taux euro » mais : **le taux
servi est-il assez frais, et la série quotidienne du même émetteur est-elle le
même instrument ?**

## 1. Séries et panel

- **A — servie aujourd'hui** : `IRLTLT01DEM156N`, mensuelle, lue sur
  `fredgraph.csv` (le poste n'a pas `FRED_API_KEY`), datée au 1er du mois.
- **B — candidate** : Bund 10 ans Bundesbank, `BBSIS`
  `D.I.ZST.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A`, quotidienne, lue par le
  VRAI `BundesbankClient` de l'application (bornée par dates, piège 3 de son
  module), de 1997-08-01 au jour de la mesure.
- **Le composite AAA de la BCE (la source que nomme la feuille) n'est pas
  candidat** : c'est un mélange d'émetteurs, le motif même pour lequel le
  module écarte l'agrégat zone euro. Son écart au Bund est déjà mesuré
  (`docs/phase0/euro-yield-curve.md` §6 : +3,71 pb en moyenne sur 38 séances,
  −3,52 à +9,25) et n'est pas remesuré.
- **Panel de couverture** : les émetteurs à comptes en EUR déposant à la SEC,
  lus par `ticker_cost_of_capital` au MCP et figés dans
  `docs/phase0/taux-sans-risque-euro-brut.json` : `ASML`, `SAP`, `SNY`,
  `STLA`, `PHG`, plus `AIXA.DE` (le titre de la feuille). Seul le bloc
  `risk_free_rate`, `currency` et le statut HTTP sont gardés.

## 2. Mesures, définies avant la lecture

- **M1 — âge du point servi** : jours entre la date de la mesure et (a) la
  `observation_date` de A, (b) le dernier jour du mois qu'elle moyenne.
- **M2 — même instrument ?** Pour chaque mois commun à A et B : moyenne
  arithmétique des séances de B dans le mois civil, moins A, en points de base.
  Servi : nombre de mois, écart moyen signé, médiane et p95 de |écart|, max
  |écart| avec son mois.
- **M3 — prix du retard** : pour chaque séance d de B depuis 2000-01-01, la
  valeur que la règle actuelle servirait = A du mois civil **deux mois avant**
  celui de d (le décalage observé au §0 : le 16 novembre sert septembre), moins
  B(d), en pb. Servi : médiane et p95 de |écart|, max avec sa date, part des
  séances au-delà de 25 pb. Le décalage de deux mois est une approximation du
  calendrier de publication, nommée comme telle (ALFRED exige la clé).
- **M4 — base de taux** : B est un taux **zéro-coupon** (ajustement de
  Svensson), A une moyenne de **rendements** d'obligations, et `DGS10` (USD)
  un rendement **au pair**. Non remesuré : la BCE publie un écart comptant/pair
  de 2,81 pb à 10 ans (`docs/phase0/euro-yield-curve.md`). Cité, et la nature
  du taux sera servie dans le bloc si B est retenue.

## 3. Critère, écrit avant la lecture

**C1 — B remplace A** si, sur les mois communs : **médiane |M2| ≤ 5 pb ET p95
|M2| ≤ 15 pb**. Alors B est le même émetteur et la même maturité, à la
fréquence près, et R11-1 change la source du bloc (série quotidienne, date de
la séance servie, `frequency: daily`, nature `zero_coupon_spot`), sans toucher
à la règle « souverain 10 ans de la devise des comptes ».

Si C1 tombe : A reste servie, **le libellé « du jour » est corrigé** pour
l'euro (c'est un défaut quel que soit le verdict), et le choix d'instrument
passe en ticket `arbitrage` avec les deux écarts chiffrés.

M3 ne décide rien : c'est le prix du statu quo, servi à côté.

## 4. Ce que ce lot ne fait pas

- il ne fait pas entrer AIXA.DE ni aucun titre hors SEC dans le coût du
  capital (porte des dix exercices, décision ailleurs) ;
- il ne touche pas l'USD (`DGS10`) ;
- il n'ajoute aucune devise (GBP, DKK, JPY… restent `null` + raison) ;
- aucun code dans `app/` dans cette PR.

## 5. Résultats

Lu le 2026-11-16 vers 12:35 UTC, depuis le poste, par
`.venv/Scripts/python -m scripts.measure_taux_sans_risque_euro --today 2026-11-16`
→ `docs/phase0/taux-sans-risque-euro.json`. A : 845 observations
(1956-05 → 2026-09, CSV `82ffb573…`). B : 7 432 séances
(1997-08-07 → 2026-11-16) par le vrai `BundesbankClient`.

### 5.1 M1 — le point servi a 76 jours

Dernier point de A : **2026-09-01, 3,4695 %**, la moyenne de septembre.
**76 jours** après sa date, **47 jours** après la fin du mois qu'il moyenne.
Le même jour, B sert **3,45 %** à la séance du 2026-11-16.

### 5.2 M2 — B n'est pas le même instrument : C1 tombe

Sur **350 mois communs** (1997-08 → 2026-09), moyenne mensuelle de B moins A :

| mesure | valeur | seuil C1 |
|---|---|---|
| écart moyen signé | **+12,85 pb** | — |
| médiane de \|écart\| | **10,97 pb** | ≤ 5 pb |
| p95 de \|écart\| | **28,96 pb** | ≤ 15 pb |
| max \|écart\| | 48,23 pb (2009-03) | — |

**C1 tombe sur ses deux branches.** L'écart n'est pas un bruit : il est
**signé**, B au-dessus de A presque partout (+6 à +12 pb sur les 24 derniers
mois, +6,27 pb en septembre 2026). C'est la signature d'un écart de NATURE :
B est un taux **zéro-coupon** ajusté (Svensson), A une moyenne de
**rendements** d'obligations à coupon, et sur une courbe montante le
zéro-coupon passe au-dessus du rendement. Le §2 M4 l'annonçait ; la mesure le
chiffre à ~13 pb, cinq fois les 2,81 pb que la BCE publie pour sa propre
courbe AAA — ce n'est donc pas le seul effet comptant/pair, et la cause exacte
n'est pas établie ici.

### 5.3 M3 — le prix du retard est plus lourd que l'écart de nature

Sur **6 828 séances** depuis le 2000-01-03, la valeur que la règle actuelle
servirait (A du mois civil deux mois avant) contre B du jour :

- médiane de |écart| **16,95 pb**, p95 **59,05 pb** ;
- pire **147,57 pb**, le **2022-10-21** (remontée des taux de 2022) ;
- **33,6 %** des séances au-delà de 25 pb.

Aujourd'hui l'écart est petit (**+1,95 pb**, 3,4695 contre 3,45) : c'est un
hasard du moment, pas une propriété de la règle. Dans le MEDAF, le taux sans
risque entre **sans coefficient** dans le coût des fonds propres : 59 pb au
p95, ce sont 59 pb de coût des fonds propres.

### 5.4 Couverture — cinq émetteurs, aucun WACC

Les cinq émetteurs à comptes en EUR du panel (`ASML`, `SAP`, `SNY`, `STLA`,
`PHG`) servent le même bloc A (3,4695 %, 2026-09-01). **Aucun ne sert de
WACC** : la valeur de marché des fonds propres est `null`
(`quote_currency_differs_from_presentation_currency`, cotation en USD,
ratio d'ADR inconnu). Le taux sans risque euro n'atteint donc aujourd'hui
que le **coût des fonds propres** de ces titres, jamais leur WACC ni leur DCF.
`AIXA.DE` : 404 `out_of_coverage`, comme annoncé au §0.

### 5.5 Ce que la mesure tranche, et ce qu'elle ne tranche pas

1. **B ne remplace pas A** (C1). Rien ne change de source dans `app/` sur
   cette mesure.
2. **Le libellé « du jour » est faux pour l'euro**, quel que soit le verdict
   (`value_creation_spread.bases.wacc.spot_inputs` : `sovereign_10y_of_the_day`
   sur un point de 76 jours). Correction à part : **R11-1a**, sans changer de
   série — dire `monthly_average` et l'âge du point pour l'euro.
3. **Écart au §3, écrit ici et non caché** : le §3 envoyait le choix
   d'instrument en ticket `arbitrage`. La doctrine interdit un ticket pour une
   question qu'une mesure peut trancher, et il en reste une : un candidat C de
   même NATURE que A — rendement quotidien des titres fédéraux cotés à
   ~10 ans de durée résiduelle, publié par la même Bundesbank — n'a pas été
   mesuré. S'il passe C1 contre A, il supprime l'arbitrage (fraîcheur de B,
   nature de A). D'où **R11-0b** : son protocole écrit avant lecture, même C1,
   même sonde. Le ticket ne s'ouvre que si C tombe aussi, avec les deux
   écarts chiffrés ici (nature +12,85 pb contre retard 16,95 / 59,05 pb).

## 6. R11-0b — protocole du candidat C, écrit avant la lecture

**Cette section est commitée et poussée AVANT toute lecture des valeurs de C.**
Le §7 reçoit les résultats. Les §0 à §5 ne bougent pas.

### 6.1 La série, repérée sans lire ses valeurs

Repérage le 2026-11-16 vers 15:55 UTC par une requête sur un seul jour
(2000-01-03) avec le joker sur l'article et la maturité
(`BBSIS/D.I..RD.EUR.S1311.B.A604..R.A.A._Z._Z.A`) : seuls les noms de séries et
leurs titres (`BBK_TITLE`) ont été affichés, pas les observations. Six séries
quotidiennes de rendement des titres fédéraux cotés existent :

| clé | titre Bundesbank |
|---|---|
| `D.I.UMR.RD.EUR.S1311.B.A604.A.R.A.A._Z._Z.A` | Umlaufsrenditen … Börsennotierte Bundeswertpapiere / Tageswerte |
| `… .UMR. … .R0305. …` | … RLZ von über 3 bis 5 Jahren |
| `… .UMR. … .R0508. …` | … RLZ von über 5 bis 8 Jahren |
| `… .UMR. … .R0815. …` | … RLZ von über 8 bis 15 Jahren |
| `… .UMR. … .R1530. …` | … RLZ über 15 bis 30 Jahren |
| **`D.I.UMU.RD.EUR.S1311.B.A604.R0910.R.A.A._Z._Z.A`** | **ungewogene Umlaufsrenditen … RLZ von über 9 bis 10 Jahren / Tageswerte** |

**C = la dernière** : rendement moyen NON PONDÉRÉ des titres fédéraux cotés de
durée résiduelle de plus de 9 à 10 ans, quotidien. C'est la seule à la maturité
de A ; `R0815` (8 à 15 ans) n'est pas candidate, sa maturité moyenne n'est pas
10 ans. C est un **rendement d'obligations à coupon**, comme A, et non un
zéro-coupon ajusté comme B.

### 6.2 Mesures

- **M2c — même instrument ?** Exactement M2 du §2 avec C à la place de B :
  moyenne arithmétique des séances de C dans le mois civil, moins A, en pb, sur
  les mois communs. Mêmes statistiques servies, plus le nombre minimal de
  séances par mois.
- **M5 — fraîcheur de C** : jours entre la date de la mesure et la dernière
  séance servie par C.
- **M3c — prix du retard, contre C** : M3 du §2 avec C(d) à la place de B(d)
  (A du mois civil deux mois avant, depuis le 2000-01-01). Ne décide rien.
- **M6 — C contre B, séance par séance** : B(d) − C(d) sur les séances
  communes, écart moyen signé et médiane de |écart|. Ne décide rien : il dit
  si l'écart de nature mesuré au §5.2 est bien entre B et le reste.

C est lue par le même chemin que B dans le vrai client (`Accept:
application/json`, déballage `_unwrap`, parseur `EcbClient._parse_history`),
bornée par dates du **1990-01-01** au jour de la mesure, jamais par compte
(piège 3 du module).

### 6.3 Critère

**C passe** si, sur les mois communs : **médiane |M2c| ≤ 5 pb ET p95 |M2c|
≤ 15 pb** (le C1 du §3, inchangé), **ET** M5 ≤ 7 jours (C n'a de raison d'être
que sa fraîcheur).

- C passe → **R11-1b** change la source du taux sans risque euro pour C :
  série quotidienne, date de la séance servie, `frequency: daily`, nature
  « rendement moyen non pondéré, 9 à 10 ans de durée résiduelle ». La règle
  « souverain 10 ans de la devise des comptes » ne bouge pas.
- C tombe → **un** ticket `arbitrage` avec les écarts chiffrés au §5 et au §7.

Dans les deux cas **R11-1a** (le libellé « du jour ») reste à faire tant que A
est servie. Aucun code dans `app/` dans cette PR.

## 7. R11-0b — résultats

Lu le 2026-11-16 vers 16:00 UTC, depuis le poste, par
`.venv/Scripts/python -m scripts.measure_taux_sans_risque_euro_c --today 2026-11-16`
→ `docs/phase0/taux-sans-risque-euro-c.json`. A : 845 observations, **même CSV
qu'au §5** (`82ffb573…`). C : **8 465 séances** (1990-01-05 → 2026-11-16).

### 7.1 M2c — A est la moyenne mensuelle de C

Sur **441 mois communs** (1990-01 → 2026-09) : écart moyen signé **0,00 pb**,
médiane de |écart| **0,00 pb**, p95 **0,00 pb**, pire **0,46 pb** (2026-09).
**C1 passe**, et pas de justesse : la série servie par FRED/OCDE **est** la
moyenne arithmétique des séances de C. Le point de septembre servi,
3,4695238… %, est une moyenne de 21 valeurs à deux décimales ; C porte 22
séances en septembre, d'où les 0,46 pb (une séance que l'OCDE n'a pas
comptée, ou une valeur révisée depuis — non tranché, sans effet sur C1).

### 7.2 M5 — C est du jour

Dernière séance de C : **2026-11-16, 3,38 %**, âge **0 jour** (≤ 7). Le même
jour, A sert 3,4695 % (septembre) : **9 pb** d'écart aujourd'hui. La valeur du
jour a été lue vers 16:00 UTC ; qu'elle soit définitive ou provisoire à cette
heure n'est pas établi ici. **C passe le §6.3.**

### 7.3 M3c et M6 — ce que le changement de source rachète

- **M3c**, prix du retard contre C, sur 6 828 séances depuis 2000 : médiane
  **16,91 pb**, p95 **53,42 pb**, pire **141,57 pb** (2022-10-21), **31,2 %**
  des séances au-delà de 25 pb. C'est ce que R11-1b supprime.
- **M6**, B − C séance par séance sur 7 432 séances : **+12,80 pb** en
  moyenne signée, 11,00 en médiane de |écart|, +7,0 pb le 2026-11-16. L'écart
  de nature du §5.2 (+12,85 pb) est **tout entier entre B et les deux autres** :
  le zéro-coupon de Svensson n'est pas le rendement des titres cotés.

### 7.4 Ce que la mesure tranche

1. **C remplace A** pour le taux sans risque des comptes en euros, dans
   **R11-1b** : même émetteur, même maturité, même nature — A n'en est que la
   moyenne mensuelle publiée avec ~47 jours de retard. Aucun ticket
   `arbitrage` : la question est tranchée par la mesure.
2. **R11-1a est absorbée par R11-1b** : servir C rend le libellé
   `sovereign_10y_of_the_day` vrai pour l'euro. Le corriger à part sur A
   aurait été défait par la PR suivante.
3. Hors lot, nommé : B (la courbe de la page Macro) reste le zéro-coupon, à
   juste titre pour une courbe ; c'est le taux d'actualisation qui change de
   série, pas la courbe.

## 8. R11-1b — protocole : la fenêtre de lecture et le repli, écrit avant la lecture

**Cette section est commitée et poussée AVANT toute lecture des valeurs de C
pour ce lot.** Le §9 reçoit les résultats. Les §0 à §7 ne bougent pas.

Le lot sert C à la requête : la route lit les dernières séances de C, bornées
par dates (piège 3 du module), et sert la dernière avec sa date. Deux choses
restent à fixer, et la ligne de la file les renvoie à cette Phase 0.

### 8.1 Le repli si la Bundesbank est muette — tranché par une mesure déjà faite

Deux options : servir A (la moyenne mensuelle OCDE) en la nommant, ou servir
`null` avec sa raison. **A est écartée sans nouvelle mesure** : servir A à la
place de C, c'est exactement la règle dont M3c (§7.3) a chiffré le prix —
**53,42 pb au p95, 31,2 % des séances au-delà de 25 pb** — soit 3,6 fois le
p95 de 15 pb que C1 tolère entre deux séries tenues pour le même instrument. Un
repli qui ne passerait pas le critère qui a fait choisir C serait un second
chiffre sous le même nom. Repli retenu : **`null` + `rate_source_unavailable`**,
la règle déjà servie pour le dollar quand FRED ne répond pas.

### 8.2 M7 — la fenêtre : le plus long trou entre deux séances de C

La route lit C sur les `W` derniers jours civils et sert la dernière séance de
la fenêtre ; une fenêtre vide rend le `null` du §8.1. `W` trop court rend
`null` un jour férié ; `W` trop long sert un taux mort sans le dire autrement
que par sa date.

- **M7** : sur C lue du 2000-01-01 au jour de la mesure (même chemin que §6.2),
  l'écart en jours civils entre deux séances consécutives ; servis : le max
  avec sa date, les cinq plus grands, et le max sur les seules séances depuis
  2015.
- **Critère** : `W` = la plus petite valeur de **{7, 10, 14, 21}** strictement
  supérieure au max de M7 depuis 2000. Si aucune ne l'est, `W` = 21 et les
  trous plus longs sont nommés.
- La séance servie porte sa date (`observation_date`) : l'âge se lit, il n'est
  pas caché dans `W`.

## 9. R11-1b — résultats

Lu le 2026-11-16 vers 16:45 UTC, depuis le poste, par
`.venv/Scripts/python -m scripts.measure_taux_sans_risque_euro_fenetre --today 2026-11-16`
→ `docs/phase0/taux-sans-risque-euro-fenetre.json`. C : **6 828 séances**
(2000-01-03 → 2026-11-16), dernière à **3,38 %**.

- **M7** : le plus long trou entre deux séances est de **6 jours civils**, et il
  n'a qu'une forme — **Noël** (2001-12-21 → 12-27, 2003-12-23 → 12-29,
  2007, 2008, 2012 ; 2018-12-21 → 12-27 depuis 2015). Aucun trou de panne
  dans la série publiée.
- **Critère du §8.2** : la plus petite candidate strictement au-dessus de 6 est
  **`W` = 7 jours**. La route lit C du jour J − 7 au jour J ; une fenêtre vide
  rend `null` + `rate_source_unavailable` (§8.1), jamais A.
- Limite nommée : M7 mesure les trous de la série PUBLIÉE, pas l'heure à
  laquelle la séance du jour paraît. Une lecture faite avant publication sert
  la séance précédente, avec sa date.
