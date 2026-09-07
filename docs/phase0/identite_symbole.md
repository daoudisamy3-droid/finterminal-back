# Phase 0 — ce qu'est un symbole dans ce système

**Date des mesures** : 2026-09-07, 19:05 → 19:35 UTC.
**Base de code** : `main` à `584610b`. Aucun déploiement en cours.
**Périmètre** : lecture et mesure seules. Aucune ligne de code produite, aucune
branche, aucune PR. Sondes en `GET` sur la production et `SELECT` sur la base ;
aucun POST, PUT ni DELETE, aucune écriture. `/health` n'a servi à rien.

**Objet** : instruire les deux constats laissés ouverts par
`docs/prod/verif_82_halal_status.md` — un symbole inexistant indiscernable d'un
symbole jamais vérifié (§4), et une clé canonique qui ne repose sur aucun
référentiel (§4bis).

---

## 0. Résumé exécutif

| Question | Réponse mesurée |
|---|---|
| Combien des 7 symboles ont la même forme partout ? | **6 sur 7.** `AIXA` est le seul à diverger, et il diverge dans **3 référentiels sur 5** |
| Le suffixe de place est-il la seule source de divergence ? | **Non.** Trois sources distinctes mesurées : le suffixe, le séparateur, et une **collision de convention** |
| Qu'est-ce qui définit qu'un symbole existe ? | **Rien.** Aucun des trois candidats ne reconnaît les 7 sans en reconnaître aussi de faux |
| Le mécanisme de `/peers` est-il réutilisable ? | **Non, tel quel.** Mesuré : `/peers/AIXA` rend **404**, exactement comme `/peers/ZZZZ` |
| Le référentiel « union » ? | **Piégé** : `CASH`, le ticker conventionnel des versements, est un **vrai émetteur** de `universe` |
| La documentation est-elle fausse ? | **Oui, et l'erreur est la mienne.** Une Phase 0 d'août 2026 avait mesuré juste ; ma Phase 0 halal l'a contredite |
| Recommandation | **Ne rien coder maintenant.** Argumentée au §9 : le constat 1 n'a aujourd'hui **aucun consommateur** |

**La mesure qui décide de tout** : le mécanisme que le constat 1 invitait à
réutiliser classe déjà `AIXA` — une position réellement détenue — dans la même
catégorie que `ZZZZ`. Le réemployer tel quel ne corrigerait pas un défaut, il
en créerait un plus grave.

---

## 1. RECENSER LES FORMES — les sept symboles, cinq référentiels

Cinq référentiels, et il faut les nommer avant de les comparer :

| # | référentiel | ce qu'il est | source de la mesure |
|---|---|---|---|
| A | `transactions.ticker` | ce que le product owner a **saisi** | `SELECT` |
| B | `universe.symbol` | l'univers FinanceDatabase, 112 671 lignes | `SELECT` |
| C | le moteur de portefeuille | ce que `compute_positions` manipule et sert | `GET /portfolio/summary` |
| D | le routing vers yfinance | `resolve_quote_ticker` | lecture du code + exécution |
| E | la couche d'identité | ce que `GET /ticker/{s}/profile` rend | `GET` |

### 1.1 Le tableau

**Une absence n'est pas une case vide.** Elle est notée `ABSENT` et c'est un
fait mesuré, pas un trou dans le relevé.

