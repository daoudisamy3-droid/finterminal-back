# Phase 0 — le type RETRAIT et le cash multidevise

**Date des mesures** : 2026-09-09.
**Base de code** : `main` à `96db813`. Branche `chore/phase0-retrait`.
**Périmètre** : lecture et mesure seules. Aucune ligne de code produite, aucun
POST vers la production. Les sondes prod sont deux `GET`.

**Constat produit instruit** : le modèle ne propose que `BUY` / `SELL` /
`DIVIDEND` / `DEPOSIT`. Il n'existe pas de type retrait, et des retraits réels
existent, en EUR **et** en USD.

**Décision close, non rediscutée** : aucun flux net fusionné n'est saisi ; la
table ne porte que des flux réels, un par un, à leur date réelle.

---

## 0. Résumé exécutif

| Question | Réponse mesurée |
|---|---|
| Le type est-il une énumération ? | **Non en base** — `String` nu, aucune contrainte SQL. Oui en Pydantic, 4 valeurs |
| Le montant est-il en `Decimal` ? | **Non. Tout est `Float` / `float`**, en base comme à la saisie |
| Existe-t-il une devise par transaction ? | **OUI** — `currency` NOT NULL, plus `fx_rate_to_eur` par ligne |
| `type="RETRAIT"` envoyé ? | **422**, sur les DEUX routes (POST et bulk). Message nommant les 4 types acceptés |
| Un retrait déguisé en dépôt négatif ? | **422 explicite**, avec le motif écrit en toutes lettres dans le code |
| Un flux de cash en USD est-il représentable ? | **OUI, dès aujourd'hui.** Le blocage est le TYPE, pas la devise |
| Combien de consommateurs supporteraient un `WITHDRAWAL` ? | **4 sur 7 en silence** ; **3 le compteraient à tort**, dont un qui fabriquerait une position fantôme |
| Le retrait refermerait-il l'écart de cash ? | **Non — il l'AGGRAVERAIT**, mesuré à −103,01 € aujourd'hui |

**Le résultat qui décide de l'arbitrage** : la devise n'est pas le problème.
`transactions` porte déjà `currency` et `fx_rate_to_eur` par ligne, et le
service de cash calcule déjà des **poches par devise sans jamais convertir**.
L'option (b) — « type retrait **+** devise par transaction » — demande donc
**zéro travail sur la devise** : elle est déjà là. Les deux options du §6 ne
diffèrent pas sur le stockage, mais sur ce qu'on accepte de *servir*.

---

## 1. LE MODÈLE ET LE SCHÉMA DE SAISIE

### 1.1 Le type — `String` nu en base, énumération en Pydantic seulement

`app/db/models.py:53` :

```python
    transaction_type = Column(String, nullable=False)  # BUY | SELL | DIVIDEND
```

**Aucune contrainte SQL.** Pas de `CHECK`, pas de type `ENUM` Postgres : la
base accepterait `"RETRAIT"`, `"n'importe quoi"`, ou une chaîne vide. Le
commentaire est de surcroît **périmé** — il ne cite pas `DEPOSIT`, ajouté
depuis, alors que 5 lignes en portent (§4.2).

L'énumération vit uniquement dans la couche de saisie,
`app/routes/portfolio.py:43` :

```python
TRANSACTION_TYPES = ("BUY", "SELL", "DIVIDEND", "DEPOSIT")
```

appliquée par `app/routes/portfolio.py:229-236` :

```python
    @field_validator("transaction_type")
    @classmethod
    def _known_type(cls, value: str) -> str:
        if value not in TRANSACTION_TYPES:
            raise ValueError(
                f"type inconnu : {value!r}. Attendu : {', '.join(TRANSACTION_TYPES)}"
            )
        return value
```

précédée d'une normalisation de casse, `app/routes/portfolio.py:220-228`
(`_upper`, `mode="before"`) : `"achat"` et `"BUY"` sont indifférents, la casse
seule l'est — pas le vocabulaire.

