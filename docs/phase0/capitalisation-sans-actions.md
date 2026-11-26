# Phase 0 — D31 : pourquoi ServiceTitan n'a pas de capitalisation dans le filtre d'actions

Rejouable :

    python -m scripts.measure_capitalisation_sans_actions --archive mesures/companyfacts.zip

Résultats figés : `docs/phase0/capitalisation-sans-actions.json`.

## Le défaut

MCP, 2026-11-26 à 23:32 UTC : `ticker_peers("TTAN")` sert
`subject_market_cap_status: share_count_unavailable` et dix pairs pris par
ordre alphabétique ; `ticker_peers("MPWR")` sert `share_basis_unverified` ;
`NAVN` relevé en `share_count_unavailable` par D30-0. Pourtant
`ticker_relative_valuation("TTAN")` calcule un P/B (4,65) et un P/FCF
(67,29), donc trouve un nombre d'actions.

## Ce que le code dit, AVANT toute lecture de donnée

Lu dans le code, pas encore mesuré :

- `discovery_market` (cron `0 23 * * 1-5`) lance
  `refresh_discovery_metrics --stage market` **sans `--archive`**
  (`app/services/scheduled_refresh.py`). Les actions ne viennent alors que
  des trois cadres `dei/EntityCommonStockSharesOutstanding`
  (`fetch_cover_page_shares`), et la forme du dépôt que des lignes déjà
  `computed` d'une passe précédente (`read_known_forms`).
- `quarterly_bulk` lance les étapes `bulk`, `classification`, `insiders`
  avec l'archive, **mais pas `market`**. Aucune passe planifiée ne requalifie
  donc la base d'actions ; celle avec archive se lance à la main.
- Les cadres `frames` et les companyfacts ne portent **aucun fait
  dimensionnel** : un émetteur qui déclare sa page de garde PAR CLASSE
  d'actions n'est dans aucun cadre.
- `/relative-valuation` lit les companyfacts (`extract_fundamentals`) :
  `shares_outstanding_end` puis repli sur `shares_outstanding_diluted`
  (`share_count_concept`).

**Hypothèses non vérifiées** que la mesure tranche : TTAN et NAVN déclarent
leur page de garde par classe (absents des cadres), et l'archive leur
donnerait une base ; MPWR a des actions par les cadres mais n'a jamais été
qualifié par une passe avec archive.

## Le protocole, fixé AVANT la lecture

**Panel nommé** : `TTAN`, `NAVN`, `MPWR`. CIK lus dans
`company_tickers.json` de la SEC, jamais tapés.

**Périmètre** : les symboles de `company_tickers.json` qui passent
`is_us_ticker`, réduits au symbole principal de chaque CIK
(`primary_tickers`), et dont le CIK est dans l'archive du 2026-11-23. C'est
une **approximation** du périmètre de production (lu dans la base, que le
poste n'a pas) : elle est nommée, et les comptes s'entendent sur elle.

Chaque ligne est qualifiée par **les fonctions du script**
(`resolve_shares`, `latest_share_form`, `qualify_market_cap`), cours supposé
présent, dans deux modes :

| mode | actions | forme du dépôt |
|---|---|---|
| A — la passe quotidienne | cadres seuls | aucune (passe à froid) |
| B — une passe avec archive | cadres puis archive | `latest_share_form` de l'archive |

Le mode A à froid rend `share_basis_unverified` pour toute ligne qui a des
actions : on n'y lit que la colonne « actions trouvées ou non ».

### Les quatre questions et leurs critères

**Q1 — TTAN et NAVN.** Pour chacun : (a) tous les concepts de l'archive dont
l'unité est `shares`, avec leur dernier `end` et leur forme ; (b) présence
dans chacun des trois cadres ; (c) statut en mode A et en mode B. Verdict
par ticker, fixé d'avance :

- `archive_only` — absent des cadres, actions en mode B : la passe
  quotidienne ne peut pas les voir, une passe avec archive les verrait ;
- `none_anywhere` — aucune base ni dans les cadres ni dans l'archive ;
- `in_frames` — présent dans un cadre (alors la cause est ailleurs, et on
  la nomme).

La cause « plusieurs classes » n'est retenue que si l'archive porte un
concept par classe OU si l'absence des cadres coïncide avec plusieurs
classes lues dans le dernier 10-K/10-Q ; sinon elle reste « non vérifiée ».

**Q2 — MPWR.** Statut en mode A et B. Verdict : `never_qualified` (actions
en mode A, `computed` en mode B : seule une passe avec archive manquait),
`not_domestic` (mode B rend `foreign_private_issuer_adr_ratio_unknown`),
`no_form` (mode B reste `share_basis_unverified`).

**Q3 — la base de `/relative-valuation`.** Pour TTAN, NAVN, MPWR : le
concept rendu par `share_count_concept`, sa dernière valeur et sa date ; et
le rapport `valeur / (marketCap / cours)` de Yahoo, lu le même jour. **Sûre**
si le rapport tombe dans **[0,9 ; 1,1]** (bande de `withhold_shares_end`,
D20-2) ; sinon nommée « base différente ».

**Q4 — combien de lignes une passe avec archive rendrait, et à quelle
justesse.** Comptes du périmètre : lignes sans actions en mode A, dont
celles qui en ont en mode B ; lignes `computed` en mode B. Puis un **panel
de justesse tiré par une règle** : parmi les lignes sans actions en mode A
et `computed` en mode B, triées par symbole, une sur `max(1, n // 40)`,
40 au plus, plus TTAN, NAVN, MPWR s'ils y sont. Pour chacune,
`market_capitalization(cours, actions, facteur de split)` de la fonction du
script, cours et splits par `fetch_prices`, contre `marketCap` de Yahoo.

Règle de décision, écrite avant de lire :

- **K4 passe** si au moins **90 %** des lignes du panel lisibles des deux
  côtés tombent dans **[0,9 ; 1,1]** du `marketCap` Yahoo, ET si TTAN y est.
  Alors D31-1 = ajouter `--stage market` à la passe avec archive de
  `quarterly_bulk` (aucune règle neuve, aucune colonne neuve), plus la
  commande à lancer par Daoudi pour requalifier tout de suite.
- **K4 échoue** sinon : les écarts sont nommés ligne par ligne, rien dans
  `app/`, D31 passe `BLOQUÉ` avec ce qu'il faudrait mesurer de plus.
- **Une capitalisation Yahoo ne remplace jamais** le calcul : elle sert ici
  de témoin, pas de source.

Les déposants étrangers (`RIO`, `NVO`, `VOXR`) restent hors périmètre.

Réseau : SEC (`company_tickers.json`, trois cadres) sous le User-Agent du
poste, lu dans l'environnement et jamais imprimé ; Yahoo pour les cours et
les `marketCap` du panel. Erreur réseau persistante après deux reprises :
sortie 3, rien d'écrit. Un cadre en 404 est un cadre non publié, nommé.

## Résultats

À remplir après la lecture.
