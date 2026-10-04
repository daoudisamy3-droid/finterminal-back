# OHLCV hebdomadaire et mensuel — décision

**2026-10-04.** Mesures : `docs/phase0/ohlcv-weekly-monthly.md`. Sonde :
`scripts/measure_ohlcv_intervals.py`. Tests : `tests/test_ohlcv_intervals.py`.

Le besoin de la case : « aujourd'hui plafonné à ~4 ans en quotidien ». Il est
réel et le chiffre est juste — le plafond de transport MCP est
`PAYLOAD_LIMIT_BYTES = 200 * 1024`, soit **204 800 octets**, et le quotidien
le franchit entre 3 et 4 ans. L'hypothèse qui accompagnait la case,
« 1wk/1mo passent sous le plafond MCP de 200 Ko », est en revanche **vraie à
moitié**, et ce document dit laquelle.

---

## D1. Un PARAMÈTRE, pas un outil neuf — et pas un paramètre neuf non plus

**Décidé : `timeframe` accepte deux valeurs de plus, `1week` et `1month`.**
Aucun outil MCP ajouté, aucun paramètre ajouté. Le compte d'outils reste
**75**, mesuré depuis `list_tools()`.

Les trois options étaient :

1. un outil MCP neuf, `ticker_ohlcv_weekly` ;
2. un paramètre neuf `interval` sur `ticker_ohlcv` ;
3. deux valeurs de plus sur le paramètre `timeframe` qui existe déjà.

**(1) est écartée.** Un 76e outil forcerait à rebaser quatre compteurs
épinglés (`tests/test_mcp_data_tools.py`, `tests/test_mcp_socle.py`,
`tests/test_mcp_ticker_tools.py`, `tests/test_portfolio_dca.py`) plus deux
sous-compteurs (36 outils ticker, 38 outils data) et un commentaire
arithmétique (`# 1 + 36 + 38`) — sept endroits pour une fonctionnalité qui
tient dans deux valeurs de chaîne. Le dépôt a déjà payé ce piège : un dixième
échec local introduit sur un quatrième compteur, vu seulement en lançant la
suite entière. L'argument de découvrabilité, lui, est servi par la DESCRIPTION
de l'outil, qui est ce qu'un agent lit réellement.

**(2) est écartée aussi**, et c'est l'arbitrage moins évident. La convention
du dépôt pour un paramètre optionnel d'outil MCP est bien `X | None = None`
avec `if v is not None`, et 7 paramètres la suivent. Mais `ticker_ohlcv` porte
DÉJÀ un axe d'intervalle : `timeframe`, avec `1day`, `1hour`, `4hour`. Ajouter
`interval` à côté donnerait **deux noms pour un seul axe**, et un agent qui lit
`timeframe=1day` et `interval=1wk` dans la même signature n'a aucun moyen de
savoir lequel gagne. Le coût d'un vocabulaire dédoublé se paie à chaque appel ;
celui d'une valeur de plus se paie une fois.

**(3) est retenue.** Conséquence de vocabulaire : la route sert `1week` et
`1month`, pas `1wk`/`1mo`, parce que l'axe existant parle en `1day`/`1hour`.
La traduction vers le vocabulaire yfinance est dans
`ohlcv_intervals.TIMEFRAME_TO_INTERVAL`, à un seul endroit.

---

## D2. Ce qui est servi, et jusqu'où

| `timeframe` | source | borne mesurée | pire cas à la borne |
| --- | --- | --- | --- |
| `1day` | yfinance (puis FMP, TwelveData) | **3 ans** | 157 426 octets (ISDW.L, 760 bougies) |
| `1week` | **yfinance seul** | **18 ans** | 196 937 octets (ISDW.L, 940 bougies) |
| `1month` | **yfinance seul** | toute la profondeur publiée | 151 708 octets (GE, 778 bougies) |