**Conséquence pour l'arbitrage** : ajouter un type ne demande **aucune
migration**. C'est une valeur de plus dans un tuple Python. La table, elle, ne
sait rien de l'énumération et n'a rien à apprendre.

### 1.2 Le montant — il n'y en a pas un, il y en a cinq

`TransactionIn`, `app/routes/portfolio.py:158`, ne porte aucun champ nommé
« montant ». Cinq champs numériques se partagent le rôle,
`app/routes/portfolio.py:201-218` :

```python
    quantity: float | None = Field(default=None, gt=0)
    unit_price: float | None = Field(default=None, ge=0)
    currency: str = "EUR"
    fees: float = Field(default=0.0, ge=0)
    net_cash_flow: float | None = None
    fx_rate_to_eur: float | None = Field(default=None, gt=0)
    dividend_amount: float | None = Field(default=None, ge=0)
```

| champ | contrainte | commentaire du code |
|---|---|---|
| `quantity` | **`gt=0`** | « une quantité nulle ne crée pas de position, elle crée une ligne qui n'a aucun effet » (`:200-201`) |
| `unit_price` | `ge=0` | « un prix de zéro existe (attribution gratuite, scission). C'est le NÉGATIF qui n'a pas de sens » (`:203-204`) |
| `fees` | `ge=0` | négatif interdit : « une faute de signe passerait autrement pour une remise » (`:207-210`) |
| **`net_cash_flow`** | **aucune — signe LIBRE** | « Seul champ dont le signe est libre : négatif à l'achat, positif à la vente et au dividende » (`:213-214`) |
| `dividend_amount` | `ge=0` | — |
| `fx_rate_to_eur` | `gt=0` | un change nul ou négatif est refusé |

**`net_cash_flow` est le champ qui porterait un retrait**, et il est déjà le
seul dont le signe est libre. C'est structurellement favorable.

### 1.3 Aucun `Decimal`, nulle part sur ce chemin

`app/db/models.py:51-58` : `quantity`, `unit_price`, `fees`, `net_cash_flow`,
`fx_rate_to_eur`, `dividend_amount` sont tous des `Column(Float, …)`. Côté
Pydantic, tous des `float`.

Le dépôt emploie `Decimal` ailleurs — `app/services/edgar_smart_money.py`
convertit en `Decimal` en interne et sérialise en `float` — mais **pas dans le
module portefeuille**. À dire franchement plutôt que de le supposer : un type
retrait n'introduirait pas de `Decimal` et n'aurait pas à en introduire, sous
peine de faire cohabiter deux arithmétiques dans une même somme.

### 1.4 La devise — elle existe, par transaction, et depuis l'origine

`app/db/models.py:56` :

```python
    currency = Column(String, nullable=False)  # USD | EUR
```

`NOT NULL`. Accompagnée de `app/db/models.py:58-59` :

```python
    fx_rate_to_eur = Column(Float, nullable=True)  # 1 unité native -> EUR (EUR=1.0)
    fx_rate_source = Column(String, default="auto")  # auto | manual
```

Côté saisie, `app/routes/portfolio.py:206` (`currency: str = "EUR"`) et le
validateur `app/routes/portfolio.py:238-247`, adossé à
`app/routes/portfolio.py:63` :

```python
CURRENCIES = ("EUR", "USD")
```

dont le commentaire (`:57-62`) dit exactement pourquoi il n'y en a que deux :

> « `_resolve_fx_rate` ne connaît que deux chemins : EUR vaut 1,0, et TOUT LE
> RESTE prend le taux EUR/USD. Une devise de plus acceptée ici, c'est le taux
> du dollar appliqué en silence à une monnaie qui n'est pas le dollar. »

**La devise n'est donc pas un manque : c'est un acquis.** Le §5 le confirme
par la mesure.

---

## 2. CE QUI SE PASSE CONCRÈTEMENT — par lecture de code

### 2.1 `type="RETRAIT"` sur `POST /transactions`

1. `_upper` (`:220-228`) normalise → `"RETRAIT"`.
2. `_known_type` (`:229-236`) : `"RETRAIT"` n'est pas dans `TRANSACTION_TYPES`
   → `ValueError`.
