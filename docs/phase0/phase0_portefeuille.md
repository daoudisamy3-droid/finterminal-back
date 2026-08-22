# Phase 0 — Chantier Portefeuille

**Dépôt porteur : `finterminal-back`** (`docs/phase0/phase0_portefeuille.md`).
Mesures prises le **2026-08-21**, portefeuille réel, prod
`finterminal-back-production.up.railway.app`.

Lecture seule : aucun code écrit, aucune branche, aucune PR, aucun `git`.
Aucune écriture sur la base — toutes les mesures passent par le MCP
FinTerminal (39 outils, lecture seule), par la lecture des deux dépôts, ou
par des scripts jetables exécutés dans le scratchpad de session.

---

## 0. Périmètre, méthode, et un trou dans la commande

### 0.1 Les 26 items n'ont pas été collés

La commande porte littéralement `[colle ici les 4 vagues et les 26 items]`.
Le marqueur n'a pas été remplacé : **je n'ai jamais reçu la liste**. Je ne
peux donc pas rendre la colonne « faisable / point de branchement / diff
estimé / y a-t-il mieux à faire » item par item.

Ce que j'ai fait à la place, et qui ne suppose rien : les quatre sections
« CE QUE LA PHASE 0 DOIT MESURER EN PRIORITÉ » sont, elles, entièrement
spécifiées. Elles sont traitées à fond, mesure par mesure (§2 à §5). Le §8
propose un découpage en PR construit **depuis les mesures**, pas depuis une
liste que je n'ai pas. Quand les 26 items arriveront, chacun se rangera dans
l'une des PR du §8 ou en sortira ; la grille de décision est déjà posée.

### 0.2 Deux dépôts, nommés à chaque fois

| | chemin | rôle dans ce rapport |
|---|---|---|
| **BACK** | `C:\Users\daoud\dev\finterminal-back` | porte le livrable ; toutes les routes, le moteur, le modèle |
| **FRONT** | `C:\Users\daoud\dev\finterminal-front` | audité en lecture ; aucune modification |

### 0.3 Ce que je n'ai PAS pu mesurer, et il faut le dire

- **La base Postgres de prod n'a pas été interrogée directement.** Le
  `DATABASE_URL` est présent dans `.env` du BACK, mais la connexion a été
  **refusée par le garde-fou de la session**. Conséquence : les types de
  colonnes réellement en place en production sont déduits de
  `app/db/models.py`, pas relevés dans `information_schema`. Comme `init_db`
  ne fait que `create_all` et ne recrée `transactions` que si elle est vide
  (`app/db/database.py:104-116`), un écart entre le modèle et la table
  déployée est **possible et invérifiable d'ici**. C'est la seule affirmation
  du rapport qui repose sur du code plutôt que sur une mesure.
- **Aucune clé `FINTERMINAL_API_KEY` en local** — `.env` du BACK ne contient
  que `DATABASE_URL`. `curl` direct sur les endpoints protégés rend 401 ; tout
  ce qui touche la prod passe donc par le MCP (authentifié en OAuth).
  Vérifié : `GET /api/v1/health` rend
  `access_control: {configured: true, request_authenticated: false}`.
- **Aucun POST/PUT/DELETE n'a été émis.** Le comportement des routes mutantes
  est établi en instanciant `TransactionIn` et `compute_positions` hors
  réseau (§2.2, §2.3), pas en écrivant dans la base.

### 0.4 Base de référence

```
$ ./.venv/Scripts/python.exe -m pytest -q -m "not network"
919 passed, 1 skipped, 7 deselected, 5 warnings in 268.44s (0:04:28)
```

Le dépôt est vert. Tout ce qui suit décrit des manques, pas des régressions.

---

## 1. Vérification des quatre affirmations de l'audit front

La commande demande de vérifier, pas de croire. Les quatre tiennent, deux
d'entre elles avec une nuance qui change leur priorité.

### 1.1 « Le back sert ~40 champs que l'écran n'affiche pas » — **CONFIRMÉ, 35 mesurés, et c'est un plancher**

Recensement des chemins de champs des payloads **réels** du 2026-08-21,
croisé avec une recherche du nom de feuille dans tout `FRONT/src/**` :

```
== /portfolio/summary : 50 champs servis | 33 lus | 17 JAMAIS lus (34 %) ==
     shape_version · fx_source · fx_as_of · pricing.cache_ttl_seconds
     pricing.priced_at_field · open_positions[].isin
     open_positions[].price_priced_at · open_positions[].price_source
     open_positions[].market_state · open_positions[].invested_native
     open_positions[].capital_pnl_native
     open_positions[].dividend_yield_on_cost_pct
     open_positions[].total_return_native · open_positions[].total_return_pct
     open_positions[].weighted_buy_fx · closed_positions[].isin
     closed_positions[].realized_pnl_native

== /portfolio/risk : 61 champs servis | 43 lus | 18 JAMAIS lus (30 %) ==
     shape_version · params.lookback_period · params.return_type
     params.annualization_factor · params.min_sessions_garch
     params.min_sessions_portfolio · fx_source · fx_as_of
     positions[].quote_ticker · positions[].close_native
     positions[].close_usd · positions[].priced_at
     positions[].fx_sessions_dropped · positions[].fx_dates_dropped
     positions[].weight · portfolio.weights
     portfolio.volatility_daily_pct_by_ticker · garch.<ticker>.mu

TOTAL des deux payloads : 111 champs servis, 35 jamais lus
```

**Biais de la méthode, à charge :** un champ est compté « lu » dès que son
nom de feuille apparaît **n'importe où** dans `src/`. `sessions`, `weight`,
`source` sont donc comptés lus alors qu'ils le sont peut-être ailleurs.
**35 est donc un plancher, pas un total.**

Et il manque un troisième payload : `GET /api/v1/portfolio/transactions` sert
**16 champs par ligne**, dont **zéro** n'atteint l'écran — le FRONT n'a même
pas de fetcher pour cet endpoint (`src/lib/api.js`, vérifié exhaustivement).
Le compte honnête est donc **35 champs morts sur des payloads consommés, plus
16 sur un payload jamais appelé**.

### 1.2 « Aucun chemin d'écriture côté front » — **CONFIRMÉ, sans nuance**

```
$ cd FRONT && grep -rn "useMutation" src/ | wc -l
0
$ grep -rn "<form" src/ | wc -l
0
$ grep -rn "\.post(\|\.put(\|\.delete(\|\.patch(" src/ | wc -l
2
```

Les deux occurrences sont `Set.prototype.delete` dans
`src/components/prices/PricesChart.jsx:462` et `:471`. **Aucun appel HTTP
mutant n'existe dans le FRONT.** `src/lib/api.js` ne déclare que des `GET` :
`fetchPortfolioSummary`, `fetchPortfolioRisk`, `fetchPortfolioMacroContext`,
et rien pour `/transactions`.

### 1.3 « La section Risque est en USD sur une page en EUR » — **CONFIRMÉ, mais ça vaut 0,58 point, et rien n'est affiché en USD aujourd'hui**

Le payload dit bien `base_currency: "USD"` (`/portfolio/risk`, shape v4),
sur une page dont l'en-tête imprime « Devise de base : EUR ».

Deux mesures qui recadrent la gravité.

**(a) Aucun montant n'est affiché dans la section Risque.**

```
$ cd FRONT && grep -c "formatCurrency" src/components/portfolio/*.jsx
CorrelationMatrix.jsx:0   GarchVolatilityTable.jsx:0
RiskSection.jsx:0         RiskVolatilityBanner.jsx:0
```

Zéro `formatCurrency`, zéro symbole monétaire. La section n'affiche que des
pourcentages et des corrélations. `base_currency`, `market_value_usd`,
`close_usd` et `weight` ne sont jamais rendus. **Il n'y a donc, à l'écran,
aucun chiffre libellé dans la mauvaise devise.** Le défaut est latent :
c'est la volatilité qui est calculée dans la mauvaise référence.

**(b) Ce que coûte réellement la mauvaise référence : 0,58 point.**

Même méthode que `app/services/risk.py` (rendements simples, covariance
empirique sur séances intersectées, ×100, ×√252), même fenêtre que le payload
servi, poids repris tels quels — les poids sont **invariants de devise**, un
facteur d'échelle commun se simplifiant au numérateur et au dénominateur.

```
fenêtre : 2021-08-19 -> 2026-08-20
séances retenues (intersection) : USD 1237 | EUR 1237

  volatilité annualisée    USD 23.88 %   EUR 24.46 %
  servi par /portfolio/risk : 24.01 % (base_currency: USD)

  ÉCART EUR - USD : +0.58 point annualisé (+2.4 % relatif)

    RIO    USD  29.57 %   EUR  30.52 %   écart +0.95 pt
    AIXA   USD  53.85 %   EUR  53.11 %   écart -0.74 pt
    EOG    USD  33.10 %   EUR  34.04 %   écart +0.94 pt
    VOXR   USD  48.69 %   EUR  49.39 %   écart +0.70 pt
```

La réplication USD (23,88 %) tombe à 0,13 point du chiffre servi (24,01 %) :
l'écart résiduel est celui du fixing ECB contre le spot yfinance, déjà
documenté à 1,01 % dans `CLAUDE.md`. La méthode est donc validée.

**Conclusion contestataire :** le défaut est réel, il est **latent**, et il
vaut **0,58 point de volatilité annualisée**. Trois autres défauts mesurés
plus bas valent respectivement une perte totale de données (§2.7), une
valorisation divisée par 4 (§3.2) et 3,65 % du capital investi (§6.3). Si les
26 items classent « Risque en EUR » avant ceux-là, **le classement est à
revoir**, et voilà la mesure qui le dit.

### 1.4 « La colonne Dividendes viole null ≠ 0 » — **CONFIRMÉ, et c'est pire que doctrinal**

`FRONT/src/pages/PortfolioPage.jsx:133-141` :

```jsx
key: 'dividends_native',
render: (row) =>
  row.dividends_native && row.dividends_native > 0
    ? formatCurrency(row.dividends_native, row.currency)
    : '—',
```

Un `0` s'affiche « — », exactement l'inverse de la doctrine que le dépôt
applique partout ailleurs (`ShortInterestChart`, `coerce_disclosed`,
`coerce_money`). **Mais les deux moitiés sont fautives dans le même sens**,
et c'est ce qui rend le défaut invisible : le BACK n'envoie jamais `null` —
`portfolio_engine.compute_positions` initialise `dividends = 0.0` et
`_num(None)` rend `0.0` (`app/services/portfolio_engine.py:82-132`). Le
`null` que le FRONT devrait distinguer n'arrive jamais.

Le vrai coût, mesuré : le « — » ne masque pas un zéro, il masque un
**dividende réellement détaché sur une position réellement détenue**. Voir
§6.2 — **0,47 USD non saisis contre 0,68 EUR affichés.**

---

## 2. VAGUE 1 — LA SAISIE

C'est le blocage annoncé. Mesuré à fond.

### 2.1 Signature exacte des 4 routes mutantes

Toutes dans `BACK/app/routes/portfolio.py`. Le modèle d'entrée est unique,
`TransactionIn` (lignes 40-55), partagé par `POST` et `PUT`.

| route | ligne | corps | codes de sortie |
|---|---|---|---|
| `POST /api/v1/portfolio/transactions` | `portfolio.py:79` | `TransactionIn` | **200** (objet créé), **400** type invalide, **422** pydantic, **401** clé absente |
| `PUT /api/v1/portfolio/transactions/{tx_id}` | `portfolio.py:139` | `TransactionIn` | **200**, **400**, **404** id inconnu, **422**, **401** |
| `DELETE /api/v1/portfolio/transactions/{tx_id}` | `portfolio.py:180` | — | **200** `{"deleted": id}`, **404**, **401** |
| `POST /api/v1/portfolio/import?replace=` | `portfolio.py:202` | `multipart` `.xlsx` | **200 TOUJOURS**, y compris sur échec total |

**`TransactionIn`, champ par champ** (`portfolio.py:40-55`) :

| champ | type | requis | défaut | contrainte déclarée |
|---|---|---|---|---|
| `date` | `datetime.date` | **oui** | — | aucune borne |
| `transaction_type` | `str` | **oui** | — | **aucune sur le modèle** ; testée dans le handler |
| `ticker` | `str` | **oui** | — | aucune (longueur, format, existence) |
| `company` | `str \| None` | non | `None` | aucune |
| `isin` | `str \| None` | non | `None` | **aucune** (ni longueur 12, ni clé de contrôle) |
| `quantity` | `float \| None` | non | `None` | **aucune** (signe libre) |
| `unit_price` | `float \| None` | non | `None` | **aucune** (signe libre) |
| `currency` | `str` | non | `"EUR"` | **aucune** — pas d'énumération |
| `fees` | `float` | non | `0.0` | **aucune** (signe libre) |
| `net_cash_flow` | `float \| None` | non | `None` | aucune |
| `fx_rate_to_eur` | `float \| None` | non | `None` | **aucune** (0 et négatif passent) |
| `dividend_amount` | `float \| None` | non | `None` | aucune |
| `notes` | `str \| None` | non | `None` | aucune (colonne `Text`, non bornée) |

**La seule validation métier de tout le module** est le triplet en dur, écrit
deux fois (`portfolio.py:87` et `:152`) :

```python
if ttype not in ("BUY", "SELL", "DIVIDEND"):
    raise HTTPException(400, f"transaction_type invalide : {payload.transaction_type}")
```

**Résolution du change** (`_resolve_fx_rate`, `portfolio.py:66-76`) :
`EUR → (1.0, "auto")` ; taux fourni → `(valeur, "manual")` ; sinon
`fx.get_eurusd_rate_at_date(date)` → `(1/eurusd, "auto")`.
`get_eurusd_rate_at_date` (`app/services/fx.py:180-200`) cherche le dernier
close **≤ date dans une fenêtre de 7 jours** — c'est un **report en arrière
silencieux**, exactement ce que `/portfolio/risk` s'interdit sur ses séances
FX (`CLAUDE.md`, « aucune interpolation, aucun report de la veille »). Les
deux règles coexistent dans le même module sans que rien ne le dise.

Et si yfinance ne répond pas : `usd_to_eur_rate(None)` rend `None`, la
transaction est **enregistrée avec `fx_rate_to_eur: null` et
`fx_rate_source: "auto"`**. Aucune erreur, aucun avertissement. Conséquence
mesurée dans le moteur : `weighted_fx_rate` passe à `None`, donc
`invested_eur` et `dividends_eur` passent à `None`, donc la ligne **sort
silencieusement des totaux EUR** (`portfolio_service.py:265-275`, les
compteurs sont gardés par `if ... is not None`). Une transaction saisie un
jour où la source est muette devient invisible dans le total du portefeuille,
sans le moindre signal.

### 2.2 Ce que la validation laisse réellement passer — 11 cas mesurés

Test hors réseau sur le modèle réel :

```
== Ce que la route accepte SANS broncher ==
   ACCEPTÉ  : quantité négative        (quantity = -10.0)
   ACCEPTÉ  : prix négatif             (unit_price = -93.44)
   ACCEPTÉ  : frais négatifs           (fees = -5.0)
   ACCEPTÉ  : devise inventée          (currency = "XYZ")
   ACCEPTÉ  : ticker vide              (ticker = "")
   ACCEPTÉ  : ticker 200 caractères
   ACCEPTÉ  : ISIN bidon               (isin = "PAS-UN-ISIN")
   ACCEPTÉ  : fx = 0
   ACCEPTÉ  : fx négatif               (fx_rate_to_eur = -1.5)
   ACCEPTÉ  : date en 1900
   ACCEPTÉ  : date en 2999

== Ce que la route REFUSE ==
   ACCEPTÉ par le modèle : type inconnu   -> 400 levé DANS le handler
   422 pydantic : date illisible          -> date_from_datetime_parsing
   422 pydantic : quantité texte          -> float_parsing
```

Deux cas méritent d'être suivis jusqu'à leur conséquence :

- **`currency: "XYZ"`** → `_resolve_fx_rate` voit « pas EUR », interroge
  `EURUSD=X`, et applique **le taux dollar à une devise qui n'est pas le
  dollar**. La ligne entre dans les totaux EUR avec un change faux. Rien ne
  le signale.
- **`fx_rate_to_eur: 0`** → `_fx_for` rend `0.0` (pas `None`), donc
  `fx_known` reste `True`, `fx_cost` reste à 0, et la garde
  `fx_cost > _EPS` (`portfolio_engine.py:144`) fait tomber `weighted_fx` à
  `None`. Même effacement silencieux qu'au §2.1.

**Aucun test ne couvre ces routes.** `grep` sur `tests/` :
`create_transaction`, `update_transaction`, `delete_transaction`,
`import_from_excel` — **zéro occurrence**. Les seuls tests qui mentionnent
`/portfolio/transactions` sont dans `tests/test_shared_key.py`, et ils
construisent une **application factice** pour éprouver le middleware, jamais
les vraies routes. Les 24 tests portfolio existants
(`test_portfolio_engine.py` 7, `test_portfolio_summary.py` 10,
`test_portfolio_mappings.py` 7) portent tous sur le calcul, jamais sur
l'écriture.

### 2.3 Le modèle `Transaction` : trois types, et le dépôt de cash n'en est pas un

`BACK/app/db/models.py:37-78`.

| colonne | type SQLAlchemy | type Postgres | nullable |
|---|---|---|---|
| `id` | `Integer` PK autoincrement | `integer` | non |
| `date` | `Date` | `date` | non |
| `transaction_type` | `String` | `varchar` **sans contrainte** | non |
| `ticker` | `String` indexé | `varchar` | non |
| `company`, `isin` | `String` | `varchar` | oui |
| `quantity`, `unit_price` | **`Float`** | **`double precision`** | oui |
| `currency` | `String` | `varchar` **sans contrainte** | non |
| `fees` | `Float` défaut `0.0` | `double precision` | **non** |
| `net_cash_flow`, `fx_rate_to_eur`, `dividend_amount` | `Float` | `double precision` | oui |
| `fx_rate_source` | `String` défaut `"auto"` | `varchar` | oui |
| `notes` | `Text` | `text` | oui |
| `created_at` | `DateTime(timezone=True)` | `timestamptz` | oui |

**Aucun `CheckConstraint`, aucun `Enum`, aucune `ForeignKey`, aucun `Index`
hors `ticker`.** Le triplet `BUY|SELL|DIVIDEND` n'existe qu'en commentaire et
dans le handler.

**Un dépôt de cash n'est pas représentable, et le contourner fabrique une
fausse ligne.** Trois portes, toutes fermées :

1. `POST /transactions` avec `transaction_type: "DEPOSIT"` → **400**.
2. `POST /import` : `_SENS_MAP` (`portfolio_import.py:26-33`) connaît
   `achat/buy/vente/sell/dividende/dividend`. Tout autre libellé produit
   `"Ligne N: sens inconnu"` et la ligne est sautée.
3. Insertion directe en base → mesuré sur le moteur :

```
$ python -c "compute_positions([{transaction_type:'DEPOSIT', ticker:'CASH', ...}, {BUY EOG ...}])"

closed: [ { "ticker": "CASH", "company": "Versement", "quantity_held": 0.0,
            "pru": 0.0, "total_invested_native": 0.0, "realized_pnl_native": 0.0,
            "dividends_received_native": 0.0, "status": "CLOSED" } ]
```

