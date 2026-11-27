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

## Résultats (lus le 2026-11-26 à 23:58 UTC, 521 s)

Cadres `CY2026Q3I` (4 214 CIK), `CY2026Q2I` (4 462), `CY2026Q1I` (4 615).
Périmètre approché : **6 965** symboles principaux, 0 illisible.

### Q1 — TTAN et NAVN : `archive_only` tous les deux

| | dans un cadre | mode A | mode B | base en mode B |
|---|---|---|---|---|
| `TTAN` | aucun des trois | `share_count_unavailable` | `computed` | moyenne diluée 92 378 699 au 2026-01-31 (10-K) |
| `NAVN` | aucun des trois | `share_count_unavailable` | `computed` | **fin d'exercice 45 782 871 au 2025-01-31**, avant l'introduction en bourse |

Ni l'un ni l'autre ne porte **aucun** `dei:EntityCommonStockSharesOutstanding`
dans l'archive (MPWR en porte 62 points) : leur page de garde n'est déclarée
que sous une dimension. La cause « plusieurs classes » reste **non vérifiée**
au sens du protocole — aucun concept par classe dans l'archive (elle n'en
porte pas par construction), et le 10-K n'a pas été lu. Le chemin, lui, est
établi : la passe quotidienne (cadres seuls) ne peut pas leur trouver
d'actions ; une passe avec archive leur en trouverait.

### Q2 — MPWR : `never_qualified`

Actions de la page de garde en mode A (48 768 000 au 2026-10-27, cadres),
`computed` en mode B (forme 10-K). Seule une passe avec archive manquait :
`quarterly_bulk` ne lance pas `--stage market`, et la passe quotidienne ne
qualifie que les lignes déjà `computed` avant elle.

### Q3 — la base de `/relative-valuation`

| | concept | valeur | Yahoo implicite | rapport | verdict |
|---|---|---|---|---|---|
| `TTAN` | moyenne diluée (aucun nombre de clôture) | 92 378 699 (exercice 2026) | 96 467 908 | 0,958 | sûre |
| `MPWR` | nombre de clôture | 47 877 000 (2025) | 48 767 998 | 0,982 | sûre |
| `NAVN` | moyenne diluée (clôture sur moins de la moitié des exercices) | 97 795 703 (exercice 2026) | 260 410 509 | **0,376** | **base différente** |

La moyenne pondérée de l'exercice de l'introduction en bourse ne compte les
actions nouvelles qu'au prorata des jours : chez NAVN, la capitalisation de
`/relative-valuation` est donc **2,7 fois trop petite**, et ses multiples
aussi. Constat hors du périmètre de D31, nommé ici.

### Q4 — une passe avec archive : **K4 échoue**

Sur le périmètre : **2 468** lignes sans actions en mode A ; **1 594** en
trouvent dans l'archive ; **593** deviennent `computed` en mode B. En mode B :
4 714 `computed`, 874 `share_count_unavailable`, 1 128 ADR, 249
`share_basis_unverified`.

Panel de justesse (règle du protocole, 40 + TTAN + NAVN) : 42 lignes, 39
lisibles des deux côtés, **18 dans [0,9 ; 1,1] du `marketCap` Yahoo, soit
46,2 %** pour 90 % exigés. TTAN y est (0,958). **K4 échoue : rien dans
`app/`.**

Les écarts, ligne par ligne (`docs/phase0/capitalisation-sans-actions.json`,
`panel`), se rangent en deux familles — observation, pas une règle :

- **la base retenue est ancienne** (plus d'un an) : 16 lignes, **2 dans la
  bande**. `resolve_shares` prend la clôture XBRL AVANT la moyenne diluée
  quel que soit son âge : `SHOP` sort sur sa clôture de **2014** (rapport
  0,031), `IBKR` 2015 (0,038), `EVGO` 2021 (0,001), `NAVN` janvier 2025
  (0,176), `TOP`, `OPFI`, `VIA`, `RDAR`… ;
- **la base est récente mais n'est pas celle de la société entière** : 23
  lignes, 16 dans la bande. Hors bande : `SDHC` 0,181, `BHM` 0,289, `NTSK`
  0,524, `PTRN` 0,651, `BRCB` 0,740 (une classe seule, ou l'année de
  l'introduction), `FRSH` 1,120 et `HIMS` 1,102 (dilution potentielle comptée).

Même en ne gardant que les bases récentes, la part tombe à 70 % : une règle
de fraîcheur seule ne passerait pas.

### Décision

D31 passe **`BLOQUÉ` — non servable sur mesure**. Le `null` servi
aujourd'hui pour TTAN est plus juste que ce qu'une passe avec archive
écrirait pour les 593 lignes qu'elle rattraperait. **Rouvrir seulement si**
une règle écrite d'avance — base bornée en âge ET repérage des bases d'une
seule classe ou de l'année d'introduction — est mesurée sur un panel NEUF
(même tirage, rangs décalés) et passe K4.

**Conséquence pour la commande de D29** (`refresh_discovery_metrics --stage
market --archive …`, à lancer par Daoudi) : elle écrit ces 593 lignes, dont
`SHOP` à 5,2 Md$ au lieu d'environ 170 ; la passe quotidienne suivante
(23:00 UTC, sans archive) les remet en `share_count_unavailable`. Le défaut
dure donc au plus une journée, mais il existe.
