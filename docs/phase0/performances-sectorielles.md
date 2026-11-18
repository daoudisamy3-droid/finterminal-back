# Phase 0 de F12 — les performances des onze secteurs (ETF SPDR)

F12 : une route qui sert, pour les onze ETF sectoriels SPDR, la performance sur
une séance, une semaine, un mois et un an, préalable de la carte des secteurs
du front (F14). La file pose la question à trancher avant tout code : **les
ETF suivent GICS, les poids servis par `/markets/sectors` suivent la taxonomie
Yahoo** ; le rapprochement se mesure avant de colorer quoi que ce soit.

Découpé le 2026-11-18 : **F12-0** (cette mesure), **F12-1** (route et outil).

## §0. Ce qui est mesuré, et par où

Le cloud ne sort pas vers Yahoo (doctrine, « presque tout l'extérieur est
fermé ») : tout se lit par le MCP FinTerminal et se **fige** dans
`docs/phase0/performances-sectorielles-gel.json`, que
`python -m scripts.measure_performances_sectorielles` relit sans réseau.

- `ticker_ohlcv(symbol, period="1y")` pour chacun des onze ETF : la série
  quotidienne servie (ajustée des dividendes par défaut, `auto_adjust=True`,
  `app/services/yfinance_service.py`). Seules la date, la clôture et la colonne
  `Dividends` sont recopiées.
- `markets_sectors()` : les onze secteurs Yahoo, clé, nom, poids.
- `markets_sector(key)` pour chacun : la liste `top_etfs` que Yahoo rattache
  lui-même au secteur. C'est Yahoo qui fait le rapprochement, pas nous.

## §1. Le panel — les onze, aucun choix

`XLB` matériaux, `XLC` services de communication, `XLE` énergie, `XLF`
finance, `XLI` industrie, `XLK` technologies de l'information, `XLP`
consommation de base, `XLRE` immobilier, `XLU` services aux collectivités,
`XLV` santé, `XLY` consommation discrétionnaire. Ce sont les onze secteurs
GICS ; il n'y en a pas d'autre à choisir.

## §2. Les horizons, définis avant la lecture

`D` est la dernière séance servie. La performance sur un horizon est
`clôture(D) / clôture(R) − 1`, où `R` est :

| horizon | `R` |
|---|---|
| séance | la séance qui précède `D` |
| semaine | la dernière séance **au plus tard** à `D − 7 jours` |
| mois | la dernière séance au plus tard à `D − 1 mois calendaire` |
| un an | la dernière séance au plus tard à `D − 1 an calendaire` |

Une `R` absente de la série rend `null` avec sa raison, jamais la plus proche
séance d'après. Calendaire et non « n séances » : un jour férié ne déplace pas
la borne, et c'est la convention des pages de performance publiées.

## §3. Les critères, fixés avant la lecture

- **C1 — la série est servie** : pour **11 ETF sur 11**, au moins 245 séances
  dans `period="1y"` et la dernière séance à moins de 5 jours calendaires de la
  lecture. Sous 11, la route sert le secteur manquant en `null` nommé ; C1
  échoue seulement sous **9**.
- **C2 — les quatre horizons ont leur `R`** : pour 11 sur 11, la séance `R` de
  l'horizon « un an » existe **dans la même requête** `period="1y"`. Si elle
  manque (la fenêtre de Yahoo commence après `D − 1 an`), F12-1 doit demander
  `period="2y"` ; C2 nomme le nombre de jours manquants.
- **C3 — ce que mesure la clôture** : la série est ajustée des distributions
  (rendement total) ou pas (prix seul). Lu sur les ETF qui ont distribué dans
  la fenêtre : une clôture ajustée **n'a pas de saut** à la date ex-dividende
  égal au montant distribué. Le critère ne passe ni n'échoue : il décide du
  libellé (« rendement, dividendes réinvestis » ou « variation du prix »), que
  F12-1 servira tel quel.
