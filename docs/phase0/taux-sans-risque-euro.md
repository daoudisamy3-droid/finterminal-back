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

*(rempli après la lecture, par `python -m scripts.measure_taux_sans_risque_euro`)*
