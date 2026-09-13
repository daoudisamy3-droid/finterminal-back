# Phase 0 — répartition sectorielle, et l'onglet calendrier

**Date des mesures** : 2026-09-14.
**Nature** : lecture seule. Aucune écriture en base, aucun code de production,
aucune PR de code. Tous les appels API sont des `GET`.
**Rapports liés** : `docs/phase0/watchlist.md` (2026-09-13, les mesures qui ont
fondé le chantier) et `docs/watchlist-bilan.md` (la décision d'abandon de la
PR 4 et ses trois conditions de réouverture, §3).

**Deux demandes instruites séparément**, deux recommandations distinctes. Elles
ne partagent qu'un rapport.

---

## 0. Résumé exécutif

| | recommandation | pourquoi en une ligne |
|---|---|---|
| **A — répartition sectorielle** | **OUVRIR**, mais découpée autrement que demandé : un champ, puis un bloc | le secteur est **déjà chargé** côté watchlist (0 requête de plus) et l'exposition sectorielle dit quelque chose que le HHI de lignes ne dit pas : **43,90 %** contre **23,96 %** |
| **B — onglet calendrier** | **OUVRIR**, mais pas pour la raison attendue, et avec une mesure bloquante d'abord | la couverture n'est **plus** le problème (**8/8** par l'union de deux routes déjà servies) ; le problème est que **les deux routes se contredisent sur 4 titres comparables sur 5** |

**Deux faits de contexte qui changent les chiffres du brief** :

1. **La watchlist porte 8 titres, pas 3.** Mesuré le 2026-09-14 : `6525.T`,
   `AIXA.DE`, `ARDX`, `KEX`, `MPWR`, `RS`, `TMDX`, `TTAN`. Le « coût à N=3 »
   demandé a donc été mesuré à **N=8**, la taille réelle.
2. **Le portefeuille porte 6 lignes ouvertes**, dont **deux pour le même
   émetteur** — `AIXA` et `AIXA.DE` coexistent dans `transactions`. Ce doublon
   est au cœur de la partie A.

---

# PARTIE A — LA RÉPARTITION SECTORIELLE

## A1. Où vit le secteur, et ce qu'il vaut

**Une seule colonne, une seule table** : `universe.sector`
(`app/db/models.py:112`), indexée, alimentée **exclusivement** par
`scripts/refresh_universe.py`, en manuel. Il n'existe aucune autre source de
secteur dans le dépôt : ni `financial_metrics`, ni `transactions`, ni aucun
payload fournisseur normalisé.

`screener_options` n'est pas une table : c'est la route qui **expose les valeurs
distinctes** de ces mêmes colonnes pour alimenter les filtres du screener. Elle
lit `universe`, elle ne détient rien.

**La taxonomie est GICS niveau 1 — 11 secteurs, et ils y sont tous.** Mesuré sur
les 112 671 lignes :

| secteur | lignes |
|---|---:|
| Financials | 16 669 |
| Industrials | 15 159 |
| Materials | 14 000 |
| Health Care | 12 280 |
| Information Technology | 12 031 |
| Consumer Discretionary | 10 899 |
| **(NULL)** | **9 211** |
| Consumer Staples | 5 682 |
| Real Estate | 4 993 |
| Communication Services | 4 687 |
| Energy | 4 559 |
| Utilities | 2 501 |

`industry` existe aussi — **80 valeurs distinctes**, couverture nettement plus
basse (72 637 lignes, 64,5 %). Une répartition par industrie serait un autre
produit, et plus trouée ; ce rapport ne l'instruit pas.

### Le taux de couverture, mesuré

| | lignes | avec `sector` | |
|---|---:|---:|---:|
| univers entier | 112 671 | 103 460 | **91,8 %** |
| hors délistés | 102 268 | 93 500 | **91,4 %** |

**Zéro chaîne vide.** Vérifié explicitement (`sector IS NOT NULL AND btrim = ''`
rend **0**) — sans quoi `count(sector)` aurait compté comme couverte une ligne
qui ne l'est pas. C'est la vérification qui empêche un faux vert sur le chiffre
central de cette partie.

Instantané de l'univers : `snapshot_date = 2026-09-06`, source
`github_commit`.

### L'avertissement que porte le modèle, et qu'il faut respecter

Le docstring de `Universe` (`app/db/models.py:99-106`) est explicite :

> Couche de **DÉCOUVERTE** : aucun champ ne doit alimenter un calcul financier
> ou un signal. Le GICS de FinanceDatabase est **approximé par la communauté**.

Une répartition affichée est un **affichage**, et rien n'oblige à en faire une
entrée de calcul. Mais la frontière est fine et doit être écrite quelque part :
le secteur peut pondérer un camembert, il ne doit **jamais** produire un verdict
(« portefeuille trop exposé à la tech »), ni entrer dans le risque, ni dans le
screener financier. Et le payload doit **nommer sa taxonomie et sa date
d'instantané**, pour qu'un lecteur sache qu'il regarde une classification
communautaire vieille de huit jours et non un GICS sous licence.

## A2. La couverture sur les titres RÉELLEMENT concernés

### La watchlist : 8 titres, 7 secteurs connus

| symbole | dans `universe` | secteur |
|---|---|---|
| `6525.T` (Kokusai Electric) | oui | **NULL** |
| `AIXA.DE` (AIXTRON SE) | oui | Information Technology |
| `ARDX` (Ardelyx) | oui | Health Care |
| `KEX` (Kirby) | oui | Industrials |
| `MPWR` (Monolithic Power) | oui | Information Technology |
| `RS` (Reliance Steel) | oui | Materials |
| `TMDX` (TransMedics) | oui | Health Care |
| `TTAN` (ServiceTitan) | oui | Information Technology |

**8/8 présents dans l'univers, 7/8 avec un secteur.** La part inconnue n'est pas
un cas théorique à prévoir « au cas où » : elle vaut **12,5 % dès le premier
écran**, et elle porte un nom, `6525.T`, coté à Tokyo.

### Le portefeuille : 6 lignes, et le piège de l'identité des symboles

`transactions` porte **9 tickers distincts** hors `CASH`. La jointure directe
`transactions.ticker = universe.symbol` échoue sur **un** d'entre eux :

```
AIXA     -> ABSENT DE universe
AIXA.DE  -> AIXA.DE   Information Technology
CRWD, EOG, NVO, RIO, TMDX, TTAN, VOXR  -> trouvés
```

C'est exactement le piège nommé par `docs/phase0/watchlist.md` §2.4. **Mais il
est déjà résolu dans le dépôt, et dans le bon sens.** En passant par
`resolve_quote_ticker` — le mapping ticker portefeuille → symbole de cotation
déjà utilisé par `/summary` pour les splits et les prix :

```
AIXA -> AIXA.DE  (mappé)  Information Technology
```

**9/9 des tickers de `transactions`, et 6/6 des lignes ouvertes, obtiennent un
secteur.** La direction qui bloquait le §2.4 était l'inverse (retrouver un
ticker de portefeuille depuis un symbole d'univers) ; celle dont la répartition
a besoin est déjà outillée.

### L'objection des cotations multiples est mesurée morte

Un émetteur occupe plusieurs lignes d'univers, et on pourrait craindre que le
secteur dépende de la ligne choisie. Mesuré :

| émetteur | lignes dans `universe` | secteurs distincts sur ces lignes |
|---|---:|---|
| AIXTRON | **19** | **1** — `Information Technology` |
| Vox Royalty | **3** | **1** — `Materials` |

Le secteur est **constant à travers les places**. Choisir `AIXA.DE`, `AIX2.F` ou
`AIIXY` donne la même réponse. L'objection tombe, et elle tombe sur mesure et
non sur intuition.

## A3. Un titre sans secteur : la part « inconnu » est représentable

Elle l'est, et le dépôt a déjà le patron exact. `compute_currency_exposure`
(`app/services/portfolio_service.py:342`) sert :

```
basis: "current_value_eur"   unpriced_lines: 0   by_currency: {…pct…}
```

et son docstring pose la règle : une ligne non valorisée est **exclue**, son
compte est **servi**, et `basis` **nomme le dénominateur** — « les pourcentages
somment à 100 % sur les lignes valorisées, jamais sur le portefeuille supposé
complet ».

Un secteur inconnu relève du même contrat, avec **une différence à ne pas
manquer** : une ligne non valorisée sort du dénominateur parce que sa valeur est
inconnue ; une ligne **valorisée mais sans secteur** a une valeur parfaitement
connue. Elle doit donc **rester dans le dénominateur** et former sa propre part,
nommée. Les deux fautes symétriques à interdire :

1. la **répartir au prorata** sur les autres secteurs — elle inventerait une
   exposition que personne n'a mesurée ;
2. la **retirer du total** — les autres parts gonfleraient toutes, et un
   camembert à 100 % masquerait qu'un titre sur huit n'est pas classé.

Sur les données réelles : **0 €** d'inconnu côté portefeuille aujourd'hui
(6/6 classées), **1 titre sur 8** côté watchlist. La part inconnue est donc
vide là où on la regarderait en premier et non vide là où on l'oublierait —
raison de plus pour l'écrire avant d'en avoir besoin.

## A4. Le coût : nul d'un côté, une requête de l'autre

**Côté watchlist : zéro appel, zéro requête de plus.** `build_row`
(`app/services/watchlist.py:362-387`) reçoit déjà `universe_row` et en sert
`company`, `mic`, `exchange`, `in_universe`. La ligne d'univers est **déjà
chargée et déjà en main** ; `sector` est un champ à ajouter au dict, rien de
plus. Vérifié sur le payload servi en production : les 21 champs par ligne
contiennent `company`, `mic`, `exchange`, `in_universe` — et **pas** `sector`.

**Côté portefeuille : une requête SQL, aucun appel réseau.** `/summary` ne
touche pas `universe` aujourd'hui (`grep sector` sur `portfolio_service.py` et
`routes/portfolio.py` : aucune occurrence). Il faut donc un `SELECT symbol,
sector FROM universe WHERE symbol = ANY(...)` sur les symboles de cotation des
lignes ouvertes — **6 symboles**, colonne indexée. Aucun fournisseur n'est
appelé : le secteur ne coûte pas une seconde de réseau, dans aucun des deux cas.

