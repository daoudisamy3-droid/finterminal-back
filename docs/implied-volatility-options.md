# Volatilité implicite et chaîne d'options — décision

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
> la décision. Les **mesures** qui la justifient sont dans
> `docs/phase0/implied-volatility-options.md`, rejouables par
> `python -m scripts.measure_option_chain all --out <fichier>`.

**`GET /api/v1/ticker/{symbol}/implied-volatility`**, outil MCP
`ticker_implied_volatility`. Logique pure dans
`app/services/option_chain.py`, lecture de source dans
`YFinanceService.get_option_chain`, orchestration dans
`RiskService.compute_implied_volatility`. Onglet **Risque** de la fiche titre,
P2 de `docs/arborescence-sources.md`.

---

## 0. La doctrine, et elle est absolue

**AUCUNE OPTION N'EST DÉTENUE ET AUCUNE NE LE SERA.** Ce lot sert une **mesure
de risque**, jamais une suggestion de position.

**ZÉRO VERDICT**, et ce n'est pas une intention : c'est un test.
`tests/test_option_chain.py` grep **20 motifs interdits** dans les textes
RÉELLEMENT servis — l'OpenAPI réelle, la description que `list_tools()` rend, et
les notes du payload — plus le payload **entier sérialisé**. Même esprit que les
21 mots de `scripts/check-benchmark.mjs` côté front, flèches de tendance
comprises : une flèche EST un verdict sans mot.

Les motifs portent sur des **expressions**, pas sur des mots nus. « Couverture »
est légitime (« couverture autour du cours », « couverture US ») là où
« couverture recommandée » ne l'est pas : bannir le mot seul rendrait le test
inécrivable sans rendre la réponse plus honnête.

Et l'interdiction a une moitié POSITIVE, qui compte autant : le texte servi doit
**dire** que la volatilité implicite est un **PRIX, pas une mesure du passé**.
Une IV et un GARCH annualisés se ressemblent trait pour trait ; sans cette
phrase, les ranger sous un seul nom est le réflexe normal, et c'est exactement
le défaut « deux grandeurs sous un seul nom » que le dépôt démonte partout.
`interpretation` est servi à `null` **avec la phrase qui l'explique** : un champ
rempli serait un verdict, un champ absent laisserait croire à un oubli.

---

## 1. Trois sorties, trois codes — et la source ne les distingue pas

C'est la décision structurante, et elle repose sur une mesure.

| cas | code | corps |
|---|---|---|
| cotation servant des options | **200** | `classification: "options_served"` |
| cotation **connue** sans options listées | **200** | tout à `null`, `unavailable_reason: "no_listed_options_on_this_quotation"` |
| symbole **inconnu** | **404 nu** | — |
| échéance demandée non listée | **404 `out_of_coverage`** | avec la liste des échéances servies |

**Les deux vides du milieu sont INDISCERNABLES chez la source.** Mesuré : les
six cotations hors US du panel et `ZZZZ` rendent tous `options == ()`,
`option_chain()` à trois champs `None`, et le **même message d'erreur au
caractère près** sur une échéance explicite. Aucun des deux ne lève. C'est le
piège #1 du dépôt — le gestionnaire d'erreur de yfinance — et il est **déjà là
en 0.2.66**, sans la bascule 1.x qui a été refusée le 2026-10-04 précisément
pour ce motif.

**Le discriminateur est le bloc de cotation de la MÊME lecture** : `0` clé pour
un symbole inconnu, **62 à 84** avec un cours réel pour une cotation hors US
sans options. Il est porté par `Ticker._underlying`, que `_download_options` ne
renseigne que lorsque `optionChain.result` est non vide.

**`Ticker.options` ne suffit pas et n'est pas utilisé seul** : il efface la
différence. Décider sur lui rendrait **200 avec un payload creux** sur un
symbole inventé — le faux vert que ce dépôt proscrit.

### Pourquoi la cotation sans options est 200 et pas 404

La cotation existe, et ne pas porter d'options listées est un **fait**. Même
arbitrage que `no_proxy_filed` (gouvernance) et que le statut halal jamais
vérifié : un 404 se confondrait avec « symbole inconnu », qui est l'autre
sortie de cette famille et qui, elle, est un vrai 404.