| symbole | A — `transactions` | B — `universe` | C — moteur | D — yfinance | E — `profile` |
|---|---|---|---|---|---|
| **RIO** | `RIO` (3 lignes) | `RIO` — *Rio Tinto plc*, XNYS | `RIO` | `RIO` (identité) | 200, `RIO`, *Rio Tinto Group*, fmp |
| **AIXA** | `AIXA` (4 lignes) | **ABSENT** | `AIXA` | **`AIXA.DE`** (traduit) | **404** — « Ticker AIXA introuvable » |
| **EOG** | `EOG` (3 lignes) | `EOG` — *EOG Resources, Inc.*, XNYS | `EOG` | `EOG` (identité) | 200, `EOG`, fmp |
| **TMDX** | `TMDX` (1 ligne) | `TMDX` — *TransMedics Group, Inc.*, XNAS | `TMDX` | `TMDX` (identité) | 200, `TMDX`, fmp |
| **CRWD** | `CRWD` (2 lignes) | `CRWD` — *CrowdStrike Holdings, Inc. Class A*, XNAS | `CRWD` | `CRWD` (identité) | 200, `CRWD`, fmp |
| **NVO** | `NVO` (3 lignes) | `NVO` — *Novo Nordisk A/S*, XNYS | `NVO` | `NVO` (identité) | 200, `NVO`, fmp |
| **VOXR** | `VOXR` (5 lignes) | `VOXR` — *Vox Royalty Corp. Common Stock*, XNAS | `VOXR` | `VOXR` (identité) | 200, `VOXR`, fmp |

Le moteur (C) ne traduit **rien** : les `ticker` servis par
`/portfolio/summary` sont mot pour mot ceux de la colonne.

```
open_positions[].ticker   : RIO, AIXA, EOG, TMDX
closed_positions[].ticker : CRWD, NVO, VOXR
tickers distincts de /transactions : AIXA, CASH, CRWD, EOG, NVO, RIO, TMDX, VOXR
```

### 1.2 Le huitième ticker, que le brief n'énumère pas

`transactions` porte **8 tickers distincts**, pas 7. Le huitième est **`CASH`**,
5 lignes, la convention des versements (`DEPOSIT`), documentée dans le
`CLAUDE.md` : « `transactions.ticker` est NOT NULL, d'où `CASH_TICKER = "CASH"`,
une convention qui coûte zéro migration ».

Il compte, et le §4 dira pourquoi.

### 1.3 Ce que l'univers porte pour AIXTRON — les 19 lignes, aucune n'étant `AIXA`

```
AIIXY         OTCM   PNK    AIXTRON SE
AIXXF         OTCM   PNK    AIXTRON SE
AIX2.F        XFRA   FRA    AIXTRON SE
AIXA.F        XFRA   FRA    AIXTRON SE
AIXN.F        XFRA   FRA    AIXTRON SE
0NP9.IL       XLON   IOB    AIXTRON SE
AIXA.BE       XBER   BER    AIXTRON SE
AIXA.DE       XETR   GER    AIXTRON SE
AIXA.DU       XDUS   DUS    AIXTRON SE
AIXA.HA       XHAN   HAN    AIXTRON SE
AIXA.HM       XHAM   HAM    AIXTRON SE
AIXA.MU       XMUN   MUN    AIXTRON SE
AIXA.SG       XSTU   STU    AIXTRON SE
AIXA.TI       -      TLO    AIXTRON SE
AIXN.DE       XETR   GER    AIXTRON SE
AIXT.VI       XWBO   VIE    AIXTRON SE
MI56.VI       XWBO   VIE    EB OE TL.Z./AIXTRON
MI57.VI       XWBO   VIE    EB OE TL.Z./AIXTRON
AIXAD.XC      -      -      AIXTRON
```

`AIXA` est **préfixe de 10 symboles** de l'univers et n'en est aucun. Le
contrôle : `SELECT COUNT(*) FROM universe WHERE symbol LIKE 'AIXA%'` rend
**10**, `WHERE symbol = 'AIXA'` rend **0**.

Les six autres émetteurs occupent eux aussi plusieurs lignes — RIO 32, EOG 11,
NVO 10, CRWD 8, VOXR 3, TMDX 1 — mais **la forme portefeuille est l'une
d'elles** dans les six cas.

---

## 2. QUANTIFIER L'ÉCART

### 2.1 Le compte

**6 des 7 symboles ont une forme identique dans les cinq référentiels.**
`AIXA` est le seul à diverger, et il diverge dans **trois référentiels sur
cinq** :

| référentiel | ce que `AIXA` y devient |
|---|---|
| A `transactions` | `AIXA` — la référence |
| B `universe` | **absent** |
| C moteur | `AIXA` — conforme |
| D yfinance | **`AIXA.DE`** |
| E `profile` | **404** |

Mesuré côté base, le compte global :