## A5. Exposition ≠ composition, et une seule des deux mérite un calcul serveur

Ce sont bien deux objets, et les confondre serait servir un chiffre qui ne veut
rien dire.

| | **portefeuille** | **watchlist** |
|---|---|---|
| nature | **EXPOSITION** — combien d'argent | **COMPOSITION** — combien de titres |
| pondération | `current_value_eur`, le **même dénominateur** que `weight` et que `concentration` | aucune : une liste de veille ne porte pas d'argent |
| voisins déjà servis | `currency_exposure`, `concentration` | aucun |

**Recommandation, et elle réduit le périmètre demandé :**

- **Le portefeuille mérite un bloc calculé côté serveur** — `sector_exposure`
  dans `totals`, à côté de `currency_exposure` et de `concentration`, même
  `basis`, même traitement des lignes non valorisées. Il rejoint une famille
  existante au lieu d'ouvrir une route.
- **La watchlist ne mérite PAS d'agrégation côté serveur.** Compter 8 lignes par
  secteur est un `reduce` de trois lignes dans le composant qui affiche déjà le
  tableau. Servir un second payload agrégé créerait **deux vérités** — le
  tableau et le camembert pourraient diverger d'un rafraîchissement — pour
  économiser un calcul trivial. Le back sert **le champ** ; le front compte.