### Et le texte ne dit jamais ce qu'il ne sait pas

Il ne dit **pas** « ce titre n'a pas de volatilité implicite ». Il dit que la
source ne liste aucune option **sur cette cotation**, et il nomme le
contre-exemple mesuré : **`SAP` sert 15 échéances et 658 lignes** sur sa
cotation de New York quand `SAP.DE` n'en sert aucune. « Hors US » n'est donc pas
le critère — c'est la **place**.

### Le symbole est RÉSOLU avant toute lecture

`resolve_quote_ticker`, le mapping existant du dépôt, jamais un second.
Mesuré : **`AIXA`** — le ticker tel que `transactions.ticker` le stocke — est
**inconnu de Yahoo** (0 clé de cotation) et sortirait en 404 sur une ligne
réellement détenue. `AIXA.DE` est connu et ne porte pas d'options listées, ce
qui est la bonne réponse. Les **deux** symboles sont servis (`symbol` et
`resolved_symbol`) : rendre le seul résolu répondrait « AIXA.DE » à qui a
demandé « AIXA ».

---

## 2. La sentinelle — `0.0` n'existe pas, et c'est pire

| | mesure sur 4 907 lignes |
|---|---|
| `impliedVolatility == 0.0` | **0 ligne** |
| `impliedVolatility` absent ou `NaN` | **0 ligne** |
| sentinelle `1.0000000000000003e-05` | **288 lignes — 5,87 %** |
| valeurs distinctes sous 0,01 | **une seule** |
| dont `inTheMoney` | **288 / 288 — 100,0 %** |

Les 288 occurrences sont le **même flottant au dernier bit** : une volatilité
réellement calculée ne retombe pas 288 fois sur les dix-sept chiffres du même
nombre. C'est un **plancher de solveur**, donc une **absence**, et sa cause est
nommée parce qu'elle est mesurée à 100 % — la source ne sait pas inverser une
option dans la monnaie cotée sous sa valeur intrinsèque.

**Décision : toute valeur sous `IV_SENTINEL_CEILING = 1e-4` sort à `null`** avec
`source_sentinel_not_a_volatility`. **Jamais `0.0`, jamais `0.00001`** — l'un
comme l'autre entreraient dans une moyenne.

**Un plafond, pas une égalité de flottant.** Le dernier bit de la sentinelle est
un détail d'implémentation du solveur de Yahoo : une égalité exacte
redeviendrait fausse **en silence** le jour où il change. `1e-4` vaut 0,01 % de
volatilité annualisée, qu'aucune option listée ne porte, et **aucune ligne du
panel ne tombe dans l'intervalle ouvert `]1e-05 ; 1e-02[`**.

**La valeur brute reste servie** dans `implied_volatility_source`, y compris
quand elle est refusée : un écrêtage muet serait un chiffre fabriqué. C'est la
règle de `tax_rate_bounded` (`/quality`) et de `days_to_cover_finra` (FINRA).

**Un `0.0` serait refusé aussi s'il arrivait un jour** : une option sans
incertitude n'existe pas. Et une absence franche porte une raison **distincte**
(`not_served_by_source`) — confondre les deux enverrait chercher la panne au
mauvais endroit, leçon du `reason` de FINRA.

**Le point à la monnaie ÉCARTE les sentinelles au lieu de les servir à `null`.**
Un ATM à `null` serait indiscernable d'une échéance sans ATM, alors qu'il existe
presque toujours un strike voisin qui porte une vraie IV. Le compte des
écartées reste dans `coverage`. C'est ici que le refus a le plus compté : le
minimum brut du skew de `RIO` et d'`EOG` dans la bande servie **vaut la
sentinelle** — sans le refus, la courbe aurait commencé à 0,001 %.

---

## 3. L'âge — une valeur RÉELLE, mal datée. Jamais nullée.

**Le vrai défaut de cette source est l'âge, pas le zéro.**

| | mesure sur 4 907 lignes |
|---|---|
| âge > 7 jours | **43,73 %** |
| âge > 30 jours | **18,61 %** |
| âge maximum | **689,9 jours** (TMDX) |
| `bid` nul ou absent | 19,50 % |
| `ask` nul ou absent | 5,99 % |

