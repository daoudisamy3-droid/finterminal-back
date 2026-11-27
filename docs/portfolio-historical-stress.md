# Stress tests historiques 2008 / 2020 / 2022 — `GET /portfolio/stress/historical`

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence
de la décision.** Les mesures qui la justifient sont dans
`docs/phase0/portfolio-historical-stress.md` ; la sonde qui les rejoue est
`scripts/measure_historical_stress.py`, en mode positionnel.

Logique pure dans `app/services/portfolio_stress.py`, route dans
`app/routes/portfolio.py` (sous le préfixe existant), outil MCP
`portfolio_historical_stress` dans `app/mcp_tools_data.py`, tests dans
`tests/test_portfolio_stress.py`, fixtures réelles dans
`tests/fixtures/stress/` figées par `scripts/extract_stress_fixtures.py`.

---

## 1. L'arbitrage central : a-t-on le droit d'appliquer les poids d'AUJOURD'HUI à une histoire où le portefeuille N'EXISTAIT PAS ?

**Oui. Et le résultat est une MESURE D'EXPOSITION HYPOTHÉTIQUE, jamais une
performance de portefeuille.**

Le raisonnement, et il faut en garder le chemin plutôt que la seule
conclusion.

### Ce que la mesure répond

Elle répond à une question précise : **« ce que l'exposition d'AUJOURD'HUI
aurait subi pendant CET épisode »**. Cette question a un sens parce que
l'exposition d'aujourd'hui est un fait vérifiable — six lignes, des poids
mesurés à la clôture `as_of` — et que les rendements de l'épisode sont un
autre fait vérifiable. Le produit des deux est défini, reproductible, et
répond à quelque chose qu'aucune autre route du dépôt ne mesure.

### Ce qu'elle ne répond pas, et qui est mesuré AILLEURS

Elle ne dit rien de ce que le portefeuille a réellement fait. L'histoire
réelle est déjà mesurée, par le `twr` de `/api/v1/portfolio/performance`.
**Deux mesures, deux questions, jamais réconciliées.**

C'est l'idiome déjà en place dans ce dépôt, et il est appliqué ici sans
nouveauté :

| deux grandeurs | ce qui les sépare |
|---|---|
| `twr` contre `value_change` | pondération par le TEMPS contre pondération par l'ARGENT |
| `/portfolio/risk` contre `/portfolio/summary` | clôture `as_of` contre prix de marché |
| `volatility.native` contre `volatility.eur` | devise de cotation contre devise de compte |
| **`/stress/historical` contre `/performance`** | **exposition hypothétique contre histoire réelle** |

Dans chacun de ces couples, aucune des deux grandeurs n'est « la bonne
version » de l'autre, et **chacune dit laquelle elle est**.

### La condition, et elle est contraignante

Le droit d'appliquer ces poids est **conditionnel**. Trois conditions, et
chacune est tenue par un test :

1. **La mesure est NOMMÉE dans chaque texte qui la sert.** `measure.kind` vaut
   `hypothetical_exposure`, `measure.label` dit « contrefactuelle par
   construction », et la route, l'outil MCP et la note du payload le répètent.
   Un chiffre de ce genre servi sans son nom serait rangé par le lecteur sous
   la question qu'il ne traite pas.
2. **Le mot « performance » est INTERDIT sur cette route.** C'est le raccourci
   exact qu'un lecteur pressé prendrait, et il transformerait une exposition
   contrefactuelle en résultat obtenu. La seule occurrence tolérée est le
   **renvoi** vers `/api/v1/portfolio/performance` — un chemin d'API, pas une
   qualification de ce chiffre-ci. Un test compte les occurrences dans le
   corps sérialisé et exige qu'il n'en reste qu'une.
3. **La part de portefeuille couverte est servie avec chaque chiffre.** Un
   « impact du portefeuille en 2008 » qui ne dirait pas quelle part est
   couverte serait un faux, parce que 2008 ne couvre pas tout le
   portefeuille — c'est mesuré, pas supposé.

### Ce qui n'a PAS été fait, et pourquoi