**Aucun endpoint nouveau dans les deux cas.** Un champ de plus sur une ligne
existante, un bloc de plus dans un `totals` existant.

## A6. Ce que la concentration SECTORIELLE ajoute au HHI de lignes

La question est posée honnêtement : si elle ne dit rien de neuf, il faut le
dire. **Mesuré sur les 6 lignes réelles du 2026-09-14, elle dit quelque chose de
neuf, et l'écart est large.**

Exposition sectorielle, dénominateur `current_value_eur` = **295,06 €** :

| secteur | valeur | part |
|---|---:|---:|
| Information Technology | 129,53 € | **43,90 %** |
| Health Care | 70,68 € | 23,96 % |
| Energy | 48,16 € | 16,32 % |
| Materials | 46,69 € | 15,82 % |
| *inconnu* | 0,00 € | 0,00 % |

| | par **ligne** (déjà servi) | par **secteur** |
|---|---:|---:|
| HHI | 0,1755 | **0,3018** |
| équipondéré de référence | 0,1667 (6 lignes) | 0,2500 (4 secteurs) |
| unités effectives `1/HHI` | **5,70** sur 6 | **3,31** sur 4 |
| poids maximal | **23,96 %** | **43,90 %** |

**Le bloc déjà servi dit « 5,70 lignes effectives sur 6 » — c'est-à-dire
« pratiquement équipondéré, diversifié ». Le bloc sectoriel dit que le plus gros
pari vaut 43,90 %, presque le double du plus gros poids de ligne.** Ce n'est pas
une reformulation : c'est une information que le premier bloc ne peut pas
porter, parce qu'il ne sait pas que trois de ses six lignes sont le même
secteur.