Rien dans la ligne ne le signale : même classe de défaut que le facteur 100 des
cotations en pence — un chiffre plausible, dans le bon ordre de grandeur.

**Décision : les lignes périmées sont SERVIES, avec leur âge.** Un échange qui a
eu lieu est un fait, et fabriquer une absence là où il y a une donnée datée
serait l'erreur symétrique de servir un `0.0` pour un `null`. Chaque point porte
`age_days`, `as_of` (la date du dernier échange de **ce** contrat) et `stale`
contre `params.stale_after_days = 7`. C'est le traitement de `data_age_days` du
short interest FINRA, pas celui de la sentinelle.

**Une date de dernier échange absente rend `age_days: null` et `stale: null`.**
`0.0` dirait « a traité à l'instant », soit l'inverse du sens.

**`term_structure.points_all_fresh` dit si la courbe est homogène.** Une courbe
faite de points datés de marchés différents n'est pas une courbe — c'est la
règle de `/macro/us/curve` (« une courbe est UNE séance »), portée ici par un
drapeau plutôt que par une exclusion. Même famille que `pair_consistent` et
`gap_sum_closes`. Et un point dont **une seule** jambe est périmée est périmé :
deux moitiés de dates différentes ne font pas un point comparable.

### Le skew est borné à la bande 80-120 %, et la borne est servie

| | âge > 7 j | âge > 30 j |
|---|---|---|
| toute la chaîne | 43,73 % | 18,61 % |
| **bande 80-120 %** | **23,30 %** | 5,38 % |

La bande divise presque par deux le taux de lignes périmées. Les ailes sont
mortes, le centre vit. Servir la chaîne entière noierait les points vivants ;
la tronquer **sans le dire** serait pire — `moneyness_band`, `points_served` et
`points_stale_rate` sont dans le payload.

Le point ATM, lui, est frais : **53,25 %** des 77 points ATM mesurés ont moins
d'un jour, médiane **0,98 jour**, et **24,68 %** dépassent 7 jours (maximum
43,81 j). Sur AAPL, les 21 points ATM ont tous moins d'un jour.

---

## 4. La confrontation — deux bases étiquetées, une seule unité

Même forme que les deux bases de l'écart ROIC − WACC (back #150) : deux
grandeurs côte à côte, chacune nommée avec la base qui la produit, l'écart en
**points**, et **aucune lecture**.

| jambe | base servie | horizon | source |
|---|---|---|---|
| `implied` | anticipation de prix (volatilité implicite des options) | jusqu'à l'échéance | `yfinance option_chain` |
| `realized_model` | historique observé (GARCH(1,1) sur clôtures) | **H+1** | `/ticker/{s}/volatility` |

**`comparable` est toujours faux, sur `horizon_mismatch`, et c'est mesuré et
non prudentiel** : les deux s'expriment en pourcentage annualisé mais ne portent
pas sur la même fenêtre. L'écart est servi pour être lu **avec** cette
différence, pas malgré elle.

### LE PIÈGE : deux unités pour la même grandeur

| | unité |
|---|---|
| `impliedVolatility` chez la source | **FRACTION** (0,2345) |
| `garch.volatility.annualized_pct` de `/volatility` | **POURCENTAGE** (23,45) |

Trait pour trait le ratio de frais d'ISDW (`0.006` contre `0.6`) et le facteur
100 des cotations en pence. Une soustraction directe rendrait un chiffre
**plausible et faux d'un facteur 100**. Les deux jambes sont servies en
pourcentage sous une **constante d'unité partagée** (`UNIT_ANNUALIZED_PCT`), la
fraction brute reste dans `value_source_fraction`, et un test épingle l'égalité
des deux étiquettes **plus** la conversion recalculée.

### La jambe modèle n'est pas recalculée, et son refus est relayé

`compute_ticker_volatility` est **réutilisé** — même moteur, même cache, mêmes
gardes. Deux implémentations du même GARCH divergeraient sur un cas limite sans
qu'aucun test ne casse ; le dépôt interdit déjà ce genre de recopie pour la
reconstruction du rendement total.

