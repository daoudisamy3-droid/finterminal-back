# Bloc C — réponses d'arbitrage et correctifs

Session du 2026-08-22. Sept PR ouvertes, **aucune mergée**. Les citations de
lignes renvoient à la branche `feat/portfolio-benchmark` après correctifs.

---

## 1. RÉPONSES

### 1.1 PR #69 — série de prix et change jour par jour

**Série : OUI, `auto_adjust=False`, avec ajustement des splits en interne
depuis `SplitMap`.** Les deux moitiés sont bien celles décrites.

Le prix : `app/services/portfolio_service.py:419`

```python
rows = await self.yfinance.get_history(
    symbol, period=period, interval="1d", auto_adjust=False
)
```

`auto_adjust=False` laisse `Close` **ajusté des splits** (yfinance ne rend pas
de série non ajustée des splits) et **cesse de l'ajuster des dividendes**. Le
paramètre entre dans le namespace de cache (`..._raw`), sans quoi deux séries
de contenus différents se serviraient l'une pour l'autre.

Les quantités : `build_history(..., splits=splits)` où `splits` vient de
`load_split_map`, le **même** collecteur que `/summary` et `/risk`. Le facteur
est appliqué **par transaction** dans `quantities_by_day`, jamais par position —
deux lots de part et d'autre d'un split n'ont pas le même, et c'est le cas
normal d'un DCA. Un test le verrouille sur un lot pré- et un lot post-split
(4 + 2 = 6 actions, et non 12 ni 3).

Les deux bases se rencontrent donc dans le même référentiel : quantités
ramenées à la base d'aujourd'hui × clôtures ajustées des splits sur toute leur
longueur.

**Le correctif 5 ajoute le contrôle nominal demandé** — voir §2.2.

---

**Change : `FXService.get_eurusd_daily_series`** (`app/services/fx.py:170`),
appelée depuis `portfolio_service.py:481`. C'est **yfinance `EURUSD=X`**,
`history(period, interval="1d", auto_adjust=False)`, un seul appel pour toute
la fenêtre — là où `get_eurusd_rate_at_date` en coûterait 123. Les `NaN` sont
écartés au parsing.

Ce n'est **pas** le fixing ECB de `/portfolio/risk`, et c'est cohérent avec
`/summary`, qui valorise au spot yfinance. La courbe et le total du jour
partagent donc la même famille de change.

**`fx_as_of` borné par la date de chaque point : la règle est RESPECTÉE dans le
calcul, mais le CHAMP n'existe pas.**

Le lookup est `_carry(fx_series, day)` (`portfolio_history.py:214`, appelé
ligne 271), et il ne regarde **que le passé** :

```python
for day in series:
    if day < when and (best is None or day > best):
        best = day
```

Aucun point ne peut donc être converti par un taux postérieur à sa propre date —
c'est exactement l'invariant de la PR #40, « un payload ne peut pas dater sa
conversion après sa propre séance de référence », et la recherche est
unidirectionnelle pour la même raison : un fixing postérieur n'a pas pu servir,
donc « le plus proche dans les deux sens » serait faux, pas seulement imprécis.

**En revanche `/portfolio/history` n'expose aucun `fx_as_of`.** Le payload
porte `fx_source: "yfinance"` et rien d'autre sur le change. Il n'y a donc
aucune affirmation fausse — le défaut que #40 corrigeait était un champ qui
**nommait un taux n'ayant rien converti**, et ce champ n'existe pas ici. Mais
la garantie n'est pas lisible depuis la réponse.

**Ce que je propose, et que je n'ai PAS fait** (hors périmètre des correctifs
demandés) : ajouter `fx_as_of` par point, égal à la date du taux réellement
utilisé, à côté du `stale_lines` qui nomme déjà les clôtures reportées. Trois
lignes, `_carry` rend déjà cette date et elle est jetée. Dis-moi si tu la veux
avant merge.

### 1.2 PR #70 — ticker benchmark et asymétries

**Le code porte `ISDW.L`**, `app/config_portfolio.py:120` :

```python
PORTFOLIO_BENCHMARK: dict[str, str] = {
    "symbol": "ISDW.L",
    "currency": "USD",
    "name": "iShares MSCI World Islamic UCITS ETF USD",
```

**Ta décision D6 dit « ISWD.L principal », et c'est le piège mesuré en Phase 0
§3.4.** Les deux tickers désignent le **même fonds** ; ce qui change est la
ligne de cotation :

| ticker | devise | séances | note |
|---|---|---|---|
| `ISDW.L` | **USD** | 4 708 depuis 2008-01-02 | la ligne retenue |
| `ISWD.L` | **GBp** (pence) | 4 453 depuis 2009-01-02 | même fonds, **cotée en pence** |

Basculer sur `ISWD.L` introduirait **un facteur ~100 et un change GBP** que le
dépôt ne câble nulle part — `_resolve_fx_rate` ne connaît que EUR/USD. Le
module le refuse d'ailleurs explicitement : `simulate()` rend
`unsupported_currency` sur toute devise hors EUR/USD, et un test rejoue le cas
`GBp`. C'est la même garde que `CURRENCIES` à la saisie.

**Je n'ai donc pas appliqué D6 telle qu'écrite, et je m'arrête là-dessus.**
Trois lectures possibles, à toi de trancher :

1. **Transposition de lettres** — tu voulais `ISDW.L`, qui est déjà en place.
   Rien à faire.
2. **Tu veux vraiment la ligne en pence** — il faut alors câbler EUR/GBP :
   nouvelle série de change, `BENCHMARK_SUPPORTED_CURRENCIES` élargie,
   conversion pence → livres. Environ 40 lignes plus des tests. À chiffrer
   séparément, et ça n'apporte rien : même fonds, série **plus courte** de 255
   séances.
3. **Tu veux SPUS en principal** — un mot et c'est fait, `PORTFOLIO_BENCHMARK`
   est une constante ; SPUS mesuré à 33,30 % (delta +14,40 pt).

**Les trois asymétries, telles qu'écrites dans le payload** (`caveats`,
`app/services/portfolio_benchmark.py`, constante `CAVEATS`) :

1. « Le benchmark ne paie AUCUN frais de courtage ; le portefeuille en a payé
   11,99 € sur 327,94 € achetés bruts (3,66 %). Un DCA réel sur ETF paierait
   les siens. »
2. « Les distributions du benchmark sont réinvesties BRUTES ; celles du
   portefeuille sont encaissées NETTES de retenue à la source. »
3. « La simulation suppose que les mêmes montants auraient été versés aux mêmes
   dates sur un autre support. C'est une hypothèse, pas une mesure. »

Plus une quatrième entrée, qui n'est pas une asymétrie mais un caveat de
lecture : « Le taux est ANNUALISÉ : sur une fenêtre courte, l'annualisation
amplifie des deux côtés. À lire avec `xirr_window_days`. »

**Les trois vont dans le même sens.** Le portefeuille bat ce benchmark de
11,31 points **malgré** elles.

### 1.3 PR #67 — `net_cash_flow: null` et bracket sans changement de signe

**Les quatre transactions :**

| id | ticker | date | type | montant reconstruit |
|---|---|---|---|---|
| **16** | TMDX | 2026-08-05 | BUY | 0,9975679 × 74,01 + 1,15 = **74,98 $** |
| **18** | VOXR | 2026-06-08 | BUY | 3,93700787 × 5,08 + 0,00 = **20,00 $** |
| **21** | VOXR | 2026-08-06 | SELL | 9,2024156 × 4,88 − 1,15 = **43,76 $** |
| **22** | VOXR | 2026-08-06 | SELL | 0,007 × 4,29 − 1,15 = **−1,12 $** |

Les trois lignes VOXR sont le renfort puis la clôture complète de la position ;
#16 est l'achat de **la plus grosse ligne du portefeuille**. Lire
`net_cash_flow` au lieu de reconstruire ferait donc disparaître quatre flux du
XIRR, dont celui-là — et le taux resterait un nombre d'apparence normale.

Noter #22 : un flux de vente **négatif**, la commission dépassant le produit.
Il est correctement signé et entre bien dans le calcul.

**Le solveur sans changement de signe rend `(None, "no_sign_change")`** —
`app/services/xirr.py:134`, constante ligne 81 :

```python
low, high = _RATE_LOW, _RATE_HIGH          # -0.9999 ; 100.0
f_low, f_high = npv(low, ordered), npv(high, ordered)
if f_low * f_high > 0:
    return None, REASON_NO_SIGN_CHANGE
```

**Jamais un chiffre, jamais une exception.** Sans ce test, la bissection
convergerait vers une borne et la servirait comme une solution — un −99,99 %
d'apparence sérieuse. Le cas réel : un portefeuille qui n'a fait qu'acheter et
dont la valeur finale est nulle ou absente.

Le contrôle positif existe à côté : une **perte quasi totale se calcule**
(100 € placés, 1 € récupéré un an après → −99 %). Le module ne refuse pas les
mauvaises nouvelles, il refuse les questions sans réponse.

Les autres refus : `no_cash_flow`, `single_date` (durée nulle : indéfini, pas
0 %), `fx_unknown`, `no_valuation`, `did_not_converge` (filet jamais déclenché).

---

## 2. CORRECTIFS

Tous poussés. **Tests verts par branche**, `-m "not network"`.

### 2.1 URGENT — PR #72, `fix/universe-tests-refuse-prod-database` → `main`

`tests/test_universe_endpoints.py` exécutait `CREATE SCHEMA` puis
`DROP SCHEMA "universe_test" CASCADE` sur la base désignée par `DATABASE_URL` —
sur ce poste **`switchyard.proxy.rlwy.net`, base `railway`**, celle qui porte
`transactions`. Le schéma isole le contenu, pas le serveur.

Résolution du moteur, dans l'ordre :

1. `TEST_DATABASE_URL` si posée — **refusée quand même sur un hôte Railway**,
   où l'intention la plus fréquente est un copier-coller.
2. `DATABASE_URL` **uniquement si son hôte est local**. Tout autre hôte
   **skippe** le module avec sa raison.

Le contrôle est une **liste blanche** : énumérer `rlwy.net`, `railway.app`,
`neon.tech` laisserait passer le prochain hébergeur. Les messages de refus
nomment la variable et ne portent **que l'hôte**, jamais l'URL — un garde-fou
qui fait fuiter un mot de passe est un défaut de plus.

Skip et non fail : un `fail` annoncerait une régression inexistante, un run
silencieux un vert qui n'a rien exercé. Trois tests couvrent le garde-fou et
n'ouvrent aucune connexion, donc ils tournent même quand le module skippe.

`universe_test` est **laissé tel quel** sur la prod, comme demandé. Variable
documentée dans le README (tableau des variables + section « Tests ») et dans
le docstring du module.

```
avant : 52 erreurs de setup contre la production
après : 3 passed, 52 skipped
suite complète sur main : 984 passed, 53 skipped, 0 erreur
```

### 2.2 PR #69 — le contrôle RIO

`test_RIO_on_2026_03_05_is_93_37_and_never_88_88`. Ce n'est **pas** une
assertion sur la fixture : le test rejoue l'appel du service, récupère la série
qu'il a effectivement demandée, et lit la clôture dans **ce flux-là**.

```
clôture réellement cotée               93,37
clôture rétro-ajustée des dividendes   88,88
prix de transaction saisi ce jour-là   93,44
```

Le test assert aussi que la variante fautive **existe bien dans la fixture** :
sans ça il passerait sur une fixture n'ayant jamais porté que la bonne série,
et ne vérifierait rien. Et il regarde un point **du milieu** — l'ajustement
dividendes ne déforme pas le dernier point, donc une vérification qui compare
la fin à `/summary` le laisserait passer intégralement.

`tests/test_portfolio_history.py` : **19 passed**.

### 2.3 PR #67 — champs de payload et oracle pyxirr

**Champs ajoutés** (dans `totals`, préfixe `xirr_` comme les autres) :

| champ | valeur mesurée |
|---|---|
| `xirr_annualized` | `true` |
| `xirr_horizon_warning` | `true` |
| `xirr_horizon_warning_below_days` | `365` |
| `xirr_amounts_reconstructed` | `21` |
| `xirr_amounts_without_net_cash_flow` | `4` |

**Deux compteurs et pas un** : le premier dit que la politique est appliquée
(tous les montants sont rebâtis), le second qu'elle est **nécessaire**. Servir
seulement le premier laisserait croire à une précaution gratuite.

**⚠️ Il n'y a PAS de champ `days`.** `xirr_window_days` **est** le nombre de
jours, et il existait déjà : il vaut **171**. Deux noms pour un même nombre
divergent le jour où l'un change de règle, et un XIRR n'expose que son taux —
rien ne signalerait l'écart. Un test assert qu'il existe exactement un champ de
jours. **Si tu veux quand même l'alias `days`, dis-le, c'est une ligne** — mais
je le déconseille.

**Oracle pyxirr**, `pyxirr==0.10.8` dans `requirements-dev.txt` uniquement :

```
26 flux réels   : écart absolu 2,6e-11 sur un taux de 0,477
                  soit 5,5e-11 en relatif — 4 ordres de grandeur sous rel=1e-6
```

Plancher posé à `1e-9` et pas plus bas : pyxirr s'arrête sur sa propre
tolérance de Newton, et exiger l'égalité au bit ferait échouer le test sur un
changement de version de l'oracle plutôt que sur une régression du solveur.

Trois cas limites en plus, que le portefeuille réel ne porte pas : perte quasi
totale, fenêtre courte violemment annualisée, DCA mensuel de trois ans.

Un test **qui ne skippe jamais** verrouille la séparation prod/test : il lit
les fichiers d'épingles et cherche un vrai `import pyxirr` dans `app/` — pas la
chaîne, puisque `xirr.py` nomme pyxirr dans son docstring pour expliquer
pourquoi il ne l'utilise pas. Il assert aussi que cette mention existe, donc la
regex est prouvée capable de distinguer parler d'importer.

`tests/test_portfolio_xirr.py` : **27 passed**. Suite complète : **1 025
passed**.

### 2.4 PR #70 — horizon et commentaire croisé

`horizon_warning`, `annualized`, `window_days`, `horizon_warning_below_days` au
niveau racine du payload benchmark, **par import** de
`xirr.HORIZON_WARNING_BELOW_DAYS` — un test assert que les deux constantes sont
le même objet. Un seuil recopié qui divergerait ferait dire à deux payloads du
même chantier deux choses du même portefeuille.

**L'avertissement porte sur le DELTA autant que sur chaque taux** : les deux
sont annualisés sur la même fenêtre courte, donc `+11,31 pt` sur 171 jours
n'est pas `+11,31 pt` sur un exercice. C'est ce delta que le hero du front doit
afficher — un test le nomme.

**Commentaire croisé** posé dans les deux fichiers, avec le même tableau :

| module | `auto_adjust` | série | question |
|---|---|---|---|
| `portfolio_history` | `False` | `close_split_adjusted_only` | ce que la ligne **VALAIT** |
| `portfolio_benchmark` | `True` | `close_total_return` | ce que l'argent a **RAPPORTÉ** |

Ici la série brute est imposée par le **fait** (la série ajustée passe sous les
prix payés) ; là le rendement total est imposé par la **symétrie** (le XIRR du
portefeuille compte déjà ses dividendes ; les ignorer côté benchmark le
pénaliserait de 1,50 point).

Deux tests : les constantes `PRICE_SERIES` **diffèrent**, et chaque fichier
**nomme l'autre**. Les égaliser « pour la cohérence » casserait l'un des deux
sans qu'aucun chiffre ne devienne visiblement absurde.

`tests/test_portfolio_benchmark.py` : **22 passed**. Suite complète : **1 087
passed**.

### 2.5 PR #68 — états nommés et `pending`

**Les quatre états sont SERVIS**, dans
`totals.dividends_reconciliation.dividends_status_values` — chaque état avec ce
que vaut le champ sous lui. Plus `detachment_status_values` pour les trois
états d'un détachement.

Raison : un consommateur qui inférerait l'état depuis la valeur le ferait
**faux**, puisque `null` couvre deux cas opposés — un dividende détaché jamais
saisi (il faut saisir) et une source muette (il faut réessayer).

**`not_due` devient `pending`**, ainsi que le compteur (`pending`) et le total
(`pending_gross_by_currency`). « Pas encore dû » décrivait le point de vue de
l'émetteur ; le champ répond à la question du lecteur — « dois-je saisir
quelque chose ? ».

**RIO ex-2026-08-14, vérifié de bout en bout** :

```
status                 "pending"
gross_due_native       1,1430   (USD)
age_days               7
recorded_native        null
matched_transaction_id null
totals.pending         1        missing 0
totals.pending_gross_by_currency  {"USD": 1,1430}
```

La **ligne** RIO reste `recorded` : le détachement de mars a bien été touché,
et un détachement en attente ne fait pas basculer la ligne entière.

`tests/test_portfolio_dividends.py` : **21 passed**. Suite complète : **1 046
passed**.

---

## 3. ÉTAT DES BRANCHES

Chaînées. Les correctifs de chaque PR ont été **propagés vers l'aval** par
merge, pour que chaque branche reste verte seule.

| PR | branche | base | tests (hors `test_universe_endpoints.py`) |
|---|---|---|---|
| **#72** | `fix/universe-tests-refuse-prod-database` | `main` | **984 passed, 53 skipped** (suite entière, rien d'exclu) |
| #66 | `feat/portfolio-fees-currency-concentration` | `main` | 998 passed |
| #67 | `feat/portfolio-xirr` | #66 | **1 025 passed** |
| #68 | `feat/portfolio-dividends` | #67 | **1 046 passed** |
| #69 | `feat/portfolio-history` | #68 | **1 070 passed** |
| #70 | `feat/portfolio-benchmark` | #69 | **1 092 passed**, + 3 `network` |
| #71 | `feat/portfolio-cash` | #70 | **1 106 passed**, + 3 `network` |

Comptes de la **seconde passe**, après propagation. Les trois tests `network`
de #70 sont déselectionnés par `-m "not network"` et ont été exécutés à part,
contre la source réelle : **3 passed**.

**Ordre de merge recommandé : #72 d'abord**, puis 66 → 67 → 68 → 69 → 70 → 71.
GitHub recible automatiquement la PR suivante à chaque merge.

`test_universe_endpoints.py` est exclu des comptes du Bloc C parce que le
garde-fou vit sur #72, branchée sur `main` : tant que #72 n'est pas mergée, les
branches du Bloc C portent encore les 52 erreurs contre la prod. Une fois #72
mergée dans `main` puis #66 mergée, elles disparaissent partout.

**#71 est inchangée**, comme décidé : `cash_eur` reste `null`, aucun type
`WITHDRAWAL` ni `CURRENCY_CONVERSION` créé. Elle a seulement reçu la
propagation des correctifs amont.

---

## 4. CE QUI RESTE À TRANCHER

1. **D6 / `ISWD.L`** — §1.2. Je n'ai rien changé. Trois options chiffrées.
2. **`fx_as_of` par point sur `/portfolio/history`** — §1.1. Trois lignes,
   la donnée est déjà calculée puis jetée. Pas fait, hors périmètre.
3. **Alias `days`** — §2.3. Déconseillé, mais c'est une ligne.

---

## 5. SECONDE PASSE DE CORRECTIFS

### 5.1 Ce rapport est commité — branche de #72

Il vivait à la racine, non suivi. **Un rapport non commité n'existe pas** : il
disparaît au prochain `git clean`, ne suit aucune revue, et n'est pas là quand
quelqu'un rouvre la question dans six mois. Il rejoint `docs/phase0/`, où le
`README.md` du dossier pose la règle : « toute Phase 0 future vit ici, jamais à
la racine ».

Il est posé sur la branche de **#72** et non sur une branche du Bloc C, pour
deux raisons : #72 est basée sur `main` et se merge en premier, donc le rapport
arrive avant les chantiers qu'il arbitre ; et les six PR chaînées portent déjà
leurs mesures dans `phase0_portefeuille.md` §21, qui est leur place naturelle —
un rapport d'arbitrage n'est pas une mesure.

**Conséquence de ce choix, à savoir :** les §5.2 et §5.3 ci-dessous décrivent
des commits poussés sur les branches de **#70** et **#69**, qui ne portent pas
ce fichier. Ils sont donc écrits ici après coup, dans un commit de
documentation distinct sur la branche de #72. C'est un commit de plus que les
trois annoncés, et il est assumé : l'alternative aurait été d'écrire le rapport
avant de faire le travail.

### 5.2 Branche de #70 — la ligne de cotation du benchmark, contre la source

`app/config_portfolio.py` déclare `{"symbol": "ISDW.L", "currency": "USD"}`.
**Cette devise n'est pas une préférence : c'est le diviseur de chaque flux
rejoué.** Si iShares recotait la ligne, ou si yfinance rattachait le symbole à
une autre ligne du même fonds, la simulation **continuerait de tourner** et
rendrait un benchmark faux d'un facteur ~100 sans rien signaler — le taux servi
resterait un pourcentage d'allure normale.

Ce n'est pas une inquiétude théorique. Mesuré le 2026-08-22 contre la source
réelle :

```
ISDW.L   currency: USD   exchange: LSE   quoteType: ETF
         shortName: ISHARES II PLC ISHRS MSCI WRLD ...
ISWD.L   currency: GBp   exchange: LSE   quoteType: ETF
         shortName: ISHARES II PLC ISHRS MSCI WRLD ...
SPUS     currency: USD   exchange: PCX   quoteType: ETF
```

**Même fonds, même nom, même place, deux devises** — et les deux symboles
diffèrent d'une transposition de lettres. C'est exactement le piège du §3.4, et
c'est aussi ce qui rendait l'amendement de D6 nécessaire.

**Ce que le test compare, et ce qu'il refuse de comparer.** Il lit
`info["currency"]` chez la source et le confronte à
`PORTFOLIO_BENCHMARK["currency"]` — **jamais à une constante `"USD"` écrite
dans le test**. Un test qui réaffirmerait `"USD"` des deux côtés ne détecterait
rien : c'est le rapprochement source ↔ configuration qui porte l'information.

Trois tests, `tests/test_portfolio_benchmark_network.py`, module `network`
selon la convention du dépôt (fichier `*_network.py`, `pytestmark` au niveau
module, déselectionné par `-m "not network"`). Aucun mock : ces tests ne
vérifient pas un calcul, ils vérifient une **hypothèse sur le monde
extérieur**.

1. La devise servie par la source **égale celle déclarée**, et la déclarée est
   dans `BENCHMARK_SUPPORTED_CURRENCIES` — une config cohérente avec la source
   mais inconvertible serait un second défaut.
2. La ligne en pence **diffère toujours** de la ligne retenue. Le test assert
   la DIFFÉRENCE, pas `"GBp"` : le jour où iShares les alignerait, le piège
   disparaîtrait et ce test tomberait — ce qui est l'information utile, pas une
   régression.
3. Le simulateur **refuse** la devise que la source annonce pour la ligne en
   pence. Sans ce chaînon on aurait d'un côté une mesure, de l'autre une garde,
   et aucune preuve qu'elles parlent de la même chose.

`tests/test_portfolio_benchmark_network.py` : **3 passed** contre la source
réelle. Suite hors réseau sur la branche : **1 092 passed**.

### 5.3 Branche de #69 — la règle de change et son ancienneté, servies