```
tickers distincts dans transactions          : 8
tickers de transactions ABSENTS de universe  : 1
  -> AIXA
```

**Un seul ticker sur huit ne joint pas.** L'écart est un cas particulier, pas
un motif.

### 2.2 Le suffixe de place n'est PAS la seule source de divergence

C'en est une, la plus visible, mais la mesure en fait apparaître **trois**, de
natures différentes :

**(a) Le suffixe de place** — `AIXA` / `AIXA.DE`. Une place de cotation
qualifie le symbole. C'est le cas mesuré ici, et le seul des sept.

**(b) Le séparateur de classe d'actions.** Mesuré au passage :
`routing.is_us_ticker('BRK-B')` rend `False` (le tiret casse la regex
`^[A-Z]{1,5}$`) tandis que `ticker_classifier.is_us_ticker('BRK-B')` rend
`True`. Et le `CLAUDE.md` documente déjà que FINRA le connaît sous `BRKB`,
sans séparateur — trois formes pour un titre. Aucune position du portefeuille
n'est concernée aujourd'hui ; la divergence existe et n'a rien à voir avec un
suffixe.

**(c) La collision de convention — et c'est la plus vicieuse.**
Le ticker conventionnel des versements, `CASH`, **existe dans `universe`** :

```
universe : {'symbol': 'CASH', 'name': 'Meta Financial Group, Inc.',
            'mic': 'XNAS', 'exchange': 'NMS', 'country': 'United States',
            'delisted': False}

GET /api/v1/ticker/CASH/profile  -> HTTP 200, source fmp,
                                    symbol 'CASH', Pathward Financial, Inc.
```

Un symbole qui **ne désigne aucun titre** dans notre système désigne une
banque américaine cotée au NASDAQ dans les deux référentiels externes. (Les
deux noms diffèrent parce que Meta Financial Group a été renommée Pathward —
même émetteur, deux instantanés.) `GET /peers/CASH` rend **200** et des
comparables sectoriels.

Cette troisième source n'est pas une question de forme mais de **sens** : la
même chaîne veut dire deux choses selon le référentiel interrogé.

### 2.3 Ce qui n'a PAS divergé

`is_us_ticker` du routing rend `True` sur les **sept** symboles portefeuille —
ils font tous 1 à 5 lettres majuscules. C'est ce qui explique le 404 d'AIXA
(cf. §3.3) et cela signifie qu'aucun d'eux n'est routé vers `_INTL_ROUTING`.

---

## 3. LA TRADUCTION EXISTANTE

### 3.1 Où elle vit

`app/services/ticker_mapping.py` — **21 lignes en tout**, dont le module
complet :

```python
# app/services/ticker_mapping.py:13-16
PORTFOLIO_TICKER_TO_QUOTE: dict[str, str] = {
    "AIXA": "AIXA.DE",  # Aixtron SE, XETRA (ISIN DE000A0WMPJ6)
    # ajouter ici les futures positions EU si besoin (ex: "MC": "MC.PA")
}

# app/services/ticker_mapping.py:19-21
def resolve_quote_ticker(portfolio_ticker: str) -> str:
    """Ticker à utiliser pour le prix live. Identité si non mappé."""
    return PORTFOLIO_TICKER_TO_QUOTE.get(portfolio_ticker.upper(), portfolio_ticker)
```

### 3.2 Sa règle exacte

**Un dictionnaire en dur d'UNE entrée, et l'identité pour tout le reste.**
Elle n'est pas générale : il n'y a ni règle de dérivation, ni lecture d'un
référentiel, ni heuristique. Le docstring l'assume (`:6-8`) : « Mapping
EXPLICITE (pas de règle automatique devise → suffixe : faux pour .PA
françaises, .AS néerlandaises, etc.). À étendre au fil des positions ».

**Ce qu'elle ferait d'un symbole nouveau** : rien. Elle le rendrait
inchangé. Une position achetée demain sur Euronext Paris sous `MC` serait
demandée à yfinance sous `MC` — qui est le ticker de LVMH sur… le NYSE en ADR
pour certains flux, et surtout pas `MC.PA`. Le défaut ne lèverait aucune
exception : il servirait le prix d'un autre titre.

