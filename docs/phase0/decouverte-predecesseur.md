# Phase 0 — D29 : les colonnes de découverte de XOM, DMRC, XPRO, lues sous chaque CIK

Rejouable :

    python -m scripts.measure_decouverte_predecesseur --archive mesures/companyfacts.zip

Résultats figés : `docs/phase0/decouverte-predecesseur.json`.

## Le défaut

D28 (`#568`) fait calculer les ratios de `financial_metrics` de trois tickers
sur l'entité qui dépose les comptes annuels (`docs/phase0/bulk-predecesseur.md`),
mais la ligne garde le CIK de la table — la holding. Or
`scripts/refresh_discovery_metrics.py` joint ses quatre étapes sur ce CIK.
MCP `screener(sector="Energy", market_cap="Mega Cap")`, 2026-11-25 avant la lecture,
ligne `XOM` : `piotroski`, `altman_z2`, `roic`, `sic` à `null`, **et
`market_cap_usd` `null` avec `market_cap_status` `share_basis_unverified`**
alors que `shares_outstanding` (4 079 222 444, page de garde au 2026-09-30) et
`price` sont servis. La note de D29 ne nommait que trois colonnes : la
capitalisation en est une quatrième, relevée ici avant toute lecture.

## Le protocole, fixé AVANT la lecture

Les trois tickers et leurs deux CIK sont ceux que D28 a substitués, lus dans
`docs/phase0/bulk-predecesseur.json` (`decision == "substitue"`), aucun
ajouté à la main. Pour chacun, **chaque étape est rejouée deux fois, par ses
propres fonctions** (`scripts/refresh_discovery_metrics.py`, jamais une copie),
une fois sous le CIK de la table (T), une fois sous le CIK qui dépose (D) :

| étape | ce qui est rejoué | grandeur relevée |
|---|---|---|
| `bulk` | `build_bulk_rows` sur l'archive du 2026-11-23 | `piotroski`, `altman_z2`, `roic`, `beneish_m`, `total_debt` |
| `market` | `fetch_cover_page_shares` (trois cadres), `read_archive_shares`, `fetch_prices`, `build_market_rows` | actions de la page de garde, forme du dépôt, `market_cap_status`, `market_cap` |
| `classification` | `read_sub_txt` sur les quatre jeux `calendar_quarters` du jour | `sic` par jeu, et l'union telle que l'étape la bâtit |
| `insiders` | `read_form345` sur le premier jeu publié des quatre | dépôts par CIK émetteur, `insider_buyers` |

**Règle de décision, par étape et par ticker, écrite avant de lire :**

1. T sert la grandeur → l'étape lit **à raison** la holding, rien à changer.
2. T rend `null` et D la sert → l'étape **doit lire D** pour ce ticker.
3. T et D rendent `null` → rien à changer (absence réelle, pas un défaut de jointure).
4. T et D servent des valeurs différentes (`sic`) → on garde T, l'écart est nommé.

**Garde propre à `market`.** La forme du dépôt ne s'emprunte à D que si les
actions servies sous T (page de garde) et le dernier encours de fin
d'exercice de D sont dans la bande **[0,9 ; 1,1]** — la bande de
`withhold_shares_end` (D20-2). Hors bande, la base d'actions de la holding
n'est pas celle des comptes de D : la ligne reste `share_basis_unverified`.

**Pas de règle neuve sur le choix de D** : c'est la substitution de D28
(index de la SEC, zéro contradiction, dix montants concordants, un seul
candidat), qui n'est pas rejouée ici.

Réseau : SEC (trois cadres `frames`, quatre jeux FSDS, au plus quatre jeux
Form 345) sous le User-Agent du poste, jamais imprimé, et Yahoo pour trois
cours. Une erreur réseau persistante après deux reprises : sortie 3, rien
d'écrit. Un jeu SEC en 404 est un jeu non publié, nommé, pas une erreur.

## Résultats (lus le 2026-11-25 à 02:30 UTC, 87 s)

Jeux lus : cadres `frames` `CY2026Q3I` à `CY2026Q1I` (5 106 CIK) ; FSDS
`2026q3`, `2026q2`, `2026q1` (`2026q4` non publié) ; Form 345 **`2026q1`**
seulement (`2026q4`, `2026q3` et `2026q2` non publiés au 2026-11-25), fenêtre
de dépôt 2026-01-02 → 2026-03-31.

