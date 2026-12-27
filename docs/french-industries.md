# Portefeuilles sectoriels de Kenneth French (R92)

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
la décision**. Mesures : `docs/phase0/r92-french-industries.md`. Phase 0
antérieure : `docs/phase0/historiques-sectoriels.md` (R78, `#1081`).

Route : `GET /api/v1/markets/french-industries/{division}` — outil MCP
`markets_french_industries`. Huit découpages par code SIC (5, 10, 12, 17, 30, 38,
48, 49 industries), en mensuel, depuis **1926-07**.

## Un portefeuille à la fois, et c'est une MESURE qui l'impose

R78 a pesé les payloads avant que ce lot n'écrive une ligne :

| | octets |
|---|---:|
| un portefeuille mensuel, au plus | 21 194 (R78) → **23 943** (mesuré ici) |
| 10 industries ensemble | **209 338** |
| 12 industries ensemble | **251 249** |
| *plafond d'une réponse* | *204 800* |

**Un découpage entier ne peut donc pas être servi avec ses valeurs.** Ce n'est
pas un choix de confort, et le tronquer serait pire : un extrait ressemble trait
pour trait à une série complète.

Sans `portfolio`, la route rend donc l'**index** du découpage — les codes, leur
début réel, leurs trous, leur dernier mois — **et aucune valeur**, avec
`values_served: false` et `values_withheld_reason`. Le protocole promettait un
refus en 422 ; l'index est meilleur et il est écrit comme un écart assumé :
« donne-moi ce découpage » a une réponse juste à 2 227 octets, là où un refus
aurait laissé l'appelant deviner les codes.

## La profondeur n'est pas celle du fichier

**1926-07 est le début du FICHIER, pas celui de chaque colonne.** Mesuré sur le
découpage en 48 : huit colonnes partent plus tard, de `PerSv` (1927-07) à
**`Hlth` (1969-07)**. Servir « un siècle d'historique » serait faux de 43 ans sur
cette colonne.

`coverage.start` est le début **réel**, `coverage.file_start` celui du fichier, et
`starts_after_file_start` dit lequel regarder. Les mois absents sont comptés
**séparément avant et après** le début : `Rubbr` a 48 mois avant son début et
**12 trous après**, et les confondre ferait disparaître la différence entre « n'a
pas encore commencé » et « manque au milieu ».

Le découpage en **12** n'a aucune colonne tardive ni aucun trou : c'est celui à
préférer quand la profondeur compte plus que la finesse.

## Les marqueurs d'absence sont des `null`, et ils sont comptés

`-99.99` et `-999` sont les marqueurs de la bibliothèque. Servis tels quels, ils
se liraient comme des rendements de **−99,99 %** — un chiffre plausible pour un
portefeuille sectoriel en 1929 ou en 2008, et c'est exactement ce qui le rend
dangereux. Ils sortent en `null`, sont comptés dans `coverage.months_missing` et
listés dans `missing_months` (plafonné à 120, et le payload **dit** qu'il
tronque).

## Aucune condition d'utilisation — et le mot « licence » n'est nulle part

La bibliothèque **ne publie aucune condition d'utilisation, seulement un
copyright** : « Copyright 2026 Eugene F. Fama and Kenneth R. French », vérifié
mot pour mot dans les deux archives lues. Il est servi dans `copyright`, **un
champ qui ne s'appelle pas `license`**, et un test vérifie que ni `license` ni
`licence` n'apparaissent dans un payload. Un mot sert de garantie dès qu'il est
écrit : même doctrine que l'absence de « détresse » dans les scores de qualité.

## Le millésime CRSP est servi avec la série

**Le passé se réécrit à chaque millésime** (R78, point 4) : `vintage` le nomme
dans chaque réponse. Deux millésimes ne se comparent pas valeur à valeur, et un
millésime écrit en commentaire ne protège personne.

Mesuré le 2026-12-27 : **CRSP 202610, dernière observation 2026-10** — inchangé
depuis la lecture de R78 le 11/12, alors que les fichiers ont été republiés le
2026-12-08. Le retard de publication ne prédit pas la cadence des millésimes.

## Aucun raccordement aux ETF sectoriels, même « pour information »

R78 l'a tranché et ce lot n'y revient pas : ce sont des **rendements de
portefeuilles définis par code SIC**, pas des cours, et le découpage diffère du
GICS servi par `markets_sector*`. Un rapprochement présenté comme indicatif
serait un raccordement de fait. Un test vérifie qu'aucun code d'ETF sectoriel
n'apparaît dans le payload.

## Ce qui est réutilisé, et pourquoi rien n'est réécrit

Le lecteur d'archive est `parse_archive` (`app/services/industry_recessions.py`,
R82-3) : il gère déjà les marqueurs, le millésime, le copyright et la continuité
des mois. **Deux lecteurs du même fichier divergeraient un jour sur un cas limite
sans qu'aucun test ne casse** — un test interdit donc au module neuf d'importer
`zipfile` ou de décoder lui-même.

`FrenchClient.get_division` partage le client httpx, l'en-tête générique
(`FinTerminal-research/1.0`, **ni navigateur imité, ni coordonnées**) et
`FRENCH_LIMITER` de `get()`. Un limiteur par fournisseur — mais deux limiteurs
pour le **même** fournisseur n'en seraient pas un. Cache 24 h
(`CACHE_TTL["french_industries"]`), une clé par découpage.

## Erreurs

- **200** avec `source: "none"` et la raison nommée si l'archive est muette ou
  déformée — jamais un 500.
- **404** `unknown_division` ou `unknown_portfolio`, **avec la liste des codes**.
  Pas une série vide : elle se lirait « ce secteur n'a pas d'historique ».