Exécutée sur les sept plus trois témoins :

```
portefeuille  -> yfinance     traduit ?
RIO           RIO             non (identite)
AIXA          AIXA.DE         OUI
EOG           EOG             non (identite)
TMDX          TMDX            non (identite)
CRWD          CRWD            non (identite)
NVO           NVO             non (identite)
VOXR          VOXR            non (identite)
CASH          CASH            non (identite)   <- le versement demande a yfinance
ZZZZ          ZZZZ            non (identite)
```

### 3.3 Son périmètre — et pourquoi AIXA rend quand même 404 sur `/profile`

Le docstring est catégorique (`:3-4`) : « Sert **UNIQUEMENT** à récupérer le
prix live d'une position. N'altère jamais le ticker stocké en DB ni affiché
dans la réponse API. »

Ses six seuls appelants le confirment :

```
app/services/portfolio_service.py:180  get_splits
app/services/portfolio_service.py:233  get_dividends
app/services/portfolio_service.py:439  prix live
app/services/portfolio_service.py:482  prix live
app/services/risk.py:753               séries de clôture
scripts/snapshot_estimates.py:389      snapshot d'estimations
```

**Aucun appelant dans `app/routes/ticker.py`.** La famille `profile` ne passe
donc jamais par la traduction : `GET /ticker/AIXA/profile` demande `AIXA` à
FMP puis à yfinance — `is_us_ticker('AIXA')` valant `True`, c'est le plan
`_US_ROUTING` — les deux ignorent ce symbole, et `try_sources` lève
`TickerNotFoundError` → **404**.

Le 404 d'AIXA n'est donc pas une lacune de couverture : c'est **une traduction
qui existe et que ce chemin n'emprunte pas**.

---

## 4. LE RÉFÉRENTIEL D'IDENTITÉ — le cœur de l'arbitrage

### 4.1 Les trois candidats, sur les sept symboles

```
symbole   universe    transactions   union    verdict
RIO       oui         oui            oui      connu des deux
AIXA      NON         oui            oui      transactions SEUL
EOG       oui         oui            oui      connu des deux
TMDX      oui         oui            oui      connu des deux
CRWD      oui         oui            oui      connu des deux
NVO       oui         oui            oui      connu des deux
VOXR      oui         oui            oui      connu des deux
```

Et sur cinq formes témoins, qui sont ce qui départage les candidats :

```
AIXA.DE    universe=oui   transactions=NON
ZZZZ       universe=NON   transactions=NON
AAPL       universe=oui   transactions=NON
CASH       universe=oui   transactions=oui
BRK-B      universe=oui   transactions=NON
```

Tailles : `universe` 112 671 lignes (102 268 non délistées), `transactions`
26 lignes / 8 tickers distincts.

### 4.2 Ce que chaque candidat reconnaît, et ce qu'il rate

| candidat | reconnaît les 7 ? | rejette `ZZZZ` ? | le défaut |
|---|---|---|---|
| **`universe` seul** | **NON — rate `AIXA`** | oui | Il appellerait « inconnue » une position détenue. C'est le défaut que `/peers` produit déjà aujourd'hui (§5) |
| **`transactions` seul** | oui | oui | Il ne reconnaît **que ce qui est détenu** : `AAPL` serait « inconnu ». Vérifier un titre **avant** de l'acheter devient impossible — or c'est le premier usage d'un statut halal |
| **union des deux** | oui | oui | **Accepte `CASH`**, qui n'est pas un titre du portefeuille mais une convention de versement — et que l'union valide doublement, puisqu'il est aussi un vrai émetteur de `universe` |

### 4.3 La conclusion, qui est un constat d'absence

**Rien, dans ce système, ne définit qu'un symbole existe.** Aucun des trois
candidats ne reconnaît les sept sans reconnaître aussi quelque chose qu'il ne
devrait pas :