Rien n'est reconstruit du portefeuille historique : aucune transaction
d'époque n'est inventée, aucune ligne n'est substituée à une autre, aucun
proxy sectoriel ne remplace une ligne absente. Une ligne qui ne cotait pas
reste `null` avec sa raison. Fabriquer une exposition de 2008 à partir de la
composition de 2026 serait **une seconde hypothèse empilée sur la première**,
et celle-là ne serait pas vérifiable.

---

## 2. LES POIDS NE SONT JAMAIS RENORMALISÉS À 100 %

C'est l'interdiction la plus importante du chantier, et elle demande une
distinction qui n'est pas évidente.

**Ce qui est interdit** : servir, comme impact du portefeuille, une somme dont
les poids auraient été remis à 1 sur les seules lignes couvertes. En 2008, les
quatre lignes couvertes pèsent **54,0211 %**. Les renormaliser à 100 %
donnerait **−56,1476 %** présenté comme l'impact du portefeuille — et le trou
de 45,9789 % aurait disparu de la réponse. C'est exactement le faux que la
barre de couverture de `/portfolio/benchmark/composition` existe pour
empêcher : là-bas, `weight_covered: 0.364319801` et les 63,57 % non servis
sont hachurés à l'écran, impossibles à contourner.

**Ce qui est servi** : les poids **réels**, qui somment à `weight_covered` et
pas à 1. `coverage.weights_renormalized` vaut `false`, et le test
`test_the_weights_are_NEVER_renormalized_to_one_hundred_percent` exige que la
somme des poids servis sur les lignes couvertes de 2008 vaille 0,540211 et
**diffère de 1**.

**La nuance** : la grandeur ramenée à la part couverte **existe bel et bien**,
mais comme **seconde** grandeur, explicitement étiquetée « sur la part
couverte seulement », jamais à la place de la première. L'interdiction porte
sur le fait de **cacher** la renormalisation, pas sur le fait de la proposer
nommément. Les deux sont servies côte à côte, et un test exige qu'aucune ne
puisse voyager sans l'autre.

---

## 3. Deux grandeurs étiquetées, sur le modèle des deux bases de l'écart ROIC − WACC

Par épisode et **par bloc de devise** :

| champ | ce qu'il mesure | base |
|---|---|---|
| `impact_pct` | `Σ wᵢ · rᵢ` sur les lignes COUVERTES, poids réels | `somme_des_rendements_ponderes_sur_les_seules_lignes_couvertes` |
| `impact_on_covered_part_pct` | la même, divisée par `weight_covered` | `impact_pct_divise_par_weight_covered` |

**La première est INCOMPLÈTE dès qu'une ligne manque, et le payload le dit** :
`is_understated_by_construction: true`, plus un champ `understatement` qui
nomme le poids non couvert — cette part n'apporte aucun rendement à la somme,
et cette absence n'est pas un zéro mesuré. Couverture entière : `false` et
`null`. La seconde porte toujours `false` : un drapeau toujours vrai ne dirait
rien.

D41 (2026-11-27, forme `v2`) : la phrase disait « SOUS-ESTIMÉE » sur une
hausse de +38,36 % (`tightening_2022`). Le rendement d'une ligne non couverte
est inconnu, donc le sens de l'écart aussi. Le nom du champ est conservé parce
que le front le lit (`utils/portfolioStress.js`).