**Et il y a pire, mesuré.** Deux des six lignes sont **le même émetteur** :
`AIXA` et `AIXA.DE` valent ensemble **75,13 €, soit 25,46 %**. Le HHI de lignes
les compte comme **deux** positions et **flatte donc la diversification** ; la
somme sectorielle les réunit mécaniquement. Le bloc sectoriel corrige un biais
que le bloc de lignes introduit — ce qui est exactement « dire quelque chose que
l'autre ne dit pas ».

Réserve à écrire dans le payload : avec **4 secteurs présents sur 11**, un HHI
sectoriel est un indicateur à faible effectif. Il se sert avec son
`equal_weight_hhi` et son compte de secteurs, comme le fait déjà le bloc de
lignes — jamais nu.

## A7. Recommandation A

**OUVRIR, en deux temps, sans nouvelle route.**

**PR 1 — le champ.** `sector` (et sa `snapshot_date`) ajouté à la ligne de
`GET /watchlist`, depuis la ligne d'univers **déjà chargée**. Coût : nul. Le
front affiche la colonne et dessine la répartition en comptant. La part
`(inconnu)` est une part comme les autres, jamais redistribuée.

**PR 2 — le bloc.** `sector_exposure` dans `totals` de `/summary`, pondéré par
`current_value_eur`, avec `basis`, la part `unknown` servie telle quelle, et un
`sector_concentration` calqué sur `compute_concentration`. Coût : une requête
SQL sur 6 symboles, via `resolve_quote_ticker`.

**Ce qui n'est pas fait**, et qui doit être écrit noir sur blanc dans les deux
PR : le secteur vient d'une classification **communautaire**, il porte sa date
d'instantané, et il **n'alimente aucun signal, aucun verdict, aucun calcul de
risque** — la ligne que le docstring de `Universe` trace déjà.

---

# PARTIE B — L'ONGLET CALENDRIER

## B1. Les trois conditions de réouverture, une par une

Reprises de `docs/watchlist-bilan.md` §3.

### Condition 1 — « une source dont le coût ne croît PAS avec le nombre de titres »

**Littéralement : NON SATISFAITE.** Les deux routes servantes restent à **un
appel par titre**. Aucun calendrier par fenêtre de dates n'a été trouvé parmi
les fournisseurs déjà câblés.

**Mais le chiffre qui avait motivé la condition n'est pas le bon.** Mesures du
2026-09-14, 8 titres **en parallèle**, sur l'API de production :

| route | source qui répond | **à froid** | **à chaud** |
|---|---|---:|---:|
| `/ticker/{s}/earnings-calendar` | Finnhub | **0,61 s** | 0,14 s |
| `/ticker/{s}/earnings-surprises` | yfinance (FMP parfois) | **2,90 s** | 0,15 s |

Le « à froid » est mesuré sur un panel de 8 symboles **hors watchlist et hors
portefeuille** (`ADBE`, `LRCX`, `ETN`, `PH`, `CTAS`, `SAP.DE`, `ASML.AS`,
`7203.T`), choisi pour que le cache Redis de production ait peu de chances
d'être chaud ; le « à chaud » est le même panel rejoué immédiatement.

Les **3,75 s pour 25 titres** de la Phase 0 chronométraient `get_earnings_dates`
— c'est-à-dire le chemin **yfinance**, celui de `/earnings-surprises`, le plus
cher des deux. Le chemin réellement emprunté par `/earnings-calendar` en
production est **Finnhub**, et il coûte **0,61 s pour 8 titres à froid**.