- `universe` est un **référentiel de découverte**, et son propre modèle le
  dit (`app/db/models.py:84-86`) : « aucun champ ne doit alimenter un calcul
  financier ou un signal ». Il n'a jamais prétendu être une autorité
  d'existence, et il est régénéré intégralement par `refresh_universe` ;
- `transactions` est un **registre de détention**, pas un référentiel de
  titres. Sa clé n'a pas d'unicité d'émetteur, et elle porte une convention
  (`CASH`) qui n'est pas un titre ;
- l'union est une **réunion de deux choses qui ne répondent pas à la même
  question**, et elle hérite des deux défauts.

La documentation de la PR #82 affirme que la clé est « le symbole sous sa
forme portefeuille, celle que porte `transactions` ». C'est exact comme
description de la **convention retenue**, et trompeur si on l'entend comme
« il existe un référentiel qui la définit ». Il n'y en a pas.

---

## 5. LE MÉCANISME DE `/peers` — il existe, et il est FAUX pour ce cas

### 5.1 La règle, en fichier:ligne

`app/routes/ticker.py:1203-1221` :

```python
symbol_u = symbol.upper()
target = (
    await session.execute(select(Universe).where(Universe.symbol == symbol_u))
).scalar_one_or_none()
...
if target is None:
    return JSONResponse(
        status_code=404,
        content=ErrorResponse(
            error="data_unavailable",
            detail=(
                f"Symbole {symbol_u} absent de l'univers FinanceDatabase "
                "(source financedatabase)"
            ),
            symbol=symbol_u,
        ).model_dump(),
    )
```

**La règle est : `universe.symbol` seul.** Une ligne dans `universe` ⇒ le
symbole existe ; pas de ligne ⇒ 404 `data_unavailable`. C'est exactement le
candidat n°1 du §4.2, avec son défaut.

### 5.2 La mesure qui tranche

`/peers` appliqué aux sept plus trois témoins :

```
RIO        HTTP 200
AIXA       HTTP 404      <-- une position REELLEMENT DETENUE
EOG        HTTP 200
TMDX       HTTP 200
CRWD       HTTP 200
NVO        HTTP 200
VOXR       HTTP 200
AIXA.DE    HTTP 200
CASH       HTTP 200      <-- la convention de versement
ZZZZ       HTTP 404
```

Les deux corps, côte à côte :

```json
{"error":"data_unavailable","detail":"Symbole AIXA absent de l'univers FinanceDatabase (source financedatabase)","symbol":"AIXA"}
{"error":"data_unavailable","detail":"Symbole ZZZZ absent de l'univers FinanceDatabase (source financedatabase)","symbol":"ZZZZ"}
```

**Identiques à la chaîne du symbole près.** Le mécanisme que le constat 1
invitait à réutiliser range donc déjà `AIXA` — 23 % du portefeuille en poids —
dans la même catégorie que `ZZZZ`, un symbole qui n'existe nulle part. Et il
range `CASH`, qui ne désigne aucun titre, du côté des symboles valides.

### 5.3 Réutilisable ? À quel coût ?

**Tel quel : non.** Il produirait sur `/halal` le défaut inverse de celui
qu'on cherche à corriger : au lieu de « une faute de frappe ressemble à une
tâche à faire », on aurait « une position détenue ressemble à une faute de
frappe ». C'est strictement pire — le premier trompe sur une absence de
travail, le second nie une détention.

**Adapté : oui, à un coût réel.** Trois coûts, mesurés :

1. **Une requête de plus par appel.** `/halal` lit aujourd'hui une seule table
   par une clé primaire. Ajouter le contrôle d'existence ajoute une lecture de
   `universe` (112 671 lignes, index sur `symbol`, donc peu coûteuse) et, si
   l'on veut couvrir `AIXA`, une lecture de `transactions`.
2. **Une décision de périmètre non tranchée** : l'union ou pas, avec le piège
   `CASH`.
3. **Un couplage nouveau** : `/halal` dépend aujourd'hui d'une seule table
   neuve. L'adosser à `universe` le rend sensible à `refresh_universe`, dont
   la Phase 0 halal a précisément voulu l'isoler.

---

## 6. CORRIGER LA DOCUMENTATION