« Data age always visible » est une règle du projet, et
`/portfolio/history` était le seul payload à ne pas l'honorer. `/summary` porte
`fx_as_of` ; `/risk` porte un `fx_as_of` borné par sa séance de référence
(PR #40). **La courbe, elle, a un taux PAR POINT** : il n'y a pas un instant
unique à nommer. Ce qui en tient lieu est le **pire écart**.

Trois champs à la RACINE du payload, présents dans **tous** les cas, y compris
sur une courbe vide :

```
fx_source              "yfinance"
fx_rule                "backward_lookup"
fx_max_staleness_days  0
```

Un champ qui apparaît et disparaît force le consommateur à tester sa présence
avant sa valeur, et c'est précisément là que naissent les `?? 0` que ce
chantier passe son temps à retirer.

**La règle était déjà appliquée ; ce qui manquait était de pouvoir la
vérifier.** `_carry` ne regarde que le passé — c'est l'invariant de la PR #40,
« un payload ne peut pas dater sa conversion après sa propre séance de
référence », et la recherche est unidirectionnelle parce qu'un taux postérieur
au point **n'a pas pu** le convertir : « le plus proche dans les deux sens » ne
serait pas imprécis, il serait faux.

**La mesure : 0.** La série `EURUSD=X` couvre chacune des 123 séances de la
fenêtre, jours fériés d'une place inclus quand l'autre cote encore. Aucun point
n'est donc converti par un taux plus vieux que lui.

**`0` n'est pas `null`, et la distinction porte quelque chose :** `0` dit
« un taux a servi, et il était du jour même » ; `null` dit « aucun taux n'a
servi ». Un portefeuille intégralement en euros rend `null` — `0` y affirmerait
la fraîcheur d'un change qui n'a jamais eu lieu.

Cinq tests, aucun mock. Les deux qui portent :

- **Trou de trois jours calendaires** dans la série de change autour d'une
  séance valorisée (17, 18 et 19 juin retirés ; le point du 19 retombe sur le
  taux du 16) : le champ passe de **0 à 3**, et la courbe garde ses 123 points.
  Sans ce test, `0` serait indiscernable d'une constante.
- **Un taux qui n'existe qu'APRÈS le flux.** Une recherche bidirectionnelle
  l'attraperait et valoriserait la ligne ; la recherche arrière ne trouve rien,
  la ligne USD sort dans `unpriced_lines`, et l'ancienneté reste `null`. C'est
  la démonstration directe de l'invariant #40.

La description de l'outil MCP porte la même garantie, **y compris que `0` et
`null` ne disent pas la même chose** — les descriptions d'outils sont des
garanties dans ce dépôt, pas de la documentation.

`tests/test_portfolio_history.py` : **24 passed**. Suite hors réseau sur la
branche : **1 070 passed**.

---

## 6. CONSTAT — `net_cash_flow` n'est ni obligatoire ni calculé

**Rien n'a été modifié.** Ce constat répond à la question posée et s'arrête là.

`app/routes/portfolio.py:116` :

```python
# Seul champ dont le signe est libre : négatif à l'achat, positif à la
# vente et au dividende. Le contraindre reviendrait à dupliquer le sens.
net_cash_flow: float | None = None
```

**Optionnel, et jamais calculé.** Le validateur de modèle ne l'exige que dans
deux cas, tous deux hors `BUY`/`SELL` :

- `DEPOSIT` — lignes **204-213** : exigé, et strictement positif (« un retrait
  n'est pas un versement négatif »).
- `DIVIDEND` — ligne **235** : exigé, ou bien `dividend_amount`.

Pour `BUY` et `SELL`, le validateur n'exige que `quantity` et `unit_price`
(lignes 227-234). `_resolved_fields` écrit ensuite la colonne **telle quelle**
(ligne 342) : aucune reconstruction à l'écriture.

**Ce que ça explique.** Les quatre transactions à `net_cash_flow: null` — #16
(TMDX), #18 (VOXR), #21 et #22 (les deux ventes VOXR) — ont toutes été
**créées le 2026-08-22**, par l'écran de saisie. Les quinze lignes issues de
l'import Excel (créées le 2026-05-28) portent toutes la colonne. Ce n'est donc
pas un défaut de saisie ponctuel : c'est un chemin d'écriture qui ne remplit
pas un champ que l'autre remplissait.

**Conséquence, déjà couverte.** C'est pour cette raison que le XIRR
reconstruit chaque montant depuis `quantity × unit_price ± frais` au lieu de
lire la colonne, et que `xirr_amounts_without_net_cash_flow` sert le compte —
**4**. Lire la colonne ferait disparaître quatre flux du calcul, dont l'achat
de la plus grosse ligne du portefeuille, et le taux resterait un nombre
d'apparence normale.

**Ce qui reste ouvert, et que je ne tranche pas :** faut-il que
`_resolved_fields` calcule `net_cash_flow` pour `BUY`/`SELL` quand il est
absent ? Deux lectures s'opposent — une colonne dérivable ne devrait pas être
stockée (elle peut diverger de ses composantes), ou une colonne présente sur
15 lignes sur 26 est pire qu'une colonne absente partout. Le calcul ne dépend
plus de cette réponse ; la cohérence de la table, si.

---

## 7. MERGES

Journal des vérifications de production, un bloc par merge. Chaque bloc porte
les **valeurs réellement lues**, jamais « conforme ».

### 7.0 Procédure — à lire AVANT de merger quoi que ce soit

**Le merge est lancé par Daoudi, jamais par l'agent.** Et sur une chaîne de PR,
la commande n'est pas indifférente :

```bash
gh pr merge <n> --squash          # SANS --delete-branch
```

**`--delete-branch` ferme automatiquement la PR suivante de la chaîne.**
Supprimer la branche qui sert de base à la PR N+1 la clôt côté GitHub, en
silence : rien dans la sortie de `gh pr merge` ne l'annonce, et la PR fermée
garde ses commits — l'erreur ne se voit qu'en listant les PR ouvertes. C'est
exactement ce qui est arrivé à la **PR #35 le 20/08/2026**.

Les branches `feat/portfolio-fees-currency-concentration` →
`feat/portfolio-benchmark` (#66 à #70) et
`fix/universe-tests-refuse-prod-database` sont donc **conservées jusqu'au merge
vérifié de #71**.

**Contrôle après CHAQUE merge de la chaîne**, pas seulement après le premier :

```bash
gh pr list --state open --json number,headRefName,baseRefName
```

La PR suivante doit être **ouverte** et **reciblée sur `main`**. Fermée, ou
sans base : **STOP, rapport, ne rien rouvrir** — rouvrir masquerait la cause.

Ordre de merge : **#72**, puis 66 → 67 → 68 → 69 → 70 → 71.

#### Le reciblage n'est PAS automatique, et le squash crée un conflit

Deux conséquences apprises au merge de #66, toutes deux structurelles.

**1. GitHub ne recible une PR que si sa base est SUPPRIMÉE.** Comme on ne
supprime pas, `#67` est restée basée sur `feat/portfolio-fees-currency-concentration`
après le merge de #66 — ouverte, `MERGEABLE`, `CLEAN`, **et pointée vers la
mauvaise cible**. La merger en l'état l'aurait squashée dans la branche de #66,
qui existe toujours à `fbb1690` : `main` n'aurait rien gagné et la PR se serait
fermée. C'est le miroir exact du piège #35 — une corne ferme la PR suivante,
l'autre la merge dans un cul-de-sac.

**2. Le squash rend la PR suivante `CONFLICTING`.** Le squash de #66 crée sur
`main` un commit **neuf** ; la base de fusion entre `main` et la branche
suivante remonte donc à avant les deux. Git voit le même contenu ajouté **des
deux côtés** sans pouvoir savoir que c'est le même. Mesuré sur #67 : **6 blocs
de conflit sur 4 fichiers**, alors que `main` et la branche de #66 sont
**identiques octet pour octet** sur ces quatre fichiers.

#### Protocole, après CHAQUE merge de la chaîne

```bash
N=<PR suivante>;  B=<sa branche>
# 1. recibler  (sinon la PR merge dans un cul-de-sac)
gh -R daoudisamy3-droid/finterminal-back pr edit $N --base main
# 2. rapatrier main dans la branche  (jamais de rebase, jamais de force-push)
git checkout $B && git merge origin/main --no-commit --no-ff
# 3. résoudre CÔTÉ BRANCHE : elle contient déjà le contenu de la PR mergée,
#    plus le sien. Vérifier d'abord que main n'apporte rien de plus sur ces
#    fichiers — `git diff origin/main:<f> <branche-precedente>:<f>` doit être VIDE.
git checkout --ours -- <fichiers en conflit> && git add <fichiers>
# 4. prouver qu'on n'a rien perdu : suite complète, compte attendu = compte
#    d'avant + les tests apportés par la PR mergée
python -m pytest -m "not network" -q
# 5. pousser, puis exiger main / MERGEABLE / CLEAN avant de merger
git commit && git push origin $B
gh -R daoudisamy3-droid/finterminal-back pr view $N --json baseRefName,mergeable,mergeStateStatus
```

**L'étape 3 n'est sûre que parce que l'étape « vérifier » la précède.**
« Prendre le côté branche » est juste **tant que `main` n'apporte rien de plus
que ce que la branche a déjà** sur les fichiers en conflit — ce qu'un squash
garantit, et qu'un merge classique ne garantirait pas.

### 7.1 #72 — ARRÊT : la PR n'est pas mergée

La vérification a été demandée « après merge de #72 ». **#72 est toujours
ouverte.** Trois sources indépendantes, le 2026-08-22 à 21:36 UTC :

```
gh pr view 72 --json state,mergedAt,mergeCommit
  -> state=OPEN  mergedAt=null  commit=none

gh api repos/daoudisamy3-droid/finterminal-back/branches/main
  -> 6d3daad1  feat(portfolio): a cash deposit is representable, ... (#65)

git show origin/main:tests/test_universe_endpoints.py | grep -c TEST_DATABASE_URL
  -> 0
git ls-tree -r origin/main --name-only | grep -c bloc_c_corrections
  -> 0
```

`origin/main` est au même commit qu'avant l'ouverture des sept PR. Ni le
garde-fou, ni ce rapport n'y sont.

**L'étape 2 n'est donc pas engagée, et rien n'a été dit à Daoudi sur #66.**
Enchaîner aurait produit un vert qui ne prouve rien : une prod qui répond 200
répond 200 avec ou sans #72.

#### Ce qui a quand même été vérifié, et qui ne dépend pas du merge

**(a) La production est vivante.** Ce constat vaut liveness, **pas** validation
de #72.

```
GET /health           HTTP 200  0,098 s   {"status":"healthy"}
GET /api/v1/health    HTTP 200  0,227 s
  access_control : configured=true, request_authenticated=false
  sources        : fmp, yfinance, finnhub, fred, twelvedata, ecb — toutes configurées
  cache          : redis_connected=true
  db             : postgres_connected=true
  timestamp      : 2026-08-22T21:36:20.798476+00:00
```

**#72 est de toute façon INVÉRIFIABLE en production, par construction.** Elle
ne touche que `tests/` et `README.md` : aucun octet de son diff n'atteint
l'image servie. Chercher une trace de #72 dans un payload serait chercher ce
qui ne peut pas s'y trouver. Sa vérification est locale, et c'est le (c).

**Empreinte du build servi**, faute de champ de version applicatif :
`portfolio_summary.shape_version` vaut **`v4`** — donc la prod est également
antérieure à #66, qui la porterait à `v5`. Cohérent avec un `main` intact.

**(b) Intégrité des transactions — CONFORME, 26/26.**

```
lignes          : 26
ids présents    : 1..16, 18..27      (17 absent)
dernière ligne  : #27, 2026-08-05, DEPOSIT 40,00 USD

RIO    0,265625   + 0,27606007                = 0,54168507   attendu 0,54168507
AIXA   0,52875082 + 0,33516315 + 0,13744654   = 1,00136051   attendu 1,00136051
EOG    0,19409938 + 0,18491768                = 0,37901706   attendu 0,37901706
TMDX   0,9975679                              = 0,9975679    attendu 0,9975679
```

Recoupé sur `portfolio_summary.open_positions[].quantity` : les quatre valeurs
sont identiques au chiffre près. Aucune divergence.

**(c) Le garde-fou, localement, sur la branche de #72.** Trois chemins exercés.

**Sans `TEST_DATABASE_URL`** — ligne de refus exacte, telle que `pytest -rs`
la rend :

```
SKIPPED [1] tests\test_universe_endpoints.py:313: DATABASE_URL pointe
switchyard.proxy.rlwy.net, hors machine locale. Ce module exécute CREATE SCHEMA
puis DROP SCHEMA universe_test CASCADE et refuse de le faire ailleurs que sur
une base jetable — poser TEST_DATABASE_URL.
```

52 tests skippés, 3 tests de garde exécutés. Le message nomme l'hôte refusé,
le DDL en cause et la variable à poser — et **pas l'URL**, qui porte le mot de
passe.

**Avec `TEST_DATABASE_URL` pointant la production** — la garde ne skippe pas,
elle lève :

```
E  RuntimeError: TEST_DATABASE_URL désigne un hôte de PRODUCTION
   (switchyard.proxy.rlwy.net). Ce module exécute CREATE SCHEMA puis
   DROP SCHEMA universe_test CASCADE : il lui faut une base jetable.
   Poser TEST_DATABASE_URL sur un Postgres local.
```

C'est le comportement voulu : une variable remplie à la main est une intention,
et l'intention la plus fréquente y est un copier-coller.

**Avec `TEST_DATABASE_URL` pointant `localhost:5433`** — la porte s'ouvre :
plus aucun skip, les 52 tests s'exécutent et échouent sur la connexion.

```
E  ConnectionRefusedError: [WinError 1225] Le système distant a refusé la
   connexion réseau
3 passed, 52 errors
```

**Ce que ça prouve, et ce que ça ne prouve pas.** Ça prouve que la liste
blanche accepte `localhost` et que la garde est bien la variable, pas un skip
écrit en dur. **Ça ne prouve PAS que la suite est verte avec une base de
test** : ce poste n'a **ni Docker, ni Podman, ni Postgres, ni `psql`**
(`where.exe docker.exe / podman.exe / postgres.exe / psql.exe` → introuvables ;
aucun service `*postgres*`). La moitié « suite verte, compte des tests » du (c)
est donc **non exécutée**, et je ne l'invente pas.

Ce qu'il faudrait pour la produire : un Postgres jetable, par exemple
`docker run --rm -d -p 5433:5432 -e POSTGRES_PASSWORD=test postgres:16`, puis
la commande du README. À faire sur un poste qui a Docker, ou en CI.

#### Second constat, 21:57 UTC — toujours pas mergée

La reprise d'étape 1 a été demandée une seconde fois, « #72 est mergée par
Daoudi ». Les quatre mêmes contrôles rendent les mêmes réponses :

```
gh pr view 72        -> state=OPEN  mergedAt=null  commit=none
gh api branches/main -> 6d3daad1  ... (#65)
git show origin/main:tests/test_universe_endpoints.py | grep -c TEST_DATABASE_URL
                     -> 0
git ls-tree -r origin/main | grep -c bloc_c_corrections
                     -> 0
```

`git fetch --all --prune` passé avant, donc ce n'est pas une vue locale
périmée ; et `gh api` interroge l'API en direct.

**Rien ne bloque le merge — il n'a simplement pas été lancé.** Le diagnostic
complet de la PR l'établit :

```
state=OPEN   isDraft=false   reviewDecision=""
mergeable=MERGEABLE          mergeStateStatus=CLEAN
base=main    head=fix/universe-tests-refuse-prod-database
updatedAt=2026-08-22T21:39:53Z
```

`CLEAN` signifie qu'aucun conflit, aucune vérification requise, aucune revue en
attente ne s'y oppose : `gh pr merge 72 --squash` aboutirait immédiatement.
Et `updatedAt` correspond au **dernier commit poussé par l'agent** (`6c03a68`,
l'ouverture de ce journal), pas à une opération de merge.

Les sept PR sont toujours ouvertes et la chaîne est intacte :

```
#66  feat/portfolio-fees-currency-concentration -> main   MERGEABLE
#67  feat/portfolio-xirr                        -> #66
#68  feat/portfolio-dividends                   -> #67
#69  feat/portfolio-history                     -> #68
#70  feat/portfolio-benchmark                   -> #69
#71  feat/portfolio-cash                        -> #70
#72  fix/universe-tests-refuse-prod-database     -> main   MERGEABLE
```

*(Les `mergeable=UNKNOWN` sur #67 à #71 sont normaux : GitHub ne calcule l'état
d'une PR que lorsque sa base est stable — il se résoudra à chaque reciblage.)*

**Production, relevé à 21:56:58 UTC** — liveness seule, encore une fois :

```
GET /health        HTTP 200  0,078 s   {"status":"healthy"}
GET /api/v1/health HTTP 200            db.postgres_connected=true
                                       cache.redis_connected=true
                                       timestamp 2026-08-22T21:56:58.127729+00:00
```

**L'étape 1 (b) n'est pas rejouée, et c'est délibéré.** Elle a été vérifiée
conforme à 21:36 UTC dans cette même session — 26 lignes, ids 1..16 et 18..27,
`#27` du 2026-08-05, quatre quantités exactes. Depuis, aucun déploiement n'a eu
lieu et aucune écriture n'a été faite. La rejouer produirait le même relevé
sans rien valider de plus ; elle sera rejouée **comme porte d'entrée** de
l'étape 2, une fois un merge réellement constaté.

### 7.2 #72 — mergée et vérifiée

```
#72  state=MERGED   mergedAt=2026-08-22T22:35:45Z   mergeCommit=322cad9d
main 6d3daad1 -> 322cad9d  "fix(tests): refuser de tourner contre la base de production (#72)"
contenu de main : TEST_DATABASE_URL x6, docs/phase0/bloc_c_corrections.md présent
branche fix/universe-tests-refuse-prod-database : CONSERVÉE
```

**Prod, liveness.** `/health` **200** en 0,087 / 0,063 / 0,187 s,
`{"status":"healthy"}` ; `/api/v1/health` **200**, `postgres_connected=true`,
`redis_connected=true`, ts `2026-08-22T22:36:47Z`.

**Railway : indéterminable de l'extérieur pour cette PR, et ce n'est pas une
approximation.** L'API n'expose aucun champ de version — les clés de
`/api/v1/health` sont `access_control, cache, db, sources, status, timestamp`.
Le push sur `main` date de `22:35:44Z`, les appels de `22:36:47Z` : un 200 ne
distingue pas l'ancien conteneur du nouveau. Le SHA déployé se lit dans le
dashboard Railway. **Et #72 ne change aucun octet de l'image** — son diff est
`tests/` + `README.md` : elle est **invérifiable en production par
construction**, sa vérification est locale.

**Intégrité (b), conforme.** 26 lignes, ids **1..16 et 18..27** (17 absent),
dernière **#27 du 2026-08-05** (DEPOSIT 40,00 USD). RIO `0.54168507` · AIXA
`1.00136051` · EOG `0.37901706` · TMDX `0.9975679`.

**Le garde-fou (c), sur `main` mergée.** Suite complète, **plus rien d'exclu** :
**984 passed, 53 skipped, 0 erreur** — contre 981 passed + 52 erreurs contre la
production avant #72. Ligne de refus exacte :

```
SKIPPED [1] tests\test_universe_endpoints.py:313: DATABASE_URL pointe
switchyard.proxy.rlwy.net, hors machine locale. Ce module exécute CREATE SCHEMA
puis DROP SCHEMA universe_test CASCADE et refuse de le faire ailleurs que sur
une base jetable — poser TEST_DATABASE_URL.
```

**La moitié « suite verte avec `TEST_DATABASE_URL` » reste NON EXÉCUTÉE**, et
elle n'est pas inventée. Ce poste n'a aucun Postgres mobilisable, vérifié :
`pip install pgserver` → *No matching distribution* (pas de roue Windows) ; WSL
non installé ; ni Docker, ni Podman, ni `postgres.exe`, ni `psql.exe`. La seule
route restante est `winget install PostgreSQL.PostgreSQL.16`, une installation
système que l'agent ne lance pas de lui-même. À produire sur un poste qui a
Docker, ou en CI.

### 7.3 #66 — mergée, déployée et vérifiée

```
#66  state=MERGED   mergedAt=2026-08-22T22:53:57Z   mergeCommit=3ded4764
main 322cad9d -> 3ded4764  "feat(portfolio): fees, currency exposure and concentration (#66)"
7 branches conservées, chaîne intacte
```

**Railway a déployé, et cette fois ça se PROUVE** : `shape_version` passe de
`v4` à **`v5`**. C'est le seul détecteur de déploiement dont on dispose de
l'extérieur, et il ne vaut que pour les PR qui changent la forme d'un payload.

Valeurs réellement servies par `portfolio_summary` :

```
shape_version                      "v5"
totals.fees_eur                    11.989266922825076      -> 11,99
totals.fees_by_currency            {"USD": 10.430000000000001, "EUR": 3}
totals.gross_invested_eur          327.93805243152605
totals.fees_pct_of_gross_invested  0.036559547859510606    -> 3,656 %
totals.fees_pct_of_total_pnl       0.3720818727885083      -> 37,2 %
totals.orders / orders_with_fees   17 / 12
totals.fees_worst_order            transaction_id=22, VOXR, 2026-08-06, SELL,
                                   gross_native=0.03003, fees_native=1.15,
                                   ratio=38.29503829503829 -> 3 829,50 %
currency_exposure.EUR.pct          0.17375393728090008     -> 17,375 %
currency_exposure.USD.pct          0.8262460627191         -> 82,625 %
currency_exposure.unpriced_lines   0
concentration.lines                4
concentration.hhi                  0.2719545237794008
concentration.equal_weight_hhi     0.25
concentration.effective_lines      3.6770853674460735      -> 3,68
concentration.max_weight           0.3726982503122689      -> 37,3 % (TMDX)
```

**L'invariant qui ne dépend d'aucune valeur attendue**, recalculé sur les poids
servis en production :

```
Σ weight    = 1.0                    (exactement)
Σ weight²   = 0.2719545237794008
hhi servi   = 0.2719545237794008     écart 0.0
1/hhi       = 3.6770853674460735  ==  effective_lines, au dernier chiffre
```

Poids par ligne et concentration lisent donc bien le **même dénominateur**.
C'était le contrôle annoncé dans la PR : un HHI est un carré, il masquerait un
écart de dénominateur au lieu de l'amplifier.

**Par ligne**, la friction que le bloc rend visible :

```
AIXA  fees_native 3.00 EUR  gross 31.4899992213  fees_pct_of_gross 0.09526834151112917
TMDX  fees_native 1.15 USD  gross 73.830000279   fees_pct_of_gross 0.015576323928676762
```

**9,53 % contre 1,56 %** — six fois plus de friction sur la ligne achetée en
petits montants, servi en production.

**Lignes clôturées** : elles portent bien leurs frais — CRWD 1,17 $, NVO 3,48 $,
VOXR 2,30 $, soit `fees_eur` 1,0055 + 3,0030 + 1,9901 = **6,00 €** sur 11,99 €.
La moitié du coût de friction vient de positions fermées.

**Intégrité (f), conforme** : 26 lignes, ids et quantités inchangés.

### 7.4 #67 — reciblée et remise à niveau, PAS mergée

`gh pr edit 67 --base main` a bien reciblé, et a révélé le conflit décrit au
§7.0. Résolution appliquée sur la branche, **sans rebase et sans force-push** :

```
git merge origin/main --no-commit --no-ff
  -> 6 blocs, 4 fichiers en conflit
git checkout --ours -- (les 4)          # la branche = contenu #66 + XIRR
conflits restants : 0     marqueurs résiduels dans l'arbre : 0
```

**Preuve qu'aucun contenu de #66 n'a été perdu**, `git diff origin/main` sur les
quatre fichiers :

```
 app/services/portfolio_engine.py   | 69 ++++++++++++++++++++++++++++++
 app/services/portfolio_service.py  | 88 ++++++++++++++++++++++++++++++++++++--
 docs/phase0/phase0_portefeuille.md | 66 ++++++++++++++++++++++++++++
 tests/test_portfolio_fees.py       |  5 ++-
 4 files changed, 223 insertions(+), 5 deletions(-)
```

**Les 5 lignes retirées ne sont pas des pertes, ce sont 5 MODIFICATIONS**, et
chacune est appariée à son remplacement dans la même section de diff :

| retiré | remplacé par |
|---|---|
| `from datetime import datetime, timezone` | `from datetime import date, datetime, timezone` |
| `SUMMARY_SHAPE_VERSION = "v5"` | commentaire v6 + `"v6"` |
| `async def get_portfolio_summary(self, db)` | signature avec `valuation_date` |
| `"""Construit le résumé complet…"""` | docstring étendu |
| `assert …["shape_version"] == "v5"` | commentaire + `== "v6"` |

Aucune ligne de #66 ne disparaît : un bump de constante s'écrit forcément
`-`/`+` dans un diff, et c'est précisément l'objet de la PR.

**Suite complète locale : 1 028 passed, 53 skipped, 0 erreur.** Le compte
attendu était **1 025 + 3** — 1 025 étant le compte de la branche avant merge
(mesuré en excluant `test_universe_endpoints.py`, qui n'avait pas encore la
garde), et 3 les tests de garde apportés par #72. **Aucun test perdu.**

Le compte d'avant merge n'a **pas** été rejoué, et c'est délibéré : sans la
garde de #72, la branche exécutait `CREATE SCHEMA` puis `DROP SCHEMA … CASCADE`
sur la base de production. Rejouer un référentiel ne vaut pas de le payer.

### 7.5 #67 — mergée, déployée, vérifiée, et deux dettes ouvertes

```
#67  state=MERGED   mergedAt=2026-08-22T23:21:16Z   mergeCommit=38362550
main 3ded4764 -> 38362550  "feat(portfolio): XIRR (#67)"
app/services/xirr.py présent dans main ; 7 branches conservées
```

**Déploiement prouvé** : `shape_version` passe **v5 → `"v6"`**. C'est le seul
détecteur dont on dispose de l'extérieur, et il ne vaut que pour les PR qui
changent la forme d'un payload.

Valeurs réellement servies par `portfolio_summary` :

```
xirr                                0.47255282885086747   -> 47,2553 %
xirr_window_days                    172
xirr_first_cash_flow                "2026-03-03"
xirr_cash_flows                     22
xirr_valuation_date                 "2026-08-22"
xirr_day_count                      "ACT/365F"
xirr_annualized                     true
xirr_horizon_warning                true
xirr_horizon_warning_below_days     365
xirr_amounts_reconstructed          21
xirr_amounts_without_net_cash_flow  4
xirr_unavailable_reason             null
```

#### L'écart avec les 47,70 % de la PR : −0,4480 pt, et il est ENTIÈREMENT daté

```
mêmes flux, mêmes prix, valorisation au 2026-08-21 : 47,7033 %
servi en production,     valorisation au 2026-08-22 : 47,2553 %
écart                                               : -0,4480 pt
valeur terminale, des deux côtés    : 217.21106417798978   (identique)
fenêtre                             : 171 -> 172 jours
```

Un jour de fenêtre en plus, **valeur terminale inchangée** — le marché était
fermé et les prix servis restent les clôtures du 21/08. L'annualisation étale
le même gain sur un jour de plus. Rien d'autre n'a bougé, et c'était le seul
écart attendu.

#### Invariant, recalculé HORS CODE

Flux retapés depuis la sortie brute de `portfolio_transactions`, formule
réécrite, **aucun import de `app/`** :

```
VAN au taux servi   : 1.920686e-14 EUR
échelle des flux    : 701,09 EUR
VAN / échelle       : 2.740e-17        (seuil demandé : 1e-6)   -> OK
taux rebissecté ici : 0.4725528288508679
écart avec le servi : 4.441e-16
flux retenus        : 21 (+ valorisation = 22), 5 DEPOSIT exclus
montants sans net_cash_flow : 4
```

Quantités ouvertes recalculées depuis les mêmes transactions : RIO
`0.54168507` · AIXA `1.00136051` · EOG `0.37901706` · TMDX `0.99756790`.

#### DEUX DETTES — à traiter dans une PR HORS CHAÎNE, après #71

**Ne pas les corriger dans la chaîne.** Elles touchent `/summary`, donc les
porter dans #68..#71 rouvrirait la question du bump de forme à chaque maillon
et mélangerait un correctif avec des chantiers déjà arbitrés.

**Dette 1 — supprimer `xirr_amounts_reconstructed`.** Il vaut **21**, c'est-à-dire
le nombre d'ordres et de dividendes du portefeuille : le même nombre que
`xirr_cash_flows - 1`. **Il ne porte aucune information** — la politique
« reconstruire tous les montants » est absolue, donc le compteur qui la mesure
est constant par construction. Pire, son nom se lit spontanément comme « ceux
qu'il a fallu rebâtir faute de colonne », ce qui est l'autre champ. Garder
**`xirr_amounts_without_net_cash_flow`** (= **4**), seul à dire quelque chose :
que la politique est NÉCESSAIRE.

**Dette 2 — PRIORITÉ 1, à corriger AVANT la PR 19 front.**
`xirr_valuation_date` doit être la date des PRIX SERVIS. Elle vaut
`"2026-08-22"`, la date calendaire de l'appel, alors que la valeur terminale
qu'elle date est faite de clôtures du **2026-08-21** (`price_priced_at`
`2026-08-21T20:00:02Z` sur RIO, EOG, TMDX ; `15:35:43Z` sur AIXA). Le payload
affirme donc avoir observé au 22 une valeur observée au 21.

**Ce n'est pas cosmétique : c'est exactement les −0,4480 pt ci-dessus.** Le taux
est calculé sur 172 jours alors que la donnée en couvre 171. C'est la doctrine
`as_of` déjà appliquée par `/portfolio/risk` (dernière séance close, horloge New
York) et par le `fx_as_of` borné de la PR #40 — **un payload ne peut pas dater
sa mesure après la séance qui l'a produite**.

Correctif attendu : `valuation_date` prise sur la dernière séance close plutôt
que sur `datetime.now(timezone.utc).date()`, ou à défaut sur le plus récent
`price_priced_at` des lignes valorisées. Conséquence à assumer : le XIRR cesse
de bouger entre deux appels d'une même journée — ce qui est le but.

**Ce qui l'a promue en priorité 1 : le taux dérive de lui-même, et ça se
mesure.** Trois relevés de la même production, sur des prix qui n'ont PAS bougé
d'un centime — `price_priced_at` reste `2026-08-21T20:00:02Z` sur les trois :

```
2026-08-22 23:23 UTC   xirr 0.47255282885086747   window 172   valuation_date 2026-08-22
2026-08-23 00:06 UTC   xirr 0.4681546284117072    window 173   valuation_date 2026-08-23
2026-08-23 00:12 UTC   xirr 0.4681546284117072    window 173   valuation_date 2026-08-23
```

**−0,88 point en deux passages de minuit**, sans qu'aucun marché n'ouvre et
sans qu'aucune transaction ne soit saisie. Le taux perd ~0,44 pt par nuit tant
que la place est fermée : c'est un chiffre qui bouge pour une raison qui n'est
pas financière.

**D'où l'urgence : la PR 19 front veut faire du delta annualisé le KPI du
hero.** Un KPI qui glisse chaque nuit sur une donnée figée est pire qu'absent —
il apprend au lecteur à ne pas le croire. **Cette dette se corrige avant la
PR 19**, pas après.

### 7.6 #68 — remise à niveau selon le protocole §7.0, PAS mergée

**Preuve préalable, exigée avant toute résolution :** `tree(origin/main)` et
`tree(feat/portfolio-xirr)` sont **le même objet** — `8b9f6636…`, **0 fichier
différent**. `main` n'apporte donc rien que la branche de #67 n'ait déjà, et
« prendre le côté branche » est démontrablement sûr avant même de savoir quels
fichiers entrent en conflit.

```
git merge origin/main --no-commit --no-ff
  -> 4 fichiers en conflit
     app/services/portfolio_service.py    main == branche #67 : IDENTIQUE
     docs/phase0/phase0_portefeuille.md   main == branche #67 : IDENTIQUE
     tests/test_portfolio_fees.py         main == branche #67 : IDENTIQUE
     tests/test_portfolio_xirr.py         main == branche #67 : IDENTIQUE
git checkout --ours -- (les 4)
conflits restants : 0     marqueurs résiduels : 0
```

**Diffstat vs `origin/main` après résolution :**

```
 app/services/portfolio_service.py  | 209 +++++++++++++++++++++++++++++++++++--
 docs/phase0/phase0_portefeuille.md |  80 ++++++++++++++
 tests/test_portfolio_fees.py       |  30 +++++-
 tests/test_portfolio_xirr.py       |  32 +++++-
 4 files changed, 341 insertions(+), 10 deletions(-)
```

**Les 10 retraits sont 10 remplacements appariés**, aucun contenu de #67 perdu :

| fichier | retiré | remplacé par |
|---|---|---|
| `portfolio_service.py` | `SUMMARY_SHAPE_VERSION = "v6"` | bloc de commentaire v7 + `"v7"` |
| `portfolio_service.py` | l'appel `load_split_map` seul (2 l.) | `asyncio.gather` splits + dividendes, versements écartés de la collecte |
| `portfolio_service.py` | `dividends_native = pos[...]` (ligne ouverte) | verdict du rapprochement + `dividends_status` |
| `portfolio_service.py` | `if capital_pnl_native is not None` | `... and dividends_native is not None` |
| `portfolio_service.py` | `if weighted_buy_fx is not None` | `... and dividends_native is not None` |
| `portfolio_service.py` | `dividends_native = pos[...]` (ligne fermée) | idem, côté clôturé |
| `test_portfolio_fees.py` | `assert ...["shape_version"] == "v6"` | commentaire + `== "v7"` |
| `test_portfolio_xirr.py` | `def test_the_shape_version_moved_to_v6()` (2 l.) | test renommé, `== "v7"` |

Les quatre derniers sont la conséquence directe du `null` sur
`dividends_native` : un terme qui peut manquer force ses consommateurs à le
tester. C'est le changement de contrat que la PR annonce.

**Suite complète : 1 049 passed, 53 skipped, 0 erreur.** Attendu **1 046 + 3** —
1 046 étant le compte de la branche avant merge, 3 les tests de garde apportés
par #72. **Aucun test perdu.**

### 7.7 #68 — mergée, déployée, vérifiée

```
#68  state=MERGED   mergedAt=2026-08-23T00:05:45Z   mergeCommit=c231d650
main 38362550 -> c231d650  "feat(portfolio): dividendes — rapprochement et null honnête (#68)"
app/services/dividend_reconciliation.py présent dans main ; 7 branches conservées
```

**Déploiement prouvé** : `shape_version` **v6 → `"v7"`**. Il a pris un peu plus
longtemps que les précédents — encore `v6` à 58 s après le merge, `v7` au relevé
suivant. Le polling du §7.0 sert exactement à ça : un `/health` à 200 ne dit
rien du build servi.

**Vue portefeuille du rapprochement, telle que servie :**

```
totals.dividends_reconciliation
  detachments 5 · matched 4 · missing 0 · pending 1
  lines_with_missing        []
  lines_unresolved          []
  missing_gross_by_currency {}
  pending_gross_by_currency {"USD": 1.1429554976999998}
  payment_window_days       60
  dividends_status_values   4 clés     detachment_status_values  3 clés
```

**Les quatre taux de retenue, servis en production**, tous conformes à la
mesure de la PR :

| ligne | `recorded_pct_of_gross` | | `payment_lag_days` |
|---|---|---|---|
| RIO | `0.9782306623436777` | 97,8 % | 41 |
| EOG | `0.8277344829704457` | 82,8 % | 30 |
| AIXA | `0.7323369815465693` | 73,2 % | 5 |
| VOXR | `0.7238968199748382` | 72,4 % | 15 |

Les décalages de paiement confirment en production ce que la PR mesurait : une
fenêtre de ±10 jours aurait déclaré **trois lignes sur quatre** manquantes.

**Le `pending` de RIO, le cas nommé en revue :**

```
ex_date 2026-08-14 · status "pending" · gross_due_native 1.1429554976999998
age_days 9 · recorded_native null · matched_transaction_id null
```

`age_days` vaut 9 et non les 7 des tests : le détachement a vieilli de deux
jours, il reste sous les 60. **La ligne RIO reste `recorded`** — un détachement
en attente ne fait pas basculer la ligne entière, et c'est ce que le test
verrouillait.

**Le `null` à quatre états, en conditions réelles.** TMDX, CRWD et NVO sortent
`none_detached` avec `dividends_native: 0` — un **fait mesuré** contre le
calendrier de l'émetteur, pas un défaut. **Aucune ligne** en
`unrecorded_detachment` ni en `unknown` : la saisie est complète et la source a
répondu.

**VOXR clôturée porte `quantity_held: 9.2094156`** au détachement du 30/06,
donc le renfort du 08/06 est bien compté : `gross_due_native` **0,138141234** et
non les 0,0791 du §6.2. La correction annoncée dans la PR tient en production.

### 7.8 #69 — remise à niveau selon le protocole §7.0, PAS mergée

**Précondition, établie avant toute résolution :** `tree(origin/main)` et
`tree(feat/portfolio-dividends)` sont **le même objet** — `622c25b2…`,
**0 fichier différent**.

```
git merge origin/main --no-commit --no-ff
  -> 2 fichiers en conflit
     app/services/portfolio_service.py    main == branche #68 : IDENTIQUE
     docs/phase0/phase0_portefeuille.md   main == branche #68 : IDENTIQUE
git checkout --ours -- (les 2)
conflits restants : 0     marqueurs résiduels : 0
```

**Diffstat vs `origin/main` après résolution — ZÉRO retrait cette fois :**

```
 app/services/portfolio_service.py  | 129 +++++++++++++++++++++++++++++++++++++
 docs/phase0/phase0_portefeuille.md |  86 +++++++++++++++++++++++++
 2 files changed, 215 insertions(+)
```

```
129   0   app/services/portfolio_service.py
 86   0   docs/phase0/phase0_portefeuille.md
```

**Aucun retrait à expliquer** : #69 n'écrase aucune ligne de #68. C'est
cohérent avec sa nature — la courbe de valeur **ajoute** une méthode et un
endpoint sans toucher au calcul du résumé, là où #67 (bump de version) et #68
(contrat `null` sur `dividends_native`) modifiaient des lignes existantes.

**Ce que #69 apporte au total, vu de `main` :**

```
 app/services/portfolio_history.py               | 375 ++++  (nouveau)
 app/services/portfolio_service.py               | 129 ++
 app/services/fx.py                              |  52 ++    (série de change quotidienne)
 app/services/yfinance_service.py                |  35 +-    (auto_adjust)
 app/routes/portfolio.py                         |  25 +     (GET /portfolio/history)
 app/mcp_tools_data.py                           |  35 +-    (outil portfolio_history)
 tests/test_portfolio_history.py                 | 656 ++++
 tests/fixtures/portfolio/closes_2026_08_21.json |   1 +
 tests/test_mcp_*.py, test_oauth_discovery_door  |  32 +-    (compteur 39 -> 40)
 docs/phase0/phase0_portefeuille.md              |  86 ++
 13 fichiers, 1 411 insertions, 15 suppressions
```

Le compteur d'outils MCP est bien à **40** (`assert len(names) == 40`), épinglé
à la main dans les trois fichiers de test — la règle du dépôt, qui interdit de
générer les outils depuis l'OpenAPI.

**Suite complète : 1 073 passed, 53 skipped, 0 erreur.** Attendu **1 070 + 3** —
1 070 étant le compte de la branche avant merge, 3 les tests de garde apportés
par #72. **Aucun test perdu.**

#### Suite

`#69` attend le merge de Daoudi. Puis le protocole du §7.0 s'applique à `#70`
et `#71`. Les deux dettes du §7.5 attendent une PR **hors chaîne** après `#71`,
la seconde étant **priorité 1 et bloquante pour la PR 19 front**.

### 7.9 #69 — vérifiée en production

**Déploiement prouvé par le compteur d'outils** : le serveur MCP rechargé
expose **40 outils** — le `39 -> 40` épinglé à la main dans les trois fichiers
de test de la PR. `portfolio_history` répond **200** avec
`shape_version: "v1"`. C'est la preuve de build : `/health` à 200 n'aurait rien
dit du code servi.

**Le contrat de la courbe, tel que servi :**

```
calendar_rule          "union"
stale_price_policy     "carry_forward"      max_carry_forward_days  10
price_series           "close_split_adjusted_only"
fx_source              "yfinance"
fx_rule                "backward_lookup"
fx_max_staleness_days  0
period_requested       "6mo"                unavailable_reason      null
from 2026-03-03   to 2026-08-21
sessions 123 · complete_points 123 · carried_forward_points 5 · silent_sources []
tickers = tickers_priced = [AIXA, CRWD, EOG, NVO, RIO, TMDX, VOXR]
```

`fx_max_staleness_days` vaut **`0`**, pas `null` : des taux ont bien servi — le
portefeuille est à 82,6 % en USD — et **aucun point** n'a été converti par un
taux d'une autre date. La distinction que la docstring impose entre `0` et
`null` est vérifiée dans le bon sens.

**Premier et dernier point :**

| | date | `value_eur` | `lines_held` | `stale_lines` |
|---|---|---|---|---|
| premier | `2026-03-03` | `71.28829754200584` | 2 | `[]` |
| dernier | `2026-08-21` | `217.21106694914369` | 4 | `[]` |

Le premier point tombe à **71,29 €**, la valeur attendue. Les deux points sont
`complete: true`, `lines_priced == lines_held`, `unpriced_lines` vide.

#### Le point 2026-08-20 vs le calcul hors code

```
production   211.81623011346113
hors code    211.81623011346113
écart absolu 0.0        écart relatif 0.0        tolérance 1e-6
```

**Identité bit à bit**, pas une égalité à la tolérance près. Rien à expliquer.

#### L'écart avec `portfolio_summary`, chiffré

```
history  points[-1].value_eur        217.21106694914369   (2026-08-21)
summary  totals.current_value_eur    217.21106417798978
écart                               +2.7711539019037446e-06 EUR
relatif                              1.2758e-08
```

**Deux dix-millionièmes de centime.** L'écart est intégralement imputable au
**change**, et il se démontre :

```
ligne EUR (AIXA)      37.7412776219        identique des deux côtés
total USD natif       209.587508787        (RIO 57,0394 + EOG 58,0086 + TMDX 94,5395)
taux implicite summary  209.587508787 / 179.4697865560898 = 1.167815
taux implicite history  209.587508787 / 179.4697893272437 = 1.167814981968023
écart de taux                                                1.8e-08
```

Les **prix coïncident** : les quatre lignes portent `market_state: "CLOSED"`,
donc le `regularMarketPrice` que `portfolio_summary` sert en mode `live` **est**
la clôture du 21/08 que la courbe utilise. Il ne reste que le taux : le spot
horodaté `fx_as_of 2026-08-21T21:29:29Z` de `portfolio_summary`, arrondi à
`1.167815`, contre la clôture EUR/USD du 21/08 remontée par le
`backward_lookup` de la courbe. **1,8e-08 sur le taux, 1,28e-08 sur le total.**

Ce n'est donc **pas** l'écart structurel que les docstrings annoncent — celui-là
(1,01 % mesuré, spot yfinance contre fixing ECB) sépare `portfolio_summary` de
`portfolio_risk`, pas de `portfolio_history`, qui prend le même `fx_source`
yfinance. Ici les deux endpoints répondent à la même question un jour de marché
clos, et ils tombent sur la même réponse à la précision flottante près.

#### Le calendrier UNION, prouvé par ses 5 reports

`carried_forward_points: 5`, et les cinq sont nommés ligne par ligne :

| date | `stale_lines` | séance fermée |
|---|---|---|
| `2026-04-06` | `["AIXA"]` | lundi de Pâques — Francfort |
| `2026-05-01` | `["AIXA"]` | 1er mai — Francfort |
| `2026-05-25` | `["EOG","RIO","VOXR"]` | Memorial Day — NYSE |
| `2026-06-19` | `["EOG","RIO","VOXR"]` | Juneteenth — NYSE |
| `2026-07-03` | `["EOG","RIO","VOXR"]` | 4 juillet observé — NYSE |

Les cinq points restent `complete: true` avec `lines_priced == lines_held` : le
report n'est pas un trou, c'est la dernière clôture connue, et la ligne
reportée est **nommée**. C'est exactement ce que `union` promet là où
`portfolio_risk` intersecte.

**#69 vérifiée en production.** Aucun écart à porter en dette.

### 7.10 #70 — remise à niveau selon le protocole §7.0, PAS mergée

**Étape 1, le reciblage.** `#70` visait `#69`, qui n'existe plus comme branche
de destination une fois `#69` mergée — le cul-de-sac décrit au §7.0.

```
gh -R daoudisamy3-droid/finterminal-back pr edit 70 --base main
```

**Précondition, établie AVANT toute résolution :** `tree(origin/main)` et
`tree(feat/portfolio-history)` sont **le même objet**, **0 fichier différent**.
La branche `#70` peut donc être résolue côté branche sans rien perdre de `#69`.

```
tree(origin/main)             aa9953463ef33d2b3a5fa0619ed2fcc8e286d200   fd22db2
tree(feat/portfolio-history)  aa9953463ef33d2b3a5fa0619ed2fcc8e286d200   c381951
git diff --name-only origin/main origin/feat/portfolio-history  ->  0 fichier
```

`main` porte bien les cinq merges de la chaîne :
`322cad9 #72` -> `3ded476 #66` -> `3836255 #67` -> `c231d65 #68` -> `fd22db2 #69`.

#### Le merge, et ses 10 conflits

Base de divergence : `6d3daad`, le merge de `#65`. Des deux côtés, quatre PR de
la chaîne ont été appliquées — `main` par merge, la branche par propagation.

```
git merge origin/main --no-commit --no-ff
  -> 10 fichiers en conflit
     app/mcp_tools_data.py                            UU
     app/routes/portfolio.py                          UU
     app/services/portfolio_history.py                AA
     app/services/portfolio_service.py                UU
     docs/phase0/phase0_portefeuille.md               UU
     tests/fixtures/portfolio/closes_2026_08_21.json  AA
     tests/test_mcp_data_tools.py                     UU
     tests/test_mcp_socle.py                          UU
     tests/test_mcp_ticker_tools.py                   UU
     tests/test_oauth_discovery_door.py               UU
```

**Trois fichiers ont fusionné tout seuls, et ils viennent de `main`** — la
branche ne les avait pas :

```
README.md                          +32   (#66)
tests/test_universe_endpoints.py  +182   (#72, le garde-fou base de prod)
docs/phase0/bloc_c_corrections.md  1273  (ajouté — ce document)
```

C'est le sens du merge : ce que la branche n'a pas, elle le prend.

#### La résolution, et sa justification fichier par fichier

Avant de choisir `--ours`, chaque fichier en conflit a été comparé aux deux
côtés. **Aucun n'a `main` en avance** : dans les dix cas la branche vaut
`main` **plus** ses propres lignes.

| fichier | branche vs `main` |
|---|---|
| `app/mcp_tools_data.py` | +29 −1 |
| `app/routes/portfolio.py` | +27 |
| `app/services/portfolio_history.py` | +18 |
| `app/services/portfolio_service.py` | +64 |
| `docs/phase0/phase0_portefeuille.md` | +88 |
| `tests/fixtures/portfolio/closes_2026_08_21.json` | +1 −1 |
| `tests/test_mcp_data_tools.py` | +10 −9 |
| `tests/test_mcp_socle.py` | +3 −3 |
| `tests/test_mcp_ticker_tools.py` | +1 −1 |
| `tests/test_oauth_discovery_door.py` | +1 −1 |

```
git checkout --ours -- (les 10)
conflits restants : 0     marqueurs résiduels : 0
```

#### Diffstat vs `origin/main` après résolution

```
 app/config_portfolio.py                         |  56 +++
 app/mcp_tools_data.py                           |  30 +-
 app/routes/portfolio.py                         |  27 ++
 app/services/portfolio_benchmark.py             | 309 ++++++++++++
 app/services/portfolio_history.py               |  18 +
 app/services/portfolio_service.py               |  64 +++
 docs/phase0/phase0_portefeuille.md              |  88 ++++
 tests/fixtures/portfolio/closes_2026_08_21.json |   2 +-
 tests/test_mcp_data_tools.py                    |  19 +-
 tests/test_mcp_socle.py                         |   6 +-
 tests/test_mcp_ticker_tools.py                  |   2 +-
 tests/test_oauth_discovery_door.py              |   2 +-
 tests/test_portfolio_benchmark.py               | 575 ++++++++++++++++++
 tests/test_portfolio_benchmark_network.py       | 139 +++++
 14 files changed, 1321 insertions(+), 16 deletions(-)
```

Ce diffstat est celui de l'arbre **résolu**, avant l'ajout des §7.9 et §7.10
à ce document. La PR complète pèse donc **15 fichiers, 1 609 insertions,
16 suppressions** — les 288 lignes d'écart sont ce log, et rien d'autre.

#### Les 16 retraits, tous expliqués

Contrairement à `#69` qui n'en portait aucun, `#70` en porte **16**. Ils se
répartissent en trois causes, et **aucune n'est une perte** :

**1. Le compteur d'outils MCP, 40 -> 41** — 13 retraits, tous appariés à un
ajout sur la même ligne :

| fichier | lignes retirées | remplacées par |
|---|---|---|
| `tests/test_mcp_socle.py` | `assert len(names) == 40` + 2 lignes de docstring | `== 41`, « elle a bougé **cinq** fois : 1, 21, 24, 39, 40 avec `/portfolio/history` et 41 avec `/portfolio/benchmark` » |
| `tests/test_mcp_ticker_tools.py` | `assert len(names) == 40` | `== 41` |
| `tests/test_oauth_discovery_door.py` | docstring « les **40** outils répondent encore » | « les **41** » |
| `tests/test_mcp_data_tools.py` | 9 lignes : `assert len(tools) == 16`, `assert len(names) == 40`, `assert len(set(names)) == 40`, les 2 noms de test (`..._sixteen_...`, `..._forty_tools`) et 4 lignes de docstring | `17`, `41`, `41`, `..._seventeen_...`, `..._forty_one_tools`, docstrings à jour |

C'est la règle du dépôt appliquée telle quelle : **le compteur est épinglé à la
main dans trois fichiers de test**, jamais généré depuis l'OpenAPI. Il a bougé
1 -> 21 -> 24 -> 39 -> 40 -> **41**, chaque fois délibérément.

**2. La docstring d'enregistrement** — 1 retrait dans `app/mcp_tools_data.py` :

```
-    """Enregistre les 16 outils portefeuille, macro, marchés et screener."""
+    """Enregistre les 17 outils portefeuille, macro, marchés et screener."""
```

**3. La fixture de clôtures** — 1 retrait, et c'est un **artefact de forme** :
le fichier tient sur **une seule ligne** de JSON, donc toute addition compte
pour un retrait plus un ajout. Comparée clé à clé, la version de la branche est
un **surensemble strict** :

```
octets                       main 40 806   ->   branche 51 688
clés                         main 3        ->   branche 5
clés retirées                []
clés communes modifiées      []
clés ajoutées                ["benchmark_raw", "benchmark_total_return"]
```

**Aucune clôture existante n'a bougé.** Les deux séries ajoutées portent
`ISDW.L`, la ligne de cotation du benchmark, brute et en rendement total.

**16 = 13 + 1 + 2.** Aucun retrait n'est un contenu perdu.

#### Suite complète : aucun test perdu

```
1095 passed, 53 skipped, 10 deselected, 6 warnings in 245.02s (0:04:05)
```

Attendu **1 073 + 22** :

- **1 073** est le compte de la branche `#69` avant merge (§7.8) ;
- **22** est exactement le nombre de tests que `tests/test_portfolio_benchmark.py`
  ajoute — `pytest --collect-only` le confirme : `22 tests collected`.

**1 073 + 22 = 1 095.** Compte exact, aucun test perdu. Les 53 skips sont
inchangés. Les 10 `deselected` de `-m "not network"` sont les 7 tests network
préexistants **plus les 3 de `#70`**.

#### Les 3 tests network de `#70`, exécutés à la main

Ils ne tournent pas dans la suite (`-m "not network"` les exclut) et ils sont
pourtant le cœur de la PR : sans mock, contre la source réelle, ils vérifient
que la **ligne de cotation** du benchmark n'a pas changé de devise — un
`ISDW.L` servi en pence rendrait la simulation fausse d'un facteur ~100 sans
rien signaler.

```
$ python -m pytest tests/test_portfolio_benchmark_network.py -v

platform win32 -- Python 3.13.14, pytest-9.1.1, pluggy-1.6.0
rootdir: C:\Users\daoud\dev\finterminal-back
plugins: anyio-4.14.2
collecting ... collected 3 items

tests/test_portfolio_benchmark_network.py::test_the_benchmark_line_still_quotes_in_the_declared_currency PASSED [ 33%]
tests/test_portfolio_benchmark_network.py::test_the_pence_twin_is_still_a_different_line_and_still_a_trap PASSED [ 66%]
tests/test_portfolio_benchmark_network.py::test_the_module_would_refuse_the_pence_twin_as_the_source_describes_it PASSED [100%]

============================== 3 passed in 3.15s ==============================
```

**3 passed contre la source réelle.** La condition de merge est remplie.

#### Suite

`#70` attend le merge de Daoudi. Puis le protocole du §7.0 s'applique à `#71`.
Les deux dettes du §7.5 attendent une PR **hors chaîne** après `#71`, la
seconde étant **priorité 1 et bloquante pour la PR 19 front**.

---

### 7.11 #70 — vérifiée en production

Appelée le **2026-08-23** via l'outil MCP `portfolio_benchmark`, sur la
production. `main` porte les six merges de la chaîne (`#72`, `#66`, `#67`,
`#68`, `#69`, `#70`) ; le compteur d'outils MCP est bien à **41**.

#### Le payload servi, valeurs réelles

```
shape_version            v1
base_currency            EUR
method                   same_cash_flows_same_dates
price_series             close_total_return
benchmark_symbol         ISDW.L
benchmark_currency       USD
benchmark_name           iShares MSCI World Islamic UCITS ETF USD
valuation_date           2026-08-23
window_days              173
annualized               true
horizon_warning          true      (horizon_warning_below_days 365)
cash_flows               21
amounts_reconstructed    21
amounts_without_net_cash_flow  4

portfolio.xirr           0.4681546284117072      soit  46,8155 %
portfolio.final_value_eur          217.21106417798978
portfolio.first_cash_flow          2026-03-03
portfolio.window_days              173

benchmark.xirr           0.37872443365471364     soit  37,8724 %
benchmark.final_value_eur          212.43565234301056
benchmark.units                    3.5788450095724316
benchmark.first_price_native       59.021053314208984
benchmark.last_price_native        69.31999969482422

delta_annualized_pt      8.943019475699355
delta_value_eur          4.775411834979224
```

**Le champ s'appelle `benchmark_symbol`, pas `benchmark_ticker`.** Sa valeur est
bien `ISDW.L`, la ligne LSE en USD — le piège du jumeau en pence reste écarté,
et les 3 tests `network` du §7.10 le verrouillent contre la source.

#### `close_total_return` : le rétro-ajustement est VISIBLE dans le payload

Le §21.5 de `phase0_portefeuille.md` mesurait le premier cours à **59,31 USD** ;
le payload sert **59,0210533**. Ce n'est pas une divergence, c'est la signature
de la série choisie :

```
59.021053 / 59.31 = 0.995128
dividende ISDW.L ex-2026-05-21 = 0.3174 USD   (dernier detachement de la fenetre)
cours implicite avant detachement = 0.3174 / (1 - 0.995128) = 65.15 USD
```

Un cours d'ISDW.L à ~65 USD à la mi-mai est exactement ce que sert la série
(clôture du 2026-07-21 : 65,59). **La barre du 03/03 est donc la barre brute
rétro-ajustée du détachement du 21/05** — la seule distribution tombée dans la
fenêtre. `price_series: "close_total_return"` n'est pas une étiquette, il se
vérifie sur le premier point.

#### L'écart avec les +11,31 pt de la PR : −2,37 pt, ENTIÈREMENT daté

Recalculé hors code sur les 21 flux, en ne changeant qu'une variable à la fois :

```
A  21/08, 171 j, valeurs du §21.5   ptf 47,7033 %   bmk 36,3952 %   +11,3080 pt
B  21/08, 171 j, bmk d'aujourd'hui  ptf 47,7033 %   bmk 38,5722 %    +9,1310 pt
C  23/08, 173 j, SERVI              ptf 46,8155 %   bmk 37,8724 %    +8,9430 pt

A -> B   une seance ISDW.L de plus        -2,1770 pt
B -> C   fenetre 171 -> 173 jours         -0,1880 pt
                                          --------
                                          -2,3650 pt
```

**A reproduit le §21.5 au centième** (47,70 / 36,40 / +11,31). Les deux causes
sont nommées et vérifiables :

1. **Une séance de benchmark en plus.** Le §21.5 a été mesuré le 21/08 alors que
   la dernière clôture ISDW.L disponible était encore celle du **20/08** — le
   même retard d'un jour que le §21.4 signalait déjà sur AIXA.DE et ISDW.L.
   `ticker_ohlcv` le confirme à la décimale :

   ```
   2026-08-20   Close 68.94000244140625     <- les 68,94 du §21.5
   2026-08-21   Close 69.31999969482422     <- le last_price_native servi
   ```

   Soit **+0,551 %** sur le seul benchmark, qui vaut **−2,18 pt** de delta.

2. **La fenêtre s'allonge de 2 jours calendaires alors que rien ne cote.** Le
   2026-08-23 est un **dimanche** : la dernière clôture reste celle du vendredi
   21/08 des deux côtés, mais `valuation_date` avance. Les deux taux sont
   réannualisés sur 173 jours au lieu de 171 ; le portefeuille perd 0,89 pt, le
   benchmark 0,70 pt, le delta **−0,19 pt**.

C'est la démonstration en acte du `horizon_warning` : **deux jours de calendrier
et une séance d'ETF déplacent le chiffre le plus décisionnel du rapport de
2,4 points.** À 173 jours, l'annualisation amplifie des deux côtés.

Le rang, lui, ne bouge pas : le portefeuille reste **devant**, et devant malgré
les trois asymétries.

#### Les trois asymétries, telles que le payload les nomme

`caveats` en porte quatre : les trois asymétries, puis l'avertissement
d'annualisation.

1. « Le benchmark ne paie **AUCUN frais de courtage** ; le portefeuille en a payé
   **11,99 € sur 327,94 € achetés bruts (3,66 %)**. Un DCA réel sur ETF paierait
   les siens. » — recoupé sur `portfolio_summary` du même appel :
   `fees_eur: 11.989266922825076`, `gross_invested_eur: 327.93805243152605`,
   `fees_pct_of_gross_invested: 0.036559547859510606`. Les trois chiffres du
   texte sont ceux de la mesure, pas des constantes recopiées.
2. « Les distributions du benchmark sont réinvesties **BRUTES** ; celles du
   portefeuille sont encaissées **NETTES** de retenue à la source. » — recoupé
   sur `dividends_reconciliation` : AIXA `recorded_pct_of_gross: 0.7323`, soit
   les 1 − 26,375 % allemands ; EOG 0,8277 ; VOXR 0,7239.
3. « La simulation **suppose** que les mêmes montants auraient été versés aux
   mêmes dates sur un autre support. C'est une hypothèse, pas une mesure. »

Et le quatrième : « Le taux est **ANNUALISÉ** : sur une fenêtre courte,
l'annualisation amplifie des deux côtés. À lire avec `xirr_window_days`. »

**Une scorie de nommage, non bloquante :** ce dernier renvoie à
`xirr_window_days`, qui est le nom du champ dans `/portfolio/summary`. Dans CE
payload le champ s'appelle `window_days` (et `portfolio.window_days`). La
description de l'outil MCP, elle, dit correctement « À lire avec
`portfolio.window_days` ». Un lecteur qui cherche `xirr_window_days` dans la
réponse du benchmark ne le trouvera pas. À corriger avec les deux dettes du
§7.5, dans la PR hors chaîne.

#### L'invariant : les flux du benchmark SONT les flux du XIRR portefeuille

Vérifié **hors code** — aucune fonction du dépôt appelée, les 26 transactions
relues depuis `portfolio_transactions` et les flux reconstruits à la main.

```
transactions servies        26
versements (DEPOSIT) ecartes 5     somme 180,71 EUR
flux retenus                21     <- cash_flows: 21, amounts_reconstructed: 21
sans net_cash_flow           4     <- amounts_without_net_cash_flow: 4
premier flux        2026-03-03     <- first_cash_flow
dernier flux        2026-08-16

somme des flux            -189,889019 EUR
  dont sorties (achats)   -336,886345 EUR   (327,938 bruts + 8,948 de frais d'achat)
  dont entrees            +146,997327 EUR
```

Le compte et la somme concordent, mais **ils ne suffisent pas** : deux listes de
21 flux de même somme peuvent porter des dates différentes. Le contrôle qui
tranche est le NPV — on injecte MA liste de flux, aux dates que J'AI lues, et on
l'évalue au taux que le payload sert. Si le taux servi annule ma liste, c'est
qu'il a été calculé sur elle :

```
NPV(mes 21 flux + 217,21106417798978 au 23/08) au taux portefeuille servi
    = +1,80e-16      (0 attendu)
NPV(mes 21 flux + 212,43565234301056 au 23/08) au taux benchmark   servi
    = -2,41e-14      (0 attendu)
```

Et en re-résolvant les deux taux nous-mêmes, par bissection sur la même liste :

```
XIRR portefeuille recalcule   0,4681546284   servi 0,4681546284
XIRR benchmark    recalcule   0,3787244337   servi 0,3787244337
delta             recalcule   8,943019 pt    servi 8,943019 pt
delta valeur      recalcule   4,775412 EUR   servi 4,775412 EUR
```

**Mêmes dates, mêmes montants EUR, un seul terme qui change : la valeur
terminale.** C'est exactement ce que la PR promet — `portfolio_cash_flows` est
appelée une fois et sert les deux côtés. Le contrôle le prouve depuis
l'extérieur, sans jamais l'importer.

Recoupement croisé sur les deux payloads servis dans le même appel :

```
                              /summary                    /benchmark
xirr                          0.4681546284117072          0.4681546284117072
window_days                   173                         173
first_cash_flow               2026-03-03                  2026-03-03
amounts_reconstructed         21                          21
amounts_without_net_cash_flow 4                           4
valeur terminale EUR          217.21106417798978          217.21106417798978
```

`/summary` annonce `xirr_cash_flows: 22` et `/benchmark` `cash_flows: 21` : le
premier compte la valeur terminale dans les flux, le second non. **Ce n'est pas
une divergence de liste** — les 21 flux d'ordres sont identiques des deux côtés,
comme le NPV vient de l'établir ; seule la convention de comptage diffère.

#### `portfolio_transactions` — 26 lignes, quantités conformes

```
26 transactions servies
RIO    0.54168507
AIXA   1.00136051
EOG    0.37901706
TMDX   0.9975679
unpriced_lines  0
```

Les quatre quantités attendues sont servies au chiffre près. `split_adjusted`
est `false` sur les quatre lignes ouvertes et `true` sur CRWD (clôturée) — le
plan de splits s'applique là où il doit, et nulle part ailleurs.

#### Suite

`#70` est **vérifiée en production**. `#71` est ouverte sur
`feat/portfolio-benchmark` et attend son reciblage sur `main` par Daoudi, puis
le protocole du §7.0. Les deux dettes du §7.5 — plus la scorie
`xirr_window_days` relevée ci-dessus — attendent une PR **hors chaîne** après
`#71`.

---

### 7.12 #71 — remise à niveau selon le protocole §7.0, PAS mergée

**Étape 1, le reciblage** — fait par Daoudi avant cette passe :

```
gh -R daoudisamy3-droid/finterminal-back pr edit 71 --base main
-> https://github.com/daoudisamy3-droid/finterminal-back/pull/71
```

**Précondition, établie AVANT toute résolution :** `tree(origin/main)` et
`tree(feat/portfolio-benchmark)` sont **le même objet**, **0 fichier
différent** — la même précondition qu'au §7.10, revérifiée après le merge de
`#70`.

```
tree(origin/main)                 48141724e0a48dc88e004365f3e3856aee98100e   7414659
tree(feat/portfolio-benchmark)    48141724e0a48dc88e004365f3e3856aee98100e   d3d3de5
git diff --stat origin/main origin/feat/portfolio-benchmark  ->  0 ligne
```

`main` porte les six merges de la chaîne :
`322cad9 #72` -> `3ded476 #66` -> `3836255 #67` -> `c231d65 #68` ->
`fd22db2 #69` -> `7414659 #70`.

#### Le merge, et ses 4 conflits

Base de divergence : `6d3daad`, le merge de `#65` — la même qu'au §7.10.

```
git merge origin/main --no-commit --no-ff
  -> 4 fichiers en conflit
     app/services/portfolio_service.py     UU
     docs/phase0/phase0_portefeuille.md    UU
     tests/test_portfolio_fees.py          AA
     tests/test_portfolio_xirr.py          AA
```

Quatre et non dix : `#71` ne touche ni `app/mcp_tools_data.py`, ni les trois
fichiers de test qui portent le compteur d'outils MCP. **`#71` n'ajoute aucun
outil** — le compteur reste à **41**, et c'est la raison pour laquelle six
fichiers de moins se heurtent.

**Trois fichiers ont fusionné tout seuls, et ils viennent de `main`** :

```
README.md                          +32     (#66)
tests/test_universe_endpoints.py  +179 -3  (#72, le garde-fou base de prod)
docs/phase0/bloc_c_corrections.md +1565    (ajoute -- ce document)
```

**Aucun des trois n'a été touché par la branche depuis la base**, ce qui est le
contrôle qui autorise à les prendre tels quels :

```
git diff --numstat 6d3daad 311ef05 -- README.md                          -> 0 ligne
git diff --numstat 6d3daad 311ef05 -- tests/test_universe_endpoints.py   -> 0 ligne
git diff --numstat 6d3daad 311ef05 -- docs/phase0/bloc_c_corrections.md  -> 0 ligne
```

Les 3 retraits sur `test_universe_endpoints.py` sont donc **ceux de `#72`**,
déjà mergés et déjà journalisés au §7.2 ; ce merge-ci n'en retire aucun.

**Le cas de `bloc_c_corrections.md` mérite d'être nommé** : ce fichier
**n'existe pas** sur la branche `#71`, qui a divergé avant sa création. Il
arrive donc en **ajout franc**, sans conflit — et la question « `--ours`
va-t-il perdre les §7.9 et §7.10 ? » ne se pose jamais. Sur `#70` elle se
posait, et c'est le contrôle `git diff origin/main:<f> <branche-precedente>:<f>`
qui y répondait.

#### La résolution, et sa justification fichier par fichier

Avant de choisir `--ours`, chaque fichier en conflit a été comparé aux deux
côtés. **Aucun n'a `main` en avance** : dans les quatre cas la branche vaut
`main` **plus** ses propres lignes.

| fichier | branche vs `main` |
|---|---|
| `app/services/portfolio_service.py` | +11 −1 |
| `docs/phase0/phase0_portefeuille.md` | +89 |
| `tests/test_portfolio_fees.py` | +1 −1 |
| `tests/test_portfolio_xirr.py` | +1 −1 |

```
git checkout --ours -- (les 4)
conflits restants : 0     marqueurs residuels : 0
```

#### Diffstat vs `origin/main` après résolution

```
 app/services/portfolio_cash.py     | 207 +++++++++++++++++++++
 app/services/portfolio_service.py  |  12 +-
 docs/phase0/phase0_portefeuille.md |  89 ++++++++++
 tests/test_portfolio_cash.py       | 356 +++++++++++++++++++++++++++++++++++++
 tests/test_portfolio_fees.py       |   2 +-
 tests/test_portfolio_xirr.py       |   2 +-
 6 files changed, 665 insertions(+), 3 deletions(-)
```

Ce diffstat est celui de l'arbre **résolu**, avant l'ajout des §7.11 et §7.12 à
ce document.

#### Les 3 retraits, tous expliqués

Contrairement aux 16 de `#70`, `#71` n'en porte que **3**, et ils sont **le même
retrait, écrit trois fois** : la version de forme de `/summary`, appariée ligne
pour ligne à son remplacement.

```
app/services/portfolio_service.py
-SUMMARY_SHAPE_VERSION = "v7"
+# v8 : `cash_eur` (toujours `null` a ce stade), `cash_unavailable_reason` et
+# `cash_diagnostics`. Le champ existe pour que le front cesse de croire qu'il
+# n'y a rien a dire, et le diagnostic pour que l'ecart soit chiffre.
+SUMMARY_SHAPE_VERSION = "v8"

tests/test_portfolio_fees.py
-    assert _summary()["shape_version"] == "v7"
+    assert _summary()["shape_version"] == "v8"

tests/test_portfolio_xirr.py
-    assert _summary()["shape_version"] == "v7"
+    assert _summary()["shape_version"] == "v8"
```

Les 11 autres lignes de `portfolio_service.py` sont **des ajouts purs** :
l'import de `compute_cash`, le commentaire qui dit pourquoi le calcul existe
alors que le champ sort à `null`, et l'appel `totals.update(compute_cash(...))`.
`phase0_portefeuille.md`, `portfolio_cash.py` et `test_portfolio_cash.py` sont
en ajout intégral, **0 retrait**.

**3 = 1 + 1 + 1.** Aucun retrait n'est un contenu perdu.

#### Suite complète : aucun test perdu

```
1109 passed, 53 skipped, 10 deselected, 6 warnings in 226.33s (0:03:46)
```

Attendu **1 095 + 14** :

- **1 095** est le compte de la branche `#70` après merge (§7.10), et celui de
  `main` aujourd'hui ;
- **14** est exactement le nombre de tests que `tests/test_portfolio_cash.py`
  ajoute — `pytest --collect-only` le confirme : `14 tests collected`.

**1 095 + 14 = 1 109.** Compte exact, aucun test perdu. Les 53 skips sont
inchangés. Les 10 `deselected` de `-m "not network"` le sont aussi : `#71`
n'ajoute **aucun** test réseau, contrairement à `#70` qui en apportait 3.

Les 52 erreurs de setup de `test_universe_endpoints.py` décrites dans
`CLAUDE.md` **n'apparaissent plus** : c'est le garde-fou de `#72`, arrivé sur
cette branche par ce merge, qui les a remplacées par des skips.

**Note d'environnement, pour la session suivante :** `pytest` n'est pas installé
dans le Python global de ce poste ; la suite tourne depuis `.venv`
(`.venv/Scripts/python.exe -m pytest`, Python 3.13.14, pytest 9.1.1) — le même
interpréteur que celui du §7.10. Lancer `python -m pytest` à la racine rend
`No module named pytest`, ce qui n'est pas un échec de la suite.

#### Ce que `#71` livre, et ce qu'elle ne livre pas

`cash_eur` est **toujours `null`**, et la garde est la constante
`UNREPRESENTABLE_MOVEMENTS`, jamais un `None` écrit en dur. Le calcul existe
pourtant : il tourne, il est chiffré, et il sert son diagnostic. Mesuré au
2026-08-22 et repris dans le commentaire du code : **−9,18 € calculés contre
99,25 € réellement en compte**. C'est tout le propos — le calcul n'est pas là
pour être affiché, il est là pour que l'écart soit **mesurable** au lieu d'être
soupçonné. Le jour où les mouvements manquants seront saisissables, c'est cet
écart-là qui devra tomber à zéro avant que le champ ne s'ouvre.

#### Suite

`#71` est **remise à niveau, poussée, et PAS mergée**. Elle attend le merge de
Daoudi. Après lui, la chaîne du bloc C est close, et les deux dettes du §7.5 —
plus la scorie `xirr_window_days` du §7.11 — passent dans une PR **hors
chaîne**, la seconde dette étant **priorité 1 et bloquante pour la PR 19
front**.

---

### 7.13 #71 — vérifiée en production, et le bloc C est CLOS

```
#71  state=MERGED   mergedAt=2026-08-23T13:09:38Z   mergeCommit=c1b80bf3
main 7414659 -> c1b80bf  "feat(portfolio): cash calculé, gardé null (#71)"
PR ouvertes restantes : 0
```

**Déploiement prouvé au premier appel** : `shape_version` **v7 → `"v8"`**. Le
polling du §7.0 était armé pour 10 minutes ; il n'a pas servi. Rien à en
conclure sur Railway — `#68` avait mis plus d'un relevé, `#71` moins d'un ; le
polling reste la seule façon de le savoir sans deviner.

#### Le bloc cash, tel qu'il est servi

```
totals.cash_eur                   null
totals.cash_unavailable_reason    "unrepresentable_movements"
totals.cash_diagnostics
  computed_eur                    -9.176959512544252
  deposits_eur                    180.71205917380962      (deposits_count 5)
  purchases_eur                   335.91729125562154
  sales_eur                       144.99444653731416
  dividends_eur                   1.0338260319535013
  pockets_native                  {"EUR": 43.8500007787, "USD": -64.6186097597}
  unrepresentable_movements       ["WITHDRAWAL", "CURRENCY_CONVERSION"]
  note                            "Solde CALCULÉ depuis les transactions, servi
                                   `null` tant que des mouvements réels ne sont
                                   pas représentables […] Mesuré au 2026-08-22 :
                                   calculé -9,18 EUR contre 115,91 USD
                                   (99,25 EUR) réellement en compte, soit
                                   108,43 EUR d'écart. Un type WITHDRAWAL seul
                                   ÉLOIGNERAIT le calcul de la réalité : les
                                   deux retraits réels du 16/07 valent
                                   -52,53 EUR."
```

**`cash_eur` est `null`**, et la raison est **nommée** plutôt que sous-entendue.
Mieux : `unrepresentable_movements` expose **la constante qui tient la porte**,
pas seulement son effet. Un lecteur de l'API sait donc quels deux mouvements
manquent, sans lire le dépôt — et le jour où le tuple se videra, le payload le
dira de lui-même.

**Ce qui est affirmatif dans ce bloc, et ce qui ne l'est pas.** Aucun champ ne
prétend être le solde : le seul qui le serait, `cash_eur`, vaut `null`. Les
chiffres de `cash_diagnostics` sont des **sommes de ce que la base contient**
— versements, achats, ventes, dividendes, poches — et `computed_eur` porte son
statut dans son nom et dans la `note`. Le garde-fou est structurel plutôt que
typographique : le solde calculé est **négatif**, et un négatif ne se confond
pas avec un solde de compte. C'est ce que le module dit de lui-même — « le
négatif, lui, se voit ».

#### Les six chiffres, recalculés HORS CODE

Aucune fonction du dépôt appelée ; les 26 transactions relues depuis
`portfolio_transactions` et les sommes refaites à la main.

```
                       recalculé                servi
depots_eur        180.7120591738         180.71205917380962      identique
achats_eur        335.9172912556         335.91729125562154      identique
ventes_eur        144.9944465373         144.99444653731416      identique
dividendes_eur      1.0338260320           1.0338260319535013    identique
computed_eur       -9.176959512544        -9.176959512544252     identique
deposits_count      5                      5
poches natives    {'EUR': 43.8500007787, 'USD': -64.6186097597}  identiques
```

**Les frais sont dans les achats et déduits des ventes**, et ce n'est pas une
supposition : refait sans eux, `achats_eur` vaut **327.9380524315**, soit
exactement le `totals.gross_invested_eur` servi par ailleurs
(`327.93805243152605`). Les deux blocs partagent donc la même définition du
brut, et le solde compte bien la friction qui a réellement quitté la poche.

**Un piège à ne pas « corriger » : les poches ne se rapprochent pas de
`computed_eur` au spot.**

```
43,8500 EUR + (-64,6186 USD / 1,167815) = -11,482916 EUR
computed_eur                             =  -9,176960 EUR
                                            ----------
                                            2,305956 EUR
```

Ces 2,31 € ne sont pas une incohérence : `computed_eur` convertit **chaque
ligne à SON taux historique**, `pockets_native` **ne convertit rien**. Deux
questions différentes, comme le fixing ECB de `/risk` et le spot de `/summary`.
Vouloir les faire coïncider reviendrait à revaloriser des mouvements passés au
change d'aujourd'hui — et à détruire précisément la vue qui rend visible que
c'est la **poche USD** qui est trouée.

#### Contrôle négatif : rien d'autre n'a bougé entre v7 et v8

Le contrôle est **valide sans réserve**, et pour une raison datable : le
2026-08-23 est un **dimanche**. Les quatre lignes sont horodatées à la clôture
du vendredi 21/08 (`price_priced_at` identiques à la seconde près), le change
est gelé sur le même instantané (`1.167815`, `fx_as_of
2026-08-21T21:29:29+00:00`). **Zéro dérive attendue** : tout écart aurait été
imputable à `#71` et à rien d'autre.

| champ | §7.3 / §7.7 | servi en v8 | écart |
|---|---|---|---|
| `fees_eur` | `11.989266922825076` | `11.989266922825076` | **0** |
| `fees_by_currency` | `{"USD": 10.43…, "EUR": 3}` | idem | **0** |
| `gross_invested_eur` | `327.93805243152605` | idem | **0** |
| `fees_pct_of_gross_invested` | `0.036559547859510606` | idem | **0** |
| `fees_pct_of_total_pnl` | `0.3720818727885083` | idem | **0** |
| `orders` / `orders_with_fees` | 17 / 12 | 17 / 12 | **0** |
| `fees_worst_order.ratio` | `38.29503829503829` | idem | **0** |
| `currency_exposure` EUR / USD | `0.17375393728090008` / `0.8262460627191` | idem | **0** |
| `concentration.hhi` | `0.2719545237794008` | idem | **0** |
| `concentration.effective_lines` | `3.6770853674460735` | idem | **0** |
| `concentration.max_weight` | `0.3726982503122689` | idem | **0** |
| `dividends_reconciliation` | 5 / 4 / 0 / 1 | 5 / 4 / 0 / 1 | **0** |
| `pending_gross_by_currency` | `{"USD": 1.1429554976999998}` | idem | **0** |
| RIO / EOG / AIXA / VOXR `recorded_pct_of_gross` | `0.9782…` `0.8277…` `0.7323…` `0.7238…` | idem | **0** |
| `xirr` | `0.4681546284117072` (§7.11) | idem | **0** |

**Aucun écart, sur aucun champ.** Le relevé v7 du §7.11 — pris le même jour,
quelques heures plus tôt — est byte pour byte celui de v8, aux **trois clés
ajoutées** près : `cash_eur`, `cash_unavailable_reason`, `cash_diagnostics`.
`#71` n'a rien déplacé de ce que le bloc C avait déjà posé.

Un mot sur `age_days` du `pending` RIO : **9** au §7.7 comme ici. Le
détachement du 2026-08-14 a bien 9 jours au 23/08 — le compteur suit le
calendrier, il ne s'est pas figé avec le prix.

#### `portfolio_transactions` — 26 lignes, quatre quantités

```
26 transactions servies, ids inchangés
RIO    0.54168507
AIXA   1.00136051
EOG    0.37901706
TMDX   0.9975679
unpriced_lines  0
```

#### Le bloc C est clos

Sept PR, dans l'ordre, toutes mergées et toutes vérifiées en production :

| PR | objet | forme | vérifiée |
|---|---|---|---|
| `#72` | garde-fou base de prod dans les tests | — | §7.2 |
| `#66` | frais, exposition devise, concentration | v4 → v5 | §7.3 |
| `#67` | XIRR | v5 → v6 | §7.5 |
| `#68` | dividendes, rapprochement et `null` honnête | v6 → v7 | §7.7 |
| `#69` | historique de valeur | — | §7.9 |
| `#70` | benchmark DCA flux pour flux | — | §7.11 |
| `#71` | cash calculé, gardé `null` | v7 → **v8** | **§7.13** |

Le compteur d'outils MCP a bougé **39 → 40 → 41** et s'arrête là : `#71`
n'ajoute aucun outil, elle enrichit `portfolio_summary`.

**Ce qui reste, hors chaîne**, dans une PR séparée :

1. Les **deux dettes du §7.5**, la seconde étant **priorité 1 et bloquante pour
   la PR 19 front**.
2. La **scorie `xirr_window_days`** du §7.11 : le 4ᵉ `caveat` de
   `/portfolio/benchmark` renvoie à un nom de champ qui n'existe que dans
   `/portfolio/summary`.

Et le chantier que `#71` a chiffré sans le traiter : **les 108,43 € d'écart de
trésorerie**, dont le terme dominant n'est pas le retrait mais la **conversion
de devise interne au courtier** — environ 219 $ d'entrées non enregistrées sur
la seule poche USD. Ajouter un type `WITHDRAWAL` seul éloignerait le calcul de
la réalité au lieu de l'en rapprocher ; c'est mesuré, et c'est la raison pour
laquelle `cash_eur` reste `null`.

---

## 8. PR HORS CHAÎNE — le XIRR se date des PRIX, pas du calendrier

Première PR après la clôture du bloc C, ouverte depuis `main` sur une branche
neuve (`fix/xirr-priced-valuation-date`). **Trois corrections, rien d'autre.**
La plus importante était portée par la dette n° 2 du §7.5 ; les deux autres
sont la scorie de nommage relevée au §7.11 et un compteur sans information.

### 8.1 Phase 0 — ce que le code faisait vraiment

Lecture avant mesure, mesure avant correctif. Trois constats, tous vérifiés
dans le code servi en production (`main` = `3f3e308`).

**1. `xirr_valuation_date` était `datetime.now(timezone.utc).date()`.**
`portfolio_service.get_portfolio_summary` posait `as_of_day` — la date UTC du
jour — et le passait à `build_xirr_payload` comme date de valorisation ET comme
date du flux terminal. Or ce flux terminal vaut `totals.current_value_eur`,
c'est-à-dire une somme de prix figés sur la **dernière séance close**.

Le numérateur était donc daté du marché et le dénominateur du calendrier.

**2. Le benchmark reproduisait le défaut, et le doublait.** `get_portfolio_-
benchmark` passait le même `as_of` à `compare()`, qui l'utilise pour les **deux**
XIRR. L'écart annualisé — le chiffre que le front affiche en tête — glissait
donc lui aussi.

**3. Le compteur `xirr_amounts_reconstructed` ne pouvait prendre qu'une
valeur.** `portfolio_service` le remplit avec `len(flows)` et la reconstruction
depuis `quantity × unit_price ± frais` est **systématique par politique** : le
champ vaut donc toujours le nombre d'ordres, quoi qu'il arrive. Son jumeau
`xirr_amounts_without_net_cash_flow` aurait pu valoir 0 — c'est lui, et lui
seul, qui prouve que la politique est nécessaire.

### 8.2 La mesure — combien le taux glisse quand SEUL le calendrier avance

Rejoué avec le code réel du dépôt (`app.services.xirr.build_payload`), sur les
21 flux réels, avec les valeurs terminales servies en production. **Aucun prix
ne change d'une ligne à l'autre : seule `valuation_date` bouge.**

```
date calend.  fenetre  xirr ptf      xirr bmk      delta pt
2026-08-21    171      47.703271     38.572227     9.131044     <- date des PRIX
2026-08-22    172      47.255283     38.219184     9.036098
2026-08-23    173      46.815463     37.872443     8.943019     <- ce qui a ete SERVI
2026-08-24    174      46.383593     37.531839     8.851755
2026-08-25    175      45.959464     37.197212     8.762253
2026-08-26    176      45.542873     36.868408     8.674466
2026-08-27    177      45.133624     36.545278     8.588346
2026-08-28    178      44.731527     36.227680     8.503847
```

| ce qui s'écoule | taux du portefeuille | delta vs benchmark |
|---|---|---|
| un week-end (J → J+2) | **−0,8878 pt** | −0,1880 pt |
| une semaine fermée (J → J+7) | **−2,9717 pt** | −0,6272 pt |

**Un portefeuille strictement immobile perdait presque trois points de
rendement annualisé en une semaine de marché fermé.** Et le glissement est
monotone : il ne se corrige jamais de lui-même, il se corrige seulement le jour
où un prix bouge assez pour le masquer.

C'est ce défaut qui explique, à lui seul, l'écart de −0,4480 pt relevé au §7.5
et la moitié de celui du §7.11. **Après correctif, la fenêtre reste 171 jours
et le taux 47,7033 % pour les huit dates ci-dessus.**

### 8.3 Correction 1 — `priced_valuation_date`, et le choix de `max`

Une fonction pure dans `portfolio_service.py`, qui ne lit que les
`price_priced_at` déjà posés dans les lignes ouvertes :

```python
priced_day = priced_valuation_date(open_positions, fallback=as_of_day)
```

Elle sert `valuation_date` **et** la date du flux terminal, et les deux blocs
dégradés (`fx_unknown`, `no_valuation`) datent leur `xirr_valuation_date` de la
même façon.

**`max` et non `min`, et ce n'est pas indifférent.** La valeur terminale est
une somme de lignes valorisées chacune à son instant. `min` serait tiré en
arrière par la ligne la plus en retard, donc **raccourcirait** la fenêtre, donc
**gonflerait** le taux annualisé. Entre deux approximations, on prend celle qui
ne flatte pas.

**Repli explicite, jamais de date inventée.** Sans aucun `price_priced_at`
exploitable — portefeuille entièrement clôturé, ou prix servis par le repli
`previousClose` qui n'est délibérément pas horodaté — la fonction rend la date
calendaire. C'est le comportement d'avant, et il reste le seul disponible ; il
est désormais **cantonné au cas où il n'y a rien d'autre**.

**Côté benchmark, la date n'est pas recalculée : elle est LUE.**
`_priced_day_from_summary` relit `xirr_valuation_date` dans le `/summary` que
la route vient déjà de construire. Deux implémentations de la même règle
divergeraient le jour où l'une traite un cas de plus, et **rien dans les deux
payloads ne le signalerait** — le delta serait simplement faux. La fenêtre de
*fetch* (`period_covering`) reste calée sur le calendrier : elle doit couvrir au
moins jusqu'à la valorisation, et `as_of >= priced_day` toujours.

### 8.4 Correction 2 — un compteur retiré, l'autre gardé

`xirr_amounts_reconstructed` disparaît de `/summary`, et son jumeau
`amounts_reconstructed` de `/benchmark`. **Les deux, et pas un seul** : c'était
deux fois le même nombre d'ordres, et n'en retirer qu'un aurait recréé sur le
compteur exactement l'asymétrie de nommage que la correction 3 supprime sur la
fenêtre.

`xirr_amounts_without_net_cash_flow` **reste**, et porte toujours son 4. C'est
la seule moitié du couple qui informe : elle aurait pu valoir 0.

### 8.5 Correction 3 — un seul nom, `xirr_window_days`, et pourquoi celui-là

Le 4ᵉ caveat de `/portfolio/benchmark` renvoyait à `xirr_window_days` alors que
le champ de ce payload s'appelait `window_days` (§7.11). Deux noms possibles,
un seul retenu.

**`xirr_window_days` partout.** Le préfixe ne peut PAS tomber côté `/summary` :
le champ y vit dans un `totals` **plat**, aux côtés de `fees_eur`,
`dividends_eur`, `gross_invested_eur` — et de `payment_window_days`, qui est la
fenêtre de règlement des dividendes. Un `totals.window_days` nu n'y dirait plus
de quelle fenêtre il parle, et il y en a déjà deux. Harmoniser signifiait donc
**adopter le nom de `/summary` dans `/benchmark`**, pas l'inverse.

Appliqué aux **deux** niveaux du payload benchmark — racine et bloc
`portfolio` — parce qu'un `portfolio.window_days` conservé « puisque le
contexte suffit » aurait laissé le lecteur devant deux noms pour un même nombre
dans un même document.

Le caveat n'a pas changé d'un caractère : **il était faux, il est vrai.** Et un
test vérifie désormais que le nom cité par un caveat **existe** dans le payload
qui le cite — un renvoi vers un champ absent envoie chercher au mauvais
endroit, et rien ne le signale.

### 8.6 Ce que le correctif a fait remonter : une fixture qui se contredisait

Cinq fichiers de test stampaient `"regularMarketTime": 1787515202` dans leur
double de cotation, en annonçant en en-tête « valorisées au 2026-08-21 par la
production ». Or :

```
1787515202  ->  2026-08-23T20:00:02Z
1787342402  ->  2026-08-21T20:00:02Z   <- ce que la production a REELLEMENT servi
ecart : 172 800 s, soit exactement 2 jours
```

**Le double datait ses prix deux jours après la valorisation qu'il prétendait
reproduire.** Invisible tant que le XIRR se datait du calendrier — le champ
n'était lu par personne — contradictoire dès qu'il se date des prix. Les cinq
doubles portent désormais l'horodatage réel.

C'est la remarque générale à retenir : **un champ que rien ne lit n'est pas
vérifié, même quand il est servi.** `price_priced_at` était dans le payload
depuis la PR #32 et personne, ni test ni calcul, ne dépendait de sa valeur.

### 8.7 Contrôle négatif — le diff complet des deux payloads

Les deux payloads ont été régénérés avec les **mêmes** doubles, les mêmes 26
transactions et les mêmes prix, une fois sur `main` et une fois sur la branche,
puis comparés champ à champ. La date calendaire passée aux deux appels est
volontairement un **dimanche** (2026-08-23) pour que l'écart avec la date des
prix (vendredi 2026-08-21) soit maximal.

**`/summary` — 6 lignes changées, toutes voulues :**

```
- "shape_version": "v8"                    + "v9"
- "xirr": 0.4681546284117072               + 0.4770327117617491
- "xirr_amounts_reconstructed": 21           (retire)
- "xirr_valuation_date": "2026-08-23"      + "2026-08-21"
- "xirr_window_days": 173                  + 171
- caveat "... fenetre de 173 jours ..."    + "... 171 jours ..."
```

**Rien d'autre.** `fees_eur`, `fees_by_currency`, `gross_invested_eur`,
`concentration` (hhi, `effective_lines`, `max_weight`), `currency_exposure`,
`dividends_reconciliation`, `cash_eur` et son `cash_diagnostics`,
`invested_eur`, `current_value_eur`, `total_pnl_*` — **identiques au dernier
chiffre**, et les ~400 lignes de positions ouvertes et clôturées ne bougent pas
d'un octet. Le relevé du §7.13 tient donc tel quel.

**`/benchmark` — 8 lignes :**

```
- "amounts_reconstructed": 21                (retire)
- "shape_version": "v1"                    + "v2"
- "valuation_date": "2026-08-23"           + "2026-08-21"
- "window_days": 173                       + "xirr_window_days": 171
- portfolio."window_days": 173             + portfolio."xirr_window_days": 171
- portfolio."xirr": 0.4681546284117072     + 0.4770327117617491
- benchmark."xirr": 0.3574106740005131     + 0.3639719798507969
- "delta_annualized_pt": 11.07439544111941 + 11.306073191095223
```

**Le contrôle qui prouve qu'aucun PRIX n'a bougé** : `benchmark.units`,
`benchmark.first_price_native`, `benchmark.last_price_native` et
`delta_value_eur` sont **inchangés**. Seule la datation change, et avec elle
l'annualisation.

Et le delta revient à **+11,306 pt**, c'est-à-dire aux **+11,31 pt** que le
§21.5 de `phase0_portefeuille.md` avait mesurés. Ce n'est pas une coïncidence :
cette mesure-là avait été faite à la date des prix. **Le correctif fait
retrouver au code le chiffre que la Phase 0 avait établi à la main.**

### 8.8 Suite complète

```
1114 passed, 53 skipped, 10 deselected, 6 warnings in 228.04s (0:03:48)
```

Attendu **1 109 + 5** :

- **1 109** est le compte de `main` après `#71` (§7.12) ;
- **5** sont les tests ajoutés : 3 dans `tests/test_portfolio_xirr.py`
  (la date de prix contre la date calendaire ; le taux invariant sur trois
  jours calendaires ; `priced_valuation_date` — `max`, repli, horodatage
  illisible) et 2 dans `tests/test_portfolio_benchmark.py` (le delta invariant
  sur trois jours calendaires ; le nom unique de la fenêtre dans les deux
  payloads, plus l'existence du champ cité par le caveat).

Aucun test perdu, aucun test réseau ajouté, skips et `deselected` inchangés.
Trois tests existants ont changé d'assertion (les deux compteurs, le nom de la
fenêtre) et un a été renommé — `test_the_shape_version_moved_to_v8` devient
`test_the_shape_version_moves_with_the_shape` : un nom qui porte un numéro de
version oblige à renommer à chaque bump.

### 8.9 Diffstat et versions de forme

```
 app/mcp_tools_data.py               |   2 +-
 app/services/portfolio_benchmark.py |  20 ++++--
 app/services/portfolio_service.py   | 117 +++++++++++++++++++++++++++++-----
 app/services/xirr.py                |  26 +++++---
 tests/test_portfolio_benchmark.py   |  83 ++++++++++++++++++++----
 tests/test_portfolio_cash.py        |  14 ++++-
 tests/test_portfolio_dividends.py   |   8 ++-
 tests/test_portfolio_fees.py        |  10 ++-
 tests/test_portfolio_xirr.py        |  99 ++++++++++++++++++++++++----
 9 files changed, 321 insertions(+), 58 deletions(-)
```

`SUMMARY_SHAPE_VERSION` **v8 → v9** et `BENCHMARK_SHAPE_VERSION` **v1 → v2**.
Les deux sont des bumps **documentaires** — aucune de ces constantes n'entre
dans une clé de cache, les deux payloads étant reconstruits à chaque appel —
mais les deux sont des changements de **contrat** : un champ retiré, deux
renommés, et surtout `xirr_valuation_date` qui **change de règle sans changer
de type**. C'est le cas le plus traître de la liste : un consommateur qui
comparait ce champ à `new Date()` doit savoir qu'il ne le peut plus.

Le compteur d'outils MCP ne bouge pas : **41**. La description de
`portfolio_benchmark` est corrigée d'un mot (`portfolio.window_days` ->
`portfolio.xirr_window_days`), la garantie qu'elle porte étant maintenant
vérifiable dans le payload.

### 8.10 Ce que cette PR ne fait PAS

- **La première dette du §7.5 reste ouverte.** Cette PR ne traite que la
  seconde, celle qui bloquait la PR 19 front.
- **Rien n'est touché hors de ces trois points.** En particulier
  `/portfolio/history` et `/portfolio/risk` gardent leurs propres règles de
  datation (`as_of` à la clôture), qui ne souffraient pas du défaut : elles se
  datent déjà d'une séance, pas d'un calendrier.
- **Le glissement n'est pas supprimé, il est déplacé au bon endroit.** Le taux
  bougera toujours d'un jour à l'autre — mais seulement quand un prix aura
  bougé, ce qui est exactement ce qu'un rendement doit faire.

---

### 8.11 #73 — vérifiée en production, et les deux dettes sont closes

```
#73  state=MERGED   mergedAt=2026-08-23T14:24:02Z   mergeCommit=d174d8dd
main 3f3e308 -> d174d8d  "fix(portfolio): date the XIRR by its prices, not by the calendar (#73)"
PR ouvertes restantes : 0
```

**Déploiement prouvé au premier appel, des deux côtés** : `portfolio_summary`
passe **v8 → `"v9"`** et `portfolio_benchmark` **v1 → `"v2"`**. Deux versions de
forme dans la même PR, donc deux détecteurs indépendants — les deux ont basculé
ensemble.

#### `/summary` — les six champs qui devaient changer, et rien d'autre

```
shape_version                      "v9"
totals.xirr                        0.4770327117617491     -> 47,7033 %
totals.xirr_window_days            171
totals.xirr_valuation_date         "2026-08-21"
totals.xirr_amounts_reconstructed  ABSENT
totals.xirr_amounts_without_net_cash_flow  4
totals.xirr_annualisation_caveat   "... à partir d'une fenêtre de 171 jours ..."
```

**`xirr_valuation_date` vaut le vendredi 21/08 alors que l'appel est fait le
dimanche 23/08.** C'est exactement le correctif : la date suit les
`price_priced_at` des lignes — `2026-08-21T20:00:02Z` (RIO),
`15:35:43Z` (AIXA), `20:00:03Z` (EOG), `20:00:00Z` (TMDX) — dont le maximum
tombe le 21/08. Avant, le payload servait `2026-08-23` et 173 jours.

Le taux remonte de **46,8155 % à 47,7033 %**, soit les **+0,8878 point** que le
§8.2 avait mesurés hors production. Il ne s'agit pas d'un gain : c'est le
glissement de deux nuits de calendrier qui est retiré.

#### `/benchmark` — et une prévision à corriger

```
shape_version              "v2"
valuation_date             "2026-08-21"
xirr_window_days           171          (racine)
portfolio.xirr_window_days 171          (bloc portfolio)
window_days                ABSENT aux deux niveaux
amounts_reconstructed      ABSENT
amounts_without_net_cash_flow  4
portfolio.xirr             0.4770327117617491    -> 47,7033 %
benchmark.xirr             0.3857222681969922    -> 38,5722 %
delta_annualized_pt        9.131044356475693
```

**Le delta servi est +9,1310 pt, et non les « environ +11,3 pt » annoncés avant
le déploiement.** L'annonce était fausse et la cause est identifiable : les
+11,306 pt du §8.7 viennent de la **fixture** `closes_2026_08_21.json`, dont la
dernière clôture ISDW.L est celle du **20/08 (68,94)**. La production dispose de
celle du **21/08 (69,32)**, donc un benchmark plus haut et un écart plus étroit.

Et le chiffre servi n'est pas seulement plausible, il était **prédit** : la
ligne B de la décomposition du §7.11 — calculée à la main, hors code, deux
jours plus tôt — donnait `ptf 47,7033 % · bmk 38,5722 % · delta +9,1310 pt`.
La production sert `47,70327 % · 38,57223 % · 9,131044`. **Identique à la
sixième décimale.** Un calcul fait à la main sur la date des prix prédit
exactement ce que le code corrigé rend ; c'est la meilleure confirmation
disponible que le correctif fait ce qu'il annonce et rien de plus.

**Le contrôle qui prouve qu'aucun PRIX n'a bougé**, en comparant au relevé
§7.11 du même dimanche :

| champ | §7.11 (v1) | maintenant (v2) |
|---|---|---|
| `benchmark.units` | `3.5788450095724316` | **identique** |
| `benchmark.first_price_native` | `59.021053314208984` | **identique** |
| `benchmark.last_price_native` | `69.31999969482422` | **identique** |
| `benchmark.final_value_eur` | `212.43565234301056` | **identique** |
| `portfolio.final_value_eur` | `217.21106417798978` | **identique** |
| `delta_value_eur` | `4.775411834979224` | **identique** |
| `valuation_date` | `2026-08-23` | `2026-08-21` |
| fenêtre | `173` | `171` |
| `delta_annualized_pt` | `8.943019475699355` | `9.131044356475693` |

**Six chiffres de marché inchangés, trois chiffres de datation qui changent.**
L'écart en euros — 4,78 € — ne bouge pas d'un centime ; seule son annualisation
bouge. C'est la définition même de ce que la PR corrigeait.

#### Le contrôle de stabilité : deux appels, six minutes d'écart

Un dimanche, aucun prix ne peut bouger : c'est la seule fenêtre où « le taux
n'a pas changé » est une affirmation **vérifiable** plutôt qu'une chance.

```
appel 1   2026-08-23T14:34:10Z
appel 2   2026-08-23T14:39:52Z        ecart ~5 min 40 s
```

L'écart dépasse largement le **TTL de 60 s** du cache prix (`pricing.cache_-
ttl_seconds`), donc le second appel a bel et bien redemandé ses cotations à
yfinance — ce n'est pas un cache rejoué.

```
                          appel 1                 appel 2
xirr                      0.4770327117617491      0.4770327117617491
xirr_valuation_date       "2026-08-21"            "2026-08-21"
xirr_window_days          171                     171
```

**Identiques bit à bit.** Avant correctif, ces deux appels auraient déjà rendu
le même chiffre — la bascule se faisait à minuit UTC, pas à la minute — mais
c'est précisément ce qui rendait le défaut difficile à voir : il ne se
manifestait qu'entre deux journées, jamais dans une session de travail. Ce
contrôle vaut donc surtout comme **base de référence** : il pourra être rejoué
lundi, quand la date calendaire aura changé et pas la dernière clôture, et
c'est là qu'il mordra.

#### Contrôle négatif complet contre le §7.13

| champ | §7.13 (v8) | v9 | écart |
|---|---|---|---|
| `fees_eur` | `11.989266922825076` | idem | **0** |
| `fees_by_currency` | `{"USD": 10.43…, "EUR": 3}` | idem | **0** |
| `gross_invested_eur` | `327.93805243152605` | idem | **0** |
| `fees_pct_of_gross_invested` | `0.036559547859510606` | idem | **0** |
| `fees_worst_order.ratio` | `38.29503829503829` | idem | **0** |
| `concentration.hhi` | `0.2719545237794008` | idem | **0** |
| `concentration.effective_lines` | `3.6770853674460735` | idem | **0** |
| `concentration.max_weight` | `0.3726982503122689` | idem | **0** |
| `currency_exposure` EUR / USD | `0.17375393728090008` / `0.8262460627191` | idem | **0** |
| `dividends_reconciliation` | 5 / 4 / 0 / 1 | 5 / 4 / 0 / 1 | **0** |
| `pending_gross_by_currency` | `{"USD": 1.1429554976999998}` | idem | **0** |
| `cash_eur` / `cash_unavailable_reason` | `null` / `unrepresentable_movements` | idem | **0** |
| `cash_diagnostics.computed_eur` | `-9.176959512544252` | idem | **0** |
| `cash_diagnostics.pockets_native` | `{"EUR": 43.85…, "USD": -64.61…}` | idem | **0** |
| `invested_eur` / `current_value_eur` | `185.93937180426474` / `217.21106417798978` | idem | **0** |
| `total_pnl_eur` / `total_pnl_pct` | `32.22212045153779` / `0.17329369320155322` | idem | **0** |
| `xirr_cash_flows` / `xirr_first_cash_flow` | 22 / `2026-03-03` | idem | **0** |

Et par ligne : les quatre `current_price_native` (105,30 · 37,69 · 153,05 ·
94,77), les quatre `price_priced_at`, les quatre `weight`, les quatre
`recorded_pct_of_gross` — **tous inchangés**. `age_days` du `pending` RIO reste
à **9** : le compteur suit toujours le calendrier, comme il le doit, et c'est le
contrôle qui montre que le correctif n'a pas figé ce qui devait continuer de
bouger.

**Le correctif n'a touché que ce qu'il annonçait.**

#### Les deux dettes du §7.5 sont closes

1. La dette **priorité 1**, bloquante pour la PR 19 front — le XIRR daté du
   calendrier — est corrigée et vérifiée en production.
2. La scorie `xirr_window_days` du §7.11 est corrigée : le nom cité par le 4ᵉ
   caveat existe désormais dans le payload qui le cite, aux deux niveaux.

Reste la **première** dette du §7.5, hors périmètre de cette PR, et le chantier
chiffré par `#71` : les **108,43 €** d'écart de trésorerie, dont le terme
dominant est la conversion de devise interne au courtier.

#### Ce qu'il faudra regarder lundi

Le contrôle qui mordra vraiment est celui du **lendemain d'une séance** :
`xirr_valuation_date` doit alors valoir le **lundi 24/08** dès que les prix de
la séance sont servis, et pas avant. Deux erreurs symétriques restent possibles
et aucune n'est encore observée : une date qui n'avancerait plus du tout
(fenêtre gelée, taux qui ne bouge plus jamais), ou une date qui avancerait
pendant la séance sur des prix partiels. Le premier appel de lundi tranche les
deux.

---

### 8.12 Le contrôle du lendemain, rejoué neuf jours plus tard

Le §8.11 se terminait sur ce qu'il fallait regarder lundi 24/08. Il a été fait
le **mercredi 02/09 à 17:45-17:48 UTC**, soit neuf jours calendaires plus tard.
Le retard **renforce** le contrôle au lieu de l'affaiblir : la question posée
était « la date avance-t-elle avec les séances », et on l'interroge sur **huit
séances** au lieu d'une, sans qu'aucune intervention n'ait eu lieu entre les
deux relevés — dernier commit du dépôt `1aba004`, dernière écriture en base
`2026-08-22T12:17:54Z`.

#### La date a suivi les séances

| champ | 23/08 (§8.11) | 02/09 | écart |
|---|---|---|---|
| `xirr_valuation_date` | `2026-08-21` | `2026-09-02` | **+8 séances** |
| `xirr_window_days` | 171 | **183** | +12 jours calendaires |
| `xirr_first_cash_flow` | `2026-03-03` | idem | 0 |
| `shape_version` | `v9` | idem | 0 |

Les huit séances sont celles que `/portfolio/history` énumère après le 21/08 —
24, 25, 26, 27, 28, 31/08 puis 01 et 02/09 — et 2026-03-03 + 183 jours tombe
bien le 02/09. **La première erreur symétrique redoutée au §8.11, la fenêtre
gelée, est écartée sans ambiguïté** : la date n'est pas restée sur le 21/08.

#### Elle ne vaut PAS la dernière séance close, et c'est exactement la règle

L'attendu posé avant la mesure était `2026-09-01`, la dernière séance US close.
Ce n'est pas ce qui est servi, et le payload dit pourquoi tout seul :

```
pricing.mode          "live"
RIO   price_priced_at 2026-09-02T17:45:34Z   market_state REGULAR
EOG   price_priced_at 2026-09-02T17:45:36Z   market_state REGULAR
TMDX  price_priced_at 2026-09-02T17:45:06Z   market_state REGULAR
AIXA  price_priced_at 2026-09-02T15:37:48Z   market_state POST
                                             -> XETRA clot a 15:30 UTC
max des quatre dates -> 2026-09-02
```

Le relevé est pris **séance US ouverte**. `priced_valuation_date` prend le
maximum des horodatages réellement servis : il tombe le 02/09. La ligne XETRA
est cohérente de son côté — 15:37:48Z est bien postérieur à la clôture de
Francfort, donc c'est la clôture du jour et non une bougie partielle.

Le contrôle croisé qui nomme la différence sans l'inventer : `/portfolio/risk`,
appelé dans la même minute, sert `as_of: "2026-09-01"` et
`weights_priced_at: "as_of_close"`. **Deux endpoints, deux dates, chacun disant
laquelle il est** — c'est la séparation posée par le `CLAUDE.md`, et elle tient.
`2026-09-01` était donc la bonne réponse à une autre question que celle que
`/summary` pose.

#### La deuxième erreur symétrique n'en est pas une

Le §8.11 redoutait « une date qui avancerait pendant la séance sur des prix
partiels ». C'est littéralement ce qu'on observe, et ce n'est pas un défaut :
la valeur terminale servie **est elle-même** la valorisation live de 17:45 —
`current_value_eur` est la somme des quatre `current_price_native` portant ces
mêmes horodatages. Numérateur et dénominateur reposent sur le même instant.

La formulation du §8.11 supposait implicitement une lecture **hors séance**, la
seule où `current_value_eur` est une somme de clôtures. En séance, dater la
fenêtre du 01/09 en servant une valeur du 02/09 raccourcirait la fenêtre d'un
jour sous une valeur plus fraîche — donc **gonflerait** le taux annualisé.
C'est exactement l'approximation que le choix de `max` au §8.3 refuse. Le
comportement servi est celui qui ne flatte pas.

#### Ce que ce relevé ne tranche PAS, et qui l'a déjà été

Le 02/09, la date des prix et la date calendaire **coïncident**. Ce relevé seul
ne distingue donc pas « la date suit les prix » de « la date suit le
calendrier » : les deux rendraient `2026-09-02`. C'est le relevé du dimanche
23/08 qui a tranché ce point-là, en servant `2026-08-21` contre un calendrier
au `2026-08-23`.

**Les deux moitiés sont complémentaires, et il fallait les deux** : le 23/08 a
prouvé la règle, le 02/09 prouve qu'elle n'a pas figé la fenêtre. Aucune ne se
suffit — une règle juste appliquée une fois puis gelée rendrait le même chiffre
pour toujours, et une date qui avance sans suivre les prix est le défaut
d'origine.

#### Les deux horloges, dans le même payload

Le contrôle le plus net tient en une ligne, et il était déjà armé au §8.11 : le
dividende RIO détaché le 2026-08-14 y portait `age_days: 9`. Il porte
aujourd'hui **19**, soit exactement les 10 jours calendaires écoulés depuis, et
son statut reste `pending` (fenêtre de règlement 60 jours).

```
compteur calendaire   age_days             9 -> 19   (+10 jours calendaires)
compteur de marche    xirr_window_days   171 -> 183  (+8 seances, 12 jours)
```

**Deux compteurs, deux horloges, dans le même objet JSON, et chacun a suivi la
sienne.** Le correctif n'a pas figé ce qui devait continuer de bouger, et n'a
pas mis au calendrier ce qui devait suivre le marché.

#### Le taux servi et la valeur terminale

```
totals.xirr                 0.21004403793025206   -> 21,0044 %
totals.current_value_eur    203.9829125700308     -> 203,98 EUR
fx_rate_eurusd              1.1592858   (spot yfinance, 2026-09-02T17:45:53Z)
```

Contre le 23/08 : **47,7033 %** et **217,21 €**. **Aucune décomposition de
l'écart n'est tentée, et c'est délibéré** : neuf jours de marché séparent les
deux relevés — huit séances de prix, un change passé de 1,1693 à 1,1593, une
fenêtre allongée de 12 jours, et l'annualisation qui amplifie sur 183 jours.
Ces termes ne se séparent pas à partir de deux relevés ; les isoler demanderait
de rejouer chaque séance, ce qu'aucune lecture ponctuelle ne permet. La
décomposition du §8.2 était lisible parce qu'**un seul terme y bougeait** ; ici
ils bougent tous. Le chiffre est servi, pas expliqué.

#### `/benchmark` — la même date, et deux centimes qui s'expliquent

```
valuation_date              "2026-09-02"        identique a /summary
xirr_window_days            183                 racine ET bloc portfolio
portfolio.xirr              0.21016522154064543 -> 21,0165 %
portfolio.final_value_eur   203.99062302081006
benchmark.xirr              0.3264633904142792  -> 32,6463 %
delta_annualized_pt         -11.629816887363376
```

La **date** est identique à celle de `/summary` : c'est la garantie du §8.3,
`_priced_day_from_summary` la lit au lieu de la recalculer. La **valeur**
diffère de 0,0077 € parce que les deux payloads ont été demandés à ~90 s
d'écart, au-delà du TTL de 60 s du cache prix : chacun a redemandé ses
cotations en séance ouverte. Ce n'est pas une divergence de calcul, ce sont deux
instants — et la date, elle, ne peut pas diverger par construction.

Le portefeuille est désormais **derrière** son benchmark de 11,63 points
annualisés, contre +9,13 le 23/08. Même remarque que ci-dessus : deux relevés
ne décomposent pas ce renversement.

#### Contrôle d'intégrité après l'absence

```
portfolio_transactions   26 lignes   derniere ecriture 2026-08-22T12:17:54Z
RIO   0.54168507      AIXA  1.00136051
EOG   0.37901706      TMDX  0.9975679

shape_version   summary v9   risk v5   benchmark v3   history v1
```

Les quatre quantités sont celles de la Phase 0 au chiffre près, donc l'empreinte
de position n'a pas bougé et la comparaison au §8.11 est légitime. Les quatre
versions de forme sont celles attendues : **aucun déploiement n'a eu lieu
pendant l'absence**, et les quatre payloads servis sont bien ceux dont ce
document décrit la forme.

Inchangé aussi, et c'est voulu : `cash_eur` reste `null` avec
`cash_unavailable_reason: "unrepresentable_movements"`. La dette de trésorerie
du §7.5 n'a pas été touchée et ne le sera pas par ce contrôle.

#### Ce que ce contrôle ne prouve pas

Qu'il n'existe pas un troisième défaut de datation en dehors des deux erreurs
symétriques nommées. Il prouve que la date avance avec les séances et qu'elle se
cale sur les prix servis ; il ne dit rien de ce que le front affiche, ni des
108,43 € d'écart de trésorerie.

**Le contrôle post-#73 est clos.** Les deux moitiés sont acquises : la règle
(23/08) et sa permanence (02/09).

---

## 9. PR HORS CHAÎNE — le benchmark sert sa COURBE, pas seulement ses bornes

Demandée par la Phase 0 de la **PR 19 front**, qui en dépend et ne peut pas
démarrer sans elle.

### 9.1 Le constat, et pourquoi il bloque

`/portfolio/benchmark` en `v2` ne servait que des scalaires **terminaux** :

```
benchmark.units                3.5788450095724316     <- compte FINAL
benchmark.first_price_native   59.021053314208984     <- une borne
benchmark.last_price_native    69.31999969482422      <- l'autre borne
benchmark.final_value_eur      212.43565234301056     <- un point
```

Aucun `points[]`. Superposer la courbe du benchmark à celle de
`/portfolio/history` — l'item 1 de la PR 19 — demandait donc au front de
**rejouer les 21 flux lui-même** : racheter des parts à chaque date de flux,
convertir USD→EUR jour par jour, accumuler. `units` étant le compte *final*,
rien ne s'en déduit ; les deux `*_price_native` sont deux bornes, pas une série.

Deux raisons de refuser, et la seconde est la vraie :

1. Le front n'a pas le droit de faire un calcul financier — tout chiffre affiché
   doit venir d'un champ servi.
2. Surtout, ce serait une **seconde implémentation de la même règle**. Le jour
   où l'une des deux traiterait un cas que l'autre ignore — une séance rendue à
   `NaN`, un jour férié d'une place et pas de l'autre — les deux courbes
   divergeraient et **rien dans aucun des deux payloads ne le signalerait**.
   C'est exactement le défaut que `_priced_day_from_summary` avait fermé au §8
   sur la date de valorisation.

La série est donc servie par le module qui décide déjà des unités.

### 9.2 Phase 0 — la série mesurée HORS CODE, avant d'en écrire une ligne

Reconstruction indépendante : `yfinance` en direct, les 21 flux réécrits à la
main depuis `/portfolio/transactions`, aucun module du dépôt importé. Le but est
d'avoir un oracle qui ne partage aucun bug avec le code à écrire.

```
flux reconstruits          21           (26 transactions - 5 DEPOSIT)
ISDW.L                    126 clôtures  2026-02-23 -> 2026-08-21
EURUSD=X                  130 taux      2026-02-23 -> 2026-08-21
calendrier /history       123 séances   2026-03-03 -> 2026-08-21

points construits         123
points reportés (ISDW.L)    3
fx_max_staleness_days       0
unités finales            3.5788450095724316
```

**L'invariant terminal, vérifié avant d'écrire le code :**

```
dernier point calculé      212.43565234301056
final_value_eur servi      212.43565234301056
écart relatif              0.000e+00        (cible < 1e-9)
```

Et les trois autres scalaires se reproduisent au bit près : `units`
`3.5788450095724316`, `first_price_native` `59.021053314208984`,
`last_price_native` `69.31999969482422`. Un calcul qui ne partage rien avec le
module retrouve exactement ce que le module sert — la simulation est donc bien
déterministe et reproductible depuis ses seules entrées.

**Les trois dates sondées :**

| date | `units` | cours ISDW.L | daté du | change | `value_eur` |
|---|---|---|---|---|---|
| 2026-03-16 | 1,542476 | 58,483681 | 16/03 | 1,143511 | **78,888347** |
| 2026-05-25 | 2,807773 | 65,919998 | **22/05** | 1,164226 | **158,979832** |
| 2026-08-21 | 3,578845 | 69,320000 | 21/08 | 1,167815 | **212,435652** |

Le point du 25/05 est celui qui vaut d'être sondé : Londres est fermée
(Spring Bank Holiday), le portefeuille cote, et la courbe porte donc un cours du
**vendredi 22**. Sans drapeau, ce point serait indiscernable d'un point coté.

**Les trois séances reportées, et leur ampleur :**

```
2026-04-06  <- 2026-04-02   4 jours   (lundi de Pâques, LSE fermé)
2026-05-04  <- 2026-05-01   3 jours   (Early May Bank Holiday)
2026-05-25  <- 2026-05-22   3 jours   (Spring Bank Holiday)
```

**Bornes de la série** : min 71,7432 € (premier point), max 247,7741 €, dernier
212,4357 €. Le maximum n'est **pas** la fin : il tombe le 05/08, jour de l'achat
TMDX — un versement, pas un sommet de marché. `/portfolio/history` fait le même
saut le même jour (235,62 €). C'est ce fait qui a décidé de servir `units` par
point (§9.4).

### 9.3 Le calendrier est LU, pas reconstruit

`get_portfolio_benchmark` appelle `get_portfolio_history` et prend ses dates :

```python
history = await self.get_portfolio_history(db, until=as_of)
calendar = [date.fromisoformat(p["date"]) for p in history["points"]]
```

Trois options ont été pesées :

| option | conséquence |
|---|---|
| calendrier propre au benchmark, bâti sur ISDW.L | 126 dates LSE contre 123 dates portefeuille : **deux abscisses différentes**, superposition fausse |
| règle UNION ré-implémentée ici | même règle, deux codes — le cas de divergence du §9.1 |
| **calendrier de `/history` lu tel quel** | « mêmes dates » devient une **identité**, pas une coïncidence à re-vérifier |

La troisième est retenue. Le coût est réel et assumé : `/benchmark` déclenche
désormais la collecte de `/history` (7 séries de clôtures + le plan de splits),
en plus de celle de `/summary`. Les deux passent par le cache du client
yfinance, et l'axe partagé ne peut pas dériver.

L'axe est ensuite **borné à la date de valorisation** et se termine dessus :
les deux taux ne sont comparables que datés du même jour (§8), et le dernier
point doit être `final_value_eur`, pas la valeur d'une séance postérieure.

### 9.4 Ce que porte chaque point, et pourquoi trois champs et pas un

```json
{"date": "2026-08-05", "value_eur": 247.774, "units": 4.211402, "carried_forward": false}
```

- **`value_eur`** — `null` et jamais `0` quand aucun cours n'est exploitable.
  Un jour sans cours ne vaut pas zéro : on ignore ce qu'il vaut, et un `0`
  ferait plonger la courbe.
- **`units`** — le compte de parts, parce qu'une courbe de **valeur** saute
  quand on verse. Mesuré : `182,91 € -> 247,77 €` du 04 au 05/08, soit **+35 %
  en une séance**. Sans le compte de parts, ce bond se lit comme un mouvement
  de marché ; avec lui, on voit que ce sont les parts qui ont augmenté, pas le
  cours. Le 06/08 deux ventes ramènent la courbe à 210,53 €, même mécanique en
  sens inverse. C'est l'équivalent de `lines_held` dans `/portfolio/history`.
- **`carried_forward`** — un **booléen**, là où `/history` sert `stale_lines`,
  une liste. La différence de forme dit la différence de fond : `/history` suit
  sept lignes et doit nommer lesquelles sont reportées, le benchmark n'en a
  qu'une.

Les drapeaux ne se recopient pas d'un endpoint à l'autre, et c'est vérifiable :
les deux courbes reportent des **jours différents**. Le 01/05, le 19/06 et le
03/07 sont fériés pour une place du portefeuille et pas pour Londres ; le 04/05
est le Early May Bank Holiday britannique, où le portefeuille cote encore.

### 9.5 Le report n'est PAS borné ici — décision, pas oubli

`/portfolio/history` borne à `MAX_CARRY_FORWARD_DAYS = 10`. La courbe du
benchmark ne borne pas, et utilise le `_close_at` que ce module applique déjà à
chaque date de flux et à la date de valorisation.

La raison est que le cap de `/history` répond à un problème que le benchmark
n'a pas. Là-bas, **une ligne** peut être suspendue des semaines pendant que le
reste du portefeuille cote : reporter sa dernière clôture produirait une courbe
lisse et fausse sur une composante, **invisible dans la somme**. Ici il n'y a
qu'une ligne, et c'est le même `_close_at` qui décide déjà de
`last_price_native` et de `final_value_eur`. Borner la courbe en laissant sa
valeur terminale non bornée créerait deux règles dans un module qui n'en a
qu'une, et ferait diverger le dernier point du chiffre servi juste à côté —
c'est-à-dire **casser l'invariant que ce bloc existe pour tenir**.

Le report reste **signalé** point par point. Et sur les données réelles les deux
règles **coïncident** : le pire report mesuré est de **4 jours**, très en deçà
de 10. La décision ne change donc rien aujourd'hui ; elle décrit ce qui se passe
le jour où elles cesseraient de coïncider, et un test l'épingle.

### 9.6 L'invariant terminal tient PAR CONSTRUCTION

`build_series` et `simulate` partagent `_close_at` et la même arithmétique, et
l'axe se termine sur la date de valorisation. Le dernier point n'est donc pas
*recollé* sur `final_value_eur` : il **est** le même calcul.

Mesuré sur la fixture (`closes_2026_08_21.json`) :

```
final_value_eur (simulate)   211.27106163539054
dernier point   (série)      211.27106163539054
écart relatif                0.000e+00
units dernier point          3.5788440337401437  == benchmark.units
```

Nul au bit près, pas seulement sous le seuil de 1e-9. Le test assère les deux :
le seuil demandé, et l'égalité stricte réellement obtenue.

> La fixture sert 211,27 € là où la production sert 212,44 €, et c'est attendu :
> sa dernière clôture ISDW.L est celle du **20/08 (68,94)**, la production a
> celle du **21/08 (69,32)** — le même écart que le §8.11 avait relevé.
> Effet secondaire utile : sur la fixture, le point terminal est lui-même
> **reporté**, ce qui exerce le chemin `carried_forward` jusque sur le dernier
> point.

### 9.7 Contrôle négatif — v2 → v3 est un AJOUT PUR

Les deux payloads régénérés avec les **mêmes** doubles, les mêmes 26
transactions et les mêmes prix, une fois sur `main` et une fois sur la branche,
puis comparés champ à champ.

```
AJOUTÉS  : calendar_rule, carried_forward_points, fx_max_staleness_days,
           fx_rule, fx_source, points, sessions        (7)
RETIRÉS  : (aucun)
MODIFIÉS : shape_version                               (1, "v2" -> "v3")
```

Les **20 champs de v2, valeur par valeur** :

| champ | valeur | écart |
|---|---|---|
| `portfolio.xirr` | `0.4770327117617491` | **0** |
| `portfolio.final_value_eur` | `217.21106417798978` | **0** |
| `portfolio.xirr_window_days` / `first_cash_flow` | `171` / `2026-03-03` | **0** |
| `benchmark.xirr` | `0.3639719798507969` | **0** |
| `benchmark.units` | `3.5788440337401437` | **0** |
| `benchmark.first_price_native` | `59.021053` | **0** |
| `benchmark.last_price_native` | `68.940002` | **0** |
| `benchmark.final_value_eur` | `211.27106163539054` | **0** |
| `delta_annualized_pt` | `11.306073191095223` | **0** |
| `delta_value_eur` | `5.940002542599245` | **0** |
| `valuation_date` / `xirr_window_days` | `2026-08-21` / `171` | **0** |
| `cash_flows` / `amounts_without_net_cash_flow` | `21` / `4` | **0** |
| `horizon_warning` / `horizon_warning_below_days` | `true` / `365` | **0** |
| `method` / `price_series` | `same_cash_flows_same_dates` / `close_total_return` | **0** |
| `base_currency` / `benchmark_symbol` / `_currency` / `_name` | EUR / ISDW.L / USD / … | **0** |
| `caveats` (4) / `benchmark_rationale` / `annualized` | inchangés | **0** |

`delta_annualized_pt` vaut `11.306073191095223` — **exactement** le chiffre du
contrôle négatif du §8.7, repris tel quel. Si la courbe avait déplacé quoi que
ce soit de ce qu'elle est censée seulement décrire, ce nombre aurait bougé.

**Taille du payload** : 15 555 octets, dont 13 672 pour les 123 points. Le
plafond MCP est de 200 Ko ; `/benchmark` en occupe **7,8 %**.

### 9.8 Suite complète

Même invocation qu'au §8.8 :

```
1122 passed, 53 skipped, 10 deselected, 6 warnings in 227.10s (0:03:47)
```

Attendu **1 114 + 8** :

- **1 114** est le compte du §8.8, après `#73` ;
- **8** sont les tests ajoutés, tous dans `tests/test_portfolio_benchmark.py` :
  l'invariant terminal ; l'axe identique à celui de `/history` date pour date ;
  le report signalé et non lissé, avec le contrôle que les deux courbes
  reportent des jours différents ; `units` qui distingue un versement d'un
  mouvement de marché ; les champs de datation toujours présents, y compris sur
  une courbe vide ; `null` contre `0` sur un benchmark en euros ; le report non
  borné et sa raison ; le contrôle négatif de forme.

**Aucun test perdu, aucun test modifié, aucun test réseau ajouté**, `skipped` et
`deselected` identiques au relevé du §8.8.

Suite **réseau comprise** : `1 129 passed, 1 failed, 55 skipped`. L'unique échec
est `test_risk_network.py::test_live_risk_payload_serves_both_blocks`, qui
assère `shape_version == "v1"` sur `/portfolio/risk` quand la production sert
`"v4"`. **Il échoue à l'identique sur `main`** (vérifié dans un worktree), il
porte sur un endpoint que cette PR ne touche pas, et il est donc **antérieur et
étranger** à ce travail. À traiter séparément.

### 9.9 Diffstat et version de forme

```
 app/mcp_tools_data.py               |   8 ++
 app/services/portfolio_benchmark.py | 223 ++++++++++++++++++++++++++++++++++--
 app/services/portfolio_service.py   |  28 +++++
 tests/test_portfolio_benchmark.py   | 215 ++++++++++++++++++++++++++++++++++
 4 files changed, 466 insertions(+), 8 deletions(-)
```

`BENCHMARK_SHAPE_VERSION` **v2 → v3**. Bump **documentaire** — la constante
n'entre dans aucune clé de cache, le payload étant reconstruit à chaque appel —
mais c'est un changement de contrat, même s'il n'est qu'additif : sept champs
apparaissent, et un consommateur qui itérait sur les clés de la racine en verra
sept de plus.

Le compteur d'outils MCP ne bouge pas : **41**. La description de
`portfolio_benchmark` gagne le paragraphe qui annonce `points`, son calendrier
partagé et les trois champs de chaque point.

`CALENDAR_RULE` et `FX_RULE` sont **importés** de `portfolio_history`, jamais
recopiés — même discipline que `HORIZON_WARNING_BELOW_DAYS`, importé de
`xirr.py`. Deux endpoints qui nomment « union » deux calendriers construits
séparément finiraient par mentir tous les deux.

### 9.10 Ce que cette PR ne fait PAS

- **Elle ne touche à aucun chiffre de v2.** Le §9.7 le vérifie champ à champ :
  ni les deux XIRR, ni le delta, ni les unités, ni les bornes de cours.
- **Elle ne touche pas `/portfolio/history`.** Le module est lu — ses deux
  constantes de règle sont importées — et son payload est inchangé.
- **Elle ne sert pas la courbe du benchmark en devise native.** Les points sont
  en EUR, comme `/portfolio/history`, parce que la superposition n'a de sens
  que sur une échelle commune. Une série en USD serait une autre question.
- **Elle ne borne pas la fenêtre.** `period_requested` reste ce que
  `period_covering` décide ; aucun paramètre `?period=` n'est ajouté, ni ici ni
  sur `/history`.
- **Elle ne débloque pas à elle seule la PR 19 front.** Elle ferme l'item 1 ;
  les items 2 à 5 étaient déjà servis par `v2` et par `/summary`.

---

### 9.11 #74 — vérifiée en production, et la PR 19 front est débloquée

```
#74  state=MERGED   mergedAt=2026-08-23T15:19:29Z   mergeCommit=5f8de983
main b0d14ce -> 5f8de98  "feat(portfolio): the benchmark serves its curve, not only its bounds (#74)"
PR ouvertes restantes : 0
```

**Déploiement prouvé par le détecteur de forme** : `portfolio_benchmark` passe
**v2 → `"v3"`**. Un premier appel juste après le merge servait encore `"v2"` sans
`points` — le décalage est celui du déploiement Railway, pas un doute sur la
livraison.

#### La courbe, et ses bornes

```
shape_version              "v3"
sessions                   123
calendar_rule              "union"
fx_source                  "yfinance"
fx_rule                    "backward_lookup"
fx_max_staleness_days      0
carried_forward_points     3
points sans valeur         0
```

Les cinq champs de datation demandés sont **tous présents**, et
`fx_max_staleness_days` vaut `0` — un fait mesuré (« un taux a servi, et il
était du jour même »), à ne pas confondre avec le `null` d'un portefeuille
intégralement en euros.

**Le premier point**, collé tel quel :

```json
{"date": "2026-03-03", "value_eur": 71.74320867311131,
 "units": 1.4218655113682415, "carried_forward": false}
```

**Le dernier point contre le chiffre déjà servi à côté de lui :**

```
dernier point .value_eur     212.43565234301056
benchmark.final_value_eur    212.43565234301056
égalité stricte              True         <- au bit, pas seulement sous 1e-9
dernier point .units         3.5788450095724316
benchmark.units              3.5788450095724316   <- identiques
```

L'invariant tient donc en production comme il tient dans la suite : par
construction, parce que `build_series` et `simulate` partagent `_close_at`.

#### Les trois points reportés, et l'écart avec la fixture

```
2026-04-06   lundi de Pâques            LSE fermé, XETRA et NYSE ouverts
2026-05-04   Early May Bank Holiday     LSE fermé, XETRA et NYSE ouverts
2026-05-25   Spring Bank Holiday        LSE fermé, XETRA et NYSE ouverts
```

Exactement les trois séances que la Phase 0 §9.2 avait mesurées à la main, avant
tout code.

**La suite compte 4 et la production 3, et l'écart s'explique par une date.** La
fixture `closes_2026_08_21.json` s'arrête à la clôture ISDW.L du **20/08
(68,94)** ; son point terminal du 21/08 est donc lui-même reporté, et entre dans
le compte. La production dispose de la clôture du **21/08 (69,32)** — celle que
`last_price_native` sert — donc son point terminal est coté et n'est pas
compté. `3 + 1 = 4` : les deux comptes disent la même chose sur deux jeux de
données qui ne s'arrêtent pas au même jour. C'est le même décalage que le §8.11
avait déjà relevé entre les deux deltas, et le §9.6 l'annonçait.

#### Sondage — un point recalculé HORS CODE

`2026-06-15`, recalculé depuis `yfinance` et les 21 flux réécrits à la main,
sans importer un seul module du dépôt :

```
cours ISDW.L 2026-06-15   68.05000305175781   (daté du 15/06, non reporté)
change EUR/USD            1.1603081226348877  (daté du 15/06)

unités recalculées        3.1078482286409432
unités servies            3.1078482286409432
valeur recalculée         182.26975862511068
valeur servie             182.26975862511068

écart relatif             0.000e+00           (cible < 1e-9)
```

**Nul au bit.** Neuf autres points échantillonnés — le premier, le dernier, les
trois reportés, le 16/03, et le triplet 04–05–06/08 qui encadre le pic — sont
comparés à la série mesurée en Phase 0 : **pire écart relatif `0.000e+00`** sur
les dix.

Le triplet mérite d'être écrit, parce que c'est lui qui justifie de servir
`units` par point :

| date | `value_eur` | `units` |
|---|---|---|
| 2026-08-04 | 182,912836 | 3,106319 |
| 2026-08-05 | **247,774114** | **4,211403** |
| 2026-08-06 | 210,529582 | 3,583453 |

`+35 %` puis `−15 %` en deux séances, sans qu'aucun cours ne fasse cela : le
05/08 le portefeuille achète TMDX et le benchmark simulé achète la même somme de
parts ; le 06/08 deux ventes VOXR les revendent. Sans le compte de parts, ces
deux marches se liraient comme du marché.

#### Contrôle négatif — les champs de v2, contre le relevé §8.11

**26 valeurs comparées, 0 écart.** Elles couvrent les 20 clés racine de v2, les
deux blocs `portfolio` et `benchmark` étant dépliés :

| champ | valeur | contre §8.11 |
|---|---|---|
| `portfolio.xirr` | `0.4770327117617491` | **0** |
| `portfolio.final_value_eur` | `217.21106417798978` | **0** |
| `portfolio.xirr_window_days` / `first_cash_flow` | `171` / `2026-03-03` | **0** |
| `benchmark.xirr` | `0.3857222681969922` | **0** |
| `benchmark.final_value_eur` | `212.43565234301056` | **0** |
| `benchmark.units` | `3.5788450095724316` | **0** |
| `benchmark.first_price_native` | `59.021053314208984` | **0** |
| `benchmark.last_price_native` | `69.31999969482422` | **0** |
| `delta_annualized_pt` | `9.131044356475693` | **0** |
| `delta_value_eur` | `4.775411834979224` | **0** |
| `valuation_date` / `xirr_window_days` | `2026-08-21` / `171` | **0** |
| `cash_flows` / `amounts_without_net_cash_flow` | `21` / `4` | **0** |
| `horizon_warning` / `horizon_warning_below_days` | `true` / `365` | **0** |
| `annualized` / `base_currency` | `true` / `EUR` | **0** |
| `method` / `price_series` | `same_cash_flows_same_dates` / `close_total_return` | **0** |
| `benchmark_symbol` / `_currency` / `_name` | `ISDW.L` / `USD` / iShares… | **0** |
| `caveats` | 4 entrées | **0** |
| les deux `xirr_unavailable_reason` | `null` | **0** |

`delta_annualized_pt` vaut toujours **9,1310 pt** et `delta_value_eur` toujours
**4,78 €**. La courbe n'a rien déplacé de ce qu'elle est censée seulement
décrire — c'est la définition d'un ajout pur, et c'est le contrôle qui la
prouve sur les données réelles et plus seulement sur les doubles.

#### `portfolio_transactions` — la source de vérité n'a pas bougé

**26 lignes**, dont 5 `DEPOSIT` écartés des flux : 21 flux, ce que
`cash_flows` annonce.

**Les quatre quantités** que le XIRR et la simulation reconstruisent, parce que
`net_cash_flow` y vaut `null` — les quatre que `amounts_without_net_cash_flow`
compte :

```
#16  2026-08-05  BUY   TMDX  quantity 0.9975679    x 74.01  - 1.15 de frais
#18  2026-06-08  BUY   VOXR  quantity 3.93700787   x  5.08
#21  2026-08-06  SELL  VOXR  quantity 9.2024156    x  4.88  - 1.15
#22  2026-08-06  SELL  VOXR  quantity 0.007        x  4.29  - 1.15
```

L'achat TMDX est la plus grosse ligne du portefeuille : lire `net_cash_flow` au
lieu de reconstruire l'aurait fait disparaître des flux, et avec lui le saut du
05/08 dans la courbe qu'on vient de vérifier.

#### Ce que cela débloque

L'item 1 de la **PR 19 front** — la courbe benchmark superposée à celle de
`/portfolio/history`, même échelle EUR — est servi. Les deux séries portent
**les mêmes 123 dates**, par identité et non par coïncidence : `/benchmark` lit
le calendrier de `/history` au lieu de le reconstruire.

Le front n'a plus aucun calcul à faire : chaque point porte sa valeur, son
compte de parts et son drapeau de report.

**La PR 19 front est débloquée.**

#### Ce qu'il reste, et qui n'est pas de cette PR

- **Un échec de test réseau, antérieur et étranger.**
  `test_risk_network.py::test_live_risk_payload_serves_both_blocks` assère
  `shape_version == "v1"` sur `/portfolio/risk` quand la production sert
  `"v4"`. Vérifié en worktree : **il échoue à l'identique sur `main` avant
  cette PR**. À traiter séparément.
- **La première dette du §7.5** reste ouverte, ainsi que les **108,43 €**
  d'écart de trésorerie chiffrés par `#71`.

---

## 10. PR HORS CHAÎNE — un ordre DIT ce qu'il a coûté ou rapporté

Douzième garde de validation, dans la lignée des onze de `#60`. Aucune
migration, aucune écriture, aucun script sur les données existantes.

### 10.1 Le constat (§ Q3)

`app/routes/portfolio.py` : `net_cash_flow` était **optionnel sur `BUY`/`SELL`
et n'était jamais calculé**. L'import Excel le remplissait — c'est une colonne
du classeur — mais l'écran de saisie du Bloc B ne l'envoyait pas. Résultat, sur
les 26 lignes réellement en base :

```
#16  2026-08-05  BUY   TMDX  0.9975679   x 74.01  - 1.15 de frais   net_cash_flow = null
#18  2026-06-08  BUY   VOXR  3.93700787  x  5.08                    net_cash_flow = null
#21  2026-08-06  SELL  VOXR  9.2024156   x  4.88  - 1.15            net_cash_flow = null
#22  2026-08-06  SELL  VOXR  0.007       x  4.29  - 1.15            net_cash_flow = null
```

Quatre trous, dont **l'achat de la plus grosse position du portefeuille**. Le
XIRR ne les perd pas : `portfolio_cash_flows` reconstruit le montant depuis
`quantité × prix ± frais` et compte ce rattrapage dans
`xirr_amounts_without_net_cash_flow` (§8.11). La reconstruction est juste, mais
c'est un pansement : elle ignore ce que le courtier a **réellement** débité, et
le compteur existe précisément pour dire qu'elle n'aurait pas dû être
nécessaire. Un défaut d'omission, pas d'absurdité — d'où sa place après les
onze.

### 10.2 Phase 0 — l'écart entre la formule et le relevé, mesuré avant d'écrire

La question qui décide de la garde n'est pas « faut-il exiger le champ » mais
**à quelle tolérance**. Le net calculé n'est pas le net réel : spread de
conversion, arrondi de place, frais de règlement s'y ajoutent sans qu'on les
connaisse. Mesuré sur les **13 ordres réels** dont `net_cash_flow` est rempli,
écart relatif au montant calculé :

```
#10  SELL NVO   declare=   98.08   calcule=   98.0835   ecart = 0.0035 %
#3   SELL CRWD  declare=   25.98   calcule=   25.9801   ecart = 0.0004 %
#9   BUY  AIXA  declare=   -5.50   calcule=   -5.5000   ecart = 0.0000 %
#8   BUY  AIXA  declare=  -11.99   calcule=  -11.9900   ecart = 0.0000 %
                                              (les 9 autres a 0.0000 %)
```

**Maximum 0,0035 %.** Une tolérance serrée sur l'arrondi serait donc tenable
sur ce portefeuille-ci — et c'est précisément pourquoi elle ne l'est pas comme
règle : treize ordres chez un seul courtier ne disent rien d'un relevé qui
porterait une commission de change ligne à ligne. La garde vise l'**inversion
de signe** et l'**ordre de grandeur**, jamais l'arrondi. Tolérance retenue :

```
tolerance = max( 5 % du montant attendu , 2 unites de devise )
```

**Le plus permissif des deux, et les deux sont nécessaires.** Le pourcentage
seul écraserait les petites lignes : 5 % du net de la #22 vaut **6 centimes**,
sur une ligne dont le net est presque entièrement composé de frais. Les 2
unités seules seraient une tolérance dérisoire sur un ordre de 10 000 €.

### 10.3 Trois contrôles, et pourquoi le troisième ne contraint pas le signe des ventes

1. **Présence.** `BUY` et `SELL` exigent `net_cash_flow`, comme `DEPOSIT`
   l'exige déjà depuis `#71`.
2. **Signe à l'achat.** Un achat décaisse : négatif **ou nul**. Le nul est un
   cas réel — attribution gratuite, scission, où `unit_price` vaut 0 et où la
   11ᵉ garde autorise déjà ce prix.
3. **Ordre de grandeur**, contre le montant attendu **signé**.

**Aucune contrainte de signe sur `SELL`, et c'est la #22 qui l'interdit** :
0,007 action à 4,29 $ = 3 centimes de brut contre 1,15 $ de frais, soit un net
de **−1,12 $**. Une vente à net négatif n'est pas une faute de saisie, c'est
une ligne de solde de position — la même #22 qui, au `#66`, faisait passer une
moyenne de ratios de frais à 3 829,50 %.

L'inversion de signe sur une vente n'est pas perdue pour autant : c'est le
contrôle 3, **signé**, qui l'attrape. Sur la #21, +43,76 attendu contre −43,76
reçu fait un écart de 87,52, très au-delà des deux tolérances.

### 10.4 Le message nomme la valeur attendue

Une saisie doit se corriger en **lisant** le refus, sans calculette et sans
rouvrir le relevé :

```
BUY exige net_cash_flow, le montant réellement débité ou crédité :
attendu ≈ -74.98 USD (0.9975679 × 74.01 + 1.15 de frais)

SELL : net_cash_flow incohérent. Reçu -43.76 USD, attendu ≈ +43.76 USD
(9.2024156 × 4.88 - 1.15 de frais). Tolérance : ±5 % ou ±2 USD, le plus
permissif des deux.
```

Le calcul est rendu en plus du résultat : c'est lui qui montre laquelle des
trois entrées est fausse quand c'est la quantité ou le prix qui a été mal tapé,
et non le net.

`expected_net_cash_flow` est la fonction que le message emploie **et** la
formule exacte de `portfolio_cash_flows`. Un test compare les deux : si elles
divergeaient, le message nommerait une valeur que le XIRR n'emploie pas.

### 10.5 La restauration rejoue l'histoire, elle ne la juge pas

Point le plus important de la PR, et il n'était pas dans le périmètre initial.

`TransactionRestoreIn` **hérite** de `TransactionIn`. Sans précaution, la 12ᵉ
garde s'appliquait donc à `POST /transactions/bulk` — et comme cette route est
en **tout ou rien**, les **26 lignes** du dump auraient été refusées en 422
**pour 4 trous**. La sauvegarde que Daoudi a exportée avant ce chantier est
antérieure à la garde : celle-ci aurait rendu irrécupérable la seule table que
le dépôt ne sait pas reconstruire. Une garde qui détruit de la donnée au lieu
d'en protéger.

`_REPLAYS_HISTORY` est donc un `ClassVar` explicite, `False` sur la création,
`True` sur la restauration — une décision lisible, pas un effet de bord de
l'héritage. C'est la doctrine « le lecteur devient tolérant avant que
l'écrivain ne devienne strict » de `CLAUDE.md`, appliquée entre deux routes
plutôt qu'entre deux services.

Contrôle de non-régression : les **26 lignes réelles** rejouées une par une
dans `TransactionRestoreIn`, `net_cash_flow` conservé à l'identique, `null`
compris.

### 10.6 Ce que la garde a cassé dans la suite existante — un test, et il avait raison

`test_a_zero_unit_price_is_ACCEPTED` (`#60`) passait `unit_price=0.0` sur la
ligne RIO de référence **en lui laissant son `net_cash_flow` de −25,98 $**. La
12ᵉ garde le refuse, et c'est le bon comportement : à prix nul, une ligne qui
décaisse encore 25,98 $ n'est pas une attribution gratuite. Le test garde son
intention — un prix nul reste accepté — et son payload devient cohérent
(−1,16 $, soit les seuls frais). Les trois champs sont désormais liés, c'est
tout le point de la garde.

Aucun autre test n'a bougé. Les **15 lignes réelles** du test paramétré de
`#60` portent toutes un `net_cash_flow`, et les 13 ordres passent la tolérance.

### 10.7 Suite complète

```
1 failed, 1153 passed, 55 skipped, 18 warnings in 309.20s
```

L'unique échec est **antérieur et étranger** : `test_risk_network.py::test_live_risk_payload_serves_both_blocks`
assère `shape_version == "v1"` quand la production sert `"v4"`. Déjà relevé au
§9.11 comme échouant à l'identique sur `main` avant la PR précédente ; il ne
touche ni à la saisie ni au portefeuille transactionnel.

```
 app/routes/portfolio.py                 | 142 ++++++++++++++-
 tests/test_transaction_net_cash_flow.py | 307 ++++++++++++++++++++++++++++++++
 tests/test_transaction_validation.py    |   9 +-
 3 files changed, 453 insertions(+), 5 deletions(-)
```

24 tests neufs : les 4 lignes réelles rejouées comme payloads de saisie avec
leur montant reconstruit, la #22 avec son net négatif, les refus (absence,
signe inversé à l'achat comme à la vente, ordre de grandeur dans les deux
sens), les deux tolérances prises chacune dans le sens où elle domine, les 26
lignes du dump restaurées, et l'identité de formule avec le XIRR.

### 10.8 Ce que cette PR ne fait PAS

- **Elle ne touche aucune donnée existante.** Les quatre lignes restent à
  `null` en base ; `xirr_amounts_without_net_cash_flow` continue de servir
  **4** jusqu'à ce que Daoudi les corrige à la main. Le `PUT` les acceptera
  avec le montant que le message d'erreur nomme.
- **Elle ne recalcule ni ne déduit `net_cash_flow`.** Le remplir d'office
  depuis la formule serait exactement le faux vert que le dépôt proscrit : la
  colonne dirait « relevé du courtier » en portant un calcul.
- **Elle ne touche pas `POST /import`.** L'import Excel construit ses objets
  ORM sans passer par `TransactionIn` et remplit déjà la colonne.

**Ordre de déploiement — la seule chose à ne pas rater.** Le back devient
STRICT sur un champ que l'écran de saisie du Bloc B **n'envoie pas encore** :
mergée telle quelle, cette PR rend la saisie manuelle inutilisable (422 sur
chaque ordre). L'ordre est donc celui de la clé partagée, à l'envers de
l'intuition : **le front envoie le champ d'abord, le back l'exige ensuite.**
D'où une PR ouverte et non mergée.

### 10.11 #75 — la garde vérifiée EN PRODUCTION, sans écrire une seule ligne

*(Le numéro reprend le créneau de la §9.11, celui du relevé de production ; il
ne suit pas la §10.8 par accident.)*

```
#75  state=MERGED   mergedAt=2026-08-23T18:56:32Z   mergeCommit=64a3bc2f
#44  state=MERGED   mergedAt=2026-08-23T18:04:25Z   (front, 52 minutes plus tôt)
```

**L'ordre a tenu.** Le front est parti d'abord et a été vérifié sur le bundle
réellement servi (`assets/index-CLjHOJJ3.js` : la formule de préremplissage, le
`net_cash_flow:y(n.net_cash_flow)` du payload, et la table de rattachement des
erreurs par nom de champ). Pendant les 52 minutes qui séparent les deux merges,
le champ partait déjà et le back ne l'exigeait pas encore : c'est exactement
l'état intermédiaire que l'inversion aurait rendu impossible.

#### Savoir que le déploiement a basculé — sans rien écrire pour le tester

Le piège de cette vérification-là est circulaire : la sonde qui prouve la garde
est un `POST`, et **tant que la garde n'est pas en ligne, ce même `POST` écrit
une transaction** dans la seule table non reconstructible. Il fallait donc un
signal **en lecture seule**.

C'est `/openapi.json` qui l'a donné : FastAPI y publie le docstring de la
route, et celui de `create_transaction` a changé avec la PR. Le marqueur
« `net_cash_flow` absent ou incohérent sur un ordre » est apparu à **19:11**,
soit ~15 minutes après le merge — deux sondages antérieurs le donnaient encore
absent, ce qui date la bascule au lieu de la supposer.

**Et le premier contrôle a menti**, dans le sens le plus dangereux — il
annonçait `False` sur une prod déjà basculée. La cause n'est pas la prod : le
marqueur accentué passait par un shell en `cp1252`, où le `é` ne survit pas.
Deux marqueurs **sans accent** (`sur un ordre`, `` net_cash_flow` absent ``) ont
tranché. Cousin direct de la règle « une vérification ne doit jamais tronquer sa
propre entrée » de `CLAUDE.md` : ici rien n'était tronqué, c'est
**l'encodage** du contrôle qui altérait ce qu'il comparait. Un faux négatif
aurait fait attendre pour rien ; le faux **positif** symétrique aurait envoyé la
sonde d'écriture sur l'ancien code.

#### Les deux refus, corps complets

Ligne RIO réelle du 2026-03-05 rejouée comme saisie neuve — `0,265625 × 93,44`
plus `1,16` de frais, donc **−25,98 USD** attendus.

**Sonde 1 — `net_cash_flow` absent.** C'est le corps exact que l'écran de saisie
envoyait avant #44.

```
HTTP 422    loc=["body"]    type=value_error
BUY exige net_cash_flow, le montant réellement débité ou crédité :
attendu ≈ -25.98 USD (0.265625 × 93.44 + 1.16 de frais)
```

**Sonde 2 — signe inversé, `+25` sur un achat.**

```
HTTP 422    loc=["body"]    type=value_error
BUY exige un net_cash_flow négatif ou nul : un achat décaisse.
Reçu +25.00 USD, attendu ≈ -25.98 USD (0.265625 × 93.44 + 1.16 de frais)
```

Le montant attendu est nommé dans les deux, avec son calcul. `loc: ["body"]` est
confirmé en production — c'est bien la forme que le front de #44 sait
rattacher à la case, et celle qu'il ne savait pas afficher avant.

#### Rien n'a été créé

```
transactions          26          (inchangé)
ids                   1..16, 18..27   (inchangé, pas de 17)
net_cash_flow nuls    16, 18, 21, 22  (les quatre, inchangés)
dernier created_at    2026-08-22T12:17:54Z   (la veille : aucune écriture ce jour)
```

Deux `POST` émis, **zéro ligne créée** : la validation pydantic refuse avant que
la session ne soit ouverte. Ce sont les deux seules écritures tentées contre la
production sur tout ce chantier, et les deux ont été refusées.

#### Contrôle négatif — `/summary` ne bouge pas d'un chiffre

```
shape_version                        v9
xirr                                 0.4770327117617491      (47,7033 %)
xirr_amounts_without_net_cash_flow   4
current_value_eur                    217,21106417798978
invested_eur                         185,93937180426474
total_pnl_eur                        32,22212045153779
```

**Les quatre reconstructions sont toujours servies, et c'est voulu.** La garde
vaut pour les écritures futures ; elle n'a pas touché l'existant, et
`xirr_amounts_without_net_cash_flow` continue d'annoncer **4** — le compteur
reste le seul endroit qui dise que quatre montants du XIRR ne viennent pas de
la colonne. Il tombera à 0 quand les quatre lignes seront corrigées, pas avant.

#### Ce qui vient ensuite

Les quatre lignes se corrigent une par une, **par le `PUT`**, avec le montant
que le message d'erreur nomme et que l'écran de saisie préremplit :

```
#16  BUY  TMDX  -74.98 USD
#18  BUY  VOXR  -20.00 USD
#21  SELL VOXR  +43.76 USD
#22  SELL VOXR   -1.12 USD     <- vente à net NÉGATIF, et la garde la laisse passer
```

À l'ouverture du formulaire sur une de ces lignes, le drapeau
`netEdited` part à `false` puisque la ligne porte `null` : la suggestion
s'affiche, il reste à la confronter au relevé Revolut avant d'enregistrer. La
#22 est celle à ne pas « corriger » vers un positif.

### 10.12 Les quatre lignes corrigées — et l'effet attendu qui n'a pas lieu

**Les quatre montants viennent du RELEVÉ REVOLUT, saisis à la main par
Daoudi**, par le `PUT` de l'écran de saisie. Ce ne sont pas des valeurs
calculées : la suggestion du formulaire les proposait, le relevé les a
confirmées ou corrigées.

```
#16  BUY  TMDX   -74,98 USD
#18  BUY  VOXR   -20,00 USD
#21  SELL VOXR   +43,75 USD     <- le relevé dit 43,75, la formule disait 43,7578
#22  SELL VOXR    -1,12 USD     <- la vente à net négatif, saisie telle quelle
```

`xirr_amounts_without_net_cash_flow` passe de **4 à 0**. Plus aucune ligne de
la table ne porte `net_cash_flow: null`.

#### Ce que la correction a touché : quatre champs sur 26 lignes

Diff champ à champ des 26 transactions, avant contre après :

```
#16 net_cash_flow: None -> -74.98
#18 net_cash_flow: None -> -20.0
#21 net_cash_flow: None -> 43.75
#22 net_cash_flow: None -> -1.12
champs modifiés au total : 4
```

`fx_rate_to_eur`, `fx_rate_source`, `created_at`, quantités, prix et frais sont
**intacts** — ce qui n'allait pas de soi : le `PUT` réécrit toutes les colonnes
par `_resolved_fields`, et un `fx_rate_to_eur` non fourni aurait été re-résolu
auprès de yfinance, donc potentiellement à un autre taux.

#### L'écart de XIRR est EXACTEMENT nul, et ce n'est pas de la chance

```
xirr avant   0.4770327117617491      (47,7033 %)
xirr après   0.4770327117617491      (47,7033 %)
écart        0.0
```

Zéro, pas « quasi nul ». La raison n'est pas que le centime de la #21 soit
négligeable : **le moteur ne lit jamais `net_cash_flow` pour un ordre.**
`portfolio_cash_flows` reconstruit le montant de chaque `BUY`/`SELL` depuis
`quantité × prix ± frais`, et c'était le choix de conception du `#67` — il
existait précisément pour que les quatre trous ne fassent pas disparaître
quatre flux. Vérifié en rejouant la fonction sur les deux jeux :

```
flux identiques avant/après : True   (21 flux)
compteur without_ncf        : 4 -> 0
```

Le compteur ne dit donc pas « le XIRR utilise enfin la colonne » : il dit
**« plus aucun ordre n'empêcherait de la lire »**. La nuance vaut d'être notée
avant qu'une session future ne lise un `0` comme une promesse.

Ce que la lecture de la colonne changerait, mesuré hors ligne sur les 26 lignes
réelles avec le `xirr` du dépôt :

```
reconstruit (ce qui est servi)   0.4681546284
lecture de la colonne            0.4679528036
écart                            -0,0202 point
```

Trois ordres portent un écart réel entre le net déclaré et le net calculé — la
#21 pour **−0,0078 USD**, la vente NVO `#10` pour **−0,0035**, la vente CRWD
`#3` pour **−0,0001** ; tous les autres tombent au bruit flottant. Le passage à
la colonne est donc une décision à prendre pour elle-même, pas un effet de
bord de cette correction : `-0,02 point` sur 47 %, à mettre en regard du fait
que la colonne dit ce que le courtier a réellement débité.

#### Contrôle négatif — 390 champs comparés, 6 diffèrent

```
totals.xirr_amounts_without_net_cash_flow   4 -> 0                    <- le seul vrai
closed_positions[2].realized_pnl_eur        -6.304236403283055  -> -6.30423640328306
closed_positions[2].realized_pnl_native     -7.362181835300001  -> -7.362181835300007
totals.realized_pnl_eur                     -7.071846928409007  -> -7.071846928409012
totals.cash_diagnostics.computed_eur        -9.176959512544252  -> -9.176959512544224
totals.cash_diagnostics.sales_eur           144.99444653731416  -> 144.9944465373142
```

Les cinq derniers sont du **bruit flottant** : écarts de 5e-15 à 3e-14, soit le
dernier bit d'un `double`, produits par un ordre de sommation qui change quand
les lignes reviennent de la base après un `UPDATE`. Aucun n'est visible à
l'affichage, aucun ne dépend de la valeur saisie.

Inchangés au bit près : `fees_by_currency` et `fees_worst_order`,
`concentration` (HHI 0,2719545237794008, 3,68 lignes effectives),
`currency_exposure` (EUR 17,375 %, USD 82,625 %),
`dividends_reconciliation`, et `cash_eur` — toujours `null`, la garde
`UNREPRESENTABLE_MOVEMENTS` du `#71` n'ayant rien à voir avec cette colonne.
`shape_version` reste **v9** : rien n'a changé de forme.

**La 12e garde est close.** Elle empêche désormais le trou de se recréer, et le
trou existant est comblé.

---

### 10.13 Le XIRR lit la colonne — décision, et les 0,0206 point qu'elle coûte

**Décision de Daoudi, suite du §10.12 :** `portfolio_cash_flows` lit
`net_cash_flow` pour les ordres `BUY`/`SELL`. La colonne est garantie présente
et validée depuis `#75`, et elle porte le montant **réellement débité ou
crédité**, arrondis de courtier compris. La reconstruction depuis
`quantité × prix ± frais` devient le **repli**, réservé à d'éventuelles données
antérieures à cette garde, et `xirr_amounts_without_net_cash_flow` la compte.

Le §10.12 avait mesuré l'écart et conclu que le passage à la colonne était
« une décision à prendre pour elle-même, pas un effet de bord ». Elle est
prise. Ce qui suit la chiffre exactement.

#### Phase 0 — l'attendu, calculé HORS CODE avant d'écrire une ligne

Rejeu des 26 transactions réelles, mêmes flux, même valeur terminale
(217,21106417798978 €), même date de valorisation (2026-08-21, fenêtre 171 j) :

```
AVANT (reconstruit)  0.4770327117617491
APRES (colonne)      0.4768267696002889
ecart               -0.0002059422   soit -0,0206 point
```

**L'avant reproduit au bit près le taux servi en production**, ce qui est le
contrôle qui autorise à croire l'après : un harnais qui ne retrouve pas le
chiffre connu ne prouve rien du chiffre inconnu.

**QUATRE ordres, et non trois.** Le §10.12 en nommait trois ; la #22 manquait
à l'appel, son écart de **−0,000030 USD** tombant sous la précision d'affichage
de la mesure d'alors. Le compte exact, en devise native :

```
#21  SELL VOXR   43.757788 calcule  ->  43.75 releve   ecart -0.007788
#10  SELL NVO    98.083473           ->  98.08                -0.003473
#3   SELL CRWD   25.980100           ->  25.98                -0.000100
#22  SELL VOXR   -1.119970           ->  -1.12                -0.000030
```

Les douze autres ordres tombent au bruit flottant (1e-15). Vérifié en les
remettant un par un : les trois du §10.12 expliquent **99,75 %** de l'écart,
les quatre en expliquent **99,998 %**. Un test le verrouille.

**Les quatre sont des VENTES, et ce n'est pas un hasard.** Un achat Revolut est
saisi pour un montant rond — 25,00 $, 20,00 $, 74,98 $ — et la quantité en est
déduite, donc le produit retombe exactement dessus. Une vente part d'une
quantité déjà détenue : c'est le montant qui est l'arrondi, et l'écart y est
structurel. La conséquence dépasse ce portefeuille : **un livre qui ne vend
jamais ne verrait aucune différence entre les deux régimes**, et le constater
sur des achats seuls conclurait à tort que la lecture ne change rien.

#### L'invariant, recalculé hors code sur les flux LUS EN COLONNE

```
npv(0.4768267696002889, flux_colonne) = 2.842170943040401e-14
residu relatif                        = 4.054e-17   (seuil du module : 1e-6)
```

Le solveur ne s'est pas contenté de rendre un nombre plausible sur des flux
qu'il n'avait pas vus : la VAN est nulle **sur les flux effectivement servis**,
pas sur ceux d'avant.

#### Le benchmark reçoit les mêmes flux, et il bouge en entier

`/portfolio/benchmark` rejoue ces montants dans `ISDW.L`. Mesuré sur la série
de production :

| | avant | après | écart |
|---|---|---|---|
| `portfolio.xirr` | 0,4770327118 | **0,4768267696** | **−0,0206 pt** |
| `benchmark.xirr` | 0,3857222682 | 0,3857223891 | +0,000012 pt |
| `benchmark.units` | 3,5788450096 | 3,5790212296 | +0,000176 part |
| `benchmark.final_value_eur` | 212,43565234 | 212,44611254 | **+0,0105 €** |
| `delta_annualized_pt` | 9,1310443565 | 9,1104380462 | **−0,0206 pt** |
| `delta_value_eur` | 4,7754118350 | 4,7649516407 | −0,0105 € |

**Le taux du benchmark ne bouge presque pas, et c'est structurel** : ses flux
ET sa valeur terminale sont dérivés des mêmes montants, donc le rapport entre
les deux est quasi invariant. Ce qui bouge chez lui, c'est le **niveau** — un
centime de plus placé achète une part de plus, qui se promène jusqu'au dernier
point. Tout l'écart de `delta_annualized_pt` vient donc du côté portefeuille.

**Les 123 points de la courbe se déplacent, pas seulement ceux des quatre
dates concernées.** Écart maximal mesuré sur `value_eur` : **0,0106 €**. Une
vérification qui ne regarderait que les dates des ordres corrigés conclurait à
tort que la courbe est intacte.

#### Contrôle négatif — 390 champs de `/summary`, DEUX diffèrent

La variante reconstruite est obtenue en retirant `net_cash_flow` des ordres :
le repli reproduit alors exactement l'ancien comportement, sans seconde copie
du code.

```
champs feuilles compares : 390
champs qui different     : 2
  totals.xirr                                0.4770327117617491 -> 0.4768267696002889
  totals.xirr_amounts_without_net_cash_flow  (artefact du harnais)
```

`fees_by_currency`, `fees_worst_order`, `concentration`, `currency_exposure`,
`dividends_reconciliation`, `cash_diagnostics`, `cash_eur`, les positions
ouvertes et clôturées : **inchangés au bit près**. Le seul chiffre servi qui
bouge en production est `totals.xirr` — et le bloc benchmark.

**Le compteur, lui, ne bouge PAS en production : il valait déjà `0` depuis le
§10.12, et il vaut `0` après.** C'est son SENS qui change, pas sa valeur — de
« combien d'ordres n'auraient pas pu être lus » à « combien de montants ont dû
être reconstruits ». Le champ reste littéralement le même compte (`BUY`/`SELL`
sans colonne) ; seule change la conséquence qu'il a sur le calcul. C'est
pourquoi il survit au défaut qu'il mesurait : la question « ce taux vient-il du
relevé ou d'une formule ? » ne se ferme jamais, alors que « la colonne
manque-t-elle ? » vient d'être fermée par `#75`.

#### Aucune version de forme n'est bumpée, et c'est raisonné

`SUMMARY_SHAPE_VERSION` reste **v9**, `BENCHMARK_SHAPE_VERSION` reste **v3**.
Aucun champ n'entre, ne sort ni ne change de type ; le compte que porte
`xirr_amounts_without_net_cash_flow` est le même compte. Ni l'une ni l'autre
n'entre dans une clé de cache — la règle du dépôt est de bumper quand la
version **protège un cache**, et `#68` avait bumpé pour un changement de
CONTRAT. Ici c'est une **valeur** qui change, pas une forme ni un contrat.

#### Tests — deux fixtures datées, et les deux servent

`transactions_2026_08_23.json` entre : l'état réel de la table, les quatre
montants du relevé posés. Vérifié champ à champ contre la table de production,
**aucun écart**. `transactions_2026_08_22.json` **reste**, et ce n'est pas de
la nostalgie : c'est désormais le seul jeu où quatre ordres n'ont pas de
`net_cash_flow`, donc le seul qui puisse prouver que le **repli** fonctionne
encore. Le supprimer laisserait un chemin de code sans couverture le jour où
une donnée ancienne réapparaîtrait.

Le jeu de 08-22 sert aussi un troisième taux, qui n'est ni l'avant ni l'après :
**0,476960657812333**, treize ordres lus et quatre reconstruits. C'est ce que
la production aurait servi si la correction du §10.12 n'avait pas eu lieu — et
c'est ce qui rend le compteur utile plutôt que décoratif.

Quatre tests ajoutés ou retournés :

- `test_the_amount_is_read_from_net_cash_flow_and_not_rebuilt` — remplace son
  contraire, et porte sur la **#21**, l'ordre où les deux montants diffèrent le
  plus. Un test posé sur un ordre où ils coïncident passerait dans les deux
  régimes et ne prouverait rien.
- `test_reading_the_column_moves_the_rate_by_two_hundredths_of_a_point` —
  monte les deux variantes et mesure l'écart, plutôt que d'affirmer la règle.
- `test_a_row_without_the_column_still_falls_back_and_is_counted` — le repli,
  sur le jeu d'avant.
- `test_the_payload_counts_the_amounts_it_had_to_rebuild` — `0` sur la table
  d'aujourd'hui, **4** sur celle d'avant : un compteur qui ne peut plus bouger
  ne prouverait rien.

#### Suite complète

```
1 155 passed, 55 skipped, 1 failed en 292,73 s
```

L'unique échec est
**`tests/test_risk_network.py::test_live_risk_payload_serves_both_blocks`**, et
il **préexiste sur `main`** — vérifié en rejouant le test après `git stash` :
il attend `shape_version == "v1"` là où `/portfolio/risk` sert `v4`. Une
assertion de test restée en arrière de son payload, sans rapport avec ce
chantier ; non corrigée ici pour ne pas mélanger deux sujets dans une PR.

Diffstat : 6 fichiers, +245/−99, plus la fixture ajoutée.

#### Ce que cette PR ne fait PAS

- Elle ne calcule pas `net_cash_flow` à l'écriture quand il manque. La question
  ouverte du §6 — « une colonne dérivable doit-elle être stockée ? » — reste
  ouverte ; `#75` l'a rendue sans objet pour les saisies neuves, et ce chantier
  n'en dépend pas.
- Elle ne touche ni `compute_positions`, ni `compute_cash`, ni
  `/portfolio/history` : le PRU, le P&L et la courbe de valeur continuent de se
  calculer sur `quantité × prix ± frais`. **Un ordre dit ce qu'il a coûté ; il
  ne dit pas combien d'actions il a apportées.** Faire dériver une quantité
  d'un montant serait l'erreur symétrique de celle qu'on vient de corriger.
- Elle ne rétro-vérifie rien en production : la PR est ouverte, pas mergée.

---

### 10.14 #76 vérifiée en production — les six chiffres prédits, tous au bit

`#76` mergée en squash (`6f6c106`), Railway a redéployé. Vérification faite
contre les attendus **calculés hors code avant d'écrire une ligne** (§10.13) :
la question n'était pas « quel taux la prod sert-elle », mais « sert-elle celui
qu'on avait annoncé ».

#### Le détecteur, et pourquoi ce n'est pas `shape_version`

Aucune version de forme n'a bougé — `/summary` reste **v9**, `/benchmark`
reste **v3**, décision raisonnée au §10.13. Le témoin habituel de bascule est
donc muet, et c'est **la valeur du taux elle-même** qui sert de détecteur :
`0.4770327117617491` avant, `0.4768267696002889` après. Le déploiement était
déjà passé à la première lecture ; aucun polling n'a été nécessaire, et il
n'est pas honnête de faire croire le contraire.

**À retenir pour une prochaine fois :** quand une PR change une valeur sans
changer une forme, il faut désigner d'avance ce qu'on va regarder pour savoir
qu'elle est en ligne. Ici c'était possible parce que le nouveau taux était
connu au chiffre près ; il ne l'est pas toujours.

#### Les attendus, un par un

```
totals.xirr                          0.4768267696002889   attendu au bit  OK
totals.xirr_amounts_without_net_cash_flow            0                   OK
totals.xirr_window_days                            171                   OK
totals.xirr_cash_flows                              22                   OK
totals.xirr_valuation_date                  2026-08-21                   OK
shape_version                                       v9   (pas de bump)   OK
```

Côté benchmark, **les cinq chiffres prédits sont servis à l'identique** :

| champ | avant | après | écart | prédit §10.13 |
|---|---|---|---|---|
| `benchmark.xirr` | 0,3857222681969922 | 0,3857223891378264 | +0,0000001209 | **identique** |
| `benchmark.units` | 3,5788450095724316 | 3,5790212295882107 | +0,0001762200 | **identique** |
| `benchmark.final_value_eur` | 212,43565234301056 | 212,44611253726535 | +0,0104601943 | **identique** |
| `delta_annualized_pt` | 9,131044356475693 | 9,11043804624625 | **−0,0206063102** | **identique** |
| `delta_value_eur` | 4,775411834979224 | 4,7649516407244334 | −0,0104601943 | **identique** |

`amounts_without_net_cash_flow` vaut **0** des deux côtés du payload, et
`cash_flows` reste à 21. Le taux du benchmark bouge de **+0,000012 point** :
exactement l'invariance structurelle annoncée — ses flux et sa valeur terminale
dérivent des mêmes montants.

#### La courbe : le déplacement s'ACCUMULE, et il change de signe

Le §10.13 annonçait « +0,0105 € sur le dernier point ». C'est vrai, mais ce
n'est pas un décalage uniforme, et le vérifier point par point le montre :

```
2026-03-03    71.74320867 ->    71.74320854   -0.00000013 EUR
2026-03-16    78.88834716 ->    78.89147164   +0.00312448 EUR
2026-08-05   247.77411433 ->   247.77770781   +0.00359348 EUR
2026-08-21   212.43565234 ->   212.44611254   +0.01046019 EUR
```

**Le premier point descend**, de 1,3e-7 €. Les deux achats du 3 mars valent
−25,00 et −58,92 au relevé comme au calcul « à l'affichage » — mais
`0,06466465 × 386,61` ne fait pas exactement 25 en binaire, et l'écart de
dernier bit suffit à déplacer le compte de parts de 2,6e-9. Puis chaque vente
corrigée ajoute sa contribution, et **une part achetée de travers se promène
jusqu'au bout** : le décalage grandit avec le temps au lieu de rester local.

Corollaire de vérification : contrôler la courbe sur les seules dates des
ordres corrigés — ce qui semble le geste naturel — passerait à côté de
l'essentiel, qui est que **les 123 points bougent**.

#### Contrôle négatif — 379 champs de `/summary`, UN diffère

Les deux payloads ont été figés dans des fichiers puis comparés feuille à
feuille, jamais lus à l'œil :

```
champs feuilles compares : 379
champs qui different     : 1
  totals.xirr   0.4770327117617491 -> 0.4768267696002889
```

Inchangés au bit près : les quatre lignes ouvertes et les trois clôturées dans
leur intégralité (quantités, PRU, prix, poids, P&L, effet de change),
`fees_eur` **11,989266922825076**, `fees_by_currency`, `fees_worst_order` (#22,
ratio 38,29503829503829), `concentration` (HHI **0,2719545237794008**, 3,677
lignes effectives), `currency_exposure` (EUR 17,375 % / USD 82,6246 %),
`dividends_reconciliation` (5 détachements, 4 rapprochés, 1 en attente), et
`cash_eur` toujours `null` avec `computed_eur` à −9,176959512544224.

Les 379 sont à comparer aux 390 du contrôle hors ligne : les blocs de prose
(`note`, `dividends_status_values`, `detachment_status_values`) ont été écartés
des deux relevés, n'étant pas des mesures.

#### `portfolio_transactions` — 26 lignes, aucune colonne vide

26 lignes servies, ids 1-16 et 18-27 (#17 supprimée de longue date), et
**aucun `net_cash_flow: null`** sur les 17 ordres. Le repli de `#76` existe
donc, en production, sans rien à replier — ce qui est exactement l'état visé :
le chemin de secours est couvert par un test et par aucune donnée.

#### Ce que cette vérification NE prouve pas

Que le repli fonctionne en production. Il n'y a plus une seule ligne pour
l'exercer, et c'est heureux ; sa seule preuve reste
`test_a_row_without_the_column_still_falls_back_and_is_counted`, sur la fixture
du 2026-08-22. C'est précisément pour cela qu'elle n'a pas été supprimée.

**#76 est vérifiée.** Le XIRR servi vient du relevé Revolut, ligne à ligne.