**Verdict honnête : la condition telle qu'elle est écrite n'est pas remplie ; ce
qu'elle protégeait l'est.** Elle protégeait un chemin critique contre une
dépense proportionnelle. Hors du chemin critique, avec un cache de **1 h**
(`config.py:214`) sur le calendrier et de **7 jours** (`fundamentals`) sur les
surprises, la dépense est payée une fois par heure et par titre, sur une page
que l'utilisateur ouvre délibérément. Une condition se juge sur ce qu'elle
protège.

### Condition 2 — « la couverture est mesurée sur les titres RÉELLEMENT suivis »

**SATISFAITE, et c'est le renversement de ce rapport.**

`/earnings-calendar`, sur les 8 titres suivis :

| symbole | source | prochaine date |
|---|---|---|
| `6525.T` | **`none`** | — |
| `AIXA.DE` | **`none`** | — |
| `ARDX` | finnhub | 2026-10-28 |
| `KEX` | finnhub | 2026-10-27 |
| `MPWR` | finnhub | 2026-10-28 |
| `RS` | finnhub | 2026-10-21 |
| `TMDX` | finnhub | 2026-10-27 |
| `TTAN` | finnhub | 2026-12-02 |

**6/8.** Et le trou n'est pas irrégulier — il est **binaire et prévisible** :

| | titres US | titres non-US |
|---|---:|---:|
| watchlist (8) | **6/6 couverts** | **0/2** |
| panel froid (8) | **5/5 couverts** | **0/3** |
| **total** | **11/11** | **0/5** |

La cause est nommée dans le code : `is_us_ticker` (`app/utils/ticker_classifier.py:52`,
heuristique par suffixe) écarte Finnhub pour un ticker non-US, et FMP ne prend
pas le relais — d'où `source: "none"`, la dégradation en 200 avec `data` vide.
Le prédicat est celui du **suffixe du symbole**, donc lisible depuis la ligne
elle-même, qui porte déjà `mic`.

**Et le trou se comble par une route déjà servie.** `/earnings-surprises`, même
jour, mêmes titres :

| symbole | source | prochaine date |
|---|---|---|
| `6525.T` | yfinance | **2026-11-09** |
| `AIXA.DE` | yfinance | **2026-10-29** |
| `ARDX` | yfinance | 2026-10-29 |
| `KEX` | yfinance | 2026-10-29 |
| `MPWR` | yfinance | 2026-10-29 |
| `RS` | yfinance | 2026-10-21 |
| `TMDX` | yfinance | 2026-10-29 |
| `TTAN` | yfinance | — |

**7/8**, et elle couvre précisément les deux que l'autre rate. Sur le panel
froid : **8/8**, `SAP.DE`, `ASML.AS` et `7203.T` compris.

> **Correction d'une mesure de ce rapport.** Une première passe a conclu « 0
> date future » sur cette route. C'était faux : le filtre cherchait la clé
> `date`, alors que la forme yfinance porte `Earnings Date`. Le contrôle qui l'a
> montré est un appel direct à `yfinance` depuis le poste, qui rend bien
> `AIXA.DE 2026-10-29` et `6525.T 2026-11-09`. La mesure a été refaite en
> acceptant les deux formes. Deux formes coexistent sur la même famille — c'est
> l'invariant d'enveloppe du dépôt, et un filtre qui n'en connaît qu'une ment
> silencieusement.

**Union des deux routes : 8/8 sur la watchlist réelle, 16/16 sur les deux
panels.** Chaque titre suivi a une prochaine date accessible par au moins une
route **déjà en production**. La couverture n'est plus un motif de refus.

### Condition 3 — « un panneau à la demande, jamais une colonne »

**SATISFAITE par construction** : c'est l'objet même de la demande.

## B2. Le vrai problème : les deux routes ne disent pas la même date

C'est le cœur de la décision, et ce n'est pas la question que la condition 2
posait.