### 6.1 Les affirmations désormais mesurées fausses

`git ls-files | xargs grep` sur `17 lignes`, `AIXA.*univers`,
`Tickers réels de l'univers` — **27 occurrences dépouillées**. Deux
affirmations distinctes s'y mêlent, et il ne faut pas les traiter pareil.

**Affirmation FAUSSE — « `AIXA` est une des lignes de l'univers »** :

| fichier:ligne | ce qu'il affirme | statut |
|---|---|---|
| `docs/phase0/halal_status_manuel.md:290` | « AIXTRON occupe 17 lignes de l'univers **et une saisie sur `AIXA` en laisse 16** en jamais vérifié » | **faux** — `AIXA` n'en est aucune |
| `docs/phase0/halal_status_manuel.md:980` | « le coût — 16 des 17 lignes… » | **faux**, même erreur |
| `app/db/models.py:625-626` | le même énoncé, recopié dans le docstring du modèle `HalalStatus` | **faux** — à corriger dans une PR de code, hors périmètre ici |
| `app/routes/portfolio.py:73` | « Tickers réels de l'univers : `AIXA`, `BRK-B`, `AIXA.DE`… » | **ambigu** — voir §6.2 |

**Affirmation PÉRIMÉE, mais juste à sa date — « 17 lignes »** : mesuré
aujourd'hui **19**. `universe` est régénérée intégralement par
`refresh_universe` ; le chiffre bouge parce que le jeu FinanceDatabase bouge.
Ce n'est pas une erreur, c'est une mesure qui se date, et le README de
`docs/phase0/` prévoit exactement ce cas. Concernés :
`app/routes/screener.py:208`, `app/models/universe.py:46`,
`docs/phase0/phase0_portefeuille.md:398,1228,1626,1687,1890,1997`,
`tests/test_universe_endpoints.py:727`, et le `CLAUDE.md` local.

### 6.2 D'où vient l'erreur — et c'est la mienne

`app/routes/portfolio.py:73` énumère `AIXA`, `BRK-B`, `AIXA.DE`, `0NP9.IL`,
`5538.TW`, `0P0001BJ4X.F` sous le libellé « Tickers réels de l'univers ». Le
paragraphe justifie la regex `_TICKER_PATTERN` : c'est une liste de **formes
possibles** destinée à montrer l'étendue des caractères à accepter, pas une
liste de lignes de la table. La formulation est imprécise ; **la lire comme
une affirmation d'appartenance était mon erreur**, commise dans
`halal_status_manuel.md` §3.4.

Cette erreur est d'autant moins excusable qu'une Phase 0 antérieure avait
**mesuré juste**. `docs/phase0/phase0_portefeuille.md:848-852`, août 2026 :

> **AIXA : la donnée existe, la clé de jointure non.** L'univers porte bien
> secteur, industrie, pays et capitalisation pour AIXTRON — sous **`AIXA.DE`**,
> et sous 16 autres symboles (§2.4). Le portefeuille stocke `AIXA`. Une
> jointure `Universe.symbol == Transaction.ticker` rend **zéro ligne**.

Et `:1997` : « `AIXA` ne résout toujours pas — le portefeuille stocke `AIXA`,
l'univers porte `AIXA.DE` ». Le dépôt savait. Ma Phase 0 halal l'a contredit
sans le relire, et l'Annexe B de ce même document avait pourtant porté
l'affirmation au passif en écrivant « à vérifier au moment de la PR ». La
vérification a eu lieu — une PR trop tard.

### 6.3 Les corrections apportées

**Ajoutées, jamais substituées.** `docs/phase0/README.md` pose la règle : « ne
pas les réécrire après coup : une mesure se date ». Deux blocs datés ont été
insérés dans `halal_status_manuel.md`, sous les §3.4 et §10.1, sur le modèle
de ce qui a été fait pour la Restart Policy. Le texte d'origine reste lisible,
avec ce qui l'invalide juste en dessous.

`app/db/models.py:625-626` porte la même affirmation fausse dans un docstring
de code. **Non corrigé ici** — cette Phase 0 s'interdit toute ligne de code.
C'est le premier élément à reprendre dans la PR qui suivra, quelle qu'elle
soit.

