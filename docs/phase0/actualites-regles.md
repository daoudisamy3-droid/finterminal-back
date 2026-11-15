# Phase 0 du lot 12 — actualités classées par règles : ce que le fil sert, à qui il parle

**Protocole écrit et commité AVANT toute lecture du fil** (2026-11-15). La
sonde : `python -m scripts.measure_actualites_regles`, qui relit le fil figé
`docs/phase0/actualites-fil.json` et écrit `docs/phase0/actualites-regles.json`.
Aucun réseau, aucune base : rejouable au bit près sur le fichier figé.

## 0. Ce que le lot demande, et pourquoi on mesure d'abord le fil

La cellule du lot 12 : des actualités **classées par règles**, **aucun modèle
de sentiment** ; le modèle du comité reçoit la **liste figée d'événements**,
jamais le texte à juger.

Avant de choisir une liste d'événements, il faut savoir si le fil servi en
contient. Une règle qui classe un article suppose que l'article PARLE de la
société : un palmarès « 3 valeurs de dividende à acheter » qui cite RIO au
passage n'est un événement de RIO sous aucune liste. Le découpage du lot :

- **12-0** (cette page) — ce que `ticker_news` sert sur le panel réel, et la
  part des articles qu'une règle mécanique rattache à l'émetteur ;
- **12-1** — la liste fermée d'événements, transcrite d'une source publiée
  (candidate : les rubriques du formulaire 8-K de la SEC — `www.sec.gov` a
  refusé le client du poste en 403 le 2026-11-15, à déposer dans
  `docs/sources/` avant d'être citée) ;
- **12-2** et suivants — le module pur, puis la route et l'outil.

La sonde ne juge AUCUN texte : elle compte. Aucune lecture humaine ou de modèle
ne décide si un article « parle vraiment » de la société — c'est précisément
ce que le lot interdit.

## 1. Le panel, fixé avant lecture

Les positions ouvertes de `portfolio_summary` et la watchlist, au 2026-11-15,
dédoublonnées : **RIO, AIXA, AIXA.DE, EOG, TMDX, TTAN, 6525.T, RS, MPWR, KEX,
ARDX** (11 symboles). AIXA, AIXA.DE et 6525.T sont hors US : la route y saute
Finnhub et passe à FMP (`app/routes/ticker.py`, `get_news`).

Le nom de l'émetteur est le champ `company` servi par `portfolio_summary` ou
`watchlist`, tel quel.

## 2. La lecture, fixée avant lecture

`ticker_news(symbol, limit=30)` par le MCP, une fois par symbole. La route lit
**30 jours** (`from_date = today − 30`) et coupe à `limit`. `30` et non `100`
parce que chaque article pèse ~0,7 Ko avec son résumé et que le fil passe par
le contexte de l'agent ; la troncature est donc MESURÉE, pas évitée : si un
symbole rend 30 articles, sa fenêtre réelle est `now − date la plus ancienne`,
et son débit s'estime sur cette fenêtre.

Champs figés par article : `publishedDate`, `title`, `site`, `url`, et la
LONGUEUR de `text` (pas le texte : il n'entre dans aucune mesure, et il n'est
pas à nous). Par symbole : `source` et `http_status`.

## 3. Les mesures, fixées avant lecture

- **M1 — couverture** : source servie, nombre d'articles, date la plus récente
  et la plus ancienne, troncature (`n == 30`), fenêtre réelle en jours.
- **M2 — doublons** : titres identiques après la clé `nfkc_casefold_espaces`
  du lot 11d (`app/services/committee_risks.py`), au sein d'un symbole.
- **M3 — rattachement à l'émetteur**, deux règles mécaniques :
  - **R_nom** : le *nom court* de l'émetteur figure dans le titre, en mots
    entiers, après la clé `nfkc_casefold_espaces`. Nom court = `company` dont
    on retire, en fin de chaîne et tant qu'il en reste, la ponctuation finale
    et les mots de forme juridique ou de catégorie d'action de cette liste
    fermée : `inc`, `corp`, `corporation`, `co`, `company`, `group`, `plc`,
    `ltd`, `limited`, `se`, `ag`, `sa`, `nv`, `holdings`, `class`, `a`,
    `common`, `stock` ;
  - **R_symbole** : le symbole figure dans le titre entre parenthèses ou après
    `NYSE:`, `NASDAQ:`, `XETRA:`, `TSE:` (casse ignorée), suffixe de place
    retiré (`AIXA.DE` → `AIXA`, `6525.T` → `6525`).
  - Un article est **rattaché** s'il passe R_nom OU R_symbole.
- **M4 — débit rattaché** : articles rattachés ramenés à 30 jours
  (`rattachés × 30 / fenêtre réelle`).
- **M5 — sites** : répartition des articles par `site`.

## 4. Les critères, fixés avant lecture

- Un symbole est **alimenté** si son débit rattaché (M4) atteint **4 articles
  par 30 jours**, soit environ un par semaine — en dessous, une liste
  d'événements tirée du fil serait vide la plupart des semaines.
- **Le lot 12 continue sur le fil d'actualités si au moins 6 des 11 symboles
  sont alimentés.** Sinon il ne se code pas sur ce fil : les événements d'un
  émetteur se liront dans ses dépôts (lot 13), et le lot 12 se réécrit dans
  `docs/chantiers.md` avec la mesure.
- Quel que soit le verdict, la part rattachée du panel (M3) est servie, avec
  ses deux règles séparées, pour que 12-1 sache sur quoi la liste travaillera.

## 5. Résultats

*(rempli après la lecture, dans un commit postérieur)*
