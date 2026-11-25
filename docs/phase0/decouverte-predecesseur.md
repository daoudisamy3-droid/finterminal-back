# Phase 0 — D29 : les colonnes de découverte de XOM, DMRC, XPRO, lues sous chaque CIK

Rejouable :

    python -m scripts.measure_decouverte_predecesseur --archive mesures/companyfacts.zip

Résultats figés : `docs/phase0/decouverte-predecesseur.json`.

## Le défaut

D28 (`#568`) fait calculer les ratios de `financial_metrics` de trois tickers
sur l'entité qui dépose les comptes annuels (`docs/phase0/bulk-predecesseur.md`),
mais la ligne garde le CIK de la table — la holding. Or
`scripts/refresh_discovery_metrics.py` joint ses quatre étapes sur ce CIK.
MCP `screener(sector="Energy", market_cap="Mega Cap")`, 2026-11-25 02:35 UTC,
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

## Résultats

À remplir par la lecture.
