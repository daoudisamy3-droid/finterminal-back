# Phase 0 — D137 : où lire un plan de divisions entier, et que coûte un plan vide

Sonde `scripts/measure_plan_divisions.py`, critères commités avant lecture ; gel
`plan-divisions.json`, lundi 2026-12-07 à 18:00 UTC, 235 titres (panel de D134 et
28 titres à divisions multiples ou anciennes). Un premier passage est tombé avant
d'écrire (constructeur du livre factice) ; instrument corrigé, critères inchangés.

## Ce qui a été lu

- **S4, confirmé.** Livre factice, 10 `NVDA` achetées le 02/01/2024 (division 10
  pour 1 le 10/06/2024), plan lu réseau coupé : `{}`, écrit pour 86 400 s. La
  source revenue, la ligne est servie à **1 294 $ et −73,1 %** au lieu de
  **12 942 $ et +168,7 %**, `split_adjusted: false`, sans rien signaler.
- **S2, 14 sur 14.** Sur les titres amputés, le mensuel BRUT porte tout le
  quotidien et la division du jour. Le plan servi en perdait sur 7 des 14
  (`OGEN` 1 sur 5, `FRSX` 1 sur 4, `VIVS` 1 sur 4, `APRE` 0 sur 1, `ABTS`, `LABT`
  et `VWAV` 1 sur 2).
- **S1, 206 sur 212, les six écarts lus à la main.**

| titre | écart | cause |
|---|---|---|
| `NVDA` 2001, `2236.TW` 2019, `TM` 1981-1988 | un à deux jours | yfinance range une division tombée hors séance à la séance d'avant ; la réponse brute, quotidienne comme mensuelle, porte le vrai jour |
| `KO` 1965, `TM` 1980 | absente du mensuel | la série mensuelle commence plus tard |
| `1EZ0.MU` 2022 | absente du quotidien | le mensuel est plus complet |
| `5606.KL` | en plus, datée du 08/12 | pas encore ouverte à la lecture |

- **S3.** Un seul plan porte une division à venir (`5606.KL`, lue sept heures avant
  son ouverture). Ni `RC` ni `APRE`, la veille de la leur, à 18:00 UTC.
- **S5, tenu.** Réseau coupé → `Timeout` ; symbole inconnu → 404 ; `TTAN`, jamais
  divisé → 26 bougies et un plan vide. Neuf titres disparus, servis jusqu'ici
  « aucune division », sont en 404.

## Décision

- `get_splits` lit le **mensuel brut**, au jour de la place ; une panne, un refus
  ou une réponse sans bougie **lèvent**, et rien n'est gardé. `{}` veut dire
  « aucune division ». Une division dont l'instant n'est pas passé est écartée.
- **Prix** : les divisions de `KO` en 1965 et de `TM` en 1980 ne sont plus
  servies. Aucun lecteur ne remonte si loin (dépôts SEC depuis 2009, ordres
  depuis 2026).
- **Une ligne du portefeuille dont le plan n'a pas été lu n'est pas valorisée** :
  `valuation_unavailable_reason: "split_plan_unavailable"`, le résultat de ses
  ventes et ses dividendes dus inconnus, muette dans la courbe, sans poids dans
  le risque et le stress. Le facteur est inconnu, il ne vaut pas 1.
- **XIRR, MIRR et comparaison à l'indice** sortent `null` dès qu'UNE ligne
  ouverte n'est pas valorisée, comme `all_lines` le faisait déjà. Ils se
  calculaient sur la valeur des seules autres lignes.

## Le code livré, sur le vrai réseau

31 titres relus à 18:05 UTC : 28 identiques au gel ; `5606.KL` sans sa division à
venir ; `1JA2.F` introuvable ; `VOXR`, hors du gel, sans division. 0,07 s en
médiane, 0,23 s au plus. Livre factice après coupure : +169 %.

## Non traité

- `get_dividends` a le même défaut, gardé **7 jours** : après la même coupure, le
  livre factice sert `dividends_native: 0.0`, « aucun détachement », un fait
  faux. Ligne D139.
- Un plan lu AVANT l'instant d'une division reste gardé jusqu'à 24 h après :
  déduit du code, non mesuré. Ligne D140, mesurée et corrigée le 2026-12-08
  (`division-echelle.md`).
- `total_pnl_pct` divise encore le résultat des lignes valorisées par le coût de
  toutes : défaut antérieur, que `unpriced_lines` signale sans le corriger.
  Ligne D141.
- `/capital-gains` garde sa règle : la ligne est servie, marquée
  `splits_unavailable` à vérifier.