- **C4 — le rapprochement GICS / Yahoo** : chaque ETF SPDR figure dans
  `top_etfs` d'**un seul** secteur Yahoo, et chaque secteur Yahoo reçoit **un
  seul** ETF. Passe si la bijection tient pour **11 sur 11**. Sinon, les
  secteurs non appariés sont nommés et F12-1 sert la performance de l'ETF
  **sans** le poids Yahoo correspondant — jamais un appariement par
  ressemblance de nom.
- **C5 — la taille servie** : le payload de F12-1 (onze lignes, quatre horizons,
  les dates `D` et `R`, le libellé) tient sous 8 Ko en JSON compact. Une
  estimation construite sur les lignes réelles, au format servi.

## §4. Ce que cette Phase 0 ne fait pas

Elle ne colore rien, ne classe rien, ne dit pas quel secteur « surperforme » :
le front affiche des nombres et leurs dates. Elle ne mesure pas la composition
des ETF ligne par ligne (aucun outil MCP ne sert les avoirs d'un ETF) : C4 lit
le rattachement que Yahoo publie, pas la liste des titres.

## §5. Résultats — lus le 2026-11-18 à 23:05 UTC, après la clôture de New York

Gel : `docs/phase0/performances-sectorielles-gel.json` (onze séries de 251
séances, clôture et distributions ; les `top_etfs` des onze secteurs, arrivés
**en ligne** sans fichier, sont transcrits). Résultat :
`docs/phase0/performances-sectorielles.json`. Tests :
`tests/test_measure_performances_sectorielles.py` (6).

| critère | verdict | ce qui l'a tranché |
|---|---|---|
| C1 série servie | **passe, 11 / 11** | 251 séances chacun, du 2025-11-19 au 2026-11-18, source `yfinance` |
| C2 borne d'un an | **échoue, 0 / 11** | la fenêtre `1y` commence le **2025-11-19**, la borne est le 2025-11-17 : **2 jours manquent**, aux onze |
| C3 ce que mesure la clôture | **rendement, distributions réinvesties** | `adjustment_rule.default = source_adj_close` sur les onze ; 4 distributions chacun dans la fenêtre ; le split 2:1 du **2025-12-05** (XLB, XLE, XLK, XLU, XLY) ne fait aucun saut (de −0,94 % à +0,73 % ce jour-là) |
| C4 bijection GICS / Yahoo | **passe, 11 / 11** | chaque ETF dans les `top_etfs` d'un seul secteur, chaque secteur reçoit un seul ETF ; premier de sa liste sauf XLK (3ᵉ, derrière QQQ et VGT) et XLRE (4ᵉ, derrière VNQ, SCHH, DFAR) |
| C5 taille | **passe, 4 002 o** | onze lignes, quatre horizons, dates `D` et `R`, poids Yahoo, sous 8 Ko |

**Ce que F12-1 en retient, et c'est contraire à l'attendu.**

1. **`period="2y"`, pas `1y`.** Le « un an » de Yahoo n'est pas un an
   calendaire : demander `1y` le 2026-11-18 rend une première séance le
   2025-11-19, donc la performance sur un an serait `null` partout, ou — pire —
   calculée sur la première séance servie, soit **un an moins deux jours**, sans
   que rien ne le dise. La requête `2y` coûte une lecture interne de plus, pas
   un octet servi.
2. **`D` est la dernière séance COMPLÈTE.** À 23:05 UTC, deux heures après la
   cloche, la ligne du 2026-11-18 est encore nommée en cours par
   `partial_candles.last` (règle de séance, minuit local) ; `D` vaut donc le
   2026-11-17. La route sert `D` et la ligne écartée, comme le profil de volume
   (F15).
3. **Le libellé est « rendement, distributions réinvesties »**, servi par la
   route : la clôture servie est ajustée, ce n'est pas une variation de prix.
4. **Le poids Yahoo s'apparie par la liste `top_etfs`**, onze sur onze. Il
   reste une part du marché US selon la taxonomie Yahoo, pas le poids GICS du
   S&P 500 : la route le nomme ainsi.

Contrôle de vraisemblance, pas un critère : sur la semaine close le
2026-11-17, neuf ETF sur onze reculent, XLE (+1,85 %) et XLP (+0,47 %)
montent ; sur le mois, XLK recule de 11,02 %. Rien n'est coloré ici.
