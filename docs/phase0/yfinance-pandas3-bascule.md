# Phase 0 — `repair=True` sous pandas 3, et ce que coûterait la bascule yfinance 1.x

Mesures du **2026-10-04**, poste local Windows 11, Python 3.13.15.
Scripts : `mesure_socle_yf.py`, `mesure_bascule_compat.py` (scratchpad de session,
non versionné — **les mesures ci-dessous font foi**).

Deux piles comparées, à pandas et numpy **identiques** :

| | pile de PRODUCTION | pile candidate |
|---|---|---|
| yfinance | **0.2.66** | **1.7.0** (dernière publiée) |
| pandas | 3.0.5 | 3.0.5 |
| numpy | 2.5.2 | 2.5.2 |
| curl_cffi | 0.7.4 | 0.16.3 (imposé) |

---

## 1. Le défaut annoncé existe encore. 10 échecs sur 10.

L'arborescence affirmait : « `repair=True` plante avec pandas 3.0.5 (ValueError) ».
**Confirmé, et le même pour toutes les cotations testées.**

```
ValueError: output array is read-only
  File "yfinance/scrapers/history.py", line 2600, in _fix_prices_sudden_change
    price_data[:,j] *= adj
```

| cotation | `history(6mo, repair=True)` | `history(5d, 1h, repair=True)` |
|---|---|---|
| AAPL | ÉCHEC | ÉCHEC |
| RIO.L | ÉCHEC | ÉCHEC |
| PETR4.SA | ÉCHEC | ÉCHEC |
| ISDW.L | ÉCHEC | ÉCHEC |
| AIXA.DE | ÉCHEC | ÉCHEC |

Cause : pandas 3 rend non inscriptible le tableau numpy sous-jacent au DataFrame ;
yfinance 0.2.x y écrit **en place**. Ce n'est pas un défaut de symbole ni de place
de cotation, c'est la pile.

**Le même appel SANS `repair` passe dans les 5 cas** (DataFrame 126 à 129 lignes).
Les quatre autres surfaces de la famille Yahoo passent aussi : `.info` (92 à
187 clés), `earnings_dates`, `calendar`, `funds_data`.

### Le mode de panne groupé est PIRE que le plantage

`yf.download(["AAPL","RIO.L","PETR4.SA","ISDW.L"], period="6mo", repair=True)`
rend un **DataFrame 0×24 sans lever aucune exception**. La même commande sur la
pile candidate avec l'extra `repair` rend **131×24**. Un appel groupé ne plante
donc pas : il rend un jeu vide, plausible, et muet.

### Mais le défaut ne sert AUCUNE donnée aujourd'hui

`grep -rn "repair" app/ scripts/` → **0 occurrence**. Le mot n'apparaît que dans
`CLAUDE.md:288`, pour expliquer qu'il est écarté. **Aucune donnée servie en
production ne dépend de ce chemin.** C'est pourquoi la production tourne sans
incident visible, et ce n'est pas une contradiction avec la mesure ci-dessus.

---

## 2. La bascule corrige le défaut — 32 cas sur 32 — mais pas en montant la version

`repair` est devenu un **extra optionnel** en 1.x. Métadonnées de `yfinance 1.7.0` :

```
scipy>=1.6.3;      extra == "repair"
scikit-learn>=1.0; extra == "repair"
```

| pile | bilan du même script de mesure |
|---|---|
| 0.2.66 | **21 passés / 11 échecs** |
| 1.7.0 **sans** l'extra | **22 passés / 10 échecs** — `ModuleNotFoundError: No module named 'scipy'` |
| 1.7.0 **avec** `yfinance[repair]` | **32 passés / 0 échec** |

Donc un simple `yfinance>=1.7` ne corrige rien : il remplace un `ValueError` par
un `ModuleNotFoundError`. Il faut `yfinance[repair]`, soit **scipy 1.18.1 +
scikit-learn 1.9.1** dans l'image de production — deux dépendances compilées pour
une option qu'aucun chemin de code n'appelle.

---

## 3. La surface d'API consommée passe la bascule : 34 entrées sur 34

Inventaire préalable de la surface réellement consommée (4 modules de prod,
8 scripts, 2 tests importent la bibliothèque ; tout le reste passe par le
wrapper `YFinanceService`). Vérification de présence sur les deux piles :

