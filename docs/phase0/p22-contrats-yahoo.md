# R159 (P22-9) — le prix quotidien des douze contrats Yahoo que le catalogue ne couvre pas

Phase 0 seulement, aucune modification de `app/`. Lu depuis le pilote le 2027-01-02
(Yahoo est fermé depuis le cloud), rejouable : `python -m scripts.measure_p22_contrats_yahoo --fetch`
(réseau, fichiers dans `mesures/contrats-yahoo/`), puis sans argument (mesure hors réseau),
`--freeze` pour `docs/phase0/p22-contrats-yahoo.json`. Critères C1 à C6 dans l'en-tête du
script, poussés avant la première lecture.

Calendrier de référence : 1 257 jours du 2021-12-31 au 2026-12-31 (jours où au moins 6 des 9
contrats du catalogue ont une ligne).

## Verdict par matière

| matière | symbole | lignes | premier → dernier cours | jours manqués (5 ans) | verdict |
|---|---|---|---|---|---|
| gaz TTF | `TTF=F` | 2 312 | 2017-10-23 → 2026-12-31 | 1 (0,08 %) | servable |
| palladium | `PA=F` | 6 648 | 1998-09-28 → 2026-12-31 | 1 | servable |
| aluminium | `ALI=F` | 3 147 | 2014-05-06 → 2026-12-31 | 1 | servable |
| soja | `ZS=F` | 6 613 | 2000-09-15 → 2026-12-31 | 1 | servable |
| riz | `ZR=F` | 6 843 | 1999-09-14 → 2026-12-31 | 1 | servable |
| sucre | `SB=F` | 6 732 | 2000-03-01 → 2026-12-31 | 0 | servable |
| café | `KC=F` | 6 769 | 2000-01-03 → 2026-12-31 | 0 | servable |
| huile de soja | `ZL=F` | 6 662 | 2000-03-15 → 2026-12-31 | 1 | servable |
| bœuf (bovins à viande) | `LE=F` | 6 476 | 2001-03-01 → 2026-12-31 | 1 | servable |
| bœuf (bovins d'engraissement, en plus) | `GF=F` | 6 446 | 2001-04-03 → 2026-12-31 | 1 | servable |
| porc | `HE=F` | 6 544 | 2000-12-15 → 2026-12-31 | 1 | servable |
| **cacao** | `CC=F` | **1** | 2026-12-31 | — | **contrats datés seulement** |
| **coton** | `CT=F` | **0** | — | — | **contrats datés seulement** |

**Neuf matières sur douze ont cinq ans de lignes et plus, à jour, sans trou notable.** Le seul
jour manqué de `PA=F` et `LE=F` est le 2025-07-04 (fête nationale américaine, que les autres
contrats du calendrier de référence cotaient).

## Ce que la lecture a montré

1. **Le cacao et le coton n'ont AUCUN historique continu.** `CC=F` rend une seule ligne (5 222 le
   2026-12-31, relue à l'identique par `ticker_ohlcv("CC=F")` du MCP), `CT=F` n'en rend aucune
   (Yahoo le range en `ALTSYMBOL` et répond « possibly delisted »), alors que la recherche les
   trouve tous deux. Un badge « Cacao » ou « Coton » branché sur `=F` resterait vide.
2. **Les échéances datées, elles, servent** (secours C6) : cacao `CCH27.NYB` 443 lignes depuis
   2025-04-01, `CCK27.NYB` 400, `CCN27.NYB` 357 ; coton `CTH27.NYB` 694 lignes depuis
   2024-04-01, `CTK27.NYB` 651, `CTN27.NYB` 609. Les mois sans cotation (G, J, M pour ces deux
   matières) rendent 0 ligne : ce n'est pas une panne, ces mois n'existent pas. Une série
   continue de cacao ou de coton se **constitue**, échéance par échéance, sur 1 à 2 ans.
3. **Tous les autres `=F` sont des futurs enchaînés** : le nom Yahoo porte le mois de
   l'échéance courante (« Coffee May 27 ») et la série saute au renouvellement. Sauts de 10 %
   et plus sur cinq ans : `PA=F` 9 (max −16,9 % le 2025-12-29), `ZR=F` 3 (−24,8 % le
   2024-07-15), `HE=F` 15 (−23,5 % le 2023-08-15), `KC=F` 2, `ZS=F` 1, `GF=F` 1, `ALI=F` 0, `SB=F`
   0, `ZL=F` 0, `LE=F` 0. **Sans calendrier des échéances on ne sépare pas un renouvellement
   d'un vrai mouvement** : à dire sur l'écran, jamais de rendement calculé d'un jour à l'autre
   sans cette réserve.
4. **`TTF=F` n'est pas un prix au comptant** : Yahoo le nomme « Dutch TTF Natural Gas Calendar »
   (contrat calendaire, ICE Endex) ; 79 sauts de 10 % et plus, dont +51,1 % le 2022-02-24, la
   crise de l'énergie. Depuis 2017 seulement (9 ans).
5. **La recherche Yahoo ne trouve pas tous les symboles connus** : `TTF=F`, `ZS=F`, `GF=F`,
   `HE=F` sont « non trouvés par la recherche » (elle rend les contrats frères) alors qu'ils
   servent. Un symbole absent de la recherche n'est donc pas un symbole absent de Yahoo ; à
   l'inverse, la recherche trouve `CC=F` et `CT=F` qui ne servent pas. **Seule la lecture de
   l'historique tranche.**
6. Aucun cours nul ou négatif, aucune ligne sans cours, sur les douze symboles.

## Ce que cette Phase 0 ne fait pas

- Aucune conversion d'unité ni de devise (cents par boisseau, cents par livre, dollars par
  tonne : à nommer par contrat au lot de code).
- Aucune vérification des symboles par une seconde source que Yahoo (la recoupe au MCP montre
  que l'application lit le même Yahoo).
- Les volumes ne sont pas évalués (`CC=F` sert un volume 0).

## Pour R160 et le code

`=F` pour dix matières ; pour le cacao et le coton, partir des échéances datées. Suite : R160
mesure combien d'échéances Yahoo sert par matière (la courbe des échéances).