Le type inconnu est journalisé en `warning` puis ignoré
(`portfolio_engine.py:134-135`) — **mais `by_ticker[tx["ticker"]]` a déjà créé
le groupe.** Il en sort une **position clôturée fantôme**, qui s'affiche dans
le bloc « Positions clôturées (P&L réalisé) » de la page avec « +0,00 € ».
Un dépôt de cash bricolé n'échoue pas : il ment.

**Verdict : un quatrième type est nécessaire**, et il touche cinq points —
le handler (×2), `_SENS_MAP`, `compute_positions`, et `portfolio_service`.
Il ouvre aussi la question du solde de liquidités, que le module n'a jamais
eu à porter (§9, décision D3).

### 2.4 Recherche de ticker : il n'y a rien à brancher, tout à construire

**L'univers, mesuré :**

```
GET /screener?country=all&mic=all&include_delisted=true&limit=1
  -> total: 112 611          (snapshot univers 2026-08-16, financedatabase)
GET /screener?country=all&mic=all&include_delisted=false&limit=1
  -> total: 102 208          (10 403 délistés)
```

Le « 112k » de la commande est exact : **112 611 lignes**.

**Le seul endpoint qui le sert est `/api/v1/screener`, et il ne sait pas
chercher un symbole.** Sa signature (`app/routes/screener.py:187-231`)
n'accepte que des filtres **catégoriels** (`sector`, `industry`, `country`,
`exchange`, `mic`, `market_cap`, `include_delisted`), des bornes numériques,
`sort`/`order`/`limit`/`offset`. **Il n'y a ni `q`, ni `symbol`, ni `name`.**

Et il n'y a aucune recherche textuelle nulle part dans le BACK :

```
$ grep -rn "ilike\|\.like(\|contains(" app/ --include=*.py
(aucun résultat)
```

**Il n'existe donc aucun autocomplete, et aucun moyen d'obtenir la ligne
d'univers d'un symbole donné.** Tout est à construire.

**Ce qu'une recherche naïve rendrait, mesuré.** `AIXTRON SE` occupe
**17 lignes** de l'univers :

```
0NP9.IL · AIIXY · AIX2.F · AIXA.BE · AIXA.DE · AIXA.DU · AIXA.F · AIXA.HA
AIXA.HM · AIXA.MU · AIXA.SG · AIXA.TI · AIXAD.XC · AIXN.DE · AIXN.F
AIXT.VI · AIXXF
```

Un autocomplete branché tel quel sur `universe` proposerait ces 17 entrées
pour une seule société. **Le point de branchement n'est pas « ajouter un
`ILIKE` » ; c'est décider quelle ligne d'un émetteur multi-cotée est LA
bonne** (place primaire, MIC de référence, ou table de résolution
explicite). Sans cet arbitrage, la fonctionnalité produit du bruit.
Voir §9, décision D2.

### 2.5 Quantités décimales : `Float`, et `Decimal` ne changerait rien — mesuré

Le portefeuille réel porte des quantités à **8 décimales** :
`0.06466465`, `1.58420186`, `5.27240773`, `0.27606007`. Les fractions
d'action passent, aujourd'hui, sans perte visible :

```
saisi 0.06466465  -> float64 0.06466465  (repr exact 0.064664650000000004070876968...)
saisi 5.27240773  -> float64 5.27240773  (repr exact 5.272407730000000292136519419...)
```

**L'artefact `50.9799999392` n'est PAS une erreur de flottant.** C'est la
valeur vraie :

```
achat 1 : 0.265625   x 93.44 + 1.16 = 25.98
achat 2 : 0.27606007 x 90.56 + 0    = 24.9999999392
cost_basis = 50.9799999392   <- invested_native servi à l'identique

le même calcul en Decimal      : 50.9799999392
écart absolu float64 / Decimal : 1.052e-15 EUR
```

Le courtier a arrondi l'**ordre** à 25,00 €, pas la **quantité** : c'est le
produit qui retombe à 24,999999... Passer la colonne en `Numeric(20,10)`
donnerait **exactement le même chiffre**.

**Verdict, contre l'intuition : migrer `Float → Numeric` ne corrige aucun
défaut mesurable et ouvre le seul chemin de migration que le dépôt ne sait
pas faire** (`CLAUDE.md` : Alembic retiré, `create_all` seul, une table
peuplée se migre à la main). Le gain est nul, le risque est une table
non reconstructible. **À écarter, sauf si un jour un montant doit être
comparé à l'euro près pour un usage fiscal** — auquel cas le vrai levier est
un arrondi explicite à l'affichage, pas le type de colonne.

Marge restante : float64 tient ~15-17 chiffres significatifs. Une quantité à
8 décimales reste exacte jusqu'à **7 chiffres avant la virgule**
(`1234567.12345678` → écart 1,0e-10). Aucun courtier grand public ne sert de
telles lignes.

### 2.6 Frais : stockés, inclus dans le PRU, jamais affichés — mesuré sur RIO

`portfolio_engine.py:99-109` : `buy_cost = q * price + fee`, puis
`cost_basis += buy_cost`. Les frais sont donc **dans le coût, donc dans le
PRU**. Vérifié sur la ligne RIO réelle :

```
achat 1 : 0.265625   x 93.44 + 1.16 = 25.98
achat 2 : 0.27606007 x 90.56 + 0    = 24.9999999392
cost_basis = 50.9799999392    qty = 0.54168507

PRU avec frais    : 94.11372541465838   <- pru_native servi
PRU sans frais    : 91.97225971024086
écart imputable aux frais : 2.1415 USD par action  (+2,33 %)
```

À la vente, `proceeds = q * price - fee` (ligne 116) : les frais de vente
sont retranchés du produit. Le traitement est correct et symétrique.

**Ce qui manque : les frais ne sortent nulle part.** `fees` n'est pas dans le
payload de `/summary` — ni par ligne, ni en total. Il n'est lisible que dans
`/transactions`, que le FRONT n'appelle pas. Le poids réel est mesuré au
§6.3, et il est considérable.

### 2.7 SAUVEGARDE — le vrai trou n'est pas `DELETE`, et il efface tout en un appel

La commande demande le chemin de restauration après une suppression
accidentelle. La réponse mesurée est plus grave que la question.

**(a) `DELETE /transactions/{id}` — aucune restauration, mais le dégât est borné.**

`portfolio.py:180-190` : `db.delete(tx)` + `commit()`. Pas de `deleted_at`,
pas de corbeille, pas de journal. Une ligne perdue est perdue. **Une seule
ligne à la fois**, et un `404` protège d'un id inexistant.

**(b) `POST /import?replace=true` efface la TABLE ENTIÈRE et peut rendre un
200 de succès sur zéro import.** C'est le vrai trou.

`portfolio_import.py:128-193`, séquence exacte :

```python
if replace and existing:
    await db.execute(delete(Transaction))          # ligne 129 : purge totale
...
for idx, row in df.iterrows():
    ...
    if sens_raw is None or ticker is None:
        continue                                   # ligne 141 : ligne sautée, SANS erreur
...
await db.commit()                                  # ligne 191 : la purge est validée
return {"imported": imported, "skipped": 0, "errors": errors}
```

Le scénario de perte totale, sans aucun bug ni aucune malveillance :
un `.xlsx` dont la feuille s'appelle bien `Transactions` mais dont les
**en-têtes ne correspondent pas** à `_COLUMN_MAP` (accents perdus, colonnes
renommées, export d'un autre courtier). Alors `rename` ne mappe rien,
`row.get("sens")` rend `None` sur chaque ligne, chaque ligne part en
`continue` **sans alimenter `errors`**, et le `commit` valide la purge.

Résultat servi à l'appelant :

```json
{"imported": 0, "skipped": 0, "errors": []}
```

**HTTP 200. Zéro erreur. Table vide. Aucune sauvegarde.** C'est exactement le
« faux vert » que `CLAUDE.md` proscrit partout ailleurs — et il est ici sur
la seule table non reconstructible du dépôt.

**Aggravation au déploiement suivant.** `init_db._migrate_empty`
(`database.py:104-116`) *droppe* `transactions` si elle est vide. Après la
purge silencieuse, le prochain push sur `main` supprime et recrée la table.
Rien de plus n'est perdu — il n'y avait plus rien — mais toute tentative de
récupération par snapshot logique disparaît avec elle.

**(c) La sauvegarde documentée n'est pas réavalable telle quelle.**

`CLAUDE.md` promet : « JSON et pas CSV : c'est la forme exacte que l'endpoint
sert et que `POST /transactions` réavale ». Mesuré, la promesse est
**approximative** :

```
champs de la sauvegarde   : 16
champs acceptés par POST  : 13
PERDUS à la restauration  : ['created_at', 'fx_rate_source', 'id']
politique extras pydantic : ignore (défaut)
```

Trois écarts, chacun réel :

1. **La sauvegarde est un TABLEAU**, `POST /transactions` accepte un **objet**.
   Restaurer 15 lignes = 15 appels ; 500 lignes = 500 appels. Il n'existe
   aucune route de restauration en masse (`/import` ne mange que du `.xlsx`).
2. **`fx_rate_source` bascule `auto → manual`.** Le champ n'est pas accepté en
   entrée ; comme `fx_rate_to_eur` l'est, `_resolve_fx_rate` classe la ligne
   restaurée en `"manual"`. Le taux est préservé, sa **provenance** est
   falsifiée.
3. **`id` et `created_at` changent.** Les identifiants ne survivent pas à
   une restauration ; toute référence externe (note, rapprochement) casse.

**Chiffrage du minimum viable** — trois options, coût croissant :

| option | mécanisme | diff estimé | ce qu'elle couvre |
|---|---|---|---|
| **A — export avant destruction** | dans `import_from_excel`, avant `delete()` : sérialiser les lignes existantes et les écrire dans une colonne `notes` d'archive **ou** les rendre dans la réponse (`"backup": [...]`) | **~25 lignes** BACK, 0 migration | `replace=true` uniquement. L'appelant reçoit ce qu'il vient d'écraser, dans la réponse même. |
| **B — corbeille** | colonne `deleted_at TIMESTAMPTZ NULL` ; `DELETE` fait `UPDATE`, toutes les lectures filtrent `deleted_at IS NULL` ; route `POST /transactions/{id}/restore` | ~60 lignes BACK + **migration manuelle sur table peuplée** | `DELETE` unitaire ET `replace`. Le coût réel est la migration, pas le code. |
| **C — endpoint de restauration en masse** | `POST /transactions/bulk` acceptant le tableau que `GET` sert, `fx_rate_source` inclus, dans une seule transaction SQL | ~40 lignes BACK, 0 migration | rend la sauvegarde documentée réellement utilisable |

**Recommandation mesurée : A + C, pas B.** A supprime le seul chemin de
perte *totale* pour 25 lignes et zéro migration. C rend honnête la phrase de
`CLAUDE.md` pour 40 lignes et zéro migration. B est la seule qui exige
d'altérer une table peuplée — c'est-à-dire l'opération que le dépôt a
explicitement décidé de ne pas savoir faire — pour couvrir un cas (`DELETE`
unitaire) qui perd une ligne, là où A en couvre un qui perd tout.

---

## 3. VAGUE 2 — CE QUI EST RECONSTRUCTIBLE, ET CE QUI NE L'EST PAS

### 3.1 L'historique de valeur : reconstructible en entier, 7 appels, 1,1 s

Reconstruction complète effectuée, exactement comme le ferait un
`/portfolio/history` : quantité détenue à chaque date depuis `transactions`,
× clôture du jour, ÷ EUR/USD du jour.

```
première transaction : 2026-03-03 | aujourd'hui : 2026-08-21
tickers à interroger : ['AIXA','CRWD','EOG','NVO','RIO','VOXR'] (6)
appels réseau : 6 séries titres + 1 série FX = 7
durée totale de collecte : 1.10 s

calendrier UNION         : 123 séances de 2026-03-03 à 2026-08-21
calendrier INTERSECTION  : 118 séances  (perte : 5, soit 4,1 %)

courbe reconstruite : 123 points, 123 complets
  premier point : 2026-03-03 ->  55.06 EUR
  dernier point : 2026-08-21 -> 161.81 EUR
  /portfolio/summary current_value_eur du jour : 161.80 EUR
```

**Profondeur : 123 séances, bornée uniquement par la première transaction.**
Aucune ligne ne manque de données. Les séries elles-mêmes vont bien plus
loin, si des transactions antérieures étaient un jour saisies :

```
RIO   1990-06-28 -> 2026-08-21   9 103 séances
EOG   1989-10-04 -> 2026-08-21   9 288 séances
NVO   1981-04-30 -> 2026-08-21  11 420 séances
AIXA  1997-11-11 -> 2026-08-21   7 366 séances
CRWD  2019-06-12 -> 2026-08-21   1 809 séances
VOXR  2020-08-04 -> 2026-08-21   1 520 séances   <- la ligne la plus courte
```

**Coût :** 7 appels yfinance, 1,10 s à froid, sur des lignes déjà appelées
par `/risk` (qui tire 5 ans sur 4 tickers à chaque calcul non caché). Une
série `{date: close}` d'un an pèse **~13 Ko** ; la profondeur maximale la plus
lourde (NVO, 45 ans) pèse **373 Ko** et dépasserait le plafond MCP de 200 Ko —
mais pas celui d'un endpoint REST.

**Une décision de conception à trancher, et elle contredit `/risk`.** Le
calendrier UNION garde 123 points, l'INTERSECTION en garde 118 — **4,1 % de
perte**, due aux jours fériés XETRA/NYSE non alignés. `/portfolio/risk`
intersecte, et c'est **juste pour une covariance** (un rendement n'existe pas
sans ses deux bornes). Une **courbe de valeur** n'a pas cette contrainte : un
portefeuille a une valeur tous les jours où au moins une place cote. Il faut
donc **reporter la dernière clôture connue** pour les lignes dont la place est
fermée — c'est-à-dire faire exactement ce que le dépôt s'interdit sur les
séries FX de `/risk`. Les deux règles sont justes, chacune pour sa question ;
elles doivent être **nommées dans le payload**, comme `fx_source` et
`weights_priced_at` le sont déjà. Voir §9, décision D4.

### 3.2 Le piège qui rend la courbe fausse : les splits — mesuré à 29,5 %

**yfinance sert une série rétro-ajustée sur la base d'aujourd'hui, sur TOUTE
sa longueur.** Les quantités en base, elles, sont celles du jour de l'ordre.
Le produit des deux est faux dès qu'un split est intervenu entre les deux
dates.

```
CRWD : split 4:1 le 2026-07-02
  prix de transaction saisi le 2026-03-03           : 386.61
  clôture servie AUJOURD'HUI pour le 2026-03-03     :  97.8550
  rapport : 3.951  == le ratio du split
```

Effet mesuré sur la courbe reconstruite du portefeuille réel :

```
points de courbe : 123 | points où le split change la valeur : 2
  2026-03-03  naïf  55.06 EUR   corrigé  71.29 EUR   écart +16.23 EUR (+29.5 %)
  2026-03-04  naïf  58.20 EUR   corrigé  75.23 EUR   écart +17.03 EUR (+29.3 %)
```

**La courbe naïve est 29,5 % trop basse sur ses deux premiers points**, à
cause d'un split survenu quatre mois plus tard sur une ligne déjà clôturée.

**Et ce n'est pas seulement un problème d'historique : le défaut est armé sur
`/portfolio/summary` aujourd'hui.** `compute_positions` somme les quantités
brutes ; `_get_quote` lit `regularMarketPrice`, c'est-à-dire le prix
**après** split. Si un split frappe une ligne **ouverte**, la valorisation
est divisée par le ratio, en silence :

```
sur 0.06466465 CRWD au prix du jour :
  valeur servie   12.28 USD   (quantité pré-split × prix post-split)
  valeur réelle   49.11 USD
```

Aucune des 4 lignes ouvertes n'a subi de split depuis son achat — **le défaut
ne mord pas aujourd'hui, il attend**. Le seul split du portefeuille est tombé
sur CRWD, vendue le 2026-03-05, quatre mois avant.

`/portfolio/risk` est exposé de la même façon : `close_native` vient d'un
historique ajusté, `quantity` de la base. `market_value_usd` et `weight`
seraient faux sur la ligne splittée.

**La règle de correction, mesurée** — et elle n'est pas celle qu'on écrit
d'instinct. On multiplie la quantité par le produit de **tous** les splits
postérieurs à la date de transaction, **quelle que soit la date évaluée** :
la série étant rétro-ajustée sur toute sa longueur, le facteur ne dépend pas
du point de la courbe. Écrire `if date_tx < date_split <= date_évaluée`
(le réflexe naturel) rend **0 point corrigé** — mesuré, c'est la première
version que j'ai écrite et elle était fausse.

La donnée nécessaire existe déjà : `/api/v1/ticker/{symbol}/dividends-splits`
la sert, et `yf.Ticker(s).splits` la rend en un appel.

### 3.3 XIRR — pyxirr a bien son wheel cp313, et le gain est mesuré à ×2,8

**Le wheel existe.** La Phase 0 réclamée depuis le débrief est faite :

```
$ python -c "urlopen('https://pypi.org/pypi/pyxirr/json')"
latest version: 0.10.8   requires_python: >=3.7   license: Unlicense
requires_dist: None                      <- AUCUNE dépendance déclarée

wheels cp313/abi3 : 25, dont
  pyxirr-0.10.8-cp313-cp313-manylinux_2_17_x86_64.manylinux2014_x86_64.whl
  pyxirr-0.10.8-cp313-cp313-musllinux_1_2_x86_64.whl
  pyxirr-0.10.8-cp37-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl
```

Le wheel `manylinux_2_17_x86_64` couvre l'image Railway. Le wheel
`cp37-abi3` couvre en prime toute version future de Python sans republication.
`.python-version` du BACK vaut **`3.13`** : la cible est exacte.

**Aucune épingle ne bouge**, vérifié sous les contraintes du dépôt :

```
$ pip install --dry-run -c <requirements.txt nettoyé> pyxirr
Collecting pyxirr
  Downloading pyxirr-0.10.8-...whl.metadata (9.4 kB)
Would install pyxirr-0.10.8
```

Une seule ligne. `requires_dist: None` le garantissait déjà : une lib sans
dépendance ne peut déplacer aucune épingle.

**Licence : Unlicense** — dédicace au domaine public. Ce n'est pas
littéralement MIT/Apache/BSD, c'est **plus permissif que les trois**. La
grille du §7 est satisfaite, à condition d'accepter que « MIT/Apache/BSD »
désigne la classe permissive et non trois libellés exacts. Voir §9,
décision D5.

**Ce que XIRR change, mesuré sur les 15 flux réels**, en EUR, valorisation du
2026-08-21 à `totals.current_value_eur` :

```
première transaction : 2026-03-03   valorisation : 2026-08-21   durée : 171 jours
flux sortants EUR : 253.54   flux entrants EUR : 108.77   valeur finale : 161.80

XIRR annualisé      : 30.83 %       (NPV au taux trouvé : -2.065e-14)
total_pnl_pct servi : 10.88 %       (P&L / investi, non annualisé)
```

**Un facteur 2,8 entre les deux chiffres.** Ils ne mesurent pas la même
chose : `total_pnl_pct` traite un euro versé en mars et un euro versé en mai
comme équivalents ; XIRR pondère par la durée d'exposition. Pour un DCA,
c'est XIRR qui répond à la question.