**Un refus d'une moitié n'efface jamais l'autre.** Mesuré : `TTAN` ne totalise
**457 séances** contre les 1 000 de `min_sessions_garch`, donc sa jambe modèle
sort à `null` avec `insufficient_history_for_garch` et sa jambe implicite vit.
Symétriquement, `AIXA` et `RIO.L` servent leur GARCH (**57,07 %** et
**23,14 %**) alors qu'elles ne portent aucune option.

### La règle de sélection de la jambe implicite est SERVIE

`leg_selection: "échéance la plus proche, sans autre critère"`. Elle est dite
parce qu'elle est discutable et que le choix n'est pas neutre : mesuré, AAPL à
**2 jours** d'échéance sort à 0,1541 quand l'échéance suivante donne 0,2168.
Choisir « la plus liquide » ou « celle à 30 jours » serait un arbitrage
financier que ce chantier ne prend pas — `days_to_expiry` est servi pour que la
durée résiduelle soit lisible.

---

## 5. Ce qui est REFUSÉ, par champ, avec sa raison

Cinq refus, tous servis dans `refused`, tous atteignables (un refus
inatteignable est du code mort qui se lit comme une garantie), et **aucun
approché par un chiffre voisin** : une approximation ressemble trait pour trait
à une mesure.

| champ | raison mesurée |
|---|---|
| `greeks` | la source n'en sert **aucun** — les 14 colonnes sont mesurées et énumérées. Les recalculer demanderait un modèle, un taux sans risque et un dividende attendu par échéance : trois hypothèses servies sous un nom qui promet une lecture de marché |
| `implied_volatility_rank` | exige un **historique d'IV**. La source ne sert que la chaîne de l'instant et le dépôt n'archive aucune IV : il n'y a pas de fenêtre sur laquelle ranger la valeur du jour |
| `skew_measure` | un skew résumé en un nombre exige les **deltas**, que la source ne sert pas, et une convention de delta non mesurée. La courbe IV par strike est servie telle quelle ; la réduire est une décision que ce module ne prend pas |
| `constant_maturity_implied_volatility` | interpoler entre deux échéances produit un nombre qu'**aucune date ne porte**, et les échéances mesurées sont irrégulières (écarts consécutifs de 2 à 364 jours). Règle de `/macro/us/curve` : des points cotés, aucune interpolation |
| `put_call_ratio` | arithmétiquement servable, mais **lu partout comme un indicateur de sens de marché**, c'est-à-dire comme un verdict. Les volumes et intérêts ouverts bruts sont dans `coverage`, sans agrégat directionnel |

`skew_measure` est refusé **deux fois** : dans `refused` et **à côté de la
courbe**, parce que c'est là qu'un lecteur cherchera le nombre.

**Le call et le put à la monnaie ne sont JAMAIS moyennés.** Deux contrats
différents peuvent porter deux IV différentes, et leur moyenne ne cote nulle
part — même faute que la somme pondérée à ρ=1 écartée par le module risque. Le
payload sert les deux jambes côte à côte, et il n'existe aucun champ
`at_the_money` fusionné.

**Aucun taux n'est calculé sur zéro ligne.** Sur une cotation sans options
listées, les comptes valent `0` et les **taux valent `null`** : un « 0,0 % de
sentinelles » sur une chaîne vide se lirait comme une chaîne parfaitement
propre.

---

## 6. Cache et TTL

**`CACHE_TTL["option_chain"] = 900`** — 15 minutes, clé propre (nouvelle
famille, nouvelle clé), justifiée en commentaire dans `app/config.py`.

C'est le **payload** qui l'impose, pas la source : il est fait de **prix**. Une
IV est extraite du prix auquel un contrat se négocie, et la moneyness de chaque
strike est rapportée au cours lu dans la même réponse. Les deux bougent en
séance. Même arbitrage que `valuation` (15 min), et **pas** les 7 jours de
`risk`, qui feraient vivre la chaîne d'une séance entière.

**Aucune date de séance dans la clé, et c'est l'inverse de `/portfolio/risk` et
de `risk_metrics`.** Là-bas la réponse est fonction de la dernière séance
**close**, donc une clé datée suffit à invalider. Ici elle est fonction de
l'**instant** : une clé datée du jour laisserait servir à la clôture la chaîne
lue à l'ouverture — une structure par terme et un skew faux de toute
l'amplitude de la séance, sans rien pour le dire.

