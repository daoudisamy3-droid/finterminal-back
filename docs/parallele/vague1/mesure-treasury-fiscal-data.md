# Mesure — US Treasury Fiscal Data (lot P25, écran Macro › Liquidité et stress)

**Date de mesure : 2026-12-28** (appels faits vers 12 h 27 UTC). Sans clé. User-Agent « FinTerminal-measure ».
Base des URL : `https://api.fiscaldata.treasury.gov/services/api/fiscal_service`.
Les crochets de `page[size]` sont encodés (`page%5Bsize%5D`), sinon curl refuse l'URL (déjà noté le 15/12).

## 1. Les quatre jeux, mesurés

| Jeu | Point d'accès | HTTP | Content-type | Octets (3 lignes) | Lignes au total | Première date | Dernière date | Fréquence | Délai au 28/12 |
|---|---|---|---|---|---|---|---|---|---|
| Dette totale (Debt to the Penny) | `/v2/accounting/od/debt_to_penny` | 200 | application/json | 2 481 | **8 461** | 1993-04-01 | **2026-12-23** | jours ouvrés | **5 jours** |
| Trésorerie de l'État (DTS, solde de caisse / TGA) | `/v1/accounting/dts/operating_cash_balance` | 200 | application/json | 3 270 | **16 886** (5 331 dates) | 2005-10-03 | **2026-12-23** | jours ouvrés | **5 jours** |
| Adjudications (Treasury Securities Auctions Data) | `/v1/accounting/od/auctions_query` | 200 | application/json | 21 713 | **11 154** | 1979-10-31 (adjudication) | **2026-10-22** (adjudication) ; dernier résultat **2026-10-15** | ~1,7 par jour ouvré (444 en 2025) | **67 jours, 74 sans résultat** |
| Charge d'intérêts (Interest Expense on the Public Debt Outstanding) | `/v2/accounting/od/interest_expense` | 200 | application/json | 2 972 | **7 435** (199 mois) | 2010-05-31 | **2026-11-30** | mensuelle | **28 jours** |

Bornes trouvées avec `sort=record_date` / `sort=-record_date` (ou `auction_date`) et `page[size]=3`. Le total vient de `meta.total-count`.
Temps de réponse : 0,3 à 0,5 s pour une petite page ; 1,7 à 2,4 s pour 10 000 lignes ; 12,9 s pour 10 000 adjudications (32,9 Mo).

### Pièges lus dans le contenu

- **Tous les montants sont des chaînes**, et les manquants valent la **chaîne `"null"`**, pas le `null` JSON.
- **Dette** : `debt_held_public_amt` et `intragov_hold_amt` valent `"null"` sur 2 958 lignes, jusqu'au 1997-09-30 exclu. Avant, seul le total existe. Unité : dollars, au cent près.
- **DTS, unité : millions de dollars.** La série du TGA change **trois fois de libellé** :
  `Federal Reserve Account` (2005-10-03 → 2021-09-30), puis `Treasury General Account (TGA)` (2021-10-01 → 2022-04-15), puis `Treasury General Account (TGA) Closing Balance` (depuis 2022-04-18).
  **Depuis le 2022-04-18, le solde de clôture est rangé dans `open_today_bal`** et `close_today_bal` vaut `"null"`. Lire la mauvaise colonne donne une série vide.
  Avant 2012, il faut aussi ajouter les comptes « Tax and Loan Note » pour obtenir la trésorerie complète. Ce recalcul n'a pas été vérifié ici.
- **Adjudications** : 117 champs par ligne. Une adjudication annoncée mais pas encore tenue a des résultats à `"null"` (`high_yield`, `bid_to_cover_ratio`, `total_accepted`). Un filtre `bid_to_cover_ratio:ne:null` rend **404**.
  **Le jeu est figé depuis mi-octobre** : la dernière annonce date du 2026-10-15, le dernier résultat aussi. Rien n'est servi depuis le 2026-11-01, avec 0 ligne en réponse. Je n'ai pas cherché pourquoi : arrêt de publication, retard ou changement de jeu, c'est **non mesuré**.
- **Intérêts** : de 34 à 38 lignes par mois (38 sur les 155 derniers mois), à la fois `INTEREST EXPENSE ON PUBLIC ISSUES` et `… ON GOVT ACCOUNT SERIES`. Certaines lignes sont négatives (primes amorties). Pas de ligne « total » dans le jeu.
- `page[size]=10000` passe ; `page[size]=20000` rend **404 « Not Found »**, pas un 400.