3. Pydantic transforme en `ValidationError` → FastAPI rend **422**, avec le
   message : `type inconnu : 'RETRAIT'. Attendu : BUY, SELL, DIVIDEND, DEPOSIT`.

Le `CLAUDE.md` confirme le contrat : « **422 pour tout corps invalide** »,
depuis l'unification des gardes dans le modèle.

`"WITHDRAWAL"` subit exactement le même sort — le tuple ne le contient pas
davantage.

### 2.2 Le même sur `POST /transactions/bulk`

`app/routes/portfolio.py:456` :

```python
class TransactionRestoreIn(TransactionIn):
```

Le modèle de restauration **hérite** de `TransactionIn` ; il n'ajoute que `id`,
`fx_rate_source` et `created_at`, et bascule `_REPLAYS_HISTORY` à `True`
(`:479`). `_known_type` étant hérité, **la route bulk rejette `"RETRAIT"` en
422 elle aussi**. Il n'y a pas de porte de service.

### 2.3 Un montant négatif — la réponse dépend du champ

- **`quantity` négatif** → 422 (`gt=0`).
- **`unit_price` ou `fees` négatif** → 422 (`ge=0`).
- **`net_cash_flow` négatif sur un `BUY`** → **accepté, et même exigé** :
  `app/routes/portfolio.py:334-339` refuse un `net_cash_flow > 0` sur un achat.
- **`net_cash_flow` négatif sur un `DEPOSIT`** → **422 explicite**,
  `app/routes/portfolio.py:376-384` :

```python
            if self.net_cash_flow <= 0:
                # Un retrait est un mouvement distinct, pas un dépôt négatif.
                # Le représenter ainsi ferait dire « versé » à un décaissement,
                # et la cadence DCA (PR 22) compterait un retrait comme un
                # apport.
                raise ValueError(
                    "DEPOSIT exige un net_cash_flow strictement positif ; "
                    "un retrait n'est pas un versement négatif"
                )
```

**Le contournement le plus naturel est donc fermé, et fermé en nommant le
retrait.** Le dépôt a anticipé exactement cette tentation.

### 2.4 Et la garde tient aussi en restauration