| symbole | `/earnings-calendar` | `/earnings-surprises` | écart |
|---|---|---|---|
| `6525.T` | — | 2026-11-09 | une seule source |
| `AIXA.DE` | — | 2026-10-29 | une seule source |
| `ARDX` | 2026-10-28 | 2026-10-29 | **−1 j** |
| `KEX` | 2026-10-27 | 2026-10-29 | **−2 j** |
| `MPWR` | 2026-10-28 | 2026-10-29 | **−1 j** |
| `RS` | 2026-10-21 | 2026-10-21 | identique |
| `TMDX` | 2026-10-27 | 2026-10-29 | **−2 j** |
| `TTAN` | 2026-12-02 | — | une seule source |

**Sur les 5 titres où les deux répondent, 4 se contredisent**, de 1 à 2 jours, et
**Finnhub est systématiquement le plus tôt**. Un seul accord, `RS`.

Un indice sur la cause, qui reste un indice : **4 titres différents reçoivent la
même date `2026-10-29` côté yfinance** (`ARDX`, `KEX`, `MPWR`, `TMDX`, et
`AIXA.DE` fait cinq), là où Finnhub en donne trois distinctes. Cela **ressemble**
à une date projetée face à une date annoncée. Le panel froid ne montre pas ce
groupement, donc l'hypothèse n'est pas établie — elle est nommée pour être
vérifiée, pas pour être servie.

### Le vocabulaire de la PR 2 ne suffit pas, et il faut le dire

`not_published` / `insufficient_history` / `source_unavailable` traitent une
**ABSENCE**. Ils sont parfaits pour les deux titres non-US du chemin Finnhub, et
c'est déjà beaucoup. Ils ne traitent pas une **CONTRADICTION** : aucune des trois
raisons ne décrit « deux sources, deux dates ». C'est un mode de défaillance que
ce chantier n'avait pas encore rencontré.

Le dépôt a déjà tranché ce genre de cas ailleurs, et sa règle s'applique
directement. `governance` refuse de servir un chiffre qu'il sait probablement
faux **même flanqué d'un avertissement** — « le lecteur retient le chiffre, pas
l'astérisque » — et ne signale que des **contradictions vérifiables entre
champs**. Ici la contradiction est vérifiable entre deux sources, mesurée, et
reproductible.

**Donc, réponse à la question posée au point 7 :**

- un calendrier **à moitié vide n'induirait PAS en erreur**, à condition d'être
  étiqueté — parce que le trou est **systématique, prévisible et explicable par
  un attribut que la ligne porte déjà** (la place de cotation). « Cette source
  ne couvre pas les titres hors États-Unis » est une phrase vraie, vérifiable
  par le lecteur, et stable ;
- un calendrier qui **choisit silencieusement entre deux dates contradictoires
  induirait en erreur**, même bien étiqueté par ailleurs — parce que rien à
  l'écran ne dirait que l'autre source dit autre chose, et que l'utilisateur
  organiserait sa semaine sur une date fausse de deux jours dans 4 cas sur 5.

C'est la contradiction, pas le trou, qui décide de la forme de la PR.

## B3. Ce que le panneau servirait au-delà d'une date

**Gratuit, dans le même appel** — aucune requête de plus. Le normalizer
`finnhub_earnings_to_fmp` (`app/services/normalize.py:281`) mappe huit clés, et
la ligne servie les porte toutes :

```json
{"date": "2026-10-28", "symbol": "ARDX", "actualEarningResult": null,
 "estimatedEarning": -0.0148, "revenueActual": null,
 "revenueEstimate": 131549583, "quarter": 3, "year": 2026}
```

- **la période fiscale** — `quarter` et `year`, servis tels quels ;
- **l'estimation** — `estimatedEarning` et `revenueEstimate` ;
- **l'historique des surprises** — la même réponse contient les lignes passées,
  `actualEarningResult` et `revenueActual` remplis. Exemple mesuré sur `TTAN` :
  publié le 2026-09-08, 0,40 attendu 0,3569. Le panneau n'a **rien à demander de
  plus** pour montrer « la dernière fois, ils ont battu ».

Côté yfinance la forme est différente mais équivalente : `Earnings Date`,
`EPS Estimate`, `Reported EPS`, `Surprise(%)`.

**Ce qui coûte, et ce qui n'existe pas :**