### `bulk` — les scores

| ticker | sous T (holding) | sous D (qui dépose) | décision |
|---|---|---|---|
| `XOM` | tout `null` | Piotroski **4** (7 critères), dette **43 537 M$**, Altman `null` | lire D |
| `DMRC` | tout `null` | Piotroski **2** (7), Altman Z″ **−22,86** | lire D |
| `XPRO` | tout `null` | Piotroski **5** (7), Altman Z″ **3,28**, dette **79 M$** | lire D |

ROIC et Beneish restent `null` sous les deux CIK : absence réelle, rien à
changer.

### `market` — la capitalisation

Sous T, les trois servent les actions de la page de garde de la holding
(XOM 4 079 222 444 au 2026-09-30) mais **aucune forme de dépôt** : la holding
n'a pas d'encours annuel dans l'archive, d'où `share_basis_unverified` et une
capitalisation `null`. Sous D, la forme est `10-K`.

| ticker | actions page de garde T | dernier encours de fin d'exercice D | rapport | bande [0,9 ; 1,1] | décision |
|---|---|---|---|---|---|
| `XOM` | 4 079 222 444 (2026-09-30) | 4 179 000 000 (2025-12-31) | **0,976** | dedans | forme lue sous D |
| `XPRO` | 111 793 099 (2026-10-27) | 116 295 090 (2024-12-31) | **0,961** | dedans | forme lue sous D |
| `DMRC` | 27 688 181 (2026-11-06) | 21 901 000 (2025-12-31) | **1,264** | **dehors** | reste `share_basis_unverified` |

La garde mord sur `DMRC` : 26 % d'actions de plus côté holding qu'au dernier
bilan de Digimarc. Ce n'est pas la même base, la capitalisation reste `null`.

### `classification` — le SIC

| ticker | T dans les FSDS | D dans les FSDS | décision |
|---|---|---|---|
| `XOM` | **absent des trois jeux** | 2911 dans les trois | lire D |
| `DMRC` | 7373 (`2026q3`) | 7373 (`2026q2`, `2026q1`) | T à raison |
| `XPRO` | 1389 (`2026q3`) | 1389 (`2026q2`, `2026q1`) | T à raison |

Pour `DMRC` et `XPRO`, la holding a déposé un 10-Q au troisième trimestre et
y porte le même SIC. Pour `XOM`, son premier dépôt tombe dans `2026q4`, pas
encore publié : la holding y apparaîtra d'elle-même en janvier. Lire D ne
sert donc qu'en attendant, et ne contredit jamais T (même code partout où les
deux existent). Pays de constitution : `KY` sous T, `NL` sous D pour `XPRO` —
la règle 4 garde T.

### `insiders` — les achats d'initiés

Le seul jeu publié (`2026q1`) **précède les trois holdings** : 0 dépôt sous
T, 19 (XOM), 11 (DMRC), 14 (XPRO) sous D. La règle dit « lire D », mais les
trois ont **0 acheteur** des deux côtés : aucune valeur servie ne change
aujourd'hui. Les jeux suivants porteront les dépôts sous T.

## Ce que ça décide (pour D29-1)

- `bulk` : lire l'entité qui dépose pour les trois substitués de D28 —
  `XOM`, `DMRC`, `XPRO` gagnent un Piotroski, deux un Altman, deux une dette.
- `market` : emprunter la FORME du dépôt à D quand le rapport tient dans la
  bande — `XOM` (≈ 645 Md$ au cours du 2026-11-24, 158,23 $) et `XPRO` gagnent
  leur capitalisation ; `DMRC` reste `null`, nommé. Les actions restent
  celles de la holding.
- `classification` : SIC de D seulement quand T n'en a aucun — `XOM` seul.
- `insiders` : unir les dépôts sous T et sous D ; sans effet servi aujourd'hui.
- **Comment D29-1 connaît D** : la ligne de `financial_metrics` ne le garde
  pas, et ajouter une colonne exige un `ALTER TABLE` à la main. Le plus court
  est que `refresh_discovery_metrics` rejoue la résolution de D28 sur son
  propre cas C (trois appels à l'index de la SEC aujourd'hui), en partageant
  la fonction de `refresh_bulk_facts` plutôt qu'en la copiant.