`_check_net_cash_flow` s'échappe sur un rejeu (`:314`, `if self._REPLAYS_HISTORY:
return`), mais la garde du dépôt vit dans `_coherent_with_its_type`
(`:357-384`), **qui ne porte aucune échappatoire de rejeu**. Un dump contenant
un dépôt négatif serait donc refusé même en restauration — et par la règle du
tout ou rien, il ferait échouer le corps entier.

---

## 3. LES CONSOMMATEURS DU TYPE

Sept consommateurs recensés (`git grep transaction_type -- app/ scripts/`,
43 occurrences dépouillées). **Le signe juste pour un retrait est négatif : il
sort de la poche.**

| # | consommateur | fichier:ligne | filtre écrit | un `WITHDRAWAL` y entrerait-il ? |
|---|---|---|---|---|
| 1 | **Moteur de positions** | `portfolio_engine.py:185` | `if ttype == "DEPOSIT": continue` — **liste noire** | **OUI, à tort.** Il entrerait dans `by_ticker` et **fabriquerait une position fantôme** sous son ticker |
| 2 | **Flux XIRR** | `portfolio_engine.py:528,543` | `if ttype in ("BUY","SELL")` / `elif == "DIVIDEND"` — **liste blanche** | Non — **ignoré en silence**. Résultat juste, mais aucun compteur ne le dit |
| 3 | **Frais / brut** | `portfolio_engine.py:407-441` | `if ttype == "BUY"` / `in ("BUY","SELL")` — **liste blanche** | Non. Un retrait n'a pas de frais d'ordre |
| 4 | **Solde de cash** | `portfolio_cash.py:121-127` | `if ttype == "DEPOSIT"` … `elif "BUY"` … — **chaîne blanche** | Non — **ignoré en silence**, donc **non soustrait**. C'est le consommateur qu'il faudrait modifier |
| 5 | **DCA** | `portfolio_dca.py:198,244` | `!= "BUY"` / `!= "DEPOSIT"` — **listes blanches** | Non. Correct : un retrait n'est pas un versement |
| 6 | **Historique de valeur** | `portfolio_history.py:221-223,283` | `not in ("BUY","SELL")` — **liste blanche** | Non. Correct |
| 7 | **Splits / dividendes / rapprochement** | `portfolio_service.py:731,750` | `!= "DEPOSIT"` / `== "DEPOSIT"` — **listes noires** | **OUI, à tort.** Le ticker du retrait partirait chercher ses splits et son calendrier de dividendes chez yfinance |

### 3.1 Le compte

**4 des 7 l'ignoreraient correctement** (2, 3, 5, 6) — mais deux d'entre eux
(2 et 4) l'ignoreraient *en silence*, ce qui n'est correct que par accident de
formulation.

**3 le compteraient à tort** (1, 7 — deux occurrences), tous trois pour la même
raison : ils filtrent par **liste noire** (`!= "DEPOSIT"`) au lieu de liste
blanche. Le plus grave est le n°1 : `compute_positions` créerait une position
sous le ticker du retrait, exactement le défaut que le commentaire du
`CASH_TICKER` décrit pour les dépôts (`portfolio.py:45-50`) — « sinon la
convention fabrique une position fantôme ».

### 3.2 Le benchmark flux pour flux

`portfolio_benchmark` consomme les flux via le même
`portfolio_cash_flows` que le XIRR (liste blanche). Un retrait n'y entrerait
donc pas — ce qui est **juste** : le benchmark simule ce qui a été *placé*, et
un retrait de liquidités n'a jamais été placé. Aucune modification n'y serait
nécessaire.

### 3.3 Le signe, et le piège qui va avec

Un retrait doit être **négatif** dans `net_cash_flow`, comme un achat. Mais il
ne doit surtout pas être compté comme un achat : la garde du n°1 est donc
indispensable *avant* toute autre. L'ordre importe — c'est la leçon déjà
écrite pour `DEPOSIT` (`portfolio_engine.py:180-186`) : « Filtrer APRÈS coup ne
suffirait pas : la position existerait déjà ».

---

## 4. MESURES EN PRODUCTION — 2026-09-09, lecture seule

### 4.1 La forme exacte d'une transaction réelle

`GET /api/v1/portfolio/transactions` — HTTP 200, 9 733 octets, **liste nue**.
Une ligne d'achat en dollars :

```json
{
  "id": 1,
  "date": "2026-03-03",
  "transaction_type": "BUY",
  "ticker": "CRWD",
  "company": "CrowdStrike",
  "isin": "US22788C1053",
  "quantity": 0.06466465,
  "unit_price": 386.61,
  "currency": "USD",
  "fees": 0.0,
  "net_cash_flow": -25.0,
  "fx_rate_to_eur": 0.8549000064714134,
  "fx_rate_source": "auto",
  "dividend_amount": null,
  "notes": null,
  "created_at": "2026-05-28T15:49:19.511421+00:00"
}
```

Et un **versement**, le type structurellement le plus proche d'un retrait :

```json
{
  "id": 23,
  "date": "2026-05-07",
  "transaction_type": "DEPOSIT",
  "ticker": "CASH",
  "company": null,
  "isin": null,
  "quantity": null,
  "unit_price": null,
  "currency": "USD",
  "fees": 0.0,
  "net_cash_flow": 39.72,
  "fx_rate_to_eur": 0.8512499772945425,
  "fx_rate_source": "auto",
  "dividend_amount": null,
  "notes": null,
  "created_at": "2026-08-22T12:16:18.557154+00:00"
}
```

**16 champs servis, et la devise est visible par ligne** : `"currency": "USD"`,
accompagnée de son `fx_rate_to_eur` et de la provenance de ce taux. Ce
versement en dollars est la preuve directe qu'un mouvement de **cash pur en
USD** est déjà stocké et servi correctement aujourd'hui.

### 4.2 Compte par type

```
type          lignes
BUY               15
DEPOSIT            5
DIVIDEND           4
SELL               4
TOTAL             28
```

*(28 et non 26 : deux achats ont été saisis depuis la mesure du 2026-09-07.)*

### 4.3 Compte par type ET par devise

```
type        devise    lignes
BUY         EUR            4
BUY         USD           11
DEPOSIT     EUR            2
DEPOSIT     USD            3
DIVIDEND    EUR            1
DIVIDEND    USD            3
SELL        USD            4
```

**Les versements sont déjà bidevises : 2 en EUR, 3 en USD.** Le pipeline de
cash multidevise n'est donc pas à construire, il tourne.

### 4.4 Les cinq versements, ligne par ligne

```
id   date        dev     net_cash_flow    fx_rate_to_eur   source
23   2026-05-07  USD             39.72      0.8512499773     auto
24   2026-07-16  EUR             18.72                 1     auto
25   2026-08-03  USD             38.78      0.8662499784     auto
26   2026-08-03  EUR             59.51                 1     auto
27   2026-08-05  USD              40.0      0.8671200696     auto
```

Chaque ligne porte **le taux de SON jour**. Un retrait en USD suivrait le même
chemin sans rien ajouter.

### 4.5 Les signes réellement présents

```
  BUY        negatifs=15   positifs=0    zero=0    null=0
  DEPOSIT    negatifs=0    positifs=5    zero=0    null=0
  DIVIDEND   negatifs=0    positifs=4    zero=0    null=0
  SELL       negatifs=1    positifs=3    zero=0    null=0