**Caveat à porter dans le payload, pas à taire.** Sur **171 jours**,
l'annualisation extrapole un demi-exercice sur douze mois : elle amplifie
mécaniquement. Un `xirr` servi sans sa fenêtre serait un chiffre spectaculaire
et fragile. Le payload doit porter `xirr`, `xirr_window_days`,
`xirr_first_cash_flow`, et **`null` avec sa raison** quand il n'y a pas de
changement de signe dans les flux — la bissection ci-dessus part d'un test
`npv(lo)*npv(hi) > 0` précisément pour ça.

**Et une note d'implémentation qui n'a pas besoin de pyxirr.** La mesure
ci-dessus a été produite par une **bissection bornée de 400 itérations en
stdlib pure** (`npv(r) = Σ aᵢ / (1+r)^(dᵢ/365)`), convergée à `2e-14`. C'est
~20 lignes. pyxirr reste préférable — il est plus rapide, testé, et évite de
réécrire un solveur — mais **le chantier XIRR n'est pas bloqué par la
dépendance** : si l'ajout d'un binaire Rust à l'image pose un jour question,
la solution stdlib est déjà mesurée et donne le même chiffre.

**Note de versionnement, à ne pas oublier.** `xirr` entre dans
`/portfolio/summary`, dont la version de forme est `SUMMARY_SHAPE_VERSION`.
`CLAUDE.md` pose la règle : **on bumpe quand la version protège un cache**.
Celle de `/summary` n'entre dans aucune clé et le payload est reconstruit à
chaque appel — le bump de `v2 → v3` est donc **documentaire**, contrairement
à ce que le débrief annonce comme une exigence. À faire quand même, pour que
deux payloads de formes différentes ne portent pas le même numéro, mais sans
croire que ça protège quoi que ce soit.

### 3.4 Benchmark halal — SPUS et ISDW testés, et **ISDW.L gagne de 18 ans**

Profondeur réelle mesurée chez yfinance, la source du BACK :

```
symbole   1re séance   der. séance  séances dev.   libellé
SPUS      2019-12-18   2026-08-21      1677 USD    SP Funds S&P 500 Sharia
HLAL      2019-07-16   2026-08-21      1786 USD    Wahed FTSE USA Shariah
UMMA      2022-01-07   2026-08-21      1159 USD    Wahed Dow Jones Islamic World
SPWO      2023-12-20   2026-08-21       669 USD    SP Funds S&P World ex-US
SPSK      2019-12-31   2026-08-21      1669 USD    SP Funds DJ Global Sukuk
SPRE      2020-12-30   2026-08-21      1417 USD    SP Funds S&P Global REIT Sharia
ISDW.L    2008-01-02   2026-08-21      4708 USD    iShares MSCI World Islamic UCITS
ISWD.L    2009-01-02   2026-08-21      4453 GBp    (même fonds, ligne en PENCE)
ISDU.L    2008-01-02   2026-08-21      4707 USD    iShares MSCI USA Islamic UCITS
ISDE.L    2008-01-03   2026-08-21      4707 USD    iShares MSCI EM Islamic UCITS
IGDA.L    2022-01-07   2026-08-21      1165 USD    Invesco Dow Jones Islamic
URTH      2012-01-12   2026-08-21      3673 USD    MSCI World (témoin NON halal)
ISDW.DE / ISDU.DE : AUCUNE SÉRIE (pas de ligne XETRA)
```

**ISDW.L couvre 4 708 séances depuis le 2008-01-02, soit 18,6 ans — contre
1 677 pour SPUS.** Il traverse 2008, 2020 et 2022, les trois seuls régimes
qui rendent une comparaison de risque instructive. SPUS n'en traverse qu'un.

Qualité de série, parce que la profondeur seule ne suffit pas :

```
symbole  libellé exact                                dev.  séances  plates       5y: plates
ISDW.L   iShares MSCI World Islamic UCITS ETF USD     USD     4708   245 (5.2%)   5 (0.4%)
ISDU.L   iShares MSCI USA Islamic UCITS ETF USD       USD     4707   306 (6.5%)   6 (0.5%)
ISWD.L   (même fonds)                                 GBp     4453    61 (1.4%)   7 (0.6%)
IGDA.L   Invesco Dow Jones Islamic                    USD     1165     8 (0.7%)   8 (0.7%)
SPUS     SP Funds S&P 500 Sharia                      USD     1677    21 (1.3%)  19 (1.5%)
URTH     MSCI World (témoin)                          USD     3673   219 (6.0%)   6 (0.5%)
```

Sur les 5 dernières années — la fenêtre que `/risk` utilise — ISDW.L affiche
**0,4 % de clôtures plates**, soit **moins que SPUS (1,5 %) et autant que le
témoin URTH (0,5 %)**. Les 5,2 % de plates sur l'historique complet sont
concentrés sur les années anciennes et peu liquides ; ils n'affectent pas la
fenêtre exploitée.

**Trois pièges mesurés, à ne pas contourner par intuition :**

1. **`ISWD.L` est le MÊME fonds coté en PENCE (`GBp`).** Le confondre avec
   `ISDW.L` (USD) introduit un facteur ~100 et un change GBP. C'est le piège
   exact de `PayVsPerformanceChart` documenté côté FRONT : lire l'unité, pas
   le nom.
2. **Aucune ligne EUR n'existe.** Testées et absentes : `ISDW.AS`, `ISDW.MI`,
   `ISDW.SW`, `ISDW.PA`, `IGDA.MI/DE/AS`, `ISDU.MI/AS`, `ISDE.MI`, `WSRI.DE`,
   `IISW.DE`, `ISLM.MI/L`. Le seul `.DE` qui répond, `IUSL.DE`, est
   *Dow Jones Global **Sustainability** Screened* — de l'ESG, pas du Sharia.
   **La conversion EUR est donc obligatoire quel que soit le choix**, et le
   BACK a déjà les deux machineries (fixing ECB pour `/risk`, spot yfinance
   pour `/summary`).