**L'asymétrie est ÉTIQUETÉE, pas corrigée.** C'est la forme exacte des deux
bases de l'écart ROIC − WACC (`bases.asymmetry_handling:
"labeled_not_corrected"`), et pour la même raison : un lecteur qui ne connaît
pas la convention ne peut pas la déduire du nombre.

Le test ne vérifie pas deux nombres mais **l'identité** entre eux —
`impact_on_covered_part_pct = impact_pct / weight_covered` — parce que c'est la
seule chose qui garantisse que la seconde grandeur est bien la première
ramenée, et non un calcul parallèle qui pourrait dériver.

---

## 4. La couverture est la moitié de la réponse

Servie par épisode, **en poids ET en lignes**, sur le modèle mesuré de
`/portfolio/benchmark/composition`.

| épisode | lignes | sous-jacents DISTINCTS | poids couvert | poids non couvert |
|---|---|---|---:|---:|
| `crisis_2008` | 4 / 6 | 3 / 5 | 54,0211 % | 45,9789 % |
| `covid_2020` | 5 / 6 | 4 / 5 | 76,2562 % | 23,7438 % |
| `tightening_2022` | 5 / 6 | 4 / 5 | 76,2562 % | 23,7438 % |

`is_complete_portfolio` vaut `false` sur les trois.

### Chaque ligne non couverte porte SA raison, et la raison porte une DATE

`no_price_history_before_2007-10-09` et non « pas d'historique » : la seconde
ne dirait pas jusqu'à quand. Le rendement reste `null` dans les trois devises
— **jamais un `0.0` muet**, qui serait lu comme une observation.

Trois raisons disjointes, et les confondre enverrait chercher la panne au
mauvais endroit (la leçon du `reason` de FINRA) :

- `no_price_history_before_<date>` — la ligne ne cotait pas encore. Fait de
  **profondeur**.
- `no_session_on_or_before_<date>` — la ligne cote, mais sa place n'a aucune
  séance à cette date ni avant. Fait de **calendrier**.
- `source_unavailable` — la source de prix n'a pas répondu.

### Un sous-jacent compté DEUX fois, et le payload le dit

`AIXA` et `AIXA.DE` sont **deux lignes du portefeuille pour une seule
cotation** : `resolve_quote_ticker("AIXA")` rend `AIXA.DE`. Elles pèsent
ensemble **23,8744 %**, soit **44,20 % de la part couverte en 2008** —
23,2910 % et **43,17 %** sur les poids recalculés hors cache (cf. §10). Deux
lignes sur quatre, et près de la moitié du poids couvert, pour un seul
émetteur. Compter quatre lignes couvertes sans dire qu'elles portent trois
sous-jacents laisserait croire à une diversité que la mesure ne montre pas —
d'où `distinct_underlyings_covered` et `duplicated_underlyings`, qui nomme le
groupe et son poids.

C'est aussi vérifiable ailleurs : `/portfolio/risk` rend des volatilités
identiques au dernier chiffre pour ces deux lignes (52,35409107323433 %) et un
GARCH identique paramètre par paramètre.

### Le décompte de lignes n'est PAS un décompte de couverture

`TTAN` pèse 23,7438 % et n'est couverte par **aucun** des trois épisodes. Elle
est le cas limite du chantier : un quart du portefeuille qui n'apporte rien à
aucune somme, et dont l'absence serait invisible sans la barre de couverture.

---

## 5. Les dates d'épisode sont MESURÉES — aucune n'est écrite en dur

Seule la **fenêtre calendaire de recherche** est une constante. Elle encadre
l'épisode sans le définir, et c'est la seule chose que le module affirme :

| épisode | fenêtre |
|---|---|
| `crisis_2008` | 2007-07-01 → 2009-06-30 |
| `covid_2020` | 2020-01-01 → 2020-06-30 |
| `tightening_2022` | 2022-01-01 → 2022-12-31 |

Le pic est la clôture maximale de la fenêtre ; le creux la clôture minimale
**postérieure ou égale** au pic. L'ordre n'est pas un détail : le minimum
global d'une fenêtre peut précéder son maximum, et le couple rendu ne serait
alors pas une baisse. Un test le vérifie sur une série écrite à la main.

**Série de référence : `^GSPC`**, nommée dans le payload avec le drawdown
mesuré. Elle est retenue pour deux raisons mesurées — **24 811 séances depuis
1927-12-30**, et elle est **déjà dans la pile servie**
(`app/config_portfolio.py`, `YFinanceService.YAHOO_INDICES`).

**Le choix de la série ne déplace AUCUNE des six dates.** C'est la mesure qui
autorise le choix, et elle est contre-intuitive : `^SP500TR`, un indice de
**rendement total**, rend exactement les mêmes pic et creux sur les trois
épisodes (3 sur 3) ; seule l'amplitude du drawdown change (−55,250 % contre
−56,775 % en 2008). La profondeur reste donc le seul critère restant.

`^STOXX50E` (1ʳᵉ séance 2007-03-30) et `URTH` (2012-01-12) sont écartées sur
une mesure de profondeur, pas sur une impression : la première ne peut pas
dater un pic de juillet 2007, la seconde ne couvre pas 2008.

**`peak_on_window_edge` est servi plutôt que corrigé.** Le pic de 2022 tombe
sur la première séance de sa fenêtre : rien dans la fenêtre ne dit qu'une
clôture plus haute ne l'attendait pas juste avant. Élargir la fenêtre serait
décider à la place de la mesure.

---

## 6. La devise — mécanisme de `/portfolio/risk`, réutilisé tel quel

Fixing ECB, série `EXR.D.USD.EUR.SP00.A`, conversion sur les **PRIX** avant le
rendement, **aucune interpolation, aucun report de la veille** — la règle
d'`etape0_fx.md`. Les fonctions `convert_to_usd` et `convert_to_eur` sont
**importées** de `app/services/risk.py`, jamais recopiées : deux
implémentations de la même conversion divergeraient sur le cas limite sans
qu'aucun test ne casse.

**Deux blocs symétriques**, `portfolio` (USD, devise de mesure) et
`portfolio_eur` (EUR, devise de compte), exactement comme `/portfolio/risk`
les sert déjà. Par ligne, trois vues : `native`, `usd`, `eur`.

### La devise pèse, et c'est chiffré

| épisode | EUR/USD pic → creux | bloc USD | bloc EUR | écart |
|---|---|---:|---:|---:|
| `crisis_2008` | 1,4037 → 1,2565 | −30,3315 % | −27,5439 % | 2,7876 points |
| `covid_2020` | 1,0800 → 1,0783 | −28,9508 % | −28,8727 % | 0,0781 point |
| `tightening_2022` | 1,1355 → 0,9706 | +32,9198 % | +51,4747 % | **18,5549 points** |

**C'est en 2022, et non en 2008, que la devise pèse le plus.** L'intuition
« 2008, l'euro de 1,60 à 1,25 » est fausse aux bornes de l'épisode : aux dates
mesurées le fixing passe de 1,4037 à 1,2565, soit −10,49 %. Le 1,60 de juillet
2008 est à l'**intérieur** de l'épisode, et un impact pic-creux ne le voit
jamais.

### Un agrégat NON converti n'est jamais servi

Une somme pondérée de rendements mesurés dans deux devises différentes ne
répond à aucune question. Mesurée pour le montrer : **+37,6512 %** en 2022,
contre +32,9198 % en dollars et +51,4747 % en euros. Elle n'est ni l'un ni
l'autre, et elle serait lue comme l'un des deux. Un test exige qu'aucun champ
d'agrégat ne porte le mot `native` ; le rendement natif reste servi **par
ligne**, là où il est exact et nommé.

### Profondeur de la série, et un refus nommé pour le jour où elle mordra

La série commence le **1999-01-04** (1,1789) — l'euro n'existait pas avant.
Les trois épisodes sont postérieurs, donc la limite ne mord pas aujourd'hui, et
`fx.series_starts` la nomme dans le payload. Un épisode antérieur à 1999
sortirait en **refus nommé**, jamais en chiffre non converti.

**Une séance sans fixing ANNULE l'agrégat de son bloc**, avec
`reason: "incomplete_covered_returns"`, plutôt que de le rendre amputé. Une
somme à laquelle une ligne couverte manque se lirait comme une somme complète
— c'est la règle de `total_pnl_eur`. Le cas n'existe pas sur le portefeuille
réel (les six séances d'épisode portent toutes un fixing), donc il est testé
sur une entrée écrite à la main : une raison inatteignable est du code mort
qui se lit comme une garantie.

### Un appel ECB par épisode, et c'est la mesure qui l'impose

Une requête sur toute la profondeur rend `ReadTimeout` ; les fenêtres bornées
répondent (510 taux sur 2007-2009). La forme suit la mesure.

---

## 7. Le rendement TOTAL, pas le prix

Les rendements de ligne sont des rendements **totaux**, reconstruits depuis
`Close` et `Dividends` par `app/services/total_return.py` — le chemin unique
du dépôt. **`Adj Close` n'est jamais lu**, et un test vérifie son absence du
source : une seule relecture réintroduirait le facteur 100 sur les lignes
cotées en sous-unité.

C'est la règle du dépôt pour un rendement réalisé (`risk_metrics` reconstruit
toutes ses lignes), et l'écart n'est pas cosmétique : **jusqu'à 9,46 points**
sur RIO en 2022, 7,73 sur EOG. Servi en prix seul, le stress test
sous-estimerait la détention de près de dix points sur la ligne la plus
ancienne du portefeuille.

**Le drawdown de référence, lui, est un drawdown de PRIX**, et le payload le
nomme (`reference.price_series: "close_price_only"`) : un indice ne sert aucun
détachement — mesuré, 0 sur les 24 811 séances de `^GSPC`. Les deux séries ne
se comparent pas terme à terme, et `price_series.note` le dit au lieu de le
laisser déduire.

---

## 8. Zéro verdict

Un drawdown n'est ni bon ni mauvais, et **« le portefeuille aurait résisté »
est interdit**. Un test grep les mots de jugement par **frontière de mot**
dans tous les textes servis — route, outil MCP, note, payload sérialisé,
docstrings — sur le modèle de `scripts/check-benchmark.mjs` et du test de
l'écart ROIC − WACC.

**La dispersion de 2022 est la raison pour laquelle aucun commentaire n'est
servi.** Les signes divergent, et ils divergent à l'intérieur d'une même
classe d'actif :

| ligne | rendement USD |
|---|---:|
| RIO | −7,4415 % |
| AIXA | +16,6472 % |
| EOG | +43,1582 % |
| TMDX | +104,1278 % |

EOG (pétrolier) monte de 43,1582 % ; **RIO (minier diversifié) BAISSE de
7,4415 %**. Les deux sont des lignes de matières premières et vont en sens
opposé. Et la plus forte hausse du panel n'est pas une matière première du
tout : TMDX, dispositifs médicaux, +104,1278 %. Un stress test qui montre une
dispersion est une **mesure**, pas un jugement.

---

## 9. Forme, cache, codes de retour

- **Payload PLAT**, aucune enveloppe : `/portfolio` l'est partout.
- **`STRESS_SHAPE_VERSION = "v1"`**, et elle **entre dans la clé de cache**
  (`portfolio:STRESS:{version}:{as_of}:{empreinte positions}`) : on bumpe
  quand la version protège un cache, pas à chaque champ ajouté.
  **L'invalidation est portée par la CLÉ** — une séance close ou une
  transaction en produit une neuve ; le TTL (`CACHE_TTL["portfolio_stress"]`,
  7 jours) ne récupère que la mémoire.
- **Clé de TTL PROPRE**, pas celle de `risk` : une nouvelle famille de données
  a sa clé dans la table (doctrine Cache), et partager la version ferait
  prétendre qu'un payload a changé quand c'est l'autre.
- **Horloge INJECTÉE** (`compute(positions, now=...)`), lue **une seule fois**,
  jamais deux. `as_of` est la dernière séance close et borne les séries : la
  bougie du jour est exclue par une règle **calendaire**. Un test exige
  `source.count("datetime.now(") == 1`.
- **404 `out_of_coverage`** sur un portefeuille vide : rien à stresser n'est
  pas un stress de zéro. **503** si la série de référence manque — sans elle
  aucun épisode ne peut être daté, et une date en dur serait un chiffre sans
  mesure.
- **Un outil MCP de plus** dans `app/mcp_tools_data.py`. Le compteur épinglé
  par les tests est celui du **MODULE** (40 → **41**) ; les trois compteurs
  globaux passent 77 → 78. Un test sur le total global seul mesurerait le
  travail des autres chantiers du lot.

---

## 10. Le défaut TROUVÉ en vérifiant ce chantier — hors de son périmètre, et nommé

Le test qui devait prouver que cette route sert **exactement** les poids de
`/portfolio/risk` a prouvé le contraire. La cause n'est pas dans le code livré
ici, et la mesure complète est au §12 de
`docs/phase0/portfolio-historical-stress.md`. En bref :

`/portfolio/risk` servait, le 2026-10-10 à 08:22:50 UTC, une clôture de
**37,73 €** pour `AIXA.DE` au 2026-10-09, sous l'étiquette
`weights_priced_at: "as_of_close"`. La source en sert **36,41 €** pour cette
même séance close, soit **−3,50 %** — et les quatre autres lignes du
portefeuille, elles, se retrouvent **au bit près**. La lecture la plus
probable est une barre encore **partielle** du 2026-10-09, mise en cache
pendant la séance XETRA (ouverte à 07:00 UTC, quand le NYSE ne l'était pas —
ce qui explique que RIO soit daté du 10-08 dans la même réponse) et servie
24 h plus tard comme une clôture.

**La règle calendaire de l'`as_of` ne peut pas l'attraper** : elle exclut la
barre du JOUR, pas une barre partielle d'hier devenue celle d'une séance close
et conservée par un cache de 24 h. C'est un **troisième bord** de la bougie
partielle, après les deux mesurés le 05/10 sur l'ouverture de fenêtre.

**Ce chantier ne le corrige pas, et c'est délibéré.** Le correctif vit dans
`YFinanceService.get_history` — ne pas écrire en cache la dernière barre quand
elle porte la séance en cours au moment de l'écriture — et ce chemin est
partagé par cinq consommateurs (`/ohlcv`, `/volatility`, `/portfolio/risk`,
`/portfolio/benchmark`, `/portfolio/performance`). Le toucher depuis une
branche de stress test ferait bouger les nombres attendus de quatre familles
de tests sans qu'aucune mesure d'ici ne le justifie.

**Ce qu'il fait, c'est rendre le défaut lisible** : `weight_priced_at` par
ligne, `weights.per_line_sessions`, `weights.caveat`, et
`weights.same_basis_as` qui nomme `/portfolio/risk`. Et il **recalcule** les
poids au lieu de les recopier depuis `/risk` : s'il les recopiait, le défaut
serait importé en silence et aucun test ne pourrait le voir. Les recalculer est
ce qui l'a révélé.

Effet de bord mesuré qui confirme la lecture : quand toutes les lignes sont
pricées à la **même** séance, `weights` et `weights_eur` coïncident à 1e-16
(le change se simplifie). Leur divergence en production est donc une
**signature** du désalignement des séances, pas une propriété du change.

---

## 11. Ce qui reste ouvert

- **Aucune ligne n'est substituée à une ligne absente.** Un proxy sectoriel
  pour `TTAN` en 2008 ferait passer la couverture de 54,02 % à 77,76 % — au
  prix d'une seconde hypothèse non vérifiable empilée sur la première. Non
  fait, et pas candidat tant que la première hypothèse n'est pas éprouvée.
- **Les épisodes sont au nombre de trois.** En ajouter un antérieur à 1999
  (1987, 1973) demande d'abord de trancher la conversion de change : la série
  ECB ne remonte pas avant le 1999-01-04, et le refus nommé est déjà câblé
  pour ce jour-là.
- **Le drawdown de référence reste un drawdown de prix.** Servir en plus un
  drawdown de rendement total demanderait `^SP500TR`, donc une seconde série
  de référence dans le payload — et la mesure du §3 montre que ça ne changerait
  aucune date, seulement une amplitude.
- **Aucun chemin de reprise (`recovery`) n'est mesuré.** « Combien de temps
  pour revenir au pic » est une autre question, sur une autre fenêtre, et elle
  demande une borne de fin qui n'est pas celle d'un épisode.