```

**Aucun `null`** sur `net_cash_flow` : les quatre trous historiques ont été
comblés. Et la vente négative (#22) est réelle — des frais supérieurs au brut.

### 4.6 Le bloc cash servi aujourd'hui

```
  cash_eur                 = None
  cash_unavailable_reason  = 'unrepresentable_movements'
  computed_eur             = -103.00765604844077
  deposits_eur             = 180.31962604800475
  purchases_eur            = 429.35534666312077
  sales_eur                = 144.9944465373142
  dividends_eur            = 1.0336180293610595
  deposits_count           = 5
  pockets_native           = {'EUR': 7.250000778699999, 'USD': -130.77860960159998}
  unrepresentable_movements= ['WITHDRAWAL', 'CURRENCY_CONVERSION']
```

**`WITHDRAWAL` est déjà nommé en production**, dans un champ servi par l'API.
Le manque n'est pas seulement connu : il est **publié**.

Et les **poches par devise sont déjà calculées sans conversion** — c'est la
forme exacte que réclamerait un cash multidevise.

### 4.7 Ce que le XIRR retient

```
  xirr                                  = 0.2909808262673189
  xirr_cash_flows                       = 24
  xirr_amounts_without_net_cash_flow    = 0
  lignes totales                        = 28
  dont DEPOSIT ecartes                  = 5