3. **`ISDW.AS` et `ISDW.MI` lèvent `AttributeError`**, pas un 404 — c'est
   très exactement le défaut amont documenté dans `CLAUDE.md` (« un ticker
   inexistant `ZZZZ` sort en **503** et non en 404, parce que yfinance plante
   dans sa propre gestion d'erreur »). Toute sonde de symbole benchmark doit
   attraper `Exception`, pas un statut.

**Ce que la commande demandait, et qui n'est pas le bon critère.** « Quel ETF
a une série exploitable **depuis la date de ta première transaction** » — la
première transaction est le **2026-03-03**, il y a **171 jours**. **Les douze
candidats la couvrent.** La profondeur n'est donc *pas* discriminante pour le
besoin immédiat ; elle le devient pour l'horizon 3-10 ans annoncé. Le vrai
discriminant aujourd'hui est **le périmètre** : le portefeuille tient RIO
(UK), AIXA (DE), EOG (US), VOXR (Cayman/CA) — il est mondial. Le comparer au
S&P 500 Sharia (SPUS) mesurerait surtout un écart géographique.

**Recommandation : `ISDW.L`** — MSCI World Islamic, USD, 4 708 séances depuis
2008, 0,4 % de plates sur 5 ans, périmètre mondial comme le portefeuille.
`SPUS` en second si une référence US pure est un jour voulue. `IGDA.L`
(Invesco DJ Islamic, 2022) et `UMMA` (2022) sont trop courts et n'apportent
rien qu'ISDW.L n'ait déjà.

---

## 4. VAGUE 3 — D'OÙ VIENNENT SECTEUR ET PAYS ?  *(CORRIGÉ au §19 : VOXR est dans l'univers, 3 lignes sur 4 résolvent)*

Mesuré sur les quatre lignes ouvertes, AIXA comprise, comme demandé.

| ligne (ticker en base) | trouvé dans l'univers ? | symbole d'univers | secteur | industrie | pays | capi | place |
|---|---|---|---|---|---|---|---|
| **EOG** | **oui, symbole identique** | `EOG` | Energy | Oil, Gas & Consumable Fuels | United States | Large Cap | NYQ / XNYS |
| **RIO** | **oui, symbole identique** | `RIO` | Materials | Metals & Mining | **United Kingdom** | Large Cap | NYQ / XNYS |
| **AIXA** | **non sous ce symbole** | `AIXA.DE` | Information Technology | Semiconductors & Semiconductor Equipment | Germany | Mid Cap | GER / XETR | 
| **VOXR** | **NON — absent de l'univers** | — | — | — | — | — | — |

**AIXA : la donnée existe, la clé de jointure non.** L'univers porte bien
secteur, industrie, pays et capitalisation pour AIXTRON — sous **`AIXA.DE`**,
et sous 16 autres symboles (§2.4). Le portefeuille stocke `AIXA`. Une
jointure `Universe.symbol == Transaction.ticker` rend **zéro ligne**.
La table de résolution existe déjà et ne demanderait qu'à être réutilisée :
`app/services/ticker_mapping.py` porte exactement `{"AIXA": "AIXA.DE"}`, mais
son docstring dit « Sert **UNIQUEMENT** à récupérer le prix live ». L'étendre
est un choix, pas une évidence.

**VOXR : absent, et ce n'est pas un problème de suffixe.**

```
GET /screener?country=all&industry=Metals & Mining&mic=XNAS&market_cap=Micro Cap
  -> total: 11, aucun VOXR
     ACNT · ATLX · BGL · FRD · IONR · LGO · NAMM · NVA · SYNL · USGO · ZTEK

GET /screener?country=Cayman Islands&industry=Metals & Mining&mic=all
  -> Vox Royalty Corp. présent sous VOX.V (VAN/XTSX) et VOXCF (PNK/OTCM)
     — jamais sous VOXR, sa cotation Nasdaq
```

Le snapshot FinanceDatabase du 2026-08-16 **ne contient pas la ligne Nasdaq
de Vox Royalty**. Aucune règle de suffixe ne rattrape ça : il faudrait
associer `VOXR` → `VOX.V` ou `VOXCF`, deux places et deux devises
différentes.

**Verdict : 2 lignes sur 4 résolvent par symbole exact ; 4 émetteurs sur 4
existent dans l'univers si l'on accepte une résolution inter-place, qui
n'existe pas.** Une répartition sectorielle branchée naïvement afficherait
donc **Energy 50 % / Materials 50 %** sur deux lignes, en omettant AIXTRON
(Information Technology) et Vox Royalty (Materials) — soit **39,7 % du
portefeuille invisible** au poids `/risk` du jour.

**Deux avertissements de sémantique, tirés du dépôt lui-même.**

- `CLAUDE.md`, docstring de `Universe` : « Couche de **DÉCOUVERTE** : aucun
  champ ne doit alimenter un calcul financier ou un signal. Le GICS de
  FinanceDatabase est **approximé par la communauté** ». Un camembert
  sectoriel affiché sans cette réserve fait passer une approximation
  communautaire pour une classification.
- **`country` est le pays du SIÈGE, pas de l'activité.** RIO ressort
  « United Kingdom », alors que l'essentiel de son actif industriel est
  australien. Une « répartition géographique » construite sur ce champ dirait
  quelque chose de vrai sur le domicile juridique et de faux sur l'exposition.
  Le libellé de l'écran doit dire lequel des deux il montre.

---

## 5. CE QUE J'AI VÉRIFIÉ SUR LE MCP, ET QUI CHANGE LA MÉTHODE

Le MCP est bien en prod, 39 outils, et il a servi de source primaire pour
tous les payloads de ce rapport. Deux limites rencontrées, à connaître avant
la prochaine Phase 0 :

- **`ticker_ohlcv` refuse au-delà de 200 Ko.** Mesuré : une série
  `{date: close}` de NVO en profondeur maximale pèse 373 Ko, RIO 262 Ko, EOG
  268 Ko. `period=5y` est déjà refusé (240 Ko). Les mesures de profondeur du
  §3.1 et du §3.4 ont donc été faites **en local via yfinance**, la même
  source que le BACK, et non via le MCP.
- **`screener` n'a pas de filtre par symbole.** Localiser AIXA, RIO, EOG et
  VOXR a demandé quatre requêtes catégorielles construites à la main
  (§4). C'est la même absence que celle qui bloque l'autocomplete (§2.4) —
  vue de l'agent cette fois, pas de l'écran.

---

## 6. VAGUE 4 — CE QUE JE N'AI PAS DEMANDÉ

Grille appliquée : gratuit sans astérisque, déterministe, vérifiable,
licence permissive, compatible Railway, **zéro IA générative**. Les six
propositions ci-dessous n'ajoutent **aucune dépendance** — elles n'utilisent
que des données déjà en base ou déjà servies par un endpoint existant.

### 6.1 Garde-fou splits et opérations sur titres — **priorité 1**

Le seul défaut mesuré qui produit un **chiffre faux à l'écran** plutôt qu'un
chiffre manquant. Mécanisme, ampleur (÷4) et règle de correction exacte :
**§3.2**. Il n'est dans aucune vague.

Coût : la donnée est déjà servie par `/ticker/{symbol}/dividends-splits`.
Un helper `split_factor(ticker, since_date)` + son application dans
`compute_positions`, `portfolio_service` et `risk`.
**Diff estimé : ~50 lignes BACK + 4 tests.**

Grille : gratuit ✓ · déterministe ✓ · vérifiable (le ratio est publié) ✓ ·
aucune dépendance ✓ · zéro IA ✓.

### 6.2 Rapprochement des dividendes — **priorité 2**

Comparer, pour chaque ligne, `dividende par action × quantité détenue la
veille du détachement` aux transactions `DIVIDEND` réellement saisies.
Mesuré sur le portefeuille réel :

```
ligne date ex       /action qté la veille   brut dû | saisi le     saisi % du brut | statut
RIO   2026-03-06     2.5400   0.26562500    0.6747 | 2026-04-16    0.66    97.8% | RAPPROCHÉ
RIO   2026-08-14     2.1100   0.54168507    1.1430 | -                -        - | non échu (7 j)
EOG   2026-07-17     1.0200   0.37901706    0.3866 | -                -        - | MANQUANT (35 j)
VOXR  2026-06-30     0.0150   5.27240773    0.0791 | -                -        - | MANQUANT (52 j)
AIXA  2026-05-14     0.1500   1.00136051    0.1502 | 2026-05-19    0.11    73.2% | RAPPROCHÉ
```

Quatre choses que ce tableau établit, et qu'aucun écran ne dit :

1. **Deux dividendes détachés sur des positions détenues n'ont jamais été
   saisis** : EOG 0,3866 USD et VOXR 0,0791 USD, soit **0,466 USD ≈ 0,40 EUR**
   contre **0,678 EUR affichés** en dividendes. Le total servi est
   sous-estimé d'environ **59 %**.
2. **Le « — » de la colonne Dividendes sur EOG et VOXR ne cache pas un zéro**,
   il cache ces montants. C'est la vraie gravité du §1.4.
3. **Les dividendes saisis sont NETS de retenue à la source**, et le taux se
   lit : AIXA à **73,2 %** du brut, soit exactement `1 − 26,375 %` (impôt
   allemand + Soli). RIO à 97,8 %. Le rapprochement ne doit donc **jamais**
   conclure « écart = erreur » — il doit nommer l'écart et laisser trancher.
4. **La transaction est datée du PAIEMENT, la source du DÉTACHEMENT.** Un
   rapprochement à date exacte ne rapproche rien : RIO ex-2026-03-06 est saisi
   le 2026-04-16, 41 jours plus tard. J'ai écrit la première version avec une
   fenêtre de ±10 jours et elle déclarait RIO manquant — c'est mesuré, et
   c'est le piège à documenter.

Aucune dépendance nouvelle. **Diff estimé : ~70 lignes BACK (un service pur,
testable offline) + 1 endpoint en lecture.**

### 6.3 Coût de friction — **priorité 3, et le chiffre est brutal**

Aucun écran, aucun payload ne montre les frais. Mesuré sur les 15
transactions réelles :

```
== FRAIS ==
  11 ordres d'achat, montant brut 246.56 EUR, frais 6.98 EUR -> 2.83 % du brut
   2 ordres de vente,                         frais 2.02 EUR
  frais totaux 9.00 EUR sur 246.56 EUR investis bruts -> 3.65 %

  détail par ordre :
    2026-03-03 CRWD  brut  21.37 EUR  frais 0.00 EUR  ->  0.00 %
    2026-03-03 NVO   brut  49.38 EUR  frais 0.99 EUR  ->  2.01 %
    2026-03-05 NVO   brut  34.27 EUR  frais 1.00 EUR  ->  2.91 %
    2026-03-05 RIO   brut  21.33 EUR  frais 1.00 EUR  ->  4.67 %
    2026-03-06 RIO   brut  21.54 EUR  frais 0.00 EUR  ->  0.00 %
    2026-03-10 AIXA  brut  16.00 EUR  frais 1.00 EUR  ->  6.25 %
    2026-03-12 AIXA  brut  10.99 EUR  frais 1.00 EUR  ->  9.10 %
    2026-03-12 AIXA  brut   4.50 EUR  frais 1.00 EUR  -> 22.22 %   <---
    2026-04-20 EOG   brut  21.29 EUR  frais 0.00 EUR  ->  0.00 %
    2026-04-20 EOG   brut  20.28 EUR  frais 1.00 EUR  ->  4.91 %
    2026-05-06 VOXR  brut  25.61 EUR  frais 0.00 EUR  ->  0.00 %

  P&L total servi par /portfolio/summary : +15.94 EUR
  frais déjà payés                       :   9.00 EUR, soit 56 % du P&L
```

**Un ordre de 4,50 € a payé 22,22 % de frais. Les frais cumulés représentent
56 % du P&L total du portefeuille.** Pour un process DCA à 150-250 €/mois,
c'est le premier levier de performance, et il est invisible.

Ce n'est pas une opinion sur la stratégie : c'est de l'arithmétique sur des
colonnes déjà stockées. Un champ `fees_native` / `fees_eur` par ligne et un
`totals.fees_eur`, plus le ratio frais/investi.

**Diff estimé : ~15 lignes BACK** (les frais sont déjà agrégés dans
`cost_basis`, il suffit de les compter séparément) **+ bump documentaire de
`SUMMARY_SHAPE_VERSION`**.

### 6.4 Cadence des versements — **priorité 4**

Le process annoncé est « 150-250 €/mois ». Ce que la base contient :

```
== CADENCE DES VERSEMENTS ==
    2026-03 :  185.37 EUR  OK
    2026-04 :   42.57 EUR  hors cible
    2026-05 :   25.61 EUR  hors cible
    2026-06 :    0.00 EUR  AUCUN VERSEMENT
    2026-07 :    0.00 EUR  AUCUN VERSEMENT
    2026-08 :    0.00 EUR  AUCUN VERSEMENT
```

**Trois mois consécutifs sans aucune transaction.** Deux lectures possibles —
les versements ont cessé, ou ils ont eu lieu et n'ont pas été saisis — et
**l'application est incapable de distinguer les deux**. C'est précisément ce
que la Vague 1 doit rendre possible : sans chemin de saisie, l'absence de
donnée et l'absence de versement se confondent.

Le tableau lui-même est trois lignes de `GROUP BY` sur `date_trunc('month')`.
La valeur n'est pas dans le calcul, elle est dans le fait qu'il n'existe pas.

**Diff estimé : ~25 lignes BACK.** À livrer **après** la Vague 1, sinon il
mesure la saisie et pas le versement.

### 6.5 Volatilité et rendement en devise de compte — **priorité 5**

Cf. §1.3 : `/portfolio/risk` mesure en USD ce qu'un investisseur EUR subit
en EUR, pour **0,58 point annualisé (+2,4 %)**. Le correctif n'est pas de
remplacer USD par EUR — `CLAUDE.md` explique très bien pourquoi
`/ticker/volatility` reste en devise de cotation — mais de **servir les deux
et de dire lequel est lequel**, comme le dépôt le fait déjà pour `fx_source`
et `weights_priced_at`.

**Diff estimé : ~40 lignes BACK** (le calcul est déjà paramétré par une
devise cible) **+ bump de `PORTFOLIO_SHAPE_VERSION` — celui-là est
OBLIGATOIRE**, la version entre dans la clé de cache `/risk` (TTL 7 jours).

### 6.6 Ce que je ne propose PAS, et pourquoi

- **Un solde de liquidités complet** (dépôts, retraits, cash non investi,
  intérêts). Le dépôt de cash est nécessaire (§2.3) ; un module de trésorerie
  ne l'est pas. Il doublerait le modèle pour une question — « combien
  dort ? » — que le relevé du courtier répond déjà.
- **Une alerte de rééquilibrage.** Ce serait une allocation déguisée, et
  `CLAUDE.md` a tranché : « Mesure seulement — aucune allocation n'est
  proposée ».
- **Un backtest « qu'aurait donné 200 €/mois depuis 2021 ».** Sur 4 lignes
  choisies a posteriori, il mesurerait le biais de survie. Le débrief le dit
  déjà (Cat. 13) et il a raison.

---

## 7. CE QUE JE CONTESTE

Quatre points, chacun avec sa mesure.

### 7.1 L'écartement des libs d'optimisation : **maintenu, mais un des quatre est mal rangé**

Vérification factuelle des quatre :

```
quantstats     0.0.81  Apache-2.0   8 dépendances directes :
   matplotlib>=3.7, numpy, pandas, python-dateutil, scipy, seaborn, tabulate, yfinance
skfolio        0.20.2  BSD-3        8 dépendances directes :
   numpy, scipy, pandas, cvxpy-base, clarabel, scikit-learn, joblib, plotly
riskfolio-lib  7.3.0   BSD-3       15 dépendances directes :
   numpy, scipy, pandas, matplotlib, clarabel, SCS, cvxpy, scikit-learn,
   statsmodels, arch, xlsxwriter, networkx, astropy, pybind11, vectorbt
pyportfolioopt 1.6.0   MIT          6 dépendances directes :
   cvxpy, numpy, pandas, scikit-base, scikit-learn, scipy

poids des wheels cp313 manylinux x86_64 :
   matplotlib 10.0 Mo · scikit-learn 9.1 Mo · plotly 9.9 Mo · cvxpy 4.4 Mo
```

**Trois confirmations, chacune renforcée par la mesure :**

- **riskfolio-lib tire `astropy` (astronomie) et `vectorbt` (framework de
  backtest).** 15 dépendances directes pour une lib d'allocation. L'argument
  de doctrine (« aucune allocation n'est proposée ») suffisait ; celui-ci est
  vérifiable en une commande.
- **skfolio et PyPortfolioOpt** tirent `cvxpy` + `clarabel` + `scikit-learn`
  (~14 Mo) pour résoudre un problème d'optimisation sur **4 actifs et
  1 233 séances**. Le débrief a raison : à 4 lignes, la question d'allocation
  ne se pose pas.
- La position « skfolio → plus tard » reste la bonne.

**Le point que je conteste : `quantstats` n'est pas une lib d'optimisation
d'allocation.** C'est une lib de **rapport de performance** — Sharpe,
drawdown, rendements glissants, comparaison à un benchmark. Le motif d'écart
énoncé dans la commande (« elles supposent un capital fixe réallouable ») ne
s'y applique pas : quantstats ne réalloue rien.

**Ce qui ne change pas le verdict — l'écart tient, pour les deux raisons du
débrief, désormais chiffrées :** (a) ses conventions d'annualisation et de
drawdown ne sont pas exposées, ce qui est le contraire de « sortie
déterministe vérifiable » ; (b) il tire **matplotlib (10,0 Mo) + seaborn**
dans une image déjà à 511 Mo, pour produire du **rendu** — alors que le rendu
est le métier du FRONT, qui a déjà `lightweight-charts` et `recharts`.

**La conséquence pratique du bon rangement.** Ce que quantstats aurait
apporté et qui manque vraiment, c'est exactement la Vague 2 : XIRR,
comparaison au benchmark, rendement pondéré par les flux. **pyxirr (1 Mo,
zéro dépendance) + ~60 lignes déterministes le couvrent**, en gardant les
conventions écrites dans le dépôt plutôt que cachées dans une lib. Écarter
quantstats n'est donc pas renoncer à la fonction — c'est refuser de
l'importer avec 10 Mo de rendu et des conventions muettes.

### 7.2 Le classement de « Risque en USD » est trop haut

Mesuré à **0,58 point de volatilité annualisée**, sur une section qui
**n'affiche aujourd'hui aucun montant** (§1.3). À comparer, dans le même
rapport : un chemin de perte totale de la seule table non reconstructible
(§2.7), une valorisation divisible par 4 (§3.2), 3,65 % du capital en frais
invisibles (§6.3). Le correctif est peu cher (§6.5) — mais il ne doit pas
passer devant les trois autres.

### 7.3 `Float → Decimal` n'a pas d'objet

Mesuré au §2.5 : `Decimal` rend le **même chiffre** à 1,0e-15 près sur la
ligne réelle qui a l'air fausse. La migration coûterait l'unique opération
que le dépôt ne sait pas faire — altérer une table peuplée sans Alembic. À
retirer du chantier, sauf besoin fiscal explicite.

### 7.4 « Profondeur du benchmark depuis la première transaction » n'est pas le bon critère

La première transaction date de **171 jours**. Les douze candidats testés la
couvrent. Le critère ne trie rien. Ce qui trie, c'est le **périmètre**
(mondial contre S&P 500) et la **qualité de série sur la fenêtre de calcul**
(0,4 % de plates sur 5 ans pour ISDW.L contre 1,5 % pour SPUS) — §3.4.

---

## 8. DÉCOUPAGE EN PR ATOMIQUES ET ORDRE RECOMMANDÉ

Chaque PR est indépendamment mergeable et laisse le dépôt vert. Les diffs
sont des estimations tirées du code lu, pas des mesures.

### Bloc A — arrêter de perdre et arrêter de mentir *(avant toute nouvelle fonctionnalité)*

| # | PR | dépôt | contenu | diff | bloque |
|---|---|---|---|---|---|
| **A1** | `fix(portfolio): import replace ne peut plus vider la table en silence` | BACK | sérialiser l'existant **avant** `delete()` et le rendre dans la réponse ; compter les lignes sautées dans `errors` ; refuser `replace=true` si `imported == 0` | ~25 l. + 4 tests | — |
| **A2** | `fix(portfolio): corriger les quantités des splits` | BACK | `split_factor()` + application dans `compute_positions`, `portfolio_service`, `risk` | ~50 l. + 4 tests | — |
| **A3** | `feat(portfolio): restauration en masse depuis la sauvegarde JSON` | BACK | `POST /transactions/bulk` acceptant le tableau que `GET` sert, `fx_rate_source` compris, en une transaction SQL | ~40 l. + 3 tests | A1 |
| **A4** | `fix(portfolio): valider ce que la saisie accepte` | BACK | `Enum` sur `transaction_type` et `currency`, `ge=0` sur `quantity`/`unit_price`/`fees`, `gt=0` sur `fx_rate_to_eur`, longueur de `ticker`, **erreur explicite si le change ne se résout pas** | ~35 l. + 8 tests | — |

**A1 d'abord, sans discussion.** C'est le seul chemin mesuré vers une perte
totale, et il rend 200.

### Bloc B — la saisie *(la Vague 1 proprement dite)*

| # | PR | dépôt | contenu | diff | bloque |
|---|---|---|---|---|---|
| **B1** | `feat(screener): recherche de symbole` | BACK | `q=` sur `/screener` (`ILIKE` sur `symbol` et `name`), index trigram ou préfixe, borne de résultats, **règle de désambiguïsation multi-place assumée** (§2.4, décision D2) | ~50 l. + 5 tests | décision D2 |
| **B2** | `feat(portfolio): quatrième type de transaction — dépôt` | BACK | `DEPOSIT` dans le handler, `_SENS_MAP`, `compute_positions` (ne crée plus de position fantôme), `portfolio_service` | ~45 l. + 6 tests | décision D3 |
| **B3** | `feat(portfolio): écran de saisie` | FRONT | `fetchTransactions` / `createTransaction` / `updateTransaction` / `deleteTransaction` dans `api.js`, hooks `useMutation`, formulaire, autocomplete sur B1, **confirmation explicite avant suppression** | ~450 l. | A3, A4, B1, B2 |
| **B4** | `feat(portfolio): liste des transactions` | FRONT | tableau lisant les 16 champs aujourd'hui jamais servis à l'écran, frais compris | ~180 l. | B3 |

### Bloc C — mesurer ce qui manque *(la Vague 2)*

| # | PR | dépôt | contenu | diff | bloque |
|---|---|---|---|---|---|
| **C1** | `feat(portfolio): frais dans le payload` | BACK | `fees_native`/`fees_eur` par ligne, `totals.fees_eur`, ratio frais/investi ; bump **documentaire** de `SUMMARY_SHAPE_VERSION` | ~15 l. + 3 tests | — |
| **C2** | `feat(portfolio): XIRR` | BACK | `pyxirr==0.10.8` dans `requirements.txt`, `xirr` + `xirr_window_days` + `xirr_unavailable_reason`, garde `null` obligatoire | ~50 l. + 6 tests | décision D5 |
| **C3** | `feat(portfolio): historique de valeur` | BACK | `GET /portfolio/history`, calendrier UNION + report explicite, `calendar_rule` nommée dans le payload, dépend de A2 | ~120 l. + 8 tests | A2, décision D4 |
| **C4** | `feat(portfolio): benchmark` | BACK | série `ISDW.L` convertie EUR, alignée sur C3, `benchmark_symbol`/`benchmark_currency`/`benchmark_fx_source` dans le payload | ~70 l. + 5 tests | C3, décision D6 |
| **C5** | `feat(portfolio): rapprochement des dividendes` | BACK | service pur + endpoint lecture ; ne conclut jamais « erreur », nomme l'écart | ~70 l. + 6 tests | A2 |
| **C6** | `feat(portfolio): courbe de valeur et benchmark` | FRONT | graphe C3 + C4, XIRR et frais dans les KPI | ~250 l. | C1..C4 |

### Bloc D — le reste

| # | PR | dépôt | contenu | diff | bloque |
|---|---|---|---|---|---|
| **D1** | `fix(portfolio): dividendes en null quand aucun n'a été perçu` | BACK+FRONT | `dividends_native: null` au lieu de `0.0` côté moteur, `isMissing` côté FRONT comme dans `ShortInterestChart` | ~20 l. | C5 |
| **D2** | `feat(risk): volatilité en devise de compte` | BACK | second bloc EUR, les deux nommés ; **bump OBLIGATOIRE de `PORTFOLIO_SHAPE_VERSION`** (entre dans la clé de cache) | ~40 l. + 4 tests | — |
| **D3** | `feat(portfolio): secteur et pays des positions` | BACK | jointure via une table de résolution étendue depuis `ticker_mapping`, `sector`/`country` avec leur réserve « couche de découverte » | ~45 l. + 4 tests | décision D1 |
| **D4** | `feat(portfolio): cadence des versements` | BACK | agrégat mensuel contre cible | ~25 l. + 3 tests | B2 |

### Ordre recommandé, et pourquoi

```
A1 → A2 → A4 → A3        (arrêter de perdre, arrêter de mentir)
   → B1 → B2 → B3 → B4   (la saisie, le blocage annoncé)
   → C1 → C2 → C5        (les trois gains à coût quasi nul)
   → C3 → C4 → C6        (l'historique, le plus gros morceau)
   → D1 → D2 → D3 → D4
```

Trois justifications, chacune adossée à une mesure :

1. **A1 avant tout.** Un chemin qui vide la seule table non reconstructible
   en rendant 200 ne doit pas survivre à une PR de plus.
2. **A2 avant C3.** Une courbe de valeur construite sans correction de split
   est fausse de 29,5 % sur le portefeuille réel — livrer C3 d'abord, ce
   serait publier un graphique faux et le corriger ensuite.
3. **C1, C2 et C5 avant C3.** ~135 lignes au total pour : le premier levier
   de performance du process (frais, 3,65 %), la seule mesure de rendement
   juste pour un DCA (XIRR, ×2,8 contre le chiffre servi) et 59 % de
   dividendes manquants. C3 pèse ~370 lignes avec le FRONT.

---

## 9. DÉCISIONS QUI REVIENNENT À DAOUDI

Six arbitrages. Aucun ne se déduit d'une mesure ; chacun bloque une PR.

**D1 — `ticker_mapping` devient-il la table de résolution générale ?**
Son docstring dit « Sert **UNIQUEMENT** à récupérer le prix live ». L'étendre
à l'univers (secteur, pays, benchmark) donne une clé unique et un seul
endroit à maintenir. La refuser impose une seconde table, avec le risque
qu'elles divergent. **Bloque D3.**

**D2 — quelle ligne d'un émetteur multi-coté l'autocomplete propose-t-il ?**
17 lignes pour AIXTRON, 3 pour Vox Royalty, dont aucune sous `VOXR`. Trois
options : (a) tout proposer, à charge de l'utilisateur ; (b) une seule par
émetteur, choisie par une liste blanche de MIC ; (c) filtrer sur les places
que le portefeuille utilise réellement. **Bloque B1.**

**D3 — un dépôt de cash crée-t-il un solde de liquidités ?**
`DEPOSIT` suffit à rendre la cadence des versements mesurable (§6.4) sans
solde. Un solde ouvre trésorerie, retraits, intérêts, et double le modèle.
**Bloque B2.**

**D4 — calendrier UNION ou INTERSECTION pour la courbe de valeur ?**
UNION garde 123 points au prix d'un report de clôture ; INTERSECTION en garde
118 (−4,1 %) sans jamais reporter. `/risk` intersecte à raison. Les deux se
défendent ; il faut choisir et l'écrire dans le payload. **Bloque C3.**

**D5 — « Unlicense » satisfait-il « MIT/Apache/BSD » ?**
pyxirr est en dédicace au domaine public : plus permissif que les trois, mais
littéralement aucun des trois. Si la grille désigne la classe permissive,
c'est oui. Sinon, la bissection stdlib de 20 lignes donne le même chiffre à
2e-14. **Bloque C2.**

**D6 — `ISDW.L` (USD, LSE, 18,6 ans) est-il le benchmark ?**
Il n'existe aucune ligne EUR d'un ETF actions halal monde ; la conversion est
obligatoire dans tous les cas. Alternative : `SPUS` (S&P 500 Sharia, 6,7 ans),
plus court et plus étroit que le portefeuille. **Bloque C4.**

---

## 10. ANNEXE — MESURES, COMMANDES, REPRODUCTIBILITÉ

Toutes les mesures de ce rapport viennent d'une de ces quatre sources.

| source | ce qu'elle a servi |
|---|---|
| **MCP FinTerminal (prod)** | `portfolio_transactions`, `portfolio_summary`, `portfolio_risk`, `screener`, `screener_options`, `health` — §1, §2.4, §4 |
| **Lecture des deux dépôts** | signatures, moteur, modèle, validation, import — §1.1, §1.2, §1.4, §2.1, §2.3, §2.7 |
| **Scripts jetables (scratchpad)** | XIRR, précision flottante, censement des champs, `TransactionIn`, `compute_positions`, reconstruction d'historique, rapprochement dividendes, splits, frais, cadence, volatilité EUR |
| **Réseau direct** | PyPI JSON (pyxirr, quantstats, skfolio, riskfolio, pyportfolioopt) ; yfinance (profondeurs, splits, dividendes, séries benchmark) |

**Commandes clés, rejouables telles quelles :**

```bash
# base de référence
cd finterminal-back && ./.venv/Scripts/python.exe -m pytest -q -m "not network"
#   -> 919 passed, 1 skipped, 7 deselected

# absence de chemin d'écriture côté FRONT
cd finterminal-front
grep -rn "useMutation" src/ | wc -l          # 0
grep -rn "<form" src/ | wc -l                # 0
grep -rn "\.post(\|\.put(\|\.delete(\|\.patch(" src/   # 2 = Set.delete

# absence de recherche textuelle côté BACK
cd finterminal-back
grep -rn "ilike\|\.like(\|contains(" app/ --include=*.py   # aucun résultat

# pyxirr sous les épingles du dépôt
grep -v '^\s*#' requirements.txt | grep -v '^\s*$' | sed 's/\[standard\]//' > /tmp/cons.txt
./.venv/Scripts/python.exe -m pip install --dry-run -c /tmp/cons.txt pyxirr
#   -> Would install pyxirr-0.10.8   (aucune autre ligne)

# absence de montant dans la section Risque du FRONT
cd finterminal-front && grep -c "formatCurrency" src/components/portfolio/*.jsx
#   -> 0 partout
```

**Une note de méthode, apprise en route et qui vaut au-delà de ce rapport.**
La règle de correction des splits que j'ai écrite en premier —
`if date_tx < date_split <= date_évaluée` — est celle que dicte l'intuition,
et elle est fausse : elle rend **0 point corrigé** sur un portefeuille où
2 points le sont réellement de 29,5 %. Elle n'a été prise en défaut que
parce que la sortie affichait le **nombre de points touchés** et non
seulement la courbe finale. Une mesure qui n'imprime que son résultat ne
peut pas se contredire elle-même.

---

## 11. ADDENDUM — A1 chiffré : le correctif minimal est un `rollback`

Question posée après lecture du §2.7 : quel est le correctif **minimal** au
chemin de perte totale de `POST /import?replace=true` ?

### 11.1 La mesure qui tranche

`portfolio_import.py` exécute la purge (ligne 129) et les insertions dans
**une seule session SQLAlchemy**, et ne commite qu'à la ligne 191. La purge
n'est donc **pas encore durable** au moment où l'on sait combien de lignes ont
été importées. Vérifié — SQLite synchrone, même unit-of-work SQLAlchemy 2.0,
autre driver :

```
lignes avant import        : 15
lignes après delete()      : 0   (dans la transaction, non committée)
imported                   : 0
-> correctif A : rollback()
lignes après rollback      : 15  -> TABLE INTACTE

contre-épreuve, code actuel (commit inconditionnel) : 0  -> PERDUE
```

**Le chemin de perte totale se ferme par trois lignes.** Il n'a jamais fallu
ni corbeille, ni migration, ni export préalable : il fallait ne pas valider
une purge dont on vient de constater qu'elle n'a rien remplacé.

### 11.2 Les cinq options, chiffrées

| | option | diff | migration | ferme la perte TOTALE | ferme la perte PARTIELLE | ce qu'elle coûte |
|---|---|---|---|---|---|---|
| **A** | `rollback()` si `imported == 0` | **~7 l. + 2 tests** | non | **oui** | non | rien |
| **B** | A + rendre l'écrasé dans la réponse (`"replaced": [...]`) | ~17 l. + 3 tests | non | oui | **atténue** (l'appelant reçoit ce qu'il a perdu) | rien |
| **C** | B + garde de proportion (`imported < existing × seuil` ⇒ refus sauf `force=true`) | ~25 l. + 5 tests | non | oui | oui | **un seuil sans mesure derrière** |
| **D** | corbeille `deleted_at` | ~60 l. + 6 tests | **oui, table peuplée, à la main** | oui | oui | la seule opération que le dépôt a décidé de ne pas savoir faire |
| **E** | retirer le paramètre `replace` | ~8 l. **retirées** | non | oui | oui | **rend l'endpoint utilisable une seule fois** |

Deux options se disqualifient par une mesure du dépôt lui-même :

- **E est plus chère qu'elle n'en a l'air.** Sans `replace`, la branche
  `existing and not replace` (ligne 117) rend un `warning` et importe zéro :
  l'endpoint devient **write-once**, et toute correction d'un fichier source
  passerait par un accès manuel à la base. On supprimerait le chemin de perte
  en supprimant le chemin d'usage.
- **C introduit un seuil arbitraire.** `CLAUDE.md` est explicite : « Avant de
  corriger une constante qui a l'air arbitraire, y chercher la mesure qui l'a
  produite. » Il n'existe aucune mesure qui dise à partir de quelle proportion
  un import est suspect — 15 lignes remplacées par 12 peut être une correction
  volontaire. Un seuil inventé ici serait exactement la constante que le
  dépôt interdit d'écrire.

### 11.3 Recommandation : **B**, et A seul si le budget est nul

**A** ferme le trou mesuré pour ~7 lignes et zéro risque. **B** ajoute
10 lignes et transforme la réponse en filet : l'appelant reçoit, dans le
corps du 200, le tableau exact qu'il vient d'écraser — **dans la forme même
que `POST /transactions/bulk` (PR A3) réavalera**. Les deux ensemble
rendent la destruction réversible sans toucher au schéma.

**D reste ouverte, plus tard, pour un autre cas.** La corbeille couvre
`DELETE /transactions/{id}`, qui perd **une** ligne. B couvre celui qui perd
**tout**. L'ordre est dicté par l'ampleur, pas par l'élégance.

---

## 12. RANGEMENT DES 26 ITEMS

Reçus après coup. Décisions D1-D6 validées, contestations Decimal / quantstats /
Risque-en-EUR actées, A1 tranchée sur l'option B.

Colonnes : **F** faisable · **branchement** fichier:ligne · **diff** estimation
tirée du code lu · **PR** du §8 · **?** un point contesté (détail au §13).

### VAGUE 0a — corriger ce qui est faux (annoncée « front seul »)

| # | item | F | branchement | diff | PR | ? |
|---|---|---|---|---|---|---|
| 1 | `total_return_pct` au lieu de `capital_pnl_pct` | **non tel quel** | `FRONT/PortfolioPage.jsx:108-113` | — | C1b | **§13.1** |
| 2 | Dividendes : `0` s'affiche `0` | oui, **mais back d'abord** | `FRONT/PortfolioPage.jsx:133-141` + `BACK/portfolio_engine.py:86` | 6 l. front + 8 l. back | D1 | §13.2 |
| 3 | dire que Risque est en USD | oui | `FRONT/RiskSection.jsx:27` | 4 l. | **0a-1** | §13.3 |
| 4 | dire pourquoi deux prix cohabitent | oui | `FRONT/PortfolioPage.jsx:164-172`, lit `pricing.note` déjà servi | 8 l. | **0a-1** | — |
| 5 | afficher `fx_source` / `fx_as_of` | oui | `FRONT/PortfolioPage.jsx:166-171`, champs servis jamais lus | 6 l. | **0a-1** | — |
| 6 | supprimer le bouton « Importer mes transactions » | oui | `FRONT/DashboardHome.jsx:170-177` | 8 l. | **0a-1** | **§13.4** |
| 7 | supprimer le P&L recalculé côté front | **non, front seul** | `FRONT/PortfolioPage.jsx:143-158` | — | C1b | **§13.1** |

### VAGUE 0b — afficher ce qui est déjà servi (annoncée « front seul »)

| # | item | F | branchement | diff | PR | ? |
|---|---|---|---|---|---|---|
| 8 | poids par ligne | **non, front seul** | `/risk positions[].weight` (jamais lu) contre `/summary` | — | C1b | **§13.5** |
| 9 | `dividend_yield_on_cost_pct` | **oui** | `FRONT/PortfolioPage.jsx`, colonne | 10 l. | **0b-1** | dépend de D1 pour le sens |
| 10 | `invested_eur` par ligne | **oui** | idem, champ servi jamais lu | 8 l. | **0b-1** | — |
| 11 | `price_priced_at` / `market_state` | **oui** | idem, 2 champs servis jamais lus | 14 l. | **0b-1** | — |
| 12 | volatilité empirique à côté de la GARCH | **oui** | `FRONT/GarchVolatilityTable.jsx`, `portfolio.volatility_daily_pct_by_ticker` | 16 l. | **0b-2** | **§13.6** |
| 13 | `unconditional_annualized_pct` | **oui** | idem, même tableau | 8 l. | **0b-2** | fusionne avec 12 |

### VAGUE 1 — la saisie

| # | item | F | branchement | diff | PR | ? |
|---|---|---|---|---|---|---|
| 14 | bouton + : dépôt, ou achat/vente | oui | `FRONT/PortfolioPage.jsx` + `BACK/portfolio.py:87` (`DEPOSIT`) | 45 l. back + 60 l. front | B2, B3 | reprend le bouton de l'item 6 |
| 15 | autocomplete ticker | oui | **rien à brancher** : `BACK/routes/screener.py:187`, aucun `q=`, aucun `ILIKE` dans tout `app/` | 50 l. back + 70 l. front | B1 | D2 tranchée |
| 16 | champs achat/vente | oui | `BACK/portfolio.py:40-55` (`TransactionIn`) | 35 l. back (A4) + 180 l. front | A4, B3 | 11 saisies absurdes acceptées aujourd'hui |
| 17 | modifier / supprimer | oui | `PUT`/`DELETE` existent, `portfolio.py:139,180` | 0 l. back + 90 l. front | B3 | — |
| 18 | protection avant destruction | oui | `BACK/portfolio_import.py:129,191` | 17 l. + 3 tests | **A1 (option B)** | déjà chiffrée §11 |

### VAGUE 2 — flux et vérité

| # | item | F | branchement | diff | PR | ? |
|---|---|---|---|---|---|---|
| 19 | cash calculé | **oui, mais gardé `null`** | `BACK/portfolio_engine.py` | 25 l. | C7 | **§13.7 — contredit D3** |
| 20 | XIRR | oui | `portfolio_service.py:299`, `pyxirr==0.10.8` | 50 l. + 6 tests | **C2** | D5 tranchée |
| 21 | historique de valeur | oui | nouvel endpoint, dépend de **A2 (splits)** | 120 l. + 8 tests | **C3** | D4 tranchée |
| 22 | benchmark DCA halal | oui | série `ISDW.L`, alignée sur C3 | 70 l. + 5 tests | **C4** | **§13.8 — le meilleur des 26** |

### VAGUE 3 — le process

| # | item | F | branchement | diff | PR | ? |
|---|---|---|---|---|---|---|
| 23a | allocation **devise** + concentration | **oui, aujourd'hui** | `portfolio_service.py`, `currency` déjà en base | 30 l. + 20 l. front | **C8** | §13.9 |
| 23b | allocation **secteur / pays** | **bloqué** | jointure `Universe`, 2 lignes sur 4 résolvent | 45 l. | D3 | **§13.9 — dépend de N4** |
| 24 | cible et écart à la cible | oui | `app/config_portfolio.py` | 40 l. + 40 l. front | D5b | **§13.10** |
| 25 | discipline DCA | oui | agrégat mensuel sur `transactions` | 25 l. + 30 l. front | **D4b** | = §6.4 de ce rapport |
| 26 | statut halal + péremption | **oui, déjà scopé, bloqué juridiquement** | `docs/phase0/brief_shariah_musaffa.md` (5 PR décrites §10) | ~350 l. | **S1-S5** | **§13.11** |

---

## 13. LES ONZE POINTS QUE JE CONTESTE, AVEC LA MESURE

### 13.1 Items 1 et 7 ne sont PAS « front seul » — le back ne sert aucun total EUR par ligne

```
$ grep -n "total_pnl_eur\|total_return" app/services/portfolio_service.py
175:            "total_pnl_eur": 0.0,        <- dans `totals`, pas dans la ligne
254:  "total_return_native": total_return_native,
255:  "total_return_pct": total_return_pct,
299:  totals["total_pnl_eur"] = (capital + dividends + fx)
```

Par ligne, le back sert `total_return_native` et `total_return_pct` — **en
devise native, et hors effet de change** (`portfolio_service.py:203-208` :
`capital_pnl_native + dividends_native`, aucun terme FX). La colonne
« P&L total € » de l'écran, elle, additionne bien les trois termes en euros
(`PortfolioPage.jsx:146-150`).

Les deux ne coïncident donc pas :

```
ligne  total_return_pct   P&L total EUR / investi EUR    écart
RIO         12.96 %                12.37 %              +0.59 pt
AIXA         9.75 %                 9.75 %               0.00 pt
EOG         15.55 %                16.12 %              -0.57 pt
VOXR         0.88 %                 1.16 %              -0.28 pt
```

**Faire l'item 1 tel qu'écrit poserait, dans deux cellules voisines de la même
ligne, un pourcentage et un montant qui se contredisent de 0,6 point.** Et
l'item 7 n'a rien à mettre à la place de ce que le front calcule : le champ
n'existe pas.

**Mieux à faire — les items 1, 7 et 8 fusionnent en une PR back.** Servir par
ligne `total_pnl_eur`, `total_pnl_pct_eur` et `weight_pct`, puis le front
n'affiche plus que ce qu'il reçoit. **~18 lignes back + 10 lignes front**,
contre trois items front qui ne peuvent pas aboutir seuls.

AIXA est à 0,00 pt d'écart parce qu'elle est en EUR : c'est le contrôle qui
prouve que l'écart est bien le change, et rien d'autre.

### 13.2 Item 2 : le `null` que le front doit distinguer n'arrive jamais

`portfolio_engine.py:86` initialise `dividends = 0.0` et `_num(None)` rend
`0.0`. Le back **n'envoie jamais `null`**. Corriger le seul front ferait
afficher « 0,00 € » sur EOG et VOXR — ce qui est **faux** : mesuré au §6.2,
EOG a détaché 1,02 $/action le 2026-07-17 sur une position détenue, soit
0,3866 USD dus et jamais saisis.

**Ordre imposé : back d'abord (`dividends_native: null` quand aucune
transaction DIVIDEND n'existe), front ensuite.** Sinon on remplace un « — »
trompeur par un « 0,00 € » faux, ce qui est pire : le tiret admet une
ignorance, le zéro affirme un fait.

### 13.3 Item 3 : le libellé changera deux fois

Aucun montant n'est affiché dans la section Risque (0 `formatCurrency`) : ce
sont les **volatilités** qui sont calculées en USD, pour 0,58 pt annualisé.
La note est juste et coûte 4 lignes — mais D2 (volatilité en devise de compte,
validée) la rendra caduque. **Écrire la note maintenant, en sachant qu'elle
est provisoire, et la remplacer en D2.** Ne pas la sur-concevoir.

### 13.4 Item 6 : ne pas supprimer ce bouton — le repointer

Le bouton est à `FRONT/DashboardHome.jsx:170-177` (pas sur la page
Portefeuille), et il vit dans `EmptyHero`, rendu **uniquement quand le
portefeuille est vide** :

```jsx
const isEmpty = !data || (openPositions.length === 0 && closedPositions.length === 0);
{isEmpty ? <EmptyHero hasError={!data} /> : <PortfolioHero totals={totals} />}
```

Deux conséquences mesurées : **(a)** avec 4 positions ouvertes et 2 clôturées,
**il n'est pas affiché aujourd'hui** — supprimer ce que personne ne voit ne
corrige rien de visible ; **(b)** il apparaît exactement dans l'état
« portefeuille vide », c'est-à-dire là où le bouton de l'item 14 devra se
trouver. Et ce n'est pas un lien mort : `<Link to="/portfolio">` mène bien
quelque part — c'est une **promesse non tenue**, pas une impasse.

**Mieux à faire : le repointer vers le formulaire de l'item 14.** Le supprimer
en 0a pour le recréer en Vague 1, c'est deux PR pour revenir au même endroit.

### 13.5 Item 8 : quel poids, et calculé où ?

Deux poids coexistent, et ils diffèrent :

```
ligne  poids /risk (clôture as_of)  poids /summary (prix live)   écart
RIO           29.55 %                     30.11 %              +0.57 pt
AIXA          24.22 %                     23.33 %              -0.90 pt
EOG           30.77 %                     30.55 %              -0.22 pt
VOXR          15.46 %                     16.01 %              +0.55 pt
```

Afficher `positions[].weight` de `/risk` dans un tableau valorisé au prix live
mélange les deux valorisations — précisément ce que `CLAUDE.md` consacre une
section entière à séparer (`weights_priced_at: "as_of_close"` contre le bloc
`pricing`). Et le recalculer côté front contredirait l'item 7, qui veut
justement supprimer les calculs front.

**Mieux à faire : un champ `weight_pct` dans `/summary`**, cohérent avec les
prix de `/summary`, ~6 lignes back. L'item 8 quitte la Vague 0b « front seul »
et rejoint la PR des items 1 et 7.

### 13.6 Items 12 et 13 : il y a TROIS volatilités, pas deux, et deux échantillons

```
ligne  empirique ann.   GARCH H+1 ann.   inconditionnelle ann.
RIO       29.28 %          31.04 %            29.21 %
AIXA      53.92 %          67.73 %            55.77 %
EOG       32.99 %          35.93 %            32.30 %
VOXR      48.49 %          55.34 %            51.10 %
```

Sur AIXA, l'écart empirique / GARCH H+1 atteint **13,8 points** — ce n'est pas
du bruit, c'est la différence entre une volatilité **inconditionnelle** et une
prévision **conditionnelle à H+1** après un choc. Les afficher côte à côte
sans nommer cette différence invite à conclure qu'un des deux est faux.

Et les deux ne portent pas sur le même échantillon : l'empirique vient de
`portfolio.volatility_daily_pct_by_ticker`, calculée sur les **1 233 séances
intersectées** ; la GARCH sur **1 252 à 1 272 séances par ligne**.

**Items 12 et 13 sont la même colonne d'un même tableau : une seule PR**, avec
l'échantillon écrit sous le tableau. `unconditional_annualized_pct` (item 13)
est d'ailleurs le bon repère de lecture de la GARCH — c'est vers lui que la
prévision converge.

### 13.7 Item 19 contredit la décision D3 que tu viens de valider — et rend un nombre négatif

D3 validée : « **Non, `DEPOSIT` seul**, pas de solde de liquidités ». L'item 19
demande un solde. Mesuré, ce que ce solde vaudrait aujourd'hui :

```
dépôts saisis : 0.00 EUR   (aucune ligne DEPOSIT : le type n'existe pas)
- achats 253.54  + ventes 108.10  + dividendes 0.67
=> cash calculé = -144.77 EUR
```

**Un solde négatif de 144,77 €**, qui ne mesure pas une dette mais l'absence
des dépôts historiques. Il le restera tant que les versements de mars à mai
n'auront pas été saisis rétroactivement.

**Mieux à faire, et ça réconcilie l'item avec D3 :** l'item 19 est une
**dérivée en lecture** (aucune table, aucun type au-delà de `DEPOSIT`), pas un
module de trésorerie — c'est bien ce que D3 autorise. Mais il doit servir
`cash_eur: null` + `cash_unavailable_reason: "no_deposit_recorded"` tant
qu'aucun dépôt n'est saisi, **jamais un négatif**. C'est la doctrine `null ≠ 0`
appliquée dans le bon sens : un solde inconnu n'est pas un solde négatif. À
livrer **après** la Vague 1 et après une saisie rétroactive des versements.

### 13.8 Item 22 est le meilleur des 26, et il est sous-spécifié

« Benchmark DCA sur ETF halal » peut vouloir dire deux choses très
différentes : une courbe d'indice ramenée à 100, ou **les mêmes flux, aux
mêmes dates, placés dans l'ETF**. Seule la seconde répond à la question d'un
DCA. Mesurée, flux pour flux, sur `ISDW.L` :

```
                          portefeuille    ISDW.L (mêmes flux)
XIRR annualisé               30.83 %           38.65 %
valeur finale EUR           161.80            165.74
écart                                          -3.95 EUR
parts ISDW.L accumulées : 2.794156   (cours 59.31 -> 69.32 USD)
```

**Le portefeuille sous-performe l'indice monde halal de 7,8 points annualisés**
sur les mêmes 171 jours et les mêmes versements. C'est le chiffre le plus
décisionnel de tout ce rapport — la seule mesure qui dise si la sélection de
titres apporte quelque chose — et **aucun écran ne l'affiche**.

Deux réserves à porter dans le payload : 171 jours annualisés amplifient
(même caveat que XIRR, §3.3) ; et la comparaison suppose que les flux auraient
été identiques, ce qui est une hypothèse, pas une mesure.

**Item 22 à spécifier « flux pour flux », pas « indice base 100 ».** Même
coût, réponse différente.

### 13.9 Item 23 se scinde : la moitié est livrable aujourd'hui, l'autre est bloquée  *(chiffre corrigé au §19 : 23,3 % et non 39,7 %)*

**23a — devise et concentration : aucune dépendance, mesuré à l'instant.**

```
EUR    37.74 EUR   23.3 %
USD   124.05 EUR   76.7 %
HHI = 0.2641  (équipondération 4 lignes = 0.2500)
poids max = 30.6 %  |  nombre effectif de lignes = 3.79
```

`currency` est en base depuis le premier jour. **~30 lignes back.**

**23b — secteur et pays : bloqué par la résolution ticker → univers.** Mesuré
au §4 : 2 lignes sur 4 joignent par symbole exact, `VOXR` est absent de
l'univers, `AIXA` y vit sous 17 symboles. Une répartition sectorielle branchée
naïvement laisserait **39,7 % du portefeuille hors du camembert**. 23b dépend
de **N4** (§14) et de D1.

Et l'avertissement du §4 tient : `Universe` est une « couche de **découverte** »
dont `CLAUDE.md` interdit qu'un champ alimente un calcul ou un signal, et
`country` est le pays du **siège** — RIO ressort « United Kingdom » pour un
actif industriel majoritairement australien.

### 13.10 Item 24 : ne pas créer une deuxième table non reconstructible

Une cible d'allocation est la **seule** donnée des 26 items qui doive être
persistée et ne soit **pas** dérivable de `transactions`. `CLAUDE.md` est net :
`transactions` est « la seule table non reconstructible du dépôt », sans
migration ni sauvegarde automatique. En ajouter une seconde double ce risque
pour trois nombres.

**Mieux à faire : `app/config_portfolio.py`.** Ce fichier porte déjà les
mappings manuels ticker → indice et ticker → commodities ; une cible
d'allocation y est exactement du même genre — éditée par PR, versionnée,
revue, jamais perdue. Coût : **~40 lignes, zéro table, zéro migration.**
Le jour où la cible doit se modifier depuis l'écran, la question se rouvre —
mais elle se rouvrira sur une fonctionnalité demandée, pas par précaution.

### 13.11 Item 26 a déjà sa Phase 0, et il est bloqué juridiquement, pas techniquement  *(l'exclusion de VOXR affirmée ici est FAUSSE, cf. §19)*

`docs/phase0/brief_shariah_musaffa.md` (20/08/2026) le scope entièrement :
table dédiée `shariah_status`, ingestion manuelle trimestrielle façon
`refresh_13f`, filtre screener, endpoint ticker, badge front — **5 PR déjà
décrites** (§10 du brief). La « péremption » demandée par l'item est son §7 :
cadence trimestrielle, `--max-age-days 90`.

**Ce qui bloque n'est pas l'ingénierie.** §9 du brief : les conditions
d'utilisation Musaffa interdisent explicitement `"any automated system,
including ... any spider, robot, ... scraper"`. Le brief conclut lui-même :
« Un agent ne tranche pas ce point. » Trois options y sont posées, dans
l'ordre : licence B2B, usage strictement personnel à bas débit, ou renoncer.

**Deux mesures qui lient l'item 26 au reste de ce rapport :**

- Couverture mesurée : **54 421 symboles sur 102 208** de l'univers, soit
  **53,2 %**. « Non couvert » n'est pas « non conforme », et le brief l'écrit.
- **`VOXR` est structurellement exclu** : le périmètre d'ingestion est
  l'intersection `universe ∩ Musaffa`, or `VOXR` n'est pas dans `universe`
  (§4). **Une ligne sur quatre du portefeuille n'aura pas de statut, quelle
  que soit la décision juridique**, tant que N4 n'est pas fait.

**Item 26 sort de la Vague 3 et devient un chantier séparé (S1-S5), en attente
de D7 (§16).**

---

## 14. LES ITEMS QUE MES MESURES ONT FAIT APPARAÎTRE

Six, dont un déjà couvert par l'item 25. Aucun n'ajoute de dépendance.

| # | item | pourquoi il compte | diff | PR |
|---|---|---|---|---|
| **N1** | **Correction des splits** | seul défaut mesuré qui met un **chiffre faux à l'écran** : `/summary` diviserait une ligne par le ratio (12,28 $ au lieu de 49,11 $ sur CRWD), et une courbe d'historique est **29,5 % trop basse** sur ses premiers points | 50 l. + 4 tests | **A2** |
| **N2** | **Frais dans le payload** | **3,65 %** du brut investi, **22,22 %** sur un ordre de 4,50 €, **56 %** du P&L total — premier levier de performance d'un DCA à 150-250 €/mois, invisible partout | 15 l. + 3 tests | **C1** |
| **N3** | **Rapprochement des dividendes** | 0,466 USD détachés sur positions détenues et jamais saisis contre 0,678 EUR affichés : le total est sous-estimé d'environ **59 %** | 70 l. + 6 tests | **C5** |
| **N4** | **Résolution ticker → univers** | `VOXR` absent de l'univers, `AIXA` sous 17 symboles : **prérequis dur de 23b et de l'item 26** | 45 l. + 4 tests | **D3** |
| **N5** | **Le change silencieux** | `get_eurusd_rate_at_date` muet ⇒ `fx_rate_to_eur: null` enregistré sans erreur ⇒ la ligne **sort des totaux EUR** sans le moindre signal | inclus dans **A4** | A4 |
| **N6** | **Restauration en masse** | la sauvegarde de `CLAUDE.md` est un **tableau**, `POST /transactions` avale un **objet** ; `fx_rate_source` bascule `auto → manual` | 40 l. + 3 tests | **A3** |

**N1 est l'item manquant le plus grave des 26.** Aucune des quatre vagues ne
mentionne les opérations sur titres, et c'est le seul mécanisme mesuré capable
de servir un montant faux sans que rien ne le signale.

**Item 25 = §6.4 de ce rapport.** Ma proposition « cadence des versements »
était déjà demandée ; je la retire de mes ajouts. Le chiffre reste : trois mois
consécutifs à zéro versement, et l'application ne sait pas dire si les
versements ont cessé ou n'ont pas été saisis.

---

## 15. PLAN CONSOLIDÉ — 26 items + 6 ajouts  *(compte de PR erroné, corrigé au §18)*

```
A1  import : rollback + "replaced" dans la réponse ........... 18      A1(B)
A2  correction des splits .................................... N1
A4  validation de la saisie .................................. 16, N5
A3  restauration en masse .................................... N6
------------------------------------------------------------------------------
0a-1  notes de vérité (front) ................................ 3, 4, 5, 6*
C1b   totaux EUR par ligne + poids (back + front) ............ 1, 7, 8
0b-1  champs servis jamais lus (front) ....................... 9, 10, 11
0b-2  les trois volatilités (front) .......................... 12, 13
------------------------------------------------------------------------------
B1  recherche de symbole ...................................... 15
B2  type DEPOSIT .............................................. 14 (back)
B3  écran de saisie ........................................... 14, 16, 17 (front)
B4  liste des transactions .................................... —
------------------------------------------------------------------------------
C1  frais ..................................................... N2
C2  XIRR ...................................................... 20
C5  rapprochement des dividendes .............................. N3
C3  historique de valeur ...................................... 21
C4  benchmark DCA flux pour flux .............................. 22
C6  courbe + benchmark (front) ................................ 21, 22
C7  cash calculé, gardé null .................................. 19
C8  devise + concentration .................................... 23a
------------------------------------------------------------------------------
D1  dividendes en null ........................................ 2
D2  volatilité en devise de compte ............................ 3 (remplace)
D3  résolution ticker -> univers, secteur, pays ............... 23b, N4
D4b discipline DCA ............................................ 25
D5b cible et écart, dans config_portfolio.py .................. 24
------------------------------------------------------------------------------
S1-S5  statut Shariah ......................................... 26   [bloqué D7]
```

`*` item 6 **repointé**, pas supprimé (§13.4).

**Couverture : 26 items sur 26 rangés.** Quatre changent de vague (1, 7 et 8
quittent « front seul » ; 26 devient un chantier séparé), un se scinde (23),
deux fusionnent (12 + 13), un est gardé `null` (19), un est repointé (6).

---

## 16. UNE SEPTIÈME DÉCISION, QUE LES 26 ITEMS FONT APPARAÎTRE  *(D7 — tranchée : renoncer, cf. §17)*

**D7 — l'accès automatisé à Musaffa.** Ses conditions d'utilisation
interdisent explicitement le scraping ; les pages sont publiques et listées
dans ses propres sitemaps, mais une clause contractuelle ne se compense pas
par un `robots.txt` permissif. Trois options dans le brief (§9) : licence B2B,
usage strictement personnel à bas débit, ou renoncer. **Bloque S1-S5, donc
l'item 26.** Le brief le dit déjà, et il a raison : un agent ne tranche pas ce
point.

---

## 17. ITEM 26 RÉVISÉ — statut halal saisi à la main, avec péremption

D7 tranchée : **renoncer à l'accès automatisé Musaffa.** Le scraping est
écarté par les ToS, une licence B2B se demande mais ne se planifie pas.
`brief_shariah_musaffa.md` reste valide et dormant — il redeviendra le plan
d'exécution le jour où une licence existe.

### 17.1 Le besoin, mesuré

Le modèle `Transaction` porte **76 colonnes** au total sur ses quatre tables ;
**aucune** ne dit si une ligne est conforme.

```
$ grep -rn "shariah\|halal\|compliant" app/ --include=*.py
(aucun résultat)
```

Et les durées de détention disent que la question s'est déjà posée :

```
ligne  1er achat    dernière vente   détention
CRWD   2026-03-03   2026-03-05        2 jours
NVO    2026-03-03   2026-03-16       13 jours

lignes ouvertes au 2026-08-21 :
RIO    2026-03-05                    169 jours
AIXA   2026-03-10                    164 jours
EOG    2026-04-20                    123 jours
VOXR   2026-05-06                    107 jours
```

**Deux jours et treize jours, contre 107 à 169 pour les lignes gardées.** Dans
un process annoncé à 3-10 ans, ces deux sorties ne sont pas du DCA — et
l'application n'a jamais rien su, ni avant ni après, de la raison. Le besoin
n'est pas d'inventer un verdict : c'est de **retenir celui qui a été rendu
ailleurs, et de savoir quand il devient vieux**.

### 17.2 Où ça vit — la même réponse qu'à l'item 24, et pour la même raison

Le statut est **par ticker**, pas par transaction, et il est saisi à la main.
Deux homes possibles, et la cohérence tranche :

- **`app/config_portfolio.py`** — le fichier porte déjà les mappings manuels
  ticker → indice et ticker → commodities. Un statut de conformité y est du
  même genre : versionné, revu en PR, jamais perdu, **zéro table, zéro
  migration**. C'est exactement l'argument du §13.10 pour l'item 24.
- **Une petite table** — éditable depuis l'écran, mais c'est une **seconde
  table non reconstructible**, précisément ce que §13.10 refuse.

**Recommandation : `config_portfolio.py`.** Et le seuil où ça cesse de tenir
est nommé d'avance : à 4 lignes, une révision trimestrielle coûte **4 PR par
an** ; à 20 lignes ce sera toujours 4 PR par an, mais avec 20 dates à tenir à
jour dans un dict. C'est le jour où l'écran devra éditer le statut que la
question se rouvre — **et elle se rouvrira en même temps que celle de l'item
24.** Les deux veulent la même chose : une petite configuration de
portefeuille, persistée, éditée à la main. **Une seule décision les couvre
toutes les deux**, le jour venu ; il ne faut surtout pas la prendre deux fois
séparément.

### 17.3 Forme et chiffrage

```
config_portfolio.py
  SHARIAH_STATUS: dict[str, tuple[str, date]]      # COMPLIANT | NON_COMPLIANT | UNKNOWN
  SHARIAH_MAX_AGE_DAYS = 90                        # péremption trimestrielle
  shariah_for(ticker) -> (status, checked_at, stale)
```

Trois champs par ligne dans `/portfolio/summary` :
`shariah_status`, `shariah_checked_at`, `shariah_stale`.

| bloc | diff |
|---|---|
| `config_portfolio.py` : dict + helper + péremption | ~20 l. |
| `portfolio_service.py` : 3 champs par ligne + compteur `shariah_stale_count` dans `totals` | ~10 l. |
| tests | 4 tests |
| **BACK total** | **~30 lignes** |
| FRONT : pastille par ligne + bandeau de péremption | ~35 l. |

**Trois règles non négociables, reprises du brief Musaffa (§8) :**

1. **`UNKNOWN` n'est pas `NON_COMPLIANT`.** Un ticker absent du dict sort
   `shariah_status: null`, jamais un verdict par défaut. Doctrine `null ≠ 0`.
2. **Aucun verdict maison.** On relaie un statut rendu ailleurs et on date sa
   vérification. On ne calcule aucun ratio, on ne réinterprète rien.
3. **`shariah_checked_at` est obligatoire avec le statut.** Un statut sans date
   ne peut pas périmer, donc il ment silencieusement dès le trimestre suivant.
   Le couple est indissociable — c'est tout l'intérêt de l'item.

**Ce que ça ne fait pas, et qu'il faut dire à l'écran :** rien ici ne
*détecte* qu'une ligne est devenue non conforme. La péremption dit « ce statut
a plus de 90 jours, revérifie-le », pas « cette ligne a basculé ». C'est un
rappel, pas une alerte. Le prétendre autrement serait la seule façon de rendre
cet item nuisible.

---

## 18. ORDRE FINAL — 24 PR

**Correction d'un chiffre que j'ai publié.** Le §15 annonce « 21 PR » : c'est
faux, le décompte du bloc lui-même en listait 25 plus les 5 PR Shariah, soit
30. Après la révision de l'item 26 (5 PR → 1) et trois fusions justifiées
ci-dessous, **le compte réel est 24**.

Trois fusions, chacune motivée :
- **frais + devise + concentration** (N2, 23a) — mêmes champs additifs sur
  `/summary`, même fichier, **un seul bump de forme au lieu de deux** ;
- **rapprochement des dividendes + `null`** (N3, item 2) — le premier mesure
  ce qui manque, le second rend l'absence honnête ; les séparer ferait servir
  un `null` sans l'explication qui l'accompagne ;
- **cible + discipline DCA** (24, 25) — tous deux lisent `transactions` et
  `config_portfolio.py`, et répondent à la même question.

### La table

**Contrainte de vérification, valable partout :** il n'y a **pas de clé
`FINTERMINAL_API_KEY` en local**. Toute vérification en production passe donc
par le **MCP** (authentifié en OAuth), par `/api/v1/health` (exempté), ou par
**l'artefact front réellement servi** — jamais par l'état du dépôt.
`CLAUDE.md` le rappelle : c'est le `grep` sur le bundle déployé qui a attrapé
la variable `VITE_API_KEY` non embarquée.

| # | dépôt | titre | items | diff | dépend de | vérifiable en prod par |
|---|---|---|---|---|---|---|
| **1** | BACK | `fix(portfolio): l'import ne peut plus vider la table en silence` | 18 | 17 l. + 3 tests | — | **par test d'abord** — cf. §18.1 |
| **2** | BACK | `fix(portfolio): corriger les quantités des splits` | N1 | 50 l. + 4 tests | — | `portfolio_summary` : aucune des 4 lignes ouvertes n'a de split, `current_value_eur` doit être **inchangé au centime**. Contrôle positif par fixture CRWD 4:1 en test. |
| **3** | BACK | `fix(portfolio): valider ce que la saisie accepte` | 16, N5 | 35 l. + 8 tests | — | `POST /transactions` avec `currency:"XYZ"` puis `quantity:-10` → **422** (aujourd'hui 200). Un POST rejeté n'écrit rien : sûr à jouer. `/docs` montre l'énumération. |
| **4** | BACK | `feat(portfolio): restauration en masse` | N6 | 40 l. + 3 tests | 1 | `portfolio_transactions` (MCP) → 15 lignes ; réinjecter ce tableau → même compte, `fx_rate_source` toujours `"auto"`. |
| **5** | BACK | `feat(portfolio): totaux EUR et poids par ligne` | 1, 7, 8 | 18 l. + 4 tests | 2 | `portfolio_summary` : Σ `weight_pct` = **100,0** et Σ `total_pnl_eur` = `totals.total_pnl_eur` **au centime**. |
| **6** | FRONT | `fix(portfolio): dire ce que la page montre` | 3, 4, 5, 6, 9, 10, 11 | 60 l. | — | `curl` le **bundle servi** et `grep -c "fx_as_of"` → ≥ 1. Le bouton du dashboard pointe vers `/portfolio#nouvelle`. |
| **7** | FRONT | `feat(risk): les trois volatilités` | 12, 13 | 24 l. | — | la ligne AIXA affiche **53,92 / 67,73 / 55,77 %** et l'échantillon sous le tableau. |
| **8** | FRONT | `fix(portfolio): consommer les totaux du back` | 1, 7, 8 | 10 l. | 5 | la colonne % et la colonne € **ne se contredisent plus** : RIO passe de 0,59 pt d'écart à 0,00. |
| **9** | BACK | `feat(screener): recherche de symbole` | 15 | 50 l. + 5 tests | D2 | `GET /screener?q=AIXTRON` → 17 lignes. **Contrôle du produit cartésien** : `total` sans `q` inchangé à 112 611. |
| **10** | BACK | `feat(portfolio): type DEPOSIT` | 14 (back) | 45 l. + 6 tests | — | `POST` un `DEPOSIT` → 200, puis `portfolio_summary` : `closed_positions` **reste à 2** (aucune position fantôme). |
| **11** | FRONT | `feat(portfolio): écran de saisie` | 14, 16, 17 | 330 l. | 3, 4, 9, 10 | saisir une transaction jetable à l'écran, la retrouver dans `portfolio_transactions` (MCP), la supprimer, recompte à 15. |
| **12** | FRONT | `feat(portfolio): liste des transactions` | — | 180 l. | 11 | les **15 lignes** s'affichent, la colonne frais totalise **9,00 €**. |
| **13** | BACK | `feat(portfolio): frais, devise, concentration` | N2, 23a | 45 l. + 6 tests | — | `portfolio_summary` : `totals.fees_eur` = **9,00** ; EUR **23,3 %** / USD **76,7 %** ; HHI **0,2641** ; n effectif **3,79**. |
| **14** | BACK | `feat(portfolio): XIRR` | 20 | 50 l. + 6 tests | — | `portfolio_summary.xirr` ≈ **0,3083**, `xirr_window_days` = **171**. Portefeuille vide ⇒ `xirr: null` + raison. |
| **15** | BACK | `feat(portfolio): dividendes — rapprochement et null honnête` | N3, 2 | 90 l. + 9 tests | 2 | `dividends_native` = **`null`** sur EOG et VOXR ; le rapprochement liste **EOG 0,3866** et **VOXR 0,0791**, et **rapproche** AIXA à 73,2 % (retenue à la source). |
| **16** | BACK | `feat(portfolio): historique de valeur` | 21 | 120 l. + 8 tests | 2 | `GET /portfolio/history` → **123 points**, dernier ≈ **161,8x €**, `calendar_rule: "union"`, et **aucun trou** au 2026-03-03. |
| **17** | BACK | `feat(portfolio): benchmark DCA flux pour flux` | 22 | 70 l. + 5 tests | 14, 16 | `benchmark.xirr` ≈ **0,3865**, `delta_annualized_pct` ≈ **−7,8 pt**, `benchmark_symbol: "ISDW.L"`, `benchmark_currency: "USD"`. |
| **18** | BACK | `feat(portfolio): cash calculé, gardé null` | 19 | 25 l. + 4 tests | 10 | sans aucun `DEPOSIT` : `cash_eur: null` + `cash_unavailable_reason: "no_deposit_recorded"` — **jamais −144,77**. |
| **19** | FRONT | `feat(portfolio): courbe, benchmark, et le delta en tête` | 21, 22, 19, 2 | 320 l. | 13..18 | le **hero** porte le delta annualisé (**−7,8 pt**) comme KPI principal ; la courbe a 123 points ; EOG affiche « — » avec l'info-bulle « aucun dividende saisi ». |
| **20** | BACK | `feat(risk): volatilité en devise de compte` | 3 (remplace) | 40 l. + 4 tests | — | `portfolio_risk` porte les deux blocs : EUR ≈ **24,46 %**, USD ≈ **23,88 %**. **Bump obligatoire de `PORTFOLIO_SHAPE_VERSION`** — contrôle : deux appels d'affilée ne servent plus l'ancien payload. |
| **21** | BACK | `feat(portfolio): résolution ticker → univers, secteur et pays` | 23b, N4 | 45 l. + 4 tests | — | `portfolio_summary` : **4 lignes sur 4** portent `sector`/`country`, ou `null` **avec** `resolution_reason` — `VOXR` doit sortir `"absent_from_universe"`, jamais un secteur deviné. |
| **22** | BACK | `feat(portfolio): cible, écart, et discipline DCA` | 24, 25 | 65 l. + 6 tests | 10, 18 | cadence servie : mars **185,37** / avril **42,57** / mai **25,61** / juin-août **0,00** ; écart à la cible calculé sur `config_portfolio.py`. |
| **23** | BACK | `feat(portfolio): statut halal saisi à la main, avec péremption` | 26 révisé | 30 l. + 4 tests | — | `portfolio_summary` : `shariah_status` / `shariah_checked_at` / `shariah_stale` par ligne. Contrôle : une date à **91 jours** rend `stale: true`, un ticker absent du dict rend `null`, **jamais `NON_COMPLIANT`**. |
| **24** | FRONT | `feat(portfolio): secteur, pays, cible, discipline, conformité` | 23b, 24, 25, 26 | 260 l. | 21, 22, 23 | pastille de conformité par ligne, « non renseigné » ≠ « non conforme » **visuellement distincts** ; bandeau de péremption au-delà de 90 j. |

**Totaux estimés : ~1 000 lignes BACK + ~1 160 lignes FRONT, 89 tests.**

### 18.1 PR 1 ne se vérifie PAS en production, et c'est le point

La vérifier, c'est déclencher le chemin destructeur. La séquence est donc
inversée par rapport à toutes les autres :

1. **Test d'abord.** `pytest tests/test_portfolio_import.py` doit couvrir les
   trois cas : en-têtes cassés ⇒ rollback + 400 ; import valide ⇒ commit +
   `replaced` peuplé ; `replace=false` sur table peuplée ⇒ comportement
   inchangé.
2. **Export en main ensuite.** `portfolio_transactions` via le MCP, sauvegardé
   hors dépôt — la sauvegarde hebdomadaire de `CLAUDE.md`, faite pour de vrai.
3. **Alors seulement, la prod.** Envoyer un `.xlsx` à en-têtes délibérément
   cassés, attendre **400** et un corps qui nomme les lignes sautées, puis
   `portfolio_transactions` → **15 lignes intactes**.

L'étape 2 n'est pas une précaution de style : si PR 1 est fausse, l'étape 3
détruit le portefeuille. **Un contrôle qui peut mentir est pire que pas de
contrôle** — ici, un contrôle qui peut détruire doit être précédé de la copie
qu'il est censé rendre inutile.

### 18.2 Trois invariants qui traversent le plan

- **Bump de forme : une seule fois obligatoire.** PR 20 bumpe
  `PORTFOLIO_SHAPE_VERSION` parce que la version entre dans la clé de cache de
  `/risk` (TTL 7 j). Les PR 5, 13, 14, 15, 16, 17, 18, 21, 22 et 23 touchent
  `/summary`, dont la version n'entre dans **aucune clé** : le bump y est
  documentaire. Le faire quand même à chaque changement de forme, sans croire
  qu'il protège quoi que ce soit.
- **`null` avec sa raison, jamais un chiffre voisin.** PR 15 (`dividends`),
  18 (`cash`), 21 (`sector`), 23 (`shariah`) servent toutes un `null` là où
  la doctrine du dépôt l'exige, **et chacune nomme pourquoi**.
- **Aucune PR ne touche la table `transactions` en schéma.** Le plan entier
  tient sans migration — le type `DEPOSIT` (PR 10) est une valeur, pas une
  colonne. C'est ce qui rend les 24 PR réversibles par simple revert.

---

## 19. CORRECTION — VOXR **est** dans l'univers, et mon §4 était faux

Découvert en vérifiant la PR 9 en production. `GET /screener?q=VOXR` rend :

```
symbol       VOXR
name         Vox Royalty Corp. Common Stock
sector       Materials
industry     Metals & Mining
country      Canada
market_cap   Small Cap
exchange     NMS
mic          XNAS
```

Le §4 affirmait : « **`VOXR` est absent de l'univers entièrement** ». C'est **faux**, et la faute est dans ma méthode de mesure, pas dans la donnée.

### Ce qui l'avait masqué

Faute de filtre par symbole — l'absence même que la PR 9 corrige — j'avais cherché VOXR par filtres catégoriels, en devinant ses attributs. J'avais deviné « Micro Cap ». Sa ligne porte **`Small Cap`**. Les trois requêtes rejouées :

```
country=all&industry=Metals & Mining&mic=XNAS&market_cap=Micro Cap   total=11   VOXR : NON
country=all&industry=Metals & Mining&mic=XNAS                        total=61   VOXR : OUI
country=Canada&mic=XNAS&market_cap=Micro Cap                         total=36   VOXR : NON
```

Un seul filtre deviné de travers, et la ligne disparaît d'une liste qui a l'air complète. **Un filtre catégoriel qui ne matche pas ne rend pas « introuvable » : il rend « absent », et rien ne distingue les deux.** C'est exactement le mode de défaillance que le dépôt proscrit ailleurs sous le nom de faux vert — et je l'ai commis en cherchant à établir une absence.

La leçon vaut au-delà de ce cas : **on ne prouve pas une absence avec un outil qui filtre**. Il fallait un outil qui cherche, et il n'existait pas — la Phase 0 l'a d'ailleurs identifié comme le manque (§2.4). J'ai conclu à une absence en m'appuyant sur l'outil dont je venais d'établir qu'il ne savait pas répondre à cette question.

### Ce que ça change, mesuré

**Trois lignes sur quatre résolvent par symbole exact**, pas deux :

```
RIO   TROUVÉ  Materials   Metals & Mining              United Kingdom
AIXA  ÉCHOUE  (1er résultat : AIXA.DE)
EOG   TROUVÉ  Energy      Oil, Gas & Consumable Fuels  United States
VOXR  TROUVÉ  Materials   Metals & Mining              Canada
```

Corrections à porter :

| § | affirmation | correction |
|---|---|---|
| §4 | « 2 lignes sur 4 résolvent par symbole exact » | **3 sur 4**. Seule AIXA échoue. |
| §4, §13.9 | « **39,7 %** du portefeuille hors du camembert sectoriel » | **23,3 %** — le seul poids d'AIXA. |
| §13.11 | « `VOXR` est **structurellement exclu** de l'intersection `universe ∩ Musaffa` » | **Faux.** VOXR est dans `universe`, donc éligible à l'intersection. Sa couverture dépend de Musaffa seul. |
| §14, N4 | « prérequis dur de 23b et de l'item 26 » | Reste vrai, mais **pour AIXA seule**. Le chantier rétrécit d'une table de résolution générale à un cas particulier. |

Ce qui ne change pas : **AIXA ne résout toujours pas** — le portefeuille stocke `AIXA`, l'univers porte `AIXA.DE` parmi 17 lignes AIXTRON. La résolution reste nécessaire, elle est simplement moins étendue que je ne l'avais écrit.

---

## 20. MESURE — latence de la recherche, et une faiblesse de classement

### Latence, cinq passages par requête

```
requête                 1er   médian      min      max
temoin (sans q)      0.483 s  0.347 s  0.293 s  0.483 s
q=AIXA               0.538 s  0.566 s  0.526 s  0.593 s
q=AIXTRON            0.547 s  0.567 s  0.547 s  0.857 s
q=EOG                0.766 s  0.606 s  0.529 s  0.766 s
q=VOXR               0.516 s  0.589 s  0.516 s  0.693 s
q=Vox Royalty        0.682 s  0.558 s  0.502 s  0.568 s
```

**Surcoût du `ILIKE` : +0,221 s, soit +64 %** sur la médiane du témoin. Cinq passages par requête pour que le démarrage à froid ne soit pas pris pour le régime établi ; le témoin sans `q` isole ce que coûte le parcours séquentiel du reste.

Les 0,12-0,15 s mesurés en Phase 0 sur le screener filtré étaient une mesure **serveur**, sans aller-retour réseau — d'où le témoin à 0,35 s ici. Les deux ne se comparent pas directement ; c'est l'**écart** entre témoin et recherche qui mesure le `ILIKE`.

**Verdict : utilisable, mais pas gratuit.** Pour un autocomplete qui déclenche à la frappe, 0,57 s exige un anti-rebond côté écran — sans quoi cinq lettres tapées lancent cinq parcours de 112 611 lignes. Le levier, si ça gêne : un index trigram (`pg_trgm`) sur `name` et `symbol`, créé **à la main**, `create_all` n'ajoutant pas d'index à une table existante.

### Une faiblesse de classement, mesurée

Le classement fait ce qu'il doit sur une recherche par **symbole** :

```
q=AIXA  ->  AIXA.DE (XETR) · AIXA.TI · AIXAD.XC · AIXA.F (XFRA) · AIXA.BE · AIXA.DU …
```

`AIXA.DE`, la cotation principale, arrive première ; les places secondaires allemandes suivent. **Mais sur une recherche par NOM, il se trompe :**

```
q=AIXTRON  ->  AIIXY (OTCM) · AIXXF (OTCM) · 0NP9.IL (XLON) · AIXA.DE (XETR) …
```

Les deux lignes **OTC** passent devant la cotation principale, parce qu'à rang de pertinence égal le départage est la **longueur du symbole** — et `AIIXY` fait 5 caractères contre 7 pour `AIXA.DE`. La longueur est un bon indice pour un symbole tapé, un mauvais pour un nom.

Deux corrections possibles, aucune faite ici :

1. **Déprioriser `OTCM`** comme les places secondaires allemandes. `WHITELIST_MIC_US` l'exclut déjà du défaut du screener, au motif qu'il est « trop bruité pour de la découverte long terme » — la même raison vaut au classement.
2. **Ne départager par longueur que sur les rangs de symbole** (0 et 1), et par autre chose sur les rangs de nom.

Deuxième détail : `AIXA.TI` et `AIXAD.XC` portent `mic: null` et échappent donc à la pénalité de place secondaire, ce qui les fait remonter au-dessus des lignes de Francfort. Sans conséquence sur la tête de liste, mais c'est un trou de la règle.

**Aucune de ces trois n'est corrigée dans la PR 9** : elles se mesurent en production et se traitent ensemble, avec l'index trigram si la latence le justifie.

---

## 21. BLOC C — REMESURE SUR 26 TRANSACTIONS

**Tous les chiffres du bloc C publiés aux §3, §6 et §13 sont PÉRIMÉS.** Ils
ont été mesurés le 2026-08-21 sur **15** transactions ; la base en porte **26**
au 2026-08-22. Cette section les remesure, et chaque PR du bloc C ajoute la
sienne. Les chiffres périmés restent en place, datés — les effacer ferait
disparaître ce qui a changé.

### 21.0 Ce qui a bougé dans la base, et ce que ça déplace

Onze lignes de plus. Ce ne sont pas onze lignes de même nature :

| # | date | mouvement | effet |
|---|---|---|---|
| 16 | 2026-08-05 | BUY TMDX 0,9975679 @ 74,01 $ | **cinquième ligne ouverte**, aussitôt la plus grosse |
| 18 | 2026-06-08 | BUY VOXR 3,93700787 @ 5,08 $ | renforce une ligne déjà tenue |
| 19 | 2026-07-15 | DIVIDEND VOXR 0,10 $ | comble un des deux « MANQUANT » du §6.2 |
| 20 | 2026-08-16 | DIVIDEND EOG 0,32 $ | comble l'autre |
| 21, 22 | 2026-08-06 | SELL VOXR 9,2024156 puis 0,007 | **VOXR est CLÔTURÉE** |
| 23…27 | 06/06 → 05/08 | 5 DEPOSIT | 180,71 € de versements enfin saisis |

Trois conséquences qui traversent tout le bloc :

1. **Le portefeuille a changé de forme.** Quatre lignes ouvertes toujours, mais
   plus les mêmes : VOXR sort, TMDX entre à **37,3 %** du portefeuille. Toute
   mesure de concentration, de devise ou de poids d'avant est caduque.
2. **TMDX porte +26,1 % en seize jours.** C'est ce qui retourne le benchmark
   (§21.5) et gonfle le XIRR (§21.2). Un chiffre de performance mesuré sur ce
   portefeuille mesure aujourd'hui, pour l'essentiel, TMDX.
3. **La transaction #22 est un cas limite RÉEL**, pas un jeu de test : vente
   d'un résidu de **0,007 action** pour **0,03 $** de produit contre **1,15 $**
   de commission, soit **3 829,50 %** de frais. Elle est traitée au §21.1.

Base de référence de cette remesure, à citer avec les chiffres :

```
transactions          : 26   (15 au §0.4)
lignes ouvertes       : RIO, AIXA, EOG, TMDX
lignes clôturées      : CRWD, NVO, VOXR
valorisation          : 2026-08-21, /portfolio/summary de production
totals.current_value_eur  : 217,21 €      (161,80 € au §3.1)
totals.invested_eur       : 185,94 €
totals.total_pnl_eur      :  32,22 €      soit 17,33 % (10,88 % au §3.3)
fx spot yfinance          : 1,167815      as_of 2026-08-21T21:29:29Z
```

### 21.1 Frais, devise, concentration — items N2 et 23a remesurés

**Frais : 11,99 € et non 9,00 €.**

```
== FRAIS ==  (26 transactions, 17 ordres)
  brut acheté                327,94 EUR
  frais totaux                11,99 EUR   dont 10,43 USD + 3,00 EUR
  frais / brut acheté          3,66 %     (3,65 % sur 15 transactions)
  ordres portant des frais     12 / 17
  frais / P&L total           37,2 %      (56 % sur 15 transactions)
```

Le ratio de friction est **stable** (3,65 → 3,66 %) alors que le montant a
crû d'un tiers : c'est la signature d'un courtier à commission fixe sur un
volume qui augmente. La part du P&L tombe de 56 % à 37,2 % — non parce que la
friction baisse, mais parce que TMDX a fait monter le P&L.

**L'ordre absurde, et pourquoi l'agrégat ne bouge pas.**

```
  #22  2026-08-06  SELL VOXR   brut 0,03003 USD   frais 1,15 USD  -> 3 829,50 %
  #9   2026-03-12  BUY  AIXA   brut 4,5000  EUR   frais 1,00 EUR  ->    22,22 %
  #8   2026-03-12  BUY  AIXA   brut 10,9900 EUR   frais 1,00 EUR  ->     9,10 %
```

Deux façons d'agréger, mesurées côte à côte sur les 17 ordres :

| agrégat | valeur | ce qu'il mesure |
|---|---|---|
| `Σ frais / Σ brut` | **3,66 %** | ce que la friction coûte au portefeuille |
| moyenne des ratios par ordre | **228,9 %** | ce que #22 fait à une moyenne |

Le second n'est pas « moins précis », il est **faux** : un ordre de 0,03 $ y
pèse autant qu'un ordre de 74 $. C'est le seul point de conception du bloc, et
il est verrouillé par un test qui calcule les deux.

**Contrôle que l'extrême ne déforme rien** : retirer #22 du jeu fait passer le
ratio de **3,66 %** à **3,35 %** — les 1,15 $ de frais sortent, le brut ne
bouge pas (c'était une vente). Trente-et-un centièmes de point, pas 225.
L'ordre reste NOMMÉ dans `totals.fees_worst_order` : 1,15 $ de commission sur
0,03 $ de produit est exactement ce qu'un DCA doit voir, et le taire serait
l'autre erreur.

**Par ligne, la friction ne se répartit pas comme l'investissement.**

```
  AIXA   frais 3,00 EUR / brut 31,49 EUR  ->  9,53 %   <- trois ordres de 16, 11 et 4,50 €
  RIO    frais 1,00 EUR / brut 49,82 USD  ->  2,33 %
  EOG    frais 1,00 EUR / brut 48,81 USD  ->  2,40 %
  TMDX   frais 1,00 EUR / brut 73,83 USD  ->  1,56 %
```

**9,53 % contre 1,56 %** : le même courtier, la même période, six fois plus de
friction sur la ligne achetée en petits montants. C'est l'argument chiffré
contre le fractionnement d'un DCA, et il n'était visible nulle part.

**La moitié des frais vient de lignes FERMÉES** — 6,00 € sur 11,99 €. Ne les
compter que sur les positions ouvertes ferait d'un « coût de friction du
portefeuille » le coût des seules lignes encore détenues, c'est-à-dire
l'inverse de ce qu'il mesure : un aller-retour rapide est précisément le cas
où la friction domine.

**Devise : EUR 17,4 % / USD 82,6 %** — et non 23,3 / 76,7.

```
  EUR    37,74 EUR   17,4 %      (AIXA)
  USD   179,47 EUR   82,6 %      (RIO, EOG, TMDX)
```

L'entrée de TMDX a déplacé l'exposition de six points vers le dollar, sur une
page entièrement libellée en euros.

**Concentration : HHI 0,2720, 3,68 lignes effectives.**

```
  HHI                     0,2720     (0,2641 sur 15 transactions)
  équipondération 4 lignes 0,2500
  poids max               37,3 %     TMDX  (30,6 % / VOXR avant)
  nombre effectif         3,68       (3,79 avant)
```

Le HHI seul ne se lit pas : c'est l'écart entre **4 lignes** et **3,68 lignes
effectives** qui est la concentration, et il s'est creusé.

**Deux gardes de doctrine, chacune testée.** Un HHI sur zéro ligne valorisée
rend `null` et **jamais `0`** — `0` se lit « parfaitement diversifié », soit
l'exact contraire de ce qu'un portefeuille vide signifie. Un ordre de brut nul
rend `ratio: null` et **jamais `inf`** : `inf` n'est même pas sérialisable en
JSON, et `0` affirmerait l'absence de frais.


### 21.2 XIRR — item 20 remesuré

**47,70 % et non 30,83 %.** Même méthode, même fenêtre de 171 jours, onze
transactions de plus.

```
== XIRR ==  (2026-03-03 -> 2026-08-21, 171 jours)
  flux retenus              21   (+ la valorisation finale = 22)
  versements écartés         5   (180,71 EUR)
  flux sortants EUR     336,89
  flux entrants EUR     147,00
  valeur finale EUR     217,21
  XIRR annualisé         47,70 %      (30,83 % sur 15 transactions)
  NPV au taux trouvé   1,590e-14
  total_pnl_pct servi    17,33 %      (10,88 % avant)
  facteur                 x2,75       (x2,8 avant)
```

Le **facteur reste 2,75** entre les deux mesures : ce n'est pas la méthode qui
a bougé, c'est le portefeuille. TMDX, acheté le 05/08 à 74,01 $ et valorisé
94,77 $ le 21/08, porte **+26,1 % en seize jours** sur 37 % du portefeuille —
et XIRR annualise cette exposition courte, par construction.

**Trois décisions de périmètre, chacune mesurée plutôt qu'affirmée.**

1. **Les `DEPOSIT` sont exclus.** Un versement alimente le compte, il n'achète
   rien. Les compter comme flux sortants ferait porter au rendement des TITRES
   l'argent qui n'a pas encore été placé : les 59,51 € du 03/08 restés en
   liquidités feraient chuter le taux sans qu'aucune décision d'investissement
   ne soit en cause. Un test calcule la variante fautive pour la comparer.
2. **Le montant est reconstruit, jamais lu dans `net_cash_flow`.** Quatre
   transactions réelles portent la colonne à `null` — **#16 (TMDX), #18, #21 et
   #22**. La lire ferait disparaître quatre flux du calcul, dont l'achat de la
   plus grosse ligne, et le XIRR resterait un nombre d'apparence normale.
3. **Les frais sont dedans.** Ils ont quitté la poche ; un XIRR hors frais
   mesure un placement que personne n'a fait. Contrôle : l'achat AIXA du
   2026-03-10 entre à **−17,00 €** et pas −16,00 €.

**Quatre refus, quatre raisons machine.** `xirr: null` porte toujours son
`xirr_unavailable_reason` — `no_cash_flow`, `no_sign_change` (acheter sans
jamais rien récupérer : il n'existe pas de racine), `single_date` (durée
d'exposition nulle : indéfini, pas 0 %), `fx_unknown` (un flux non convertible
n'est pas omis, il annule le bloc), `no_valuation` (des lignes ouvertes mais
aucune valorisée). Ce dernier est le plus important : calculer sans le flux
terminal rendrait le XIRR des seuls ordres bouclés, c'est-à-dire un chiffre
plausible qui traite les positions détenues comme si elles ne valaient rien.

Contrôle positif du même mécanisme : un portefeuille **intégralement soldé**
rend `current_value_eur: null` lui aussi, et garde pourtant son XIRR. Ce qui
distingue les deux cas est la présence de positions ouvertes, pas le total.

**La dépendance `pyxirr` n'est PAS prise, et la décision D5 reste ouverte.** La
Phase 0 §3.3 avait mesuré que la bissection stdlib donne le même chiffre à
2e-14. Elle est ici en 20 lignes : zéro épingle déplacée, zéro binaire Rust
ajouté à l'image, et la question « Unlicense satisfait-il MIT/Apache/BSD » n'a
pas à être tranchée par une PR dont le chantier n'en dépend pas. Si `pyxirr`
entre un jour, `xirr()` devient un appel et les 20 tests de ce module valent
cahier de recette.

**Newton-Raphson est écarté délibérément.** Il converge plus vite et **diverge**
sur des flux serrés dans le temps — le cas exact d'un DCA de six mois, où la
dérivée est petite. La bissection ne converge pas vite ; elle converge
toujours, ce qui est la propriété qu'on veut sur un chiffre affiché en tête de
page.


### 21.3 Dividendes — items N3 et 2 remesurés, et le §6.2 est CADUC

**Les deux dividendes « MANQUANT » du §6.2 ont été saisis.** EOG 0,3866 $ et
VOXR 0,0791 $ étaient les deux trous mesurés le 2026-08-21 ; les transactions
**#20** (EOG, 0,32 $ le 16/08) et **#19** (VOXR, 0,10 $ le 15/07) les comblent.
Le rapprochement remesuré :

```
ligne date ex      /action   qté la veille   brut dû | saisi le    saisi  % brut | statut
AIXA  2026-05-14    0,1500      1,00136051    0,1502 | 2026-05-19   0,11   73,2 % | RAPPROCHÉ (+5 j)
EOG   2026-07-17    1,0200      0,37901706    0,3866 | 2026-08-16   0,32   82,8 % | RAPPROCHÉ (+30 j)
RIO   2026-03-06    2,5400      0,26562500    0,6747 | 2026-04-16   0,66   97,8 % | RAPPROCHÉ (+41 j)
RIO   2026-08-14    2,1100      0,54168507    1,1430 | -               -       -  | NON ÉCHU (7 j)
VOXR  2026-06-30    0,0150      9,20941560    0,1381 | 2026-07-15   0,10   72,4 % | RAPPROCHÉ (+15 j)

  détachements sur position détenue : 5
  rapprochés : 4    manquants : 0    non échus : 1
  montant manquant : 0,0000
```

Noter la ligne VOXR : la quantité de la veille est **9,209**, pas 5,272 — le
renfort du 08/06 (#18) a doublé la position avant le détachement du 30/06. Le
brut dû passe de 0,0791 $ (§6.2) à **0,1381 $**.

**Deux corrections à ce que la Phase 0 affirmait.**

1. **« ±10 jours » était encore plus faux que mesuré.** Le §6.2 mesurait un
   seul décalage long (RIO, 41 j) sur deux rapprochements. Sur **quatre**,
   c'est le cas général : AIXA +5 j, VOXR +15 j, EOG +30 j, RIO +41 j —
   **trois sur quatre** dépassent dix jours. La fenêtre retenue est de
   **60 jours en avant**, ce qui couvre le pire décalage réel avec de la marge
   et reste sous la cadence trimestrielle (~92 j), au-delà de laquelle un
   paiement pourrait se rapprocher du détachement SUIVANT.
2. **« MANQUANT (35 j) » sur EOG était un faux positif en puissance.** Le §6.2
   déclarait EOG manquant à 35 jours d'ancienneté. Or RIO a réellement mis
   **41 jours** à payer : à 35 jours, on ne peut pas encore distinguer « pas
   saisi » de « pas encore versé ». D'où le statut **`not_due`** en dessous de
   60 jours. Le prix est écrit dans le payload : un oubli réel reste invisible
   deux mois. L'alternative — crier au bout d'une semaine — produirait une
   alerte fausse sur chaque dividende en cours de règlement, et une alerte qui
   crie faux n'est plus lue.
3. **« exactement 1 − 26,375 % » sur AIXA est une sur-affirmation.** Le brut
   dû vaut 0,15 × 1,00136051 = **0,150204 €** ; 73,625 % en font **0,1106 €**,
   et **0,11 €** ont été saisis. La retenue allemande est donc retrouvée **au
   centime**, pas à la décimale : les 0,4 point d'écart entre 73,2 % et
   73,625 % sont l'arrondi de la saisie, pas la fiscalité.

**Le `null` a QUATRE états, pas deux.** Corriger `dividends_native: 0.0` en
`null` partout aurait été la même faute dans l'autre sens : TMDX ne verse aucun
dividende, et `0` y est un **fait mesuré** contre le calendrier de l'émetteur.

| `dividends_status` | `dividends_native` | occurrence réelle au 2026-08-22 |
|---|---|---|
| `recorded` | le montant saisi | RIO, AIXA, EOG, VOXR |
| `none_detached` | `0.0` | TMDX, CRWD, NVO |
| `unrecorded_detachment` | `null` | **aucune** |
| `unknown` | `null` | aucune (source disponible) |

Aucune ligne ne sort `null` aujourd'hui, et c'est le résultat d'une saisie
complète — pas d'un `0` par défaut. Le cas `unrecorded_detachment` est donc
testé sur une base **amputée à dessein** de la transaction #20 : un mécanisme
exercé par le seul hasard des données n'est pas testé.

**Deux filtres qui écartent des réclamations fausses**, tous deux mesurés :

```
EOG   ex 2026-04-16, position ouverte le 2026-04-20  -> rien n'était dû
NVO   ex 2026-03-30, position soldée  le 2026-03-16  -> rien n'était dû
```

Un rapprochement par ticker sans la quantité de la veille réclamerait 0,39 $ et
1,27 $ jamais dus, et une ligne clôturée réclamerait des dividendes à
perpétuité.

**Effet de bord mesuré, sans rapport avec les dividendes :** `/summary`
demandait jusqu'ici les splits du ticker conventionnel `CASH`. Un aller-retour
réseau garanti sans réponse, à chaque appel. Les versements sont désormais
écartés de la COLLECTE, pas seulement du calcul.


### 21.4 Historique de valeur — item 21, et un TROISIÈME piège que le §3.2 avait manqué

La reconstruction du §3.1 tient : **123 séances**, calendrier UNION, aucune
ligne sans données. Les valeurs, elles, ont changé avec le portefeuille.

```
== COURBE ==  (2026-03-03 -> 2026-08-21)
  tickers à interroger    : AIXA, CRWD, EOG, NVO, RIO, TMDX, VOXR  (7)
  calendrier UNION        : 123 séances
  calendrier INTERSECTION : 117 séances (perte : 6, soit 4,9 %)
  premier point           :  71,29 EUR
  dernier point           : 216,83 EUR
  /summary current_value_eur : 217,21 EUR      écart -0,38 EUR
```

**L'écart de 0,38 € au dernier point est expliqué, pas toléré.** yfinance rend
`NaN` sur la séance du jour pour les places européennes — mesuré le 2026-08-21
sur **AIXA.DE et ISDW.L**. La courbe reporte donc la clôture AIXA du 20/08
(37,31) là où `/summary` lit le prix vivant (37,69). Le point porte
`stale_lines: ["AIXA"]` : le report est dit, pas subi.

C'est aussi ce qui fait passer la perte de l'intersection de 4,1 % (§3.1) à
**4,9 %** : la séance du jour s'ajoute aux cinq jours fériés non alignés
(06/04, 01/05, 25/05, 19/06, 03/07).

#### Le piège que le §3.2 n'avait pas vu : le rétro-ajustement des DIVIDENDES

Le §3.2 a mesuré les splits. Il en manquait un, du même genre et plus étendu :
`Ticker.history()` rend par défaut `Close = Adj Close`, une série rebasée pour
qu'un réinvestissement des coupons donne une performance continue.

```
== EFFET DE L'AJUSTEMENT DIVIDENDES SUR LA COURBE ==
  points déplacés : 117 / 123
  écart maximal   : 2026-03-05   brut 108,87 EUR -> ajusté 103,68 EUR  (-4,77 %)
  dernier point   : identique (le facteur d'ajustement vaut 1 à la fin)
```

**Le contrôle qui tranche** : RIO cotait **93,37** le 2026-03-05, la série
ajustée dit **88,88**, et le prix de transaction réellement saisi ce jour-là
vaut **93,44**. Une courbe bâtie sur la série ajustée passe donc SOUS ce qui a
été payé.

Ce défaut est plus vicieux que celui des splits : il ne déforme **pas la fin**
de la courbe, seulement tout ce qui précède. Une vérification qui ne regarde
que le dernier point — le réflexe, puisque c'est lui qu'on peut comparer à
`/summary` — le laisse passer intégralement. D'où `auto_adjust=False`, et un
test qui regarde **le paramètre passé à l'appel** plutôt que les chiffres
rendus.

Les deux pièges vont d'ailleurs en sens **opposés** :

| | effet sur la courbe | portée |
|---|---|---|
| splits ignorés | **−29,5 %** | 2 points sur 123 |
| dividendes rétro-ajustés | **jusqu'à −4,77 %** | 117 points sur 123 |

#### Décision D4 tranchée : UNION, et la règle est dans le payload

`calendar_rule: "union"`, `stale_price_policy: "carry_forward"`,
`price_series: "close_split_adjusted_only"` — trois choix **écrits dans la
réponse** plutôt que déduits, comme `fx_source` et `weights_priced_at` le sont
déjà ailleurs.

Le report est **borné à 10 jours calendaires** : de quoi couvrir la plus longue
fermeture réelle d'une place occidentale (Noël–Nouvel An) sans jamais lisser
une suspension de cotation, qui dure des semaines et ne doit PAS produire une
valeur. Au-delà, la ligne n'est pas valorisée et le point est marqué
`complete: false`.

#### Un défaut attrapé en écrivant les tests

La première version bouclait sur les **séries disponibles** au lieu des lignes
**détenues**. Une ligne dont la source est muette n'était alors ni valorisée,
ni comptée comme non valorisée : `complete` restait `true` sur un point amputé.
Le faux vert exact que le dépôt proscrit, et il n'a été vu que parce qu'un test
coupait délibérément la série de TMDX.

#### Coût

Sept appels `get_history` + un appel de série de change, tous **en une salve**
`asyncio.gather`. La période demandée est bornée par la **première
transaction** (`6mo` ici), jamais `max` : NVO cote depuis 1981 et sa série
complète pèse 373 Ko — à elle seule au-dessus du plafond MCP de 200 Ko.


### 21.5 Benchmark DCA — item 22, et le §13.8 se retourne de 19 POINTS

Le §13.8 concluait : « **le portefeuille sous-performe l'indice monde halal de
7,8 points annualisés**. C'est le chiffre le plus décisionnel de tout ce
rapport. » Il l'est toujours. Il a changé de signe.

```
== BENCHMARK, FLUX POUR FLUX, ISDW.L ==   (mêmes 21 flux, mêmes dates)
                              portefeuille    ISDW.L
  XIRR annualisé                  47,70 %     36,40 %
  valeur finale EUR               217,21      211,27
  parts ISDW.L accumulées                     3,578844
  cours ISDW.L                                59,31 -> 68,94 USD
  DELTA ANNUALISÉ                            +11,31 pt   (−7,8 pt au §13.8)
  écart de valeur                             +5,94 EUR
```

**Dix-neuf points de renversement, sans changement de méthode.** La cause est
identifiable et unique : TMDX, acheté le 05/08 et valorisé +26,1 % seize jours
plus tard sur 37 % du portefeuille. Un chiffre « le plus décisionnel du
rapport » qui bascule de 19 points en un mois sur une seule ligne dit surtout
que **171 jours ne suffisent pas à trancher une sélection de titres**.

#### Une décision que le §13.8 n'avait pas prise : quelle série de cours

Le XIRR du portefeuille compte ses dividendes comme des entrées de flux — c'est
déjà un rendement total. Comparer à un benchmark dont on ignorerait les
distributions le désavantagerait mécaniquement. Mesuré :

```
ISDW.L  série brute (distributions ignorées)     XIRR 34,90 %   delta +12,80 pt
ISDW.L  série rendement total (réinvesties)      XIRR 36,40 %   delta +11,31 pt
SPUS    série brute                              XIRR 32,64 %   delta +15,06 pt
SPUS    série rendement total                    XIRR 33,30 %   delta +14,40 pt
```

**1,50 point** sur ISDW.L, entièrement artificiel. La série retenue est donc le
**rendement total** — exactement l'inverse du choix fait pour la courbe de
valeur (§21.4), et pour la raison symétrique : là-bas on veut ce que la ligne
VALAIT, ici ce qu'elle a RAPPORTÉ. Les deux payloads nomment leur série.

#### Trois asymétries, toutes en faveur du benchmark, toutes dites

1. **Le benchmark ne paie aucun frais de courtage.** Le portefeuille en a payé
   **11,99 €** sur 327,94 € achetés bruts, soit 3,66 % (§21.1).
2. **Ses distributions sont réinvesties BRUTES**, quand celles du portefeuille
   sont encaissées **nettes** de retenue à la source (AIXA à 73,2 %, §21.3).
3. **La simulation suppose des flux identiques.** Personne ne sait si les mêmes
   montants auraient été versés aux mêmes dates sur un autre support.

Les trois vont dans le même sens : **le portefeuille bat ce benchmark malgré
elles.** Le payload porte les trois phrases — un lecteur de l'API n'a pas à
ouvrir le dépôt pour l'apprendre.

#### Pourquoi « flux pour flux » n'est pas un détail de spécification

Sur la même fenêtre, ISDW.L progresse de **+17,0 % en EUR**. C'est ce qu'un
« benchmark base 100 » servirait. Le DCA flux pour flux rend **36,40 %
annualisés**. Les deux nombres sont justes, aucune règle de trois ne les relie,
et un seul répond à la question posée — parce que l'essentiel du résultat d'un
DCA vient de QUAND l'argent est entré.

#### Deux refus, mesurés plutôt que supposés

- **Un benchmark en pence est refusé, jamais converti.** `ISWD.L` est le MÊME
  FONDS qu'`ISDW.L`, coté en `GBp` : le confondre introduirait un facteur ~100
  et un change GBP que le dépôt ne câble pas. Même règle que `CURRENCIES` à la
  saisie — accepter une devise de plus, c'est appliquer le taux du dollar à une
  monnaie qui n'est pas le dollar.
- **Un flux sans cours refuse la simulation ENTIÈRE.** Sauter un achat ferait
  accumuler moins de parts, donc sous-estimer le benchmark, donc **surestimer
  l'avance du portefeuille** — et rien ne le signalerait dans un résultat par
  ailleurs normal.

Nuance qui distingue les deux : un flux tombant un jour où la place du
benchmark est fermée prend la **dernière clôture connue**, ce qu'un ordre réel
aurait fait. On refuse quand il n'y a **rien avant**, pas quand la place est
simplement fermée ce jour-là.

#### D6 tranchée : ISDW.L, et SPUS mesuré à côté

`SPUS` rendrait **33,30 %** (delta +14,40 pt) — un portefeuille encore plus
flatté, sur un périmètre S&P 500 alors que le portefeuille tient du UK, du DE,
du US et du CA. Le benchmark vit dans `app/config_portfolio.py`, édité par PR :
même réponse qu'à la cible d'allocation (item 24), et pour la même raison —
`transactions` est la seule table non reconstructible du dépôt.


### 21.6 Cash calculé — item 19, et le §13.7 avait raison pour la MAUVAISE raison

Le §13.7 mesurait **−144,77 €** faute de tout versement saisi, et concluait :
servir `null` avec sa raison, jamais un négatif, « à livrer après une saisie
rétroactive des versements ». Les versements ont été saisis. **Le solde reste
faux, et plus mal qu'avant.**

```
== CASH CALCULÉ ==  (26 transactions)
  dépôts saisis      :   180,71 EUR   (5 lignes)
  - achats           :   335,92 EUR
  + ventes           :   144,99 EUR
  + dividendes       :     1,03 EUR
  = cash calculé     :    -9,18 EUR      (-144,77 EUR au §13.7)

  solde Revolut réel :   115,91 USD = 99,25 EUR (spot 1,167815)
  ÉCART              : -108,43 EUR
```

**Cent huit euros d'écart sur un portefeuille de 217 € : l'erreur vaut la
moitié de l'encours**, et elle dépasse en valeur absolue le solde réel lui-même.
La saisie des cinq versements n'a pas réglé le problème, elle a changé sa
nature — il ne vient plus d'une omission ponctuelle mais d'une **incapacité
structurelle du modèle**.

#### Réponse chiffrée à la question posée : un type `WITHDRAWAL` devient-il nécessaire ?

**Oui, il est nécessaire. Non, il ne suffirait pas — et il éloignerait d'abord
le calcul de la réalité.**

Deux retraits réels existent, le 2026-07-16 : **−18,83 €** et **−38,65 $**
(−33,70 € au change du jour), soit **−52,53 €**. Les représenter donnerait :

```
  cash calculé aujourd'hui              :  -9,18 EUR   écart -108,43 EUR
  cash calculé AVEC les retraits        : -61,71 EUR   écart -160,96 EUR
```

Les retraits sont des **sorties** : les compter creuse l'écart de 52,53 € au
lieu de le refermer. Un type `WITHDRAWAL` fait cesser un mensonge par omission
— la cadence DCA, elle, en a besoin — mais il ne referme rien du solde.

#### Le terme dominant est ailleurs : les conversions de devise

Par poche, sans jamais convertir — la forme honnête d'un total qui mélange USD
et EUR :

```
  poche EUR :   +43,85 EUR
  poche USD :   -64,62 USD    contre 115,91 USD réels -> écart -180,53 USD
```

En ajoutant le retrait USD de 38,65 $, il manque environ **219 $ d'entrées non
enregistrées** sur la seule poche dollar — **davantage que la totalité des
versements USD saisis (118,50 $)**.

L'explication tient en une phrase : **Revolut convertit des euros en dollars
pour acheter un titre américain, et ce mouvement déplace de l'argent d'une
poche à l'autre sans qu'aucune transaction ne l'enregistre.** Les dollars sont
arrivés ; la base ne sait pas d'où.

**Deux types manquants, donc, et pas un** — `WITHDRAWAL` et
`CURRENCY_CONVERSION`. Ni l'un ni l'autre n'est créé ici : la commande était de
chiffrer, pas de créer.

#### Ce qui est livré, et pourquoi c'est utile malgré le `null`

`cash_eur` reste **`null`** avec `cash_unavailable_reason:
"unrepresentable_movements"`, et `cash_diagnostics` porte le chiffre, ses
quatre composantes, les poches par devise et la liste des mouvements
manquants. Le calcul n'est pas là pour être affiché : **il est là pour que
l'écart soit comparable à un relevé de courtier, ligne à ligne.**

La garde est **la constante, pas un `None` écrit en dur** :
`UNREPRESENTABLE_MOVEMENTS` vide suffit à ouvrir la porte, et un test verrouille
ce lien — pour que la garde ne reste pas fermée par oubli le jour où les deux
types existeront, ni ne se rouvre par mégarde avant.

**Deux filets, indépendants.** Vider la constante aujourd'hui ne servirait
toujours pas de chiffre : le solde est négatif, et un solde négatif **prouve**
que des mouvements manquent. Il ne prouve jamais l'inverse — c'est pourquoi un
solde positif ne suffirait pas à ouvrir la porte. Un solde plausible est
indiscernable d'un solde juste, et c'est bien pire qu'un `null`.

**Le cash n'entre dans AUCUN total du portefeuille.** `current_value_eur` reste
à 217,21 € ; l'additionner ferait entrer un chiffre faux dans le seul montant
que la page affiche en gros.