Les octets sont ceux de la **réponse réelle**, mesurés par `ASGITransport` sur
l'application, blocs `partial_candles` et `adjustment_rule` compris — pas un
`json.dumps` maison. La première écriture de la sonde encodait l'enveloppe
avec les séparateurs par défaut de `json.dumps` et surestimait de **7,2 %**
(185 982 octets annoncés contre 172 604 servis sur 888 bougies d'AAPL) ; la
borne hebdomadaire en sortait à 17 ans au lieu de 18.

`1week` et `1month` sont yfinance-seul et **sans repli**, pour une raison
mesurée et non par paresse : FMP ne sert plus la famille `ohlcv`
(`AUDIT_DATA.md` §1.4) et son `historical-chart` n'a pas de granularité
au-delà de la journée. Faire traverser `_route` à ces deux timeframes
laisserait la chaîne couronner `fmp` sur une granularité qu'il ne sert pas —
le défaut exact que `tests/test_source_never_lies.py` verrouille.

Le défaut de `period` reste `max`, inchangé. Un défaut différent ferait rendre
à la route autre chose que ce que l'outil MCP rend pour les mêmes arguments, et
borner la fenêtre par défaut serait une troncature déguisée en réglage.

---

## D3. Ce que je REFUSE de servir, et la mesure qui le disqualifie

**Rien n'est tronqué. Tout dépassement sort en refus nommé**, par le
`too_large` qui existe déjà : `payload_too_large`, avec `bytes`, `limit` et
`path`. Je n'ai pas ajouté de garde de profondeur côté route, et c'est un
choix : une seconde borne, en années, divergerait de la première, en octets,
dès que les prix d'un titre gagneraient un chiffre. La mesure en octets est la
seule qui ne mente pas.

Ce qui est donc refusé, avec le chiffre :

| demande | octets mesurés | pourquoi |
| --- | --- | --- |
| `1week` + `period=max` sur AAPL | **468 959** | 2,29 × le plafond |
| `1week` + `period=max` sur GE | **649 392** | 3,17 × le plafond |
| `1week` + `period=max` sur ISDW.L | **205 026** | 1,001 × le plafond |
| `1week` + `period=20y` | **204 919** (ISDW.L) | 1,0006 × le plafond |
| `1day` + `period=4y` | **209 510** (ISDW.L) | première profondeur refusée |
| `1day` + `period=max` sur GE | **3 109 742** | 15,2 × le plafond |

**C'est la contradiction centrale de ce lot** : l'hypothèse disait que
`1wk`/`1mo` passaient sous le plafond. **`1mo` passe, `1wk` ne passe pas sur
les longues profondeurs.** Un `ticker_ohlcv(symbol, period="max",
timeframe="1week")` est refusé sur 7 des 9 symboles du panel.

Et la borne hebdomadaire s'arrête à 18 ans plutôt qu'à 20 pour une raison
mesurée : **au-delà, le verdict n'est pas déterministe.** Trois appels
identiques sur ISDW.L rendent 196 937 octets à 18 ans (marge 7 863, stable au
octet près), 204 743 à 19 ans (marge 57 octets) et 204 919 à 20 ans (119
octets de trop) ; sur `max`, deux appels de la même seconde diffèrent de 60
octets. La bougie en cours gagne et perd des chiffres de volume en séance, et
cela suffit à franchir le plafond dans un sens ou dans l'autre. Servir 19 ans
serait servir un endpoint qui marche une fois sur deux.

`1month` n'est pas garanti non plus : il passe sur tout le panel, pire cas
151 708 octets, mais à 74,1 % du plafond. Le plafond mensuel serait atteint
vers 83 ans de bougies ; aucune série Yahoo mesurée n'y arrive.

---

## D4. Le sort de la bougie partielle : NOMMÉE aux deux bords, jamais retirée

Mesuré, deux fois, et aucun des deux cas n'était dans le brief :

- **Bord droit.** La bougie `1mo` d'AAPL datée `2026-10-01` portait l'agrégat
  de 2 séances sur 21, servie avec la même forme que les 501 autres. Son
  volume n'est même pas réconciliable : 102 830 352 contre 69 551 800 sommés
  depuis le quotidien.
- **Bord gauche.** Une fenêtre ouverte en milieu de semaine fait servir la
  première bougie tronquée mais DATÉE du lundi de son seau. La même bougie
  `2026-08-31` sort avec Open=319,6 sur une fenêtre ouverte ce lundi-là et
  Open=326,87 sur une fenêtre ouverte le mercredi suivant.

**Décidé : les deux bords sont NOMMÉS dans le payload, et aucune bougie n'est
retirée.** Le bloc `partial_candles` porte `first`, `last`, la règle appliquée,
l'horloge de référence et son `unit`. Les raisons sont nommées et disjointes :
`seau_calendaire_en_cours` à droite, `seau_ouvert_avant_la_fenetre_demandee` à
gauche.

Pourquoi NOMMER plutôt qu'EXCLURE : la bougie en cours est l'information la
plus demandée d'une série de prix, et la retirer la rendrait invisible sans la
rendre fausse. Nommée, elle reste lisible et l'agent sait quoi en faire ;
retirée, la série s'arrêterait une semaine avant aujourd'hui sans dire pourquoi.
C'est l'inverse de la doctrine du dépôt sur `too_large` — où l'on refuse au
lieu de tronquer — parce que la nature du problème est inverse : là, la
troncature était indétectable ; ici, l'incomplétude est nommable.

La règle est **CALENDAIRE et non boursière**, et c'est un compromis assumé : un
seau est déclaré incomplet tant que sa date de fin n'est pas passée. Un samedi,
la semaine n'a plus de séance à recevoir mais son seau n'est pas clos, et la
bougie est alors signalée incomplète **par excès**. Un faux rouge se vérifie,
un faux vert se propage. L'alternative — compter les séances attendues —
exigerait un calendrier de places que le dépôt ne porte pas, et le déduire
serait de la donnée inventée.

Le bord gauche n'est mesurable que pour une profondeur RELATIVE (`3y`, `6mo`).
Pour `max` et `ytd`, `partial_candles.first` vaut `null` et
`first_unavailable_reason` dit pourquoi, plutôt que d'affirmer qu'il n'y a pas
de troncature.

---

## D5. Le défaut « sous-unité » : le chemin hebdo/mensuel passe par la correction

`app/services/total_return.py` ne corrigeait QUE `1d`
(`if not auto_adjust or interval != "1d"`), et sa docstring le justifiait : « un
facteur reconstruit sur des clôtures hebdomadaires ne serait pas celui de la
veille ». **La réserve est juste — mesurée à 1,04 % d'erreur en mensuel — mais
la conclusion qu'on en tirait servait le défaut ×100 intact** : RIO.L en
hebdomadaire sur 10 ans sortait à +165,59 % de rendement total là où la série
corrigée rend +461,35 %.

**Décidé : pour les lignes en sous-unité seulement, la série hebdomadaire ou
mensuelle est l'AGRÉGATION de la série quotidienne déjà corrigée.** Chaque
bougie n'y porte que des prix réellement cotés, chacun multiplié par le facteur
de SA séance. Le correctif #104 n'est pas réécrit : `total_return_factors` et
`rebuild_adjusted_records` sont appelés tels quels, et `ohlcv_intervals` ne fait
que regrouper leur sortie. Un facteur de sous-unité n'est pas un taux de change,
et rien ici ne le traite comme tel.

**Et `yfinance` tranche dans le même sens, dans sa propre source.** La branche
que son option `repair` ouvre pour `5d`/`1wk`/`1mo`/`3mo` porte ce commentaire :
« Yahoo's way of adjusting mutiday intervals is fundamentally broken. Have to
fetch 1d, adjust, then resample. » C'est mot pour mot le chemin retenu ici.
Cette correction amont n'est accessible que derrière cette option, **interdite
dans ce dépôt** (10 échecs sur 10 sous pandas 3) : ce lot livre donc ce qu'elle
aurait livré, sans elle, et sans toucher à l'épingle `yfinance<0.3`. Son
`_resample` emploie en prime `W-MON` et `MS` avec `label='left'`,
`closed='left'` — l'ancrage des seaux vient de la source, pas d'un arbitrage
local. Mesures : `docs/phase0/ohlcv-weekly-monthly.md` §6.2 bis.

Trois autres candidats ont été mesurés et écartés (§6.2 des mesures) : la série
ajustée de la source (fausse de 111 %), la bougie brute multipliée par un
facteur de fin de seau (fausse de 7,68 % sur l'ouverture), la reconstruction
appliquée aux bougies hebdomadaires (fausse de 1,04 %).

**Les lignes qui ne sont pas en sous-unité sortent de la source INCHANGÉES au
bit près, aux trois intervalles.** La règle du dépôt ne bouge pas : on ne
corrige que ce qui est mesuré fautif. Et `adjustment_rule` est servi dans le
payload, pour qu'un agent sache comment la série a été bâtie sans avoir à le
déduire.

Coût : un appel quotidien de plus, 0,21 à 0,29 s, et seulement sur les lignes
en sous-unité — le même surcoût que le chemin quotidien paie déjà.

---

## D6. Deux faits contraires à retenir

1. **`1month` n'est pas « le quotidien en plus profond ».** Sur 8 des 18 titres
   mesurés, le mensuel de Yahoo commence plus tard que son propre quotidien :
   `1985-01-01` contre `1962-01-02` pour KO, XOM, PG, JNJ, CAT, BA et DIS, soit
   8 400 jours perdus, et 1 481 jours pour AAPL. Pour ces titres, `1week` est le
   seul intervalle qui couvre tout l'historique — et il est borné à 18 ans.
   **Il n'existe donc aujourd'hui aucun chemin servable qui rende 64 ans de
   KO** : ni le quotidien (3 ans), ni l'hebdomadaire (18 ans, et 3 379 bougies
   à `max` sur GE pèsent 649 392 octets), ni le mensuel (tronqué à 1985 sur ce
   titre). C'est nommé, pas masqué.
2. **Les deux séries de Yahoo se contredisent sur Londres.** 23 seaux
   hebdomadaires sur 522 pour RIO.L portent une ouverture qu'aucune séance de
   son propre quotidien ne porte, et tous sont des seaux dont le premier jour
   est férié (`2026-05-25`, `2019-01-01`). La série agrégée est celle des deux
   qui ne porte que des prix attribuables à une séance ; ce document ne tranche
   pas laquelle est la vraie.

---

## D7. Ce que ce lot ne fait pas

- **Pas d'intraday.** L'hypothèse « 1h sur 730 j » de la note « Socle
  technique » est une case P2 distincte et n'est pas touchée :
  `timeframe=1hour` reste FMP-seul.
- **Pas de nouvelle source.** `yf.download` n'est pas un appel groupé — mesuré,
  1,01 s contre 1,02 s sur 25 titres — et le chantier n'a pas été ressuscité.
- **`repair=True` reste absent.** 10 échecs sur 10 sous pandas 3, et un test le
  vérifie.
- **Pas de garde de profondeur en années côté route.** Cf. D3.
- **Rien n'est poussé en production.** Une branche, une PR, aucun merge.