- **« confirmé » contre « estimé » n'est servi par AUCUNE des deux routes.**
  Ni la ligne Finnhub normalisée ni la ligne yfinance ne portent de drapeau de
  confirmation. Le distinguer suppose (a) de vérifier que la source amont le
  fournit, ce qui n'est **pas vérifiable depuis ce poste faute de clé Finnhub**,
  et (b) d'étendre le normalizer, qui **laisse tomber tout ce qu'il ne mappe
  pas**. À instruire avant de le promettre à l'écran.
- **Un `null` dans `actualEarningResult` sur une ligne future est un fait**, pas
  un trou : la publication n'a pas eu lieu. Le distinguer d'une absence de
  donnée sur une ligne passée est le travail du panneau, et c'est exactement la
  doctrine `null ≠ 0` appliquée à une colonne de dates.

## B4. Recommandation B

**OUVRIR** — mais la PR n'est pas « la PR 4 telle qu'elle était prévue », et une
mesure doit la précéder.

### La mesure bloquante, à faire avant d'écrire une ligne

**Laquelle des deux dates est la bonne ?** Comparer, sur 3 à 5 titres où les
sources divergent (`ARDX`, `KEX`, `MPWR`, `TMDX`), la date de chaque source à
**l'annonce de l'émetteur lui-même** (communiqué ou page investisseurs). Sans
cette mesure, on ne peut pas choisir une source primaire — on ne peut que
deviner, et un panneau de dates qui devine est un panneau nuisible. C'est une
Phase 0 d'une demi-journée, pas un chantier.

### Le périmètre de la PR 1, si la mesure tranche

| | |
|---|---|
| **Livre** | `GET /api/v1/portfolio/watchlist/earnings`, **à la demande**, jamais dans `GET /watchlist` |
| **Sert par titre** | la prochaine date, **le nom de la source qui l'a rendue**, la période fiscale (`quarter`/`year`), l'estimation, et la dernière publication connue avec sa surprise |
| **Quand les deux sources divergent** | **les deux dates sont servies**, avec leurs sources — jamais un arbitrage muet. Coût mesuré du double appel : **~3,5 s à froid** pour 8 titres en parallèle, ~0,3 s à chaud |
| **Quand aucune ne répond** | `unavailable_reason`, vocabulaire de la PR 2, plus **une quatrième valeur** pour la contradiction — les trois existantes décrivent une absence, pas un désaccord |
| **Bornes** | la fan-out réutilise `SERIES_CONCURRENCY`, déjà mesurée ; le plafond de titres est celui de la watchlist |
| **Utile seule ?** | oui — « quand mes titres suivis publient-ils » est la question entière |

### Ce qui attend

- **Confirmé contre estimé** : tant que la source amont n'est pas vérifiée.
- **Le champ `hour`** de Finnhub (avant ou après séance) : il n'est pas mappé
  aujourd'hui, et l'ajouter demande de toucher un normalizer partagé.
- **La même chose pour le portefeuille** : même donnée, autre écran, et rien ne
  presse tant que le panneau watchlist n'est pas utilisé.
- **Un outil MCP** : non. Une liste de huit dates est exactement ce qu'un agent
  reconstruit avec `ticker_earnings_calendar`, déjà servi.

---

## C. Vérifications d'intégrité de cette Phase 0

- **Aucune écriture.** Le script de mesure base n'émet que des `SELECT` ; les
  scripts API n'émettent que des `GET`. Aucun `POST`, `DELETE`, `INSERT`,
  `UPDATE` ni DDL.
- **Les scripts de mesure vivent hors du dépôt**, dans le répertoire temporaire
  de la session, pour qu'aucun code ne soit ajouté à la production.
- **Aucune sortie tronquée.** Chaque mesure est écrite en entier dans un
  fichier, puis relue — la règle de `CLAUDE.md` sur les vérifications qui
  mentent.
- **Une mesure fausse a été trouvée et corrigée en cours de route** (la clé de
  date de la forme yfinance, cf. §B1) ; la version corrigée est celle qui est
  servie ici, et l'erreur est consignée plutôt que effacée.
- **La clé partagée** a été lue dans le `.env` du front pour interroger l'API de
  production en lecture ; elle n'est ni imprimée, ni recopiée dans ce rapport.