---

## 7. LES OPTIONS — proposées, non codées

Ce que chacune rendrait pour **`AIXA`**, le cas dur, est la colonne qui
décide : il est détenu, il n'est dans aucun référentiel de titres, et le
système entier le manipule quand même.

### Option A — ne rien changer

`/halal` continue de rendre `never_verified` pour tout symbole.

- **Coût** : nul.
- **Suppose du référentiel** : rien.
- **Pour `AIXA`** : `never_verified` — **juste**. Il est détenu, il n'a jamais
  été vérifié.
- **Le défaut qui reste** : `ZZZZ` rend la même chose. Une faute de frappe
  reste indiscernable d'une tâche à faire.

### Option B — adosser à `universe` (le mécanisme de `/peers`)

Un `state: "unknown_symbol"`, ou un `unavailable_reason`, quand
`universe.symbol` ne trouve rien.

- **Coût** : une lecture indexée de plus par appel ; un couplage de `/halal` à
  `universe`, donc à la cadence de `refresh_universe` ; un quatrième état à
  documenter et à tester.
- **Suppose du référentiel** : que `universe` fasse autorité sur l'existence —
  ce que son propre modèle récuse (`models.py:84-86`, couche de découverte).
- **Pour `AIXA`** : **« symbole inconnu »**. **Faux, et c'est rédhibitoire.**
  Mesuré : `/peers/AIXA` rend déjà 404 pour cette raison exacte.
- **Verdict** : à écarter seule. Elle ne devient tenable qu'avec l'union, donc
  avec l'option C.

### Option C — l'union `universe ∪ transactions`, avec la convention exclue