## 2. Trois valeurs de recoupement par jeu (recopiées du contenu)

**Dette (USD)**
| date | tot_pub_debt_out_amt | autre |
|---|---|---|
| 2026-12-23 | 40 833 934 536 082,87 $ | détenue par le public 33 053 726 903 343,55 $ |
| 2026-12-22 | 40 865 066 749 677,99 $ | intragouvernementale 7 806 604 522 648,85 $ |
| 1993-04-01 | 4 225 873 987 843,44 $ | public / intragouv. = `"null"` |

**TGA, solde de clôture (millions USD, colonne `open_today_bal`)**
| date | valeur |
|---|---|
| 2026-12-23 | 872 525 M$ (ouverture 905 768, dépôts 26 197, retraits 59 440 → 905 768 + 26 197 − 59 440 = 872 525 : l'identité tient) |
| 2026-12-16 | 924 399 M$ |
| 2026-12-10 | 805 541 M$ |

**Recoupement avec FRED, fait** : `macro_us_series(TGA_WEDNESDAY)` sur le FinTerminal en production rend `WDTGAL` = **924 399** au 2026-12-16. C'est **identique au million près** au DTS du même mercredi.

**Adjudications (dernières avec résultat)**
| date | titre | résultat |
|---|---|---|
| 2026-10-15 | Bill 4 semaines | taux d'investissement 4,068 %, bid-to-cover 2,56, offert 110 Md$, accepté 117,41 Md$ |
| 2026-10-14 | Bill 17 semaines | 4,313 %, bid-to-cover 2,79, offert 75 Md$ |
| 1979-10-31 | Note 10 ans (CUSIP 912827KC5) | rendement le plus haut 10,79 %, coupon 10,75 %, offert 2 Md$ |

**Intérêts (USD, mois de novembre 2026)**
| date | ligne | montant du mois |
|---|---|---|
| 2026-11-30 | Accrued interest, Treasury Notes | 45 006 031 484,36 $ |
| 2026-11-30 | Amortized discount, Treasury Bills | 24 602 634 455,48 $ |
| 2026-11-30 | Somme des 38 lignes (calcul maison, **pas un total officiel**) | 129,74 Md$ (octobre 115,46 ; septembre 92,59) |

## 3. Couverture existante dans le dépôt (clone `main`)

- **TGA : déjà servi via FRED.** `app/services/macro_extended.py:245` sert `TGA_WEDNESDAY` = `WDTGAL` et `:246` sert `TGA_WEEKLY_AVG` = `WTREGEN`, dans le groupe `liquidity`.
  `WDTGAL` entre dans la liquidité nette (`macro_extended.py:17`, `:508`, `:526` ; `app/services/macro_inflation_liquidity.py:57` ; outil MCP décrit à `app/mcp_tools_data.py:1652` et `:1776`).
  Docs : `docs/macro-extended.md:156`, `docs/arborescence-sources.md:647`.
- **Dette totale** : aucune série FRED de dette fédérale (`GFDEBTN`, `FYGFD…`) n'apparaît dans `app/`. Le seul objet proche est `EPU_SOVEREIGN_DEBT` (`macro_extended.py:306`), qui est un indice d'incertitude, pas une dette. **Non couvert.**
- **Adjudications** : aucun résultat pour `auction` ou `adjudication` dans `app/`. **Non couvert.**
- **Charge d'intérêts de l'État** : non couverte. Les `interest_expense` trouvés (`app/services/dcf.py:434`, `xbrl_facts.py:320`, `quality_scores.py`…) concernent les **entreprises**.
- **Fiscal Data dans les docs** :
  - `docs/parallele/veille/P25-tresor-americain-fiscal-data.md` (mesure du 15/12, **debt_to_penny seulement**, RETENU 16/20) ;
  - `docs/parallele/veille/P13-public-apis.md:86`, `:125` ;
  - `docs/parallele/P15.md:68`, `:138` ;
  - `docs/phase0/contrat-sources-pays.json:230` (contrat de parsage R113, montants en chaînes) ;
  - `docs/parallele/lots.md:551-566` (P25 : « Trésor américain (Fiscal Data, quotidien et mensuel) », à mesurer).
  - Aucune ligne de `docs/chantiers.md` ne branche Fiscal Data.
- **Modèle de client à suivre** : `app/services/nyfed.py:38-112`.
  On y trouve `httpx.AsyncClient`, un `RateLimiter` propre à la source (`NYFED_LIMITER`, `:53`) et `Cache.build_key(...)` + `CACHE_TTL[...]`. Une réponse 200 vide n'est pas mise en cache (`:108`). Le champ `source` est servi dans l'enveloppe (`source: nyfed`, cf. `docs/chantiers.md:636`).

## 4. Quota, licence

- **Quota / débit : aucun documenté.** La page `https://fiscaldata.treasury.gov/api-documentation/` (HTTP 200, 568 563 o) ne contient ni « rate limit » ni « requests per ».
  Une rafale de 20 appels enchaînés a rendu 20 × 200. Le vrai plafond reste **non mesuré**.
  Les seules limites observées : `page[size]` ≤ 10 000, et un répartiteur AWS qui pose des cookies (`AWSALB`, `TS01…`) sans bloquer.
- **Licence**, citée de `https://fiscaldata.treasury.gov/api-documentation/` (section « License and Authorization ») :
  « The data is offered free, without restriction, and available to copy, adapt, redistribute, or otherwise use for non-commercial or commercial purposes. »
  Aucune clé, aucune attribution imposée.

## 5. Volume de l'historique complet

Les tailles JSON brutes sont mesurées en téléchargeant tout. Les tailles Postgres sont **estimées**, non mesurées, pour une table étroite (date + quelques `numeric` + index).

| Jeu | Lignes | JSON brut mesuré | Octets/ligne JSON | Postgres estimé (colonnes utiles) |
|---|---|---|---|---|
| Dette | 8 461 | 2 840 973 o (1 page) | 336 | ~1 Mo |
| DTS solde de caisse | 16 886 | 4 568 795 o pour 10 000 lignes → ~7,7 Mo | 457 | ~2 Mo |
| Intérêts | 7 435 | 3 248 961 o (1 page) | 437 | ~1,5 Mo |
| Adjudications | 11 154 | 32 852 702 o pour 10 000 lignes → ~36,6 Mo (CSV : 10 003 213 o / 10 000) | 3 285 | ~3 Mo pour ~15 colonnes retenues ; ~12 Mo pour les 117 |

Total : **~44 000 lignes, ~51 Mo à télécharger une fois, quelques Mo en base.** Les mises à jour se font ensuite à quelques lignes par jour : 1 pour la dette, 4 pour le DTS, environ 2 pour les adjudications, 38 par mois pour les intérêts.

## 6. Verdict

**À BRANCHER, sauf le TGA, avec une réserve sur les adjudications.**

- **TGA (DTS)** : la valeur du mercredi est un **doublon exact** de `WDTGAL` déjà servi (924 399 = 924 399). Le DTS n'ajoute que **les jours entre deux mercredis** et le détail dépôts / retraits du jour. C'est utile pour un graphe quotidien du stress de trésorerie, mais pas prioritaire : à ne brancher que si l'écran veut du quotidien.
- **Dette totale** : **ajout net**. C'est la dette au jour le jour depuis 1993, avec la part publique / intragouvernementale depuis 1997. Rien de tel n'est servi.
- **Charge d'intérêts** : **ajout net**. Mensuelle, depuis 2010, 38 postes par type de titre. Aucun équivalent public ou souverain dans le dépôt. Il faudra définir et documenter le « total » : la somme des lignes inclut les comptes intragouvernementaux.
- **Adjudications** : **ajout net sur le fond** (bid-to-cover, taux retenus, montants offerts et acceptés depuis 1979, rien dans le dépôt). Mais **le jeu n'a rien publié depuis le 2026-10-15** (74 jours). À ne brancher qu'après avoir compris ce silence, avec un seuil d'âge qui rougit, selon la règle de refresh automatique. La source alternative (TreasuryDirect) est **non mesurée**.
- Licence sans condition, pas de clé, aucun quota publié. Pièges à coder : montants en chaînes, `"null"` en chaîne, TGA lu dans `open_today_bal` depuis 2022, trois libellés successifs du TGA, crochets encodés, plafond de 10 000 lignes par page.