```

23 flux de transaction + **1 flux terminal de valorisation** = 24. Un retrait
ferait 24 lignes retenues sur 29, sans changer le taux (§3, n°2).

---

## 5. LE CASH EN USD EST-IL REPRÉSENTABLE ? — **OUI**

La question du brief suppose que la réponse pourrait être « tout le pipeline
suppose EUR ». **Ce n'est pas le cas, et la mesure est nette.**

**Preuve 1 — le stockage.** `currency` est `NOT NULL` par ligne
(`models.py:56`), accompagné de `fx_rate_to_eur` et `fx_rate_source`
(`:58-59`). Mesuré : trois versements réels sont **en USD** (§4.3-4.4).

**Preuve 2 — la conversion existe et est datée à la ligne.** `_fx_for(tx)`
(`portfolio_engine.py`) lit le taux **de la transaction**, pas un spot global.
Le docstring de `compute_cash` l'écrit : « Les composantes sont converties au
taux de CHAQUE transaction, celui du jour où l'argent a bougé. Convertir un
total au spot d'aujourd'hui daterait de maintenant des mouvements de mars. »

**Preuve 3 — les poches par devise sont déjà servies.**
`portfolio_cash.py:194-197` produit `pockets_native`, « sans AUCUNE
conversion : un total qui mélange USD et EUR au spot du jour daterait de
maintenant des mouvements de mars. Les poches sont la forme honnête du même
calcul. » Mesuré aujourd'hui : `{'EUR': 7.25, 'USD': -130.78}`.

**La seule borne réelle** est `CURRENCIES = ("EUR", "USD")`
(`portfolio.py:63`), et elle est délibérée : une troisième devise appliquerait
le taux du dollar à une monnaie qui n'est pas le dollar. Elle n'entrave pas un
retrait en USD.

**Conclusion du §5** : un flux de cash en USD est représentable **dès
aujourd'hui**, sans une ligne de code sur la devise. Ce qui manque est
uniquement le **type**.

### 5.1 La contre-intuition qu'il faut connaître avant d'arbitrer

`portfolio_cash.py:52-56` la nomme, et elle est mesurée :

> **Ajouter un type `WITHDRAWAL` ne rapprocherait PAS le calcul de la réalité,
> il l'en ÉLOIGNERAIT.** Les retraits sont des sorties : les compter ferait
> passer le solde de −9,18 € à −61,71 €.

Ces chiffres datent du 2026-08-22 ; aujourd'hui le solde calculé est
**−103,01 €** et la poche USD **−130,78 $**. L'écart s'est creusé, et pour une
raison qui n'a rien à voir avec les retraits.

**Le terme dominant est la CONVERSION DE DEVISE**, pas le retrait
(`portfolio_cash.py:62-68`) : le courtier convertit des euros en dollars pour
acheter un titre américain, et aucune transaction n'enregistre ce déplacement.
C'est ce qui explique une poche USD profondément négative alors que le compte
est créditeur.

**Deux mouvements manquent, et le retrait est le plus petit des deux.** Un
arbitrage qui n'ajouterait que `WITHDRAWAL` ne lèverait pas `cash_eur` : le
tuple `UNREPRESENTABLE_MOVEMENTS` porterait encore `CURRENCY_CONVERSION`, et
la garde de `portfolio_cash.py:92-94` tiendrait — « **Tant que ce tuple n'est
pas vide, `cash_eur` reste `null`** ».

C'est une bonne nouvelle pour le chantier, pas une objection : elle dit que le
retrait doit être livré **pour enregistrer un fait**, pas pour débloquer un
solde. Les deux motifs ne demandent pas le même périmètre.

---

## 6. LES DEUX OPTIONS, CHIFFRÉES

### Option (a) — type `WITHDRAWAL`, **en EUR seulement**

Un cinquième type, refusé si `currency != "EUR"`.

| dimension | détail |
|---|---|
| **Tables touchées** | **aucune.** Le type est une chaîne, la colonne existe. Zéro migration |
| **Modèle** | `TRANSACTION_TYPES` + 1 valeur ; une branche dans `_coherent_with_its_type` (net négatif exigé, ni quantité ni prix, ticker → `CASH`) ; un refus si la devise n'est pas EUR |
| **Endpoints touchés** | `POST /transactions`, `PUT /transactions/{id}`, `POST /transactions/bulk` — les trois par héritage du même modèle, donc **un seul point d'écriture** |
| **Consommateurs à modifier** | **3** : `portfolio_engine.py:185`, `portfolio_service.py:731`, `portfolio_service.py:750` — les trois listes noires (§3), sous peine de position fantôme |
| **Consommateurs à vérifier sans modifier** | 4 : XIRR, frais, DCA, historique |
| **Risque sur `transactions`** | **nul.** Aucun `ALTER`, aucune colonne, aucune recréation. La table peuplée n'est pas touchée |
| **Ce que ça débloque** | l'enregistrement du retrait **en euros**. `cash_eur` reste `null` (§5.1) |
| **Ce que ça NE fait pas** | les retraits réels sont **bidevises** — mesuré, −18,83 € **et** −38,65 $ le 2026-07-16. Cette option n'en enregistre que la moitié |
| **Coût estimé** | ~40 lignes + 6 tests |

**Le défaut de cette option est mesuré, pas théorique** : le seul jour de
retrait connu porte un retrait en euros ET un en dollars. Livrer (a) laisserait
le second non saisissable, alors que le versement en USD, lui, l'est déjà.

### Option (b) — type `WITHDRAWAL` **avec la devise par transaction**

Le même cinquième type, sans restriction de devise — donc en réutilisant ce qui
existe déjà.

| dimension | détail |
|---|---|
| **Tables touchées** | **aucune.** Idem (a) : `currency` et `fx_rate_to_eur` sont déjà là |
| **Modèle** | identique à (a), **moins** le refus de devise. Strictement plus simple |
| **Endpoints touchés** | les mêmes trois, par le même modèle |
| **Consommateurs à modifier** | les mêmes **3** listes noires. La devise n'en ajoute aucun : `_fx_for` est déjà appelé partout |
| **Risque sur `transactions`** | **nul**, identique |
| **Ce que ça débloque** | les **deux** retraits réels, et tous les suivants |
| **Coût estimé** | ~35 lignes + 7 tests — **moins cher que (a)**, parce qu'il n'y a pas de garde de devise à écrire ni à tester |

### La comparaison, en une ligne

**(b) coûte moins que (a) et fait davantage.** (a) n'est pas une version
prudente de (b) : c'est (b) plus une restriction supplémentaire à écrire, à
tester et à lever plus tard, sur un pipeline dont le §5 démontre qu'il gère
déjà les deux devises.

### Ce qui reste hors des deux options

Ni (a) ni (b) ne lève `cash_eur` : `CURRENCY_CONVERSION` resterait dans
`UNREPRESENTABLE_MOVEMENTS`, et c'est le terme dominant. Un solde de
liquidités servi demanderait un **sixième** type, hors du périmètre de cette
Phase 0 — et une Phase 0 à lui seul, puisqu'une conversion n'a ni ticker, ni
sens unique, ni un seul montant mais deux.

### Le point de vigilance qui vaut pour les deux

Ce sont les **trois listes noires** du §3. Elles sont aujourd'hui justes parce
qu'il n'existe qu'un type non-titre (`DEPOSIT`). Un cinquième type les rend
fausses toutes les trois d'un coup. La correction juste n'est pas d'ajouter
`and ttype != "WITHDRAWAL"` — ce serait reproduire le défaut au prochain type —
mais de passer en **liste blanche** : `if ttype in ("BUY", "SELL", "DIVIDEND")`.
Le dépôt le fait déjà partout ailleurs.

---

## Annexe A — sondes employées

| sonde | nature | écrit ? |
|---|---|---|
| `GET /api/v1/portfolio/transactions` | HTTP GET | non |
| `GET /api/v1/portfolio/summary` | HTTP GET | non |
| lecture de `models.py`, `routes/portfolio.py`, `services/portfolio_{engine,cash,dca,history,service}.py`, `services/xirr.py` | local | non |
| `git grep transaction_type` sur `app/` et `scripts/` — 43 occurrences | local | non |

Aucun POST, PUT ni DELETE. Aucune écriture en base. Aucune ligne de code de
production produite. Les sorties complètes ont été écrites dans des fichiers
puis relues — aucune mesure n'a été tronquée entre son calcul et sa lecture.

## Annexe B — ce qui n'a pas été fait, et pourquoi

- **Aucun envoi de `type="RETRAIT"` à la production.** Le §2 est établi par
  lecture de code, comme le brief l'exigeait. Un POST aurait de toute façon
  été refusé — mais il aurait été un POST.
- **Le commentaire périmé de `models.py:53`** (`# BUY | SELL | DIVIDEND`, sans
  `DEPOSIT`) est signalé, **non corrigé** : cette Phase 0 s'interdit toute
  ligne de code. À reprendre dans la PR qui ajoutera le type, où il devra de
  toute façon être réécrit.
- **Le solde de liquidités n'est pas instruit.** Il dépend de
  `CURRENCY_CONVERSION`, hors périmètre.