Connu si présent dans l'un des deux, **sauf** les tickers de convention
(`CASH`, aujourd'hui le seul).

- **Coût** : deux lectures par appel ; une liste d'exclusions à maintenir, qui
  est exactement le genre de constante qu'on oublie ; le même quatrième état
  qu'en B.
- **Suppose du référentiel** : qu'on accepte de **construire** l'autorité
  d'existence plutôt que de la trouver — c'est-à-dire d'assumer qu'elle
  n'existe pas et de la définir.
- **Pour `AIXA`** : **`never_verified`**, correct, parce que `transactions` le
  porte. Pour `ZZZZ` : « symbole inconnu ». Pour `CASH` : « symbole inconnu »
  grâce à l'exclusion — sans elle, l'union le validerait doublement.
- **Verdict** : la seule des trois qui traite les trois cas justement. C'est
  aussi la plus chère, et elle fige une définition d'existence que rien
  n'impose aujourd'hui.

### Option D — étendre la traduction, et refuser ce qui ne résout pas

Faire de `PORTFOLIO_TICKER_TO_QUOTE` un vrai référentiel de résolution
(portefeuille → cotation), et déclarer inconnu ce qu'il ne résout pas.

- **Coût** : le plus élevé — c'est le chantier N4 déjà identifié dans
  `phase0_portefeuille.md:1687` (« 45 l. + 4 tests »), et il déborde très
  largement le statut halal.
- **Suppose du référentiel** : que la table de résolution devienne
  l'autorité — un troisième référentiel, maintenu à la main.
- **Pour `AIXA`** : correctement résolu vers `AIXA.DE`, donc connu.
- **Verdict** : hors de proportion pour le seul besoin du statut halal, mais
  c'est la seule option qui corrigerait **aussi** le 404 de
  `/ticker/AIXA/profile` — un défaut plus visible que celui du statut halal.

---

## 8. LA QUESTION QUI REVIENT AU PRODUCT OWNER

> Quand tu demanderas le statut halal d'un titre que tu ne détiens pas — par
> exemple avant de l'acheter — veux-tu que l'application te dise « ce symbole
> n'existe pas » quand tu te trompes de lettres ? Si oui, il faut choisir ce
> qui fait qu'un symbole existe, et le seul choix qui marche pour AIXA coûte
> deux lectures et une liste d'exceptions à tenir.

---

## 9. RECOMMANDATION — ne rien coder maintenant

**L'option A, et l'abandon du constat 1 en l'état.** Trois raisons, dans
l'ordre de force.

**1. Le constat 1 n'a aucun consommateur.** Mesuré lors de la Phase 0 halal :
le front ne contient **aucune occurrence** du statut halal — ni hook, ni
composant, ni appel. Le seul chemin d'accès est un `GET` manuel ou l'outil MCP
`ticker_halal_status`. Personne, aujourd'hui, ne peut se tromper de symbole
dans une interface, parce qu'il n'y a pas d'interface. Corriger maintenant,
c'est corriger un défaut que rien n'expose.

**2. La correction telle qu'imaginée aggraverait les choses.** Le constat 1
suggérait de réutiliser le mécanisme de `/peers` puisqu'il « existe déjà
quelque part dans le dépôt ». Il existe, et il classe `AIXA` avec `ZZZZ`.
Réutiliser sans mesurer aurait remplacé une confusion bénigne — deux choses
inconnues qui se ressemblent — par une affirmation fausse sur une position
détenue.

**3. Le vrai défaut est ailleurs, et il est plus visible.**
`GET /ticker/AIXA/profile` rend **404** sur une ligne qui vaut 23 % du
portefeuille. C'est un défaut que l'utilisateur peut rencontrer aujourd'hui,
sur une page qui existe, et dont la cause est la même absence de référentiel.
Un chantier « identité du symbole » devrait commencer par là, pas par le
statut halal.

**Ce qui doit être fait tout de suite, et qui ne coûte rien** : corriger
`app/db/models.py:625-626`, qui répète dans un docstring de code une
affirmation mesurée fausse. C'est de la documentation dans du code, à verser à
la prochaine PR qui touchera ce fichier.

**Ce qui ferait basculer vers l'option C** : le jour où le statut halal est
branché au front, ou le jour où le product owner l'interroge sur un titre non
détenu. Les deux se verront ; ni l'un ni l'autre n'est arrivé.

---

## Annexe A — sondes employées

| sonde | nature | écrit ? |
|---|---|---|
| `SELECT` sur `transactions`, `universe`, `information_schema` | SQL lecture | non |
| `GET /api/v1/portfolio/{transactions,summary}` | HTTP GET | non |
| `GET /api/v1/ticker/{7 symboles + AIXA.DE, CASH, ZZZZ}/{profile,peers,halal}` | HTTP GET | non |
| exécution locale de `resolve_quote_ticker`, `is_us_ticker` (×2) | local | non |
| `git grep`, lecture de `ticker_mapping.py` et `routes/ticker.py` | local | non |

Aucun `INSERT`, `UPDATE`, `DELETE`, `CREATE`, `ALTER` ni `DROP`. Aucun POST,
PUT ni DELETE. Aucune clé d'API n'est recopiée ici.

## Annexe B — reproduire les mesures décisives

```sql
-- Le cœur du constat 2 : un ticker détenu qui ne joint pas.
SELECT COUNT(DISTINCT t.ticker) FROM transactions t
  LEFT JOIN universe u ON u.symbol = t.ticker WHERE u.symbol IS NULL;   -- 1 (AIXA)

SELECT COUNT(*) FROM universe WHERE symbol = 'AIXA';        -- 0
SELECT COUNT(*) FROM universe WHERE symbol LIKE 'AIXA%';    -- 10
SELECT COUNT(*) FROM universe WHERE name ILIKE '%AIXTRON%'; -- 19

-- La collision de convention.
SELECT symbol, name FROM universe WHERE symbol = 'CASH';
--  CASH | Meta Financial Group, Inc.
```

```bash
# Le mécanisme de /peers appliqué à une position détenue.
curl -s "$API/api/v1/ticker/AIXA/peers"   # 404 data_unavailable
curl -s "$API/api/v1/ticker/ZZZZ/peers"   # 404 data_unavailable, corps identique
```

Les re-jouer fera bouger les nombres — `universe` est régénérée par
`refresh_universe`, et c'est précisément ce qui a fait passer 17 à 19.
