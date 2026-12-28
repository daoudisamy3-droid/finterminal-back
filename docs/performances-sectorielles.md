# Performances des onze secteurs (ETF SPDR)

`app/services/sector_performance.py` (pur), servi par
`GET /api/v1/markets/sector-performance` et l'outil MCP
`markets_sector_performance` (F12-1, `#401`). La mesure est dans
`docs/phase0/performances-sectorielles.md` ; rien n'est recopié ici.

## Décidé

- **Les onze ETF sectoriels SPDR, un par secteur GICS** : il n'y en a pas
  d'autre à choisir.
- **La série se lit en `2y`** : le `1y` de Yahoo commence après la borne d'un an.
- **`D` est la dernière séance complète** : la bougie encore en cours est écartée
  et nommée (`excluded_partial`).
- **Horizons calendaires** : la référence est la dernière séance au plus tard à
  la borne, jamais la plus proche d'après. Sinon `null` avec sa raison.
- **C'est un rendement, distributions réinvesties.** Le libellé n'est servi que
  si la clôture est bien ajustée (`source_adj_close`).
- **`as_of` seulement si les onze partagent la même date** : comparer deux jours
  différents sans le voir serait comparer deux marchés.
- **Le poids Yahoo s'apparie par `top_etfs`**, jamais par ressemblance de nom, et
  seulement si les onze secteurs Yahoo répondent. C'est une part du marché US
  selon Yahoo, pas le poids GICS du S&P 500.
- **Les secteurs Yahoo se lisent un par un** (à froid, les onze lectures
  simultanées en perdaient) ; les onze séries d'ETF restent lues ensemble.
- Aucun classement, aucune couleur, aucun mot de jugement.

## Un secteur en détail (R79)

`app/services/sector_detail.py` (pur), servi par
`GET /api/v1/markets/sector-performance/{symbol}` et l'outil MCP
`markets_sector_detail`. Mesure : `docs/phase0/detail-secteur.md`.

- **Une seule lecture** : la série quotidienne ajustée complète. Les mois en sont
  tirés (identiques aux bougies mensuelles de Yahoo) et les baisses se lisent sur
  les séances, pas en fin de mois.
- **Mois entiers seulement** : décembre 1998, amputé, ne sert que de départ ; le
  mois en cours est servi à part.
- **Ni asymétrie ni aplatissement** : l'aplatissement a manqué son critère.
- **La saisonnalité part avec sa note** : un ETF sur onze s'écarte du hasard.
- **Pas de table** : l'historique est gardé dans le cache commun (24 h, la séance
  dans la clé), donc lu une fois par séance et non à chaque affichage. Une table
  aurait demandé sa planification et son contrôle d'âge pour une lecture d'une
  demi-seconde. Conséquence : si Yahoo tombe, la vue tombe avec lui.
- Le poids, les fondamentaux et la valorisation du marché **ne sont pas recopiés** :
  `related` donne leurs routes.

## P30 étape 1 — Monde et Europe (2026-12-28)

`app/services/sector_markets.py` (pur), servi par les mêmes route et outil avec
`market=world|europe` ; `us` ou absent rend la réponse d'avant, à l'octet (test
sur la vraie réponse capturée avant la modification). Mesures :
`docs/phase0/p30-etf-sectoriels.md`.

- **Monde = dix Xtrackers MSCI World (GICS), Europe = dix-neuf iShares STOXX
  Europe 600 (ICB)**, tous cotés à Xetra en EUR : séance close lue sur XETR.
- **ICB n'est pas GICS** : la réponse le dit (`classification`), la table
  code ICB → libellé est testée, et chaque supersecteur est servi OU absent.
- **Un secteur sans ETF fiable est dans `absent` avec sa raison** : immobilier
  Monde ; en Europe, le supersecteur 4520 (aucun ETF) et les trois que seuls des
  indices HISTORIQUES approchent (6010, 4510, 4020) — ces trois ETF sont servis
  sous leur propre nom, sans code ICB.
- **Pas de poids Yahoo hors US** : c'est une part du marché américain.
- **Lectures en séquence**, pas en `gather` : dix-neuf appels simultanés sur un
  quota partagé n'ont pas été mesurés.
