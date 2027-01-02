# P22-10 (R160) — la courbe des échéances : plusieurs contrats cotés par matière

Phase 0 seulement, aucune modification de `app/`. Relevé depuis le pilote le 2027-01-02
(Yahoo est fermé depuis le cloud), jour de référence des cours : 2026-12-31.

Rejouer : `python -m scripts.measure_p22_courbe --fetch` (pilote, ~650 sondes, un historique
par échéance, une seconde d'intervalle), puis `python -m scripts.measure_p22_courbe`
(sans réseau) et `--freeze` pour `docs/phase0/p22-courbe-echeances.json`. Les critères
(C1 à C6) sont écrits en tête du script avant la première lecture.

## Ce qui a été mesuré

Pour chacune des 21 matières (les 9 du catalogue + les 12 de R159), les symboles datés
`<racine><mois><aa>.<bourse>` de 6 mois échus à 24 mois à venir. Tous les contrats à venir
cotés rendent un dernier cours à moins de 5 jours du jour de référence (« à jour »).

| Matière | Verdict | Contrats à venir | Jusqu'à | Mois qui cotent |
|---|---|---|---|---|
| pétrole WTI (CL) | courbe longue | 24 | 2029-01 | tous |
| pétrole Brent (BZ) | courbe longue | 17 | 2029-01 | tous |
| gaz naturel (NG) | courbe longue | 24 | 2029-01 | tous |
| cuivre (HG) | courbe longue | 21 | 2028-12 | tous |
| or (GC) | courbe longue | 22 | 2028-12 | tous |
| argent (SI) | courbe longue | 18 | 2028-12 | tous |
| blé (ZW) | courbe | 10 | 2028-12 | HKNUZ |
| maïs (ZC) | courbe | 10 | 2028-12 | HKNUZ |
| platine (PL) | courbe | 10 | 2029-01 | FGJNV |
| gaz TTF | courbe courte | 4 | 2027-05 | FGHK |
| palladium (PA) | courbe | 9 | 2028-12 | FGHMUZ |
| aluminium (ALI) | courbe | 6 | 2027-06 | FGHJKM |
| soja (ZS) | courbe longue | 15 | 2029-01 | FHKNQUX |
| riz (ZR) | courbe courte | 5 | 2027-09 | FHKNU |
| sucre (SB) | courbe | 8 | 2028-10 | HKNV |
| café (KC) | courbe | 6 | 2028-03 | HKNUZ |
| cacao (CC) | courbe | 9 | 2028-09 | HKNUZ |
| coton (CT) | courbe | 9 | 2028-12 | HKNVZ |
| huile de soja (ZL) | courbe longue | 15 | 2028-12 | FHKNQUVZ |
| bœuf (LE) | courbe | 9 | 2028-06 | GJMQVZ |
| porc (HE) | courbe | 10 | 2028-04 | GJKMNQVZ |

**Les 21 matières servent au moins trois échéances cotées et à jour.** Les deux plus
minces sont le gaz TTF (4, jusqu'en mai 2027) et le riz (5, jusqu'en septembre 2027).
Le cacao et le coton, sans historique continu (R159), ont chacun 9 échéances : la courbe
existe même là où le prix continu manque.

## Profondeur : une échéance est jeune

Profondeur médiane des contrats à venir : de 201 lignes (porc) à 2 789 (gaz naturel). Le
contrat le plus mince de chaque matière va de 24 lignes (platine, palladium) à 2 537 (gaz
naturel) ; le pétrole, le gaz naturel et le TTF ont plus de 1 300 lignes même sur l'échéance
la plus jeune. Une courbe se lit donc
**aujourd'hui** sur toutes les échéances, mais son historique par échéance est court pour la
plupart des matières (or 371, cacao 251, bœuf 213 lignes en médiane).

## La limite : un contrat échu disparaît

Sur les six mois échus sondés, Yahoo ne rend plus rien pour la quasi-totalité des contrats.
Seuls deux échus rendent encore des lignes : `CLZ26.NYM` (pétrole WTI, échu le 2026-11-20,
2 264 lignes) et `LEZ26.CME` (bœuf, dernier cours 2026-12-31, donc encore coté). **Lecture
prudente** : pour une matière qui ne cote que certains mois (blé, maïs, platine…), un mois
« disparu » peut être un mois jamais coté ; le compte des disparus n'a de sens que pour les
matières qui cotent tous les mois (WTI : 5 disparus sur 6 échus, Brent 6/6, gaz naturel 6/6,
cuivre 6/6, or 6/6, argent 6/6). **La courbe passée ne se reconstruit pas depuis Yahoo : elle
se constitue jour après jour**, en gardant chaque jour le prix de chaque échéance cotée.

## Ce qui n'est pas mesuré

- pas de lecture de contango ni de backwardation, aucun verdict ;
- les échéances au-delà de 24 mois ne sont pas sondées ; les 24 mois sont atteints pour WTI
  et gaz naturel (2029-01), donc la courbe de ces deux-là peut être plus longue ;
- les mois échus depuis plus de 6 mois ne sont pas sondés ;
- les codes de mois qui cotent sont lus sur un jour, pas sur une année : une échéance
  nouvellement listée apparaîtra d'un relevé à l'autre.

## R171 — la capture du soir, mesurée le 2027-01-02 depuis le pilote

`python -m scripts.refresh_futures_curve --dry-run` (seconde étape du job
`valuation_multiples`, 22:40 UTC du lundi au vendredi) :

| mesure | valeur |
|---|---|
| symboles sondés (mois passé à +24 mois, codes de mois de C6) | 340 |
| non cotés (réponse vide) | 77 |
| en erreur | 1 (`BZZ26.NYM`, échu, `AttributeError` de yfinance) |
| contrats avec une clôture | 263, **les 21 matières** |
| clôtures lues | 5 743, sur 22 séances (2026-12-01 → 2026-12-31) |
| durée | 229 s |

Contrats cotés par matière : WTI 24, Brent 17, gaz naturel 24, cuivre 22, or 22,
argent 18, blé 10, maïs 10, platine 10, TTF 3, palladium 9, aluminium 6, soja 15,
riz 5, sucre 8, café 6, cacao 9, coton 9, huile de soja 15, bovins 10, porcs 10 —
les comptes de R160 à une échéance près (le mois passé est sondé en plus).

Deux pièges tranchés avant le code :

- **la fenêtre `5d` rend 0 ligne** un samedi pour `CLH27.NYM`, `GCG27.CMX` et
  `ZCH27.CBT` (`1mo` : 22 lignes jusqu'au 31/12, `mesures/r171_sonde.py`). Le
  premier passage en `5d` n'avait lu que les quatre matières d'ICE US ;
- **`YFinanceService.get_history` ne convient pas** : 603 s pour les 340
  symboles, parce qu'il relit chacun en `5d`, `3mo`, `1y` et sa cotation, et il
  complète une clôture absente depuis la cotation. La capture lit les barres
  brutes, une requête à la fois, une demi-seconde d'intervalle.

## Ce que ça ouvre (R160-suite, pas ici)

Un jeu `courbe_echeances` reconstruit chaque jour (table : matière, échéance, date, cours
de clôture), avec sa planification, son seuil d'âge dans `/health` et le `cron-watchdog`
(règle 3 de la doctrine : les trois, ou rien, et un service cron de plus est un go de
Daoudi). La première version ne servirait que la courbe du jour.