**Présents des deux côtés, à l'identique** — `yfinance.Ticker`, `download`,
`Search`, `Lookup`, `Sector`, `Industry`, `screen`,
`exceptions.YFDataException`, et les deux points les plus risqués de
l'inventaire : `yfinance.screener.screener.PREDEFINED_SCREENER_QUERIES` (module
interne) ainsi que **les deux attributs PRIVÉS** `Ticker._analysis._earnings_trend`
et `Ticker._analysis._fetch(["indexTrend"])`, dont la forme de réponse
`quoteSummary.result[0].indexTrend` reste lisible.

Les 27 accesseurs de `Ticker` consommés sont présents des deux côtés
(`financials`, `quarterly_*`, `balance_sheet`, `cashflow`, `fast_info` avec ses
**trois protocoles** attribut / `.get` / `__getitem__`, `institutional_holders`,
`mutualfund_holders`, `insider_transactions`, `recommendations`,
`upgrades_downgrades`, `analyst_price_targets`, `earnings_estimate`,
`revenue_estimate`, `growth_estimates`, `eps_trend`, `eps_revisions`, `news`,
`dividends`, `splits`, `earnings_dates`, `history_metadata`, `funds_data`,
`calendar`, `get_info`).

**Seul écart de signature mesuré** : le paramètre `proxy` disparaît de
`Ticker.__init__`, `Search.__init__`, `Lookup.__init__` et `screen`.
**Sans effet : le dépôt ne le passe nulle part.**

**Formes de retour inchangées** : `Ticker.history` rend un index tz-aware
(`America/New_York`, `index.name == "Date"`), `yf.download` un index naïf —
la distinction qu'épingle `tests/test_source_resilience.py:618-656` tient.
Les **159 libellés** de lignes d'états financiers d'AAPL sont identiques sur les
deux piles, témoin absent compris (`Goodwill`, qu'AAPL ne publie pas).

`curl_cffi` 0.16.3 accepte **les deux cibles d'imitation** que le dépôt utilise
(`impersonate="chrome124"` dans `yfinance_service.py:225` et `fx.py:80`,
`impersonate="chrome"` dans `yahoo_discovery.py:606`) : HTTP 200 sur
`query2.finance.yahoo.com` dans les deux cas, et `requests.exceptions.HTTPError`
existe toujours.

---

## 4. LE POINT QUI TRANCHE : en 1.7.0, un symbole inconnu NE LÈVE PLUS

C'est le risque n°1 de l'inventaire, et il est mesuré. `ZZZZ`, symbole
inexistant, session `curl_cffi` identique :

### Pile de production — 0.2.66

| surface | résultat | code HTTP récupérable |
|---|---|---|
| `.info` | **lève** | **404** |
| `.history(period=5d)` | **lève** | **404** |
| `.calendar` | **lève** | **404** |
| `.earnings_dates` | rend `None` | — |

Chaîne d'exceptions, pour les trois qui lèvent :

```
builtins.AttributeError          "'NoneType' object has no attribute 'text'"   (aucun code)
  └─ __context__ →
curl_cffi.requests.exceptions.HTTPError   "HTTP Error 404: "                   ← LE CODE EST ICI
```

C'est exactement ce que `YFinanceService._http_status`
(`app/services/yfinance_service.py:236-267`) remonte, et **exactement** ce que
son docstring décrit : yfinance plante dans son propre gestionnaire d'erreur
(`_fetch` fait `e.response.text` alors que `raise_for_status` n'attache pas de
`response`), si bien que le code de statut ne survit que dans `__context__`.

### Pile candidate — 1.7.0

| surface | résultat |
|---|---|
| `.info` | **AUCUNE EXCEPTION** — `dict` de **1 clé** |
| `.history(period=5d)` | **AUCUNE EXCEPTION** — `DataFrame (0, 6)` |
| `.calendar` | **AUCUNE EXCEPTION** — `dict` **vide** |
| `.earnings_dates` | rend `None` |

**yfinance 1.x a corrigé son gestionnaire d'erreur, et ce correctif emporte notre
détection avec lui.** Mesure corroborante sur une vraie cotation : `ISDW.L` —
un ETF dont Yahoo ne publie pas les fondamentaux — fait **lever** `calendar` en
0.2.66 (`AttributeError`, masquant un 404 `No fundamentals data found for symbol:
ISDW.L`) et rend **`{}`** en 1.7.0.

Conséquence sur nos routes, par lecture de `_classify_error`
(`yfinance_service.py:269-307`) : `status == 404` → `TickerNotFoundError` → 404
propre. Sans exception, aucune de ces branches ne s'exécute. Un symbole inconnu
ne rendrait plus un 404 : il rendrait **200 avec un payload creux**.

---

## 5. Ce que la mesure contredit dans le brief d'origine

1. **« Les quatre P1 Yahoo dépendent du socle » — FAUX, mesuré.**
   `calendar` et `funds_data`, les deux seules surfaces dont ces quatre éléments
   ont besoin, **fonctionnent sur la pile de production**. Le seul cas où la
   version change le résultat est `ISDW.L calendar` (lève en 0.2.66, rend `{}`
   en 1.7.0) — et le calendrier de résultats d'un ETF n'a pas d'objet. La
   dépendance annoncée n'existe pas ; les quatre éléments sont livrables sur
   `yfinance 0.2.66`.
2. **« Ou corriger la compatibilité pandas 3 » — hors de notre portée.**
   Le correctif est une ligne de `yfinance/scrapers/history.py`, dans la
   bibliothèque. La branche 0.2 n'est plus maintenue : il n'y a personne à qui
   l'adresser. La seule voie amont est la bascule.
3. **`fund_overview.feesExpensesInvestment` n'existe pas** (voir le chantier
   Benchmark) : `fund_overview` d'ISDW.L ne sert que `categoryName` (null),
   `family` et `legalType`. Les frais vivent ailleurs, dans deux unités
   différentes. L'arborescence annonçait « frais (funds_data) » : à corriger.