**L'échéance demandée entre dans la clé** : elle choisit le skew servi, donc
elle change le payload. Deux échéances ne peuvent pas partager une entrée —
règle d'`auto_adjust` dans le namespace des séries de prix.

`option_chain.SHAPE_VERSION = "v1"` entre dans la clé. Famille neuve : elle
expose sa version **dès l'écriture**, comme l'invariant du dépôt l'exige.

**La fraîcheur du cache et celle de la donnée sont deux problèmes distincts.**
Un TTL court ne rajeunit pas un strike qui n'a pas traité depuis 690 jours —
d'où `age_days` et `stale` par point.

---

## 7. Coût et bornes

| | mesure |
|---|---|
| première lecture (sans date), AAPL | 0,239 s |
| lectures datées suivantes, médiane AAPL | **0,077 s** |
| 21 échéances d'AAPL à froid | ~**1,9 s** |
| cotation sans options ou inconnue | 0,037 à 0,043 s |

La première lecture **classe le symbole et sert déjà la chaîne la plus proche**
— une lecture au lieu de deux, parce que la réponse sans date porte à la fois
la liste d'échéances, la chaîne du premier terme et le bloc de cotation.

`MAX_EXPIRATIONS_MEASURED = 24` : AAPL, le plus liquide du panel, en sert 21 ;
24 laisse de la marge sans ouvrir la porte à un symbole qui en servirait cent.
`expirations.available` **et** `expirations.measured` sont tous deux servis —
une liste bornée sans le dire serait une troncature silencieuse.

**Le plafond MCP de 200 Ko n'est pas heurté**, par construction : la structure
par terme sert **un point par échéance** (21 points sur AAPL) et le skew une
**seule** échéance bornée à la bande (65 points sur AAPL). Servir les 2 573
lignes de la chaîne complète d'AAPL aurait dépassé le plafond.

---

## 8. Compteurs, et pourquoi par MODULE

**`app/mcp_tools_ticker.py` passe de 36 à 37 outils.** Le test de ce lot
épingle **le compteur du MODULE**, pas le total global : un compteur global
mesure le travail des autres chantiers, et deux PR du 2026-10-05 ont rougi
exactement comme ça sans avoir ajouté un seul outil.

Les quatre compteurs globaux existants (`test_mcp_socle.py`,
`test_mcp_ticker_tools.py`, `test_mcp_data_tools.py`, `test_portfolio_dca.py`)
ont été mis à jour de 77 à **78** — ils préexistent, et l'ajout d'un outil les
casse par construction. **Ce chiffre est périmé à la seconde où une autre
branche part** : le relire dans le code, jamais le recopier.

Et l'existence de l'outil est vérifiée par **BALAYAGE** des noms enregistrés
(`[n for n in names if "implied" in n or "option" in n]`), jamais en
interdisant un nom deviné.

---

## 9. Ce qui reste ouvert

- **Cboe n'a pas été mesuré.** `docs/arborescence-sources.md` la proposait en
  alternative ; elle n'est pas écartée, elle est **non mesurée**, et la
  différence compte. C'est elle qui trancherait les deux refus centraux de ce
  lot : une source qui daterait ses IV ou qui distinguerait l'absence du
  plancher de solveur les supprimerait tous les deux.
- **Aucune place d'options locale sondée hors US** (Eurex pour AIXA.DE, LIFFE
  pour RIO.L). Yahoo n'en sert pas ; rien ne dit qu'elles n'existent pas.
- **Aucune mesure de stabilité intra-séance.** Le TTL de 15 minutes est
  justifié par la nature du payload, pas par la vitesse mesurée à laquelle une
  IV ATM bouge en séance.
- **La jambe implicite de la confrontation est l'échéance la plus proche**, qui
  peut porter deux jours de vie résiduelle. Un critère de sélection plus
  défendable existe probablement ; il demanderait un arbitrage financier qui
  n'est pas celui de ce chantier.
- **`Ticker._underlying` est un attribut privé.** Même arbitrage assumé que
  `Ticker._analysis._earnings_trend` : aucun appel réseau en plus, et c'est la
  seule preuve fournie par la source de la différence entre les deux vides. À
  revérifier à chaque montée de version — sa disparition dégraderait vers un
  404, c'est-à-dire dans le sens prudent, jamais vers un 200 creux.