---

## 6. Ce qu'une bascule future devra faire AVANT de monter la version

Dans cet ordre, parce que l'inverse livre un faux vert en production :

1. **Reconstruire la détection « symbole introuvable » sans dépendre d'une
   exception.** En 1.x le signal devient la forme du payload (`.info` à 1 clé,
   `history` à 0 ligne), pas un code HTTP. C'est un critère à mesurer sur un
   panel, pas à deviner : il faut distinguer « symbole inexistant » de « symbole
   réel sans données » (ISDW.L est le témoin : réel, et sans fondamentaux).
2. Vérifier que `TickerNotFoundError`, `RateLimitError` et
   `SourceUnavailableError` restent distinguables — `_http_status` rendant
   `None` partout, tout tomberait aujourd'hui en 503.
3. Rejouer `tests/test_never_a_500.py`, `tests/test_quote_hygiene.py` et
   `tests/test_source_resilience.py`, qui épinglent ces classements.
4. Décider si l'extra `repair` entre dans l'image (scipy + scikit-learn
   compilés) ou si `repair` reste écarté — auquel cas la bascule ne corrige
   plus rien du défaut d'origine et ne se justifie que par autre chose.

---

## 7. Découverte au passage : 7 tests ne rougissent qu'entre minuit et 2 heures

Rien à voir avec yfinance, mais mesuré en lançant la suite et noté ici plutôt
que tu, parce que la note d'état du dépôt en annonce 2 là où il y en a 9.

Le bruit local connu du dépôt était « **2** échecs dans
`tests/test_governance.py` » (ni Redis ni clés). **La mesure du 04/10 en rend 9**,
reproduits à l'identique sur `main` nu :

- les 2 de `test_governance.py`, inchangés ;
- **7 de `tests/test_source_resilience.py`**, tous sur le bloc de fraîcheur
  (`..._reads_a_REAL_engine_and_dates_what_it_finds`,
  `..._ne_rajeunit_JAMAIS_la_tranche_la_plus_vieille`,
  `..._porte_les_DEUX_ages_et_leur_poids`,
  `..._ABANDONNEE_par_l_amont_ne_rougit_PAS_stale`,
  `..._ENTRETENUE_au_dela_du_seuil_rougit_TOUJOURS_stale`,
  `..._sont_NOMMEES_et_PESEES_jamais_masquees`,
  `..._jamais_mise_a_jour_mais_RECENTE_reste_entretenue`).

**La cause n'est ni Postgres ni une clé manquante : c'est l'heure.** Ces tests
bâtissent leurs fixtures avec `date.today()` — la date **LOCALE** — tandis que
`_freshness()` calcule l'âge sur la date **UTC**. Mesuré au moment du run :
`00:22` locale pour `22:22` UTC la veille, soit deux dates civiles différentes,
d'où un âge d'un jour trop court (`assert 199 == 200`).

Conséquence : **ces 7 tests ne peuvent échouer qu'entre minuit et 02h00 locales**
(décalage Europe/Paris), et ils sont verts les 22 autres heures. La CI, en UTC,
ne les voit jamais rougir. Un test qui dépend de l'heure à laquelle on le lance
est plus dangereux qu'un test rouge : il apprend à ne pas croire le rouge.

**Non corrigé ici** — hors du périmètre de ce chantier, et le fichier touché
appartient à la famille fraîcheur (#137, #141). Nommé pour être traité à part.
