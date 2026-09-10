# Phase 0 — le type `CURRENCY_CONVERSION`

**Date des mesures** : 2026-09-10.
**Base de code** : `main` à `efbe1c1` (inclut `WITHDRAWAL`, PR #84).
**Branche** : `chore/phase0-conversion`.
**Périmètre** : lecture et mesure seules. Aucune ligne de code de production.
Les sondes sont deux `GET` servis par le connecteur MCP FinTerminal
(`portfolio_transactions`, `portfolio_summary`), plus l'exécution locale de
`compute_cash` sur les lignes réelles relues depuis un fichier.

**Rapport précédent** : `docs/phase0/retrait-multidevise.md` (PR #83), dont
celui-ci reprend la méthode et vérifie les chiffres.

---

## 0. Résumé exécutif

| Question | Réponse mesurée |
|---|---|
| Les `WITHDRAWAL` sont-ils soustraits des poches ? | **NON.** Poches identiques avec et sans eux, à la 8e décimale |
| `unrepresentable_movements` liste-t-il encore `WITHDRAWAL` ? | **OUI** — `["WITHDRAWAL", "CURRENCY_CONVERSION"]` |
| Une conversion peut-elle se représenter sans changement de schéma ? | **OUI en option (a)**, deux lignes. **NON en option (b)** sans mentir sur un nom de colonne |
| Une colonne peut-elle porter un identifiant de liaison ? | `notes` seule le pourrait — et c'est le champ que l'écran de saisie laisse effacer |
| Le taux annoncé 66,16 / 70,00 = 0,945143 est-il vraisemblable ? | **NON. Il est faux, et de façon décidable** — il implique 1 USD = 1,0580 EUR |
| La conversion suffit-elle à lever `cash_eur` ? | **NON.** Il manque encore ~96 USD, et deux retraits mesurés sont absents de la base |
| Le type est-il neutre partout sauf dans les poches ? | **OUI, vérifié consommateur par consommateur** — 6 sur 7 déjà neutres par liste blanche |

**Le résultat qui décide de l'arbitrage** n'est pas le design de
représentation : les deux options sont instruites et (a) gagne nettement. C'est
que **deux des chiffres du brief ne survivent pas à la mesure** :

1. **`66,16 USD` n'est pas la jambe entrante de la conversion.** C'est le
   montant que l'achat TTAN a *dépensé* (`id 31`, `net_cash_flow = −66,16`).
   Le prendre pour la jambe entrante produit un taux de **1,058041 EUR par
   USD** — c'est-à-dire un dollar valant plus qu'un euro. §4.
2. **`id 32` est un `WITHDRAWAL` de 70,00 EUR au 09/09** — exactement le
   montant et la date de la jambe sortante de la conversion. Soit c'est la
   jambe EUR saisie en retrait faute de type, soit c'est un retrait distinct de
   même montant le même jour. Les deux lectures donnent des poches différentes
   de **70,00 EUR**. §1.4.

Aucune des deux ne se tranche par la mesure : les deux demandent le relevé du
courtier. C'est l'arbitrage à rendre avant toute PR de code.

---

## 1. L'ÉTAT MESURÉ DE LA BASE

### 1.1 Trente-deux lignes, cinq types

Sonde `GET portfolio_transactions`, HTTP 200, liste nue.

```
type          lignes
BUY               15
DEPOSIT            6
DIVIDEND           4
SELL               4
WITHDRAWAL         3
TOTAL             32
```

Par type ET par devise :

```
BUY         EUR   4      DEPOSIT     EUR   3      WITHDRAWAL  EUR   2
BUY         USD  11      DEPOSIT     USD   3      WITHDRAWAL  USD   1
DIVIDEND    EUR   1      SELL        USD   4
DIVIDEND    USD   3
```

Les identifiants **17, 28 et 29 sont absents** : la table porte des trous
d'identifiant, ce qui est normal après suppression et confirme au passage
qu'aucune séquence n'est rejouée.

### 1.2 Les neuf mouvements de trésorerie, ligne par ligne

```
id 23  2026-05-07 DEPOSIT     USD    39.72   fx=0.8512499772945425  auto  notes=null
id 24  2026-07-16 DEPOSIT     EUR    18.72   fx=1                   auto  notes=null
id 25  2026-08-03 DEPOSIT     USD    38.78   fx=0.8662499784434220  auto  notes=null
id 26  2026-08-03 DEPOSIT     EUR    59.51   fx=1                   auto  notes=null
id 27  2026-08-05 DEPOSIT     USD    40.00   fx=0.8671200696457407  auto  notes=null
id 34  2026-08-24 WITHDRAWAL  USD    46.75   fx=0.8560500277420521  auto  notes=null
id 35  2026-08-24 WITHDRAWAL  EUR    22.91   fx=1                   auto  notes=null
id 32  2026-09-09 WITHDRAWAL  EUR    70.00   fx=1                   auto  notes=null
id 33  2026-09-09 DEPOSIT     EUR   200.00   fx=1                   auto  notes=null
```

**Tous les `notes` sont `null`.** Aucune convention de liaison n'existe donc
dans les données actuelles — ce qui compte pour l'option (a) du §2.

**Tous les `fx_rate_source` valent `"auto"`.** Aucune ligne n'est encore en
`"manual"`, et la troisième valeur qu'appellerait un taux déduit n'existe pas.

### 1.3 L'achat qui motive tout, et son change

```
id 31  2026-09-09  BUY  TTAN  1.15391443 x 56.33 USD  + 1.16 de frais
       net_cash_flow = -66.16 USD
       fx_rate_to_eur = 0.859099993097384   (EUR par USD)
```

Vérification : `1,15391443 × 56,33 = 64,99999984 USD`, plus `1,16` de frais,
soit **66,16 USD** exactement. Le net est cohérent au centime.

Le taux du jour porté par la ligne, **0,859099993097384 EUR par USD**, donne
**EUR/USD = 1,164009 USD par EUR**. C'est la seule mesure de marché du 09/09
disponible dans la base, et elle sert au §4 de contrôle de vraisemblance — le
seul usage que la décision (1) autorise.

### 1.4 LA LIGNE QUI POSE LA QUESTION — `id 32`

```
id 32  2026-09-09  WITHDRAWAL  CASH  EUR  70.00  fx=1  auto  notes=null
       created_at = 2026-09-10T16:46:04.452110+00:00
```

**70,00 EUR, au 09/09.** C'est exactement le montant et la date que le brief
attribue à la jambe sortante de la conversion.

Les `created_at` disent que les quatre mouvements récents ont été saisis dans
la même session, en quatre-vingt-trois secondes :

```
id 32  16:46:04   WITHDRAWAL  70.00 EUR   (09/09)
id 33  16:46:32   DEPOSIT    200.00 EUR   (09/09)
id 34  16:47:02   WITHDRAWAL  46.75 USD   (24/08)
id 35  16:47:27   WITHDRAWAL  22.91 EUR   (24/08)
```

Deux lectures, et **la mesure ne les sépare pas** :

- **Hypothèse B** — `id 32` **EST** la jambe EUR de la conversion, saisie en
  `WITHDRAWAL` parce qu'aucun type ne la portait le jour de la saisie. Les
  70 EUR n'ont **pas quitté le compte** : ils ont changé de poche. Dans ce cas
  la PR de code doit **re-typer `id 32`**, pas seulement ajouter un type.
- **Hypothèse A** — `id 32` est un retrait réel de 70,00 EUR vers la banque, et
  la conversion est un **sixième** mouvement, non saisi. Les 70 EUR sortent
  alors **deux fois** de la poche EUR : une fois en retrait, une fois en jambe
  sortante.

L'écart entre les deux est de **70,00 EUR sur la poche EUR** (§3.4). Il ne se
tranche pas ici : il se lit sur le relevé du courtier, où un retrait de 70 EUR
vers un compte bancaire et une conversion interne de 70 EUR sont deux lignes
différentes.

**Ce n'est pas un détail de saisie, c'est le périmètre de la PR.** L'hypothèse B
implique de modifier une ligne existante d'une table peuplée ; l'hypothèse A
n'implique que des insertions.

---

## 2. DESIGN DE REPRÉSENTATION — DEUX OPTIONS INSTRUITES

Les colonnes disponibles, `app/db/models.py:51-74` :

| colonne | ligne | type | ce qu'elle porte aujourd'hui |
|---|---|---|---|
| `id` | `:51` | `Integer` PK | — |
| `date` | `:52` | `Date` NOT NULL | la date réelle du mouvement |
| `transaction_type` | `:58` | `String` **nu** | l'énumération vit dans `portfolio.py:43` |
| `ticker` | `:59` | `String` **NOT NULL**, indexé | `CASH` par convention sur les mouvements de trésorerie |
| `company` | `:60` | `String` NULL | libellé du titre |
| `isin` | `:61` | `String` NULL | ISIN, **clé vérifiée** à la saisie |
| `quantity` | `:62` | `Float` NULL | nombre d'actions, `gt=0` à la saisie |
| `unit_price` | `:63` | `Float` NULL | prix par action, `ge=0` |
| `currency` | `:64` | `String` **NOT NULL** | **UNE SEULE devise par ligne** |
| `fees` | `:65` | `Float` NOT NULL, def. 0 | frais, `ge=0` |
| `net_cash_flow` | `:69` | `Float` NULL | le montant ; positif sur les mouvements de trésorerie |
| `fx_rate_to_eur` | `:70` | `Float` NULL | **1 unité native → EUR**, `gt=0` |
| `fx_rate_source` | `:71` | `String` def. `"auto"` | `auto` \| `manual` |
| `dividend_amount` | `:72` | `Float` NULL | montant du dividende |
| `notes` | `:73` | `Text` NULL | **texte libre, aucune sémantique** |
| `created_at` | `:74` | `DateTime` | horodatage de saisie |

Le fait structurant est `currency` en `:64` : **une ligne porte une devise, et
une seule.** Tout le reste en découle.

### 2.1 Option (a) — DEUX LIGNES LIÉES

Une ligne `CURRENCY_CONVERSION` en EUR portant le montant sorti, une ligne
`CURRENCY_CONVERSION` en USD portant le montant entré, même `date`.

```
CURRENCY_CONVERSION  CASH  EUR   70.00   fx=1.0        (sortie)
CURRENCY_CONVERSION  CASH  USD   81.xx   fx=70/81.xx   (entrée)
```

**Chaque ligne reste vraie toute seule** : un montant réel, dans une devise
réelle, à une date réelle. Aucune colonne n'est détournée de son nom. C'est la
propriété qui distingue cette option, et elle n'est pas cosmétique — c'est
exactement ce que la décision (2) demande en interdisant les flux nets fusionnés.

#### Le lien : quelle colonne peut le porter sans changer le schéma ?

| candidat | verdict |
|---|---|
| `notes` (`:73`) | **Techniquement oui, et c'est le seul.** `Text`, nullable, aucune sémantique. Une convention `FXCONV:2026-09-09:1` y tiendrait |
| `ticker` (`:59`) | **Non.** `_TICKER_PATTERN = r"^[A-Za-z0-9.\-^_]{1,24}$"` (`portfolio.py:78`) **interdit le deux-points**. `FX-EURUSD-1` passerait, mais le ticker s'affiche dans la colonne « Titre » de l'écran et casserait la convention `CASH` que le front masque déjà |
| `isin` (`:61`) | **Non.** Le validateur vérifie la **clé de contrôle** (`portfolio.py:_checked_isin`) : tout identifiant inventé serait refusé en 422 |
| `company` (`:60`) | Possible, mais c'est le libellé affiché sous le ticker : la liaison serait visible comme un nom d'entreprise |
| `dividend_amount` (`:72`) | Non : `Float`, ne peut pas porter d'identifiant |

**Ce que vaut la convention `notes` : peu, et de façon décidable.** L'écran de
saisie expose `notes` comme un champ libre éditable
(`finterminal-front`, `TransactionForm.jsx`, case « Notes », affichée sur
**tous** les types). Un utilisateur qui corrige une faute de frappe dans ses
notes peut **détruire le lien sans le savoir et sans qu'aucune garde ne le
signale**. Un lien que l'interface autorise à effacer n'est pas un lien.

#### Le lien STRUCTUREL — la meilleure réponse mesurée

**Aucune colonne n'est nécessaire.** Deux lignes `CURRENCY_CONVERSION` de même
`date` et de devises différentes forment une paire, et c'est suffisant **parce
que `CURRENCIES = ("EUR", "USD")` (`portfolio.py:94`) n'a que deux membres** :
sur une date donnée, une jambe EUR et une jambe USD ne peuvent s'apparier que
l'une à l'autre.

La limite est réelle et il faut la nommer : **deux conversions le même jour dans
le même sens deviennent ambiguës** pour l'appariement. Ce n'est pas une
objection décisive — la somme des jambes reste juste pour les poches, qui sont
le seul consommateur (§5) — mais le taux déduit par paire, lui, devient
indéterminé. Mesuré : **aucune date ne porte aujourd'hui deux mouvements de
trésorerie de même devise et de même sens**, donc le cas n'est pas encore
survenu.

#### Le risque d'incohérence : une jambe sans l'autre

**C'est le vrai coût de l'option (a), et il est structurel, pas théorique.**
`POST /transactions` écrit **une ligne à la fois** (`portfolio.py:584`,
`tx = Transaction(**await _resolved_fields(payload, fx))`). Deux appels sont
donc nécessaires, et rien n'empêche le second d'échouer, d'être oublié, ou
d'être saisi avec le mauvais montant.

`POST /transactions/bulk` **ne peut pas servir de porte atomique** : c'est un
endpoint de restauration qui **refuse en 409 sur une table peuplée**
(`test_restoring_onto_a_populated_table_is_refused_with_409`).

Trois mitigations possibles, par coût croissant :

1. **Un diagnostic d'appariement**, servi dans `cash_diagnostics` :
   `unpaired_conversion_legs`, la liste des jambes orphelines. Et
   **`cash_eur` reste `null` tant qu'elle n'est pas vide** — exactement le
   mécanisme de `UNREPRESENTABLE_MOVEMENTS`, qui est déjà « la porte » du
   module (`portfolio_cash.py:93`). Coût : ~20 lignes. **Ne prévient pas
   l'orpheline, la rend impossible à ignorer.**
2. **Un endpoint dédié** `POST /transactions/conversion` prenant les deux
   jambes dans un seul corps et les écrivant dans une seule transaction SQL.
   Aucun changement de schéma. Coût : ~60 lignes + le front. **Rend l'orpheline
   impossible à créer par l'écran.**
3. Les deux. C'est la recommandation du §7 : (2) ferme la porte d'entrée, (1)
   attrape ce qui serait déjà passé — et il y a précisément un candidat, `id 32`.

#### Impact sur `GET /transactions` et le front

- **`GET /transactions`** sert une liste nue de lignes : deux lignes de plus
  par conversion, de forme identique aux autres. Aucun changement de contrat.
- **Le front** : `TRANSACTION_TYPES` (`labels.js`) reçoit une sixième clé, par
  exemple `CURRENCY_CONVERSION: 'Conversion'`. Le mécanisme est **déjà en
  place** — la PR front #48 a montré que le `<select>` se construit par
  `Object.entries` de cette table, et que `transactionTypeLabel` rend `null`
  (donc « — ») sur un type non mappé. Une conversion non mappée s'afficherait
  donc en tiret, indiscernable d'une absence : la clé est **obligatoire** dans
  la même PR.
- **La colonne « Flux net »** afficherait `+70,00 €` et `+81,xx $` sur les deux
  jambes. Comme pour le retrait, c'est la colonne « Sens » qui porte le
  sens — et ici les deux jambes ont le même signe pour deux sens opposés, ce
  qui est la seule vraie faiblesse de lisibilité de l'option (a). Un libellé
  distinguant les deux jambes (« Conversion (sortie) » / « (entrée) ») est
  possible sans colonne, en lisant la devise.

### 2.2 Option (b) — UNE LIGNE PORTANT LES DEUX MONTANTS

Une seule ligne `CURRENCY_CONVERSION`, `currency` portant la devise sortante,
`net_cash_flow` le montant sorti, et le montant entrant dans une colonne
existante.

#### Quelle colonne pourrait porter le second montant ?

| candidat | ligne | verdict |
|---|---|---|
| `quantity` | `:62` | `Float` nullable, libre en aval — `compute_positions` est en liste blanche `SECURITY_TYPES` depuis la PR #84, donc la valeur n'atteint aucun calcul de titre. **Mais `gt=0` à la saisie convient, et le nom ment** : une quantité d'actions porterait un montant en dollars |
| `unit_price` | `:63` | Idem, `ge=0`. Pourrait porter **le taux** plutôt que le montant — moins mensonger, mais alors le second montant n'a plus de place |
| `dividend_amount` | `:72` | `Float` nullable, `ge=0`. **Le nom ment le plus fort** des trois |
| `fees` | `:65` | Non : `NOT NULL default 0`, et il est **sommé sur toutes les lignes** par `totalFeesEur` côté front et `compute_fee_summary` côté back. Y mettre un montant de conversion le ferait entrer dans le total des frais |

#### Ce qui MANQUE, et c'est décisif : la seconde devise

**Il n'existe qu'une colonne `currency` (`:64`), `NOT NULL`.** Aucune colonne
libre ne peut porter la seconde devise :

- `company` et `isin` sont des `String` — `isin` est refusé par la vérification
  de clé, `company` est affiché comme libellé.
- `notes` pourrait la porter, avec les mêmes réserves qu'au §2.1 : effaçable
  depuis l'écran.

**Reste une convention** : « la seconde devise est l'autre », valide **tant que
`CURRENCIES` n'a que deux membres**. C'est vrai aujourd'hui (`portfolio.py:94`)
et le commentaire de cette constante explique pourquoi elle ne s'élargira pas
sans câbler un taux d'abord. La convention est donc solide **et datée** : elle
casse silencieusement le jour où une troisième devise arrive, c'est-à-dire
précisément le jour où on ne pensera plus à ce fichier.

#### Validation nécessaire

- `net_cash_flow` strictement positif (montant sorti)
- le second montant strictement positif
- les deux devises différentes
- **`ticker` forcé à `CASH`**, comme les deux autres mouvements de trésorerie
- ni `fees` (une conversion n'a pas de frais d'ordre ; le coût du courtier est
  **déjà dans le taux**, décision (1))
- le taux déduit doit passer le contrôle de vraisemblance du §4

#### Risque d'incohérence

**Nul par construction, et c'est le seul avantage réel de l'option (b)** : une
ligne unique ne peut pas avoir une jambe manquante. Pas de diagnostic
d'appariement à écrire, pas d'endpoint dédié.

#### Impact sur `GET /transactions` et le front

Plus lourd que (a), et c'est contre-intuitif. `GET /transactions` sert les
colonnes telles quelles : le front recevrait `quantity: 81.48` sur une ligne de
conversion et l'afficherait dans la colonne **« Qté »**, formatée à 8 décimales
(`TransactionsTable.jsx`, colonne `quantity`). Il faudrait donc **modifier le
rendu de trois colonnes** (Qté, Prix, et le libellé) pour un seul type — là où
l'option (a) ne demande qu'une clé de libellé.

### 2.3 La comparaison, chiffrée

| dimension | (a) deux lignes | (b) une ligne |
|---|---|---|
| **Changement de schéma** | **aucun** | **aucun** |
| **Colonne détournée de son nom** | **aucune** | **une au moins** (`quantity` ou `dividend_amount`) |
| **Seconde devise** | portée par la ligne, `NOT NULL` | **aucune colonne** — convention « l'autre devise » |
| **Taux déduit** | `fx_rate_to_eur` de la jambe USD, à son sens exact | calculable, mais depuis une colonne qui ment |
| **Risque de jambe orpheline** | **RÉEL** — deux POST séparés | **nul** |
| **Mitigation du risque** | diagnostic (~20 l.) + endpoint dédié (~60 l.) | — |
| **Impact front** | **1 clé de libellé** | 1 clé + rendu de 3 colonnes |
| **Tient une 3e devise** | **oui** | **non** — casse en silence |
| **Lisibilité de la ligne** | deux lignes de même signe, sens porté par la devise | une ligne, sens implicite |
| **Coût estimé** | ~120 lignes + 12 tests | ~90 lignes + 10 tests, **plus** le front |

---

## 3. LE CALCUL DE CASH — ÉTAT MESURÉ

### 3.1 Par le code, sur les 32 lignes réelles

`compute_cash` exécuté localement (`app/services/portfolio_cash.py:101`) :

```
cash_eur                  = None
cash_unavailable_reason   = 'unrepresentable_movements'
computed_eur              = 96.99234395155923
deposits_eur              = 380.31962604800475
purchases_eur             = 429.35534666312077
sales_eur                 = 144.9944465373142
dividends_eur             = 1.0336180293610595
deposits_count            = 6
pockets_native            = {'EUR': 207.25000077869998, 'USD': -130.77860960159998}
unrepresentable_movements = ['WITHDRAWAL', 'CURRENCY_CONVERSION']
```

### 3.2 Par la sonde `GET portfolio_summary` — identique

Le bloc `cash_diagnostics` servi par la production porte **exactement les mêmes
valeurs**, à la dernière décimale, avec `shape_version: "v9"`. Le code local et
la production sont d'accord : la mesure n'est pas un artefact d'environnement.

À signaler : le champ `note` du bloc est une **chaîne écrite en dur** qui date
encore du 2026-08-22 (« calculé -9,18 EUR contre 115,91 USD… »). Elle est
désormais **fausse sur les chiffres** — le calculé vaut +96,99 EUR — et devra
être réécrite par la PR de code. Ce n'est pas un défaut de calcul : c'est une
note périmée dans un payload servi.

### 3.3 Constat vérifié — les `WITHDRAWAL` ne sont PAS soustraits

La preuve est faite par construction, pas par lecture de code :

```
poches servies                       EUR +207.25000078   USD -130.77860960
poches en RETIRANT les 3 WITHDRAWAL  EUR +207.25000078   USD -130.77860960
identiques ?                         True
deposits_count                       6 dans les deux cas
```

Retirer les trois lignes de l'entrée **ne change rien à la sortie**. Elles ne
sont donc consommées par aucun terme : ni les poches, ni `computed_eur`, ni
`deposits_count` (qui ne compte que les `DEPOSIT`, et en compte bien 6).

C'est le comportement voulu par la PR #84, et documenté : le retrait y est
**enregistré comme un fait, pas consommé**, parce que le soustraire seul
éloignerait le solde de la réalité. Ce rapport-ci mesure que la seconde moitié
du raisonnement reste à faire.

### 3.4 Ce que les poches DEVRAIENT valoir

Retraits saisis : **92,91 EUR** (`id 35` 22,91 + `id 32` 70,00) et
**46,75 USD** (`id 34`).

| état | poche EUR | poche USD |
|---|---|---|
| **0 — servi aujourd'hui** | **+207,2500** | **−130,7786** |
| **1 — + soustraction des 3 retraits** | **+114,3400** | **−177,5286** |
| 2·B — + conversion, `id 32` = jambe EUR, entrée 66,16 | +114,3400 | −111,3686 |
| 2·B — + conversion, `id 32` = jambe EUR, entrée 81,4806 | +114,3400 | **−96,0480** |
| 2·A — + conversion, `id 32` retrait réel, entrée 66,16 | +44,3400 | −111,3686 |
| 2·A — + conversion, `id 32` retrait réel, entrée 81,4806 | **+44,3400** | **−96,0480** |
| 3·B — + les deux retraits du 16/07 absents de la base | +95,5100 | −134,6980 |

**Les deux hypothèses sur `id 32` écartent la poche EUR de 70,00 EUR exactement.**
C'est le chiffre de l'arbitrage.

### 3.5 Comparaison au relevé réel — validation de la méthode

Le seul relevé de courtier disponible est celui du rapport #83 :
**115,91 USD au 2026-08-22**.

```
lignes <= 2026-08-22        26
poche USD servie            -64.6186
retraits a soustraire       0.00      (aucun retrait n'est date d'avant le 24/08)
poche USD corrigee          -64.6186
ecart au releve             -180.5286 USD
```

**−180,5286 USD**, exactement le chiffre du rapport #83 (§5.1, « environ 219 $ »
dont 180,53 de gap et 38,65 de retrait). La méthode reproduit la mesure
précédente au centime : elle est fiable.

**Aucun relevé postérieur n'est disponible.** Les états 2 et 3 du §3.4 ne sont
donc **pas confrontables au réel aujourd'hui** — ils disent ce que le calcul
donnerait, pas s'il serait juste. Obtenir le solde courant des deux poches chez
le courtier est le prérequis de toute levée de `cash_eur`.

---

## 4. LE TAUX DÉDUIT — ET LE CONTRÔLE QUI LE REFUSE

### 4.1 La décision (1) est saine, et c'est elle qui fournit le contrôle

Déduire le taux du rapport des deux montants est la bonne conception : le taux
effectif inclut alors le coût du courtier par construction, et aucune source
externe ne peut le contredire après coup. Ce rapport ne la rediscute pas.

La décision autorise explicitement un usage du taux de marché : **« un contrôle
de vraisemblance, jamais une source »**. C'est ce contrôle qui est appliqué ici,
et il ne passe pas.

### 4.2 Le taux annoncé

```
taux annonce      66,16 / 70,00  = 0,945142857 USD par EUR
taux de marche du jour           = 1,164008856 USD par EUR   (1 / fx de id 31)
ecart relatif                      -18,80 %
```

Un écart de **18,80 %** n'est pas un spread de courtier. Revolut facture la
conversion en points de base, pas en dizaines de pour cent.

### 4.3 Le contrôle décisif — le sens de la colonne

`fx_rate_to_eur` est documenté `# 1 unité native -> EUR (EUR=1.0)`
(`models.py:70`) : c'est un nombre d'**euros par unité de devise native**. Sur
la jambe USD d'une conversion, le taux déduit vaut donc `EUR sorti / USD entré` :

| montant entrant supposé | `fx_rate_to_eur` déduit | verdict |
|---|---|---|
| **66,16 USD** (annoncé) | **70,00 / 66,16 = 1,058041112455** | **impossible** |
| 81,4806 USD (70 EUR au taux du jour) | 70,00 / 81,4806 = **0,859099993097** | plausible |

**Un `fx_rate_to_eur` supérieur à 1 sur une ligne USD affirme qu'un dollar vaut
plus qu'un euro.** Ce n'est pas une imprécision de mesure, c'est une paire
inversée. Et le second calcul retrouve `0,859099993097` — le taux du 09/09
**aux douze décimales**, ce qui est attendu puisqu'il est construit depuis lui,
mais confirme l'ordre de grandeur.

**Conclusion mesurée : `66,16` n'est pas la jambe entrante.** C'est le
`net_cash_flow` de l'achat TTAN (`id 31`), c'est-à-dire les dollars
**dépensés** — pas les dollars **reçus**. Le vrai montant entrant est à lire
sur la confirmation de conversion du courtier ; il vaut approximativement
**81,5 USD**, un peu moins selon le spread appliqué.

**Ce contrôle doit devenir une garde de saisie**, et il est gratuit : sur une
jambe USD, un taux déduit `> 1` (ou hors d'une bande autour du taux du jour) se
refuse en 422. C'est le seul endroit du dépôt où le taux de marché a le droit
d'intervenir, et la décision (1) l'y autorise nommément.

### 4.4 Où le taux peut-il vivre ? — une seule réponse

**Pas sur la jambe EUR.** `_resolve_fx_rate` (`portfolio.py:485-487`) :

```python
    if payload.currency == "EUR":
        return 1.0, "auto"
```

La branche EUR rend `(1.0, "auto")` **inconditionnellement**, avant même de
regarder `payload.fx_rate_to_eur`. Un taux déduit posé sur la jambe EUR serait
donc **écrasé à 1,0**, et sa source réécrite en `"auto"` — un mensonge écrit
par le code lui-même.

**Sur la jambe USD, en revanche, le chemin existe déjà** (`:488-489`) :

```python
    if payload.fx_rate_to_eur is not None:
        return payload.fx_rate_to_eur, "manual"
```

Un taux fourni par l'appelant est accepté tel quel. Le taux déduit peut donc se
stocker **sans toucher `_resolve_fx_rate`** — il suffit de le passer dans le
corps. C'est un acquis important : la jambe EUR garde `1,0` (ce qui est juste :
un euro vaut un euro), et la jambe USD porte le taux effectif de la conversion.

### 4.5 `fx_rate_source` — pourquoi ni `auto` ni `manual` ne conviennent

Les deux valeurs actuelles (`models.py:71`, `# auto | manual`) affirment chacune
quelque chose de faux d'un taux déduit :

- **`auto`** dit « résolu depuis la source de change » — or aucune source n'a
  été interrogée, et c'est le point de la décision (1).
- **`manual`** dit « saisi à la main par l'appelant » — or le taux n'a pas été
  saisi : il a été **calculé** depuis deux montants qui, eux, sont saisis. Le
  ranger en `manual` le rendrait indiscernable d'un taux que quelqu'un aurait
  tapé de mémoire.

**`"derived"` est la bonne valeur**, et le mot dit exactement ce qui s'est
passé : le taux est le quotient de deux montants réels de la même transaction,
frais du courtier inclus. Une valeur distincte est aussi ce qui permettra plus
tard de mesurer le coût réel des conversions — comparer les `derived` aux
`auto` du même jour donne le spread payé, ligne par ligne.

Note d'implémentation, sans code : `fx_rate_source` est un `String` avec
`default="auto"` et **aucune contrainte** — ajouter une troisième valeur ne coûte
donc aucune migration, exactement comme `transaction_type` pour `WITHDRAWAL`.
Le front affiche déjà la provenance dans la colonne « Change »
(`TransactionsTable.jsx`), et devra donc apprendre le mot.

---

## 5. LES SEPT CONSOMMATEURS — COMMENT TRAITER UNE CONVERSION

**Attendu de principe, vérifié : une conversion est NEUTRE partout, SAUF dans
les poches par devise.** Elle n'est ni un apport, ni un retrait, ni un titre :
c'est le même argent, ailleurs.

| # | consommateur | fichier:ligne | filtre actuel | comportement attendu | déjà acquis ? |
|---|---|---|---|---|---|
| **1** | `compute_positions` | `portfolio_engine.py:206` | `not in SECURITY_TYPES` — **liste blanche** | **Aucune position.** Écarté avant le groupement | **OUI**, par la PR #84 |
| **2** | Flux XIRR | `portfolio_engine.py:~536` | `in ("BUY","SELL","DIVIDEND")` — liste blanche | **Exclu.** Le rendement mesuré est celui des TITRES ; une conversion ne place rien | **OUI** |
| **3** | Frais / brut | `portfolio_engine.py:407-441` | `== "BUY"` / `in ("BUY","SELL")` | **Aucun ordre, aucun brut.** Et `fees` doit rester à 0 : le coût du courtier est dans le TAUX | **OUI**, sous réserve que la garde interdise `fees > 0` |
| **4** | **Solde de cash / poches** | `portfolio_cash.py:121-155` | chaîne blanche `DEPOSIT`/`BUY`/`SELL`/`DIVIDEND` | **LE SEUL À MODIFIER.** Décrémente une devise, incrémente l'autre. **Neutre sur `computed_eur`** au taux déduit, par construction | **NON** |
| **5** | DCA | `portfolio_dca.py:198,244` | `!= "BUY"` / `!= "DEPOSIT"` — listes blanches | **Inchangé.** Une conversion n'est pas un versement : la cadence ne doit pas bouger | **OUI** |
| **6** | Historique de valeur | `portfolio_history.py:221-223,283` | `in ("BUY","SELL")` — liste blanche | **Aucun effet.** La courbe vaut des titres détenus | **OUI** |
| **7** | Splits / dividendes | `portfolio_service.py:737,756` | `in SECURITY_TYPES` — **liste blanche** | **Jamais envoyé à yfinance.** `CASH` ne cote nulle part | **OUI**, par la PR #84 |
| — | Benchmark | `portfolio_benchmark.py` | lit `portfolio_cash_flows` | **Inchangé** : mêmes flux que le XIRR. Une conversion n'a jamais été placée | **OUI** |

### 5.1 Le compte

**Six consommateurs sur sept sont déjà neutres**, et c'est le dividende direct
de la PR #84 : la conversion des trois listes noires en liste blanche
`SECURITY_TYPES` a rendu le dépôt **prêt pour le type suivant** avant qu'il
existe. Un sixième type n'a donc plus le pouvoir de fabriquer une position
fantôme ni de partir chercher des splits.

Un test le vérifie déjà, écrit par anticipation dans la PR #84 :
`test_the_filter_is_a_WHITELIST_and_not_a_blacklist_of_two` soumet un type
`CURRENCY_CONVERSION` à `compute_positions` et exige qu'il ne produise aucune
position. **Il passe aujourd'hui, avant que le type existe.**

### 5.2 Le seul à modifier — et la propriété qui le rend sûr

Dans `compute_cash`, une conversion ajoute deux mouvements de poche opposés :

```
poche(devise sortante) -= montant sortant
poche(devise entrante) += montant entrant
```

**Et son effet sur `computed_eur` est nul par construction**, à condition que le
taux stocké soit bien le taux déduit :

```
- montant_sortant x fx_sortant  +  montant_entrant x fx_entrant
= -70,00 x 1,0  +  81,4806 x (70,00 / 81,4806)
= -70,00 + 70,00
= 0
```

C'est une propriété forte et elle mérite un test dédié : **une conversion
n'ajoute ni ne retire un centime au total EUR.** Si elle en changeait, c'est que
le taux stocké n'est pas le taux déduit — et le test le dirait. C'est le
verrou qui rend la décision (1) vérifiable et non seulement déclarative.

---

## 6. LA LEVÉE DE `cash_eur` — LA CONVERSION NE SUFFIT PAS

**C'est le livrable du point 6 du brief, et la réponse est non.**

### 6.1 Il reste ~96 USD non expliqués APRÈS la conversion du 09/09

```
poche USD apres soustraction des retraits          -177,5286
avec la conversion du 09/09 a 66,16 USD  -> reste  -111,3686
avec la conversion du 09/09 a 81,4806    -> reste   -96,0480
```

Une poche de liquidités ne peut pas être durablement négative : on ne dépense
pas des dollars qu'on n'a pas. Il manque donc encore, **au mieux, 96,05 USD
d'entrées non enregistrées — soit ~82,51 EUR de conversions antérieures au
09/09.**

Le rapport #83 le disait déjà sans le nommer : au 2026-08-22, l'écart USD était
de **−180,53 USD** (§3.5), bien avant la conversion du 09/09. **Au moins une
conversion historique existe donc**, et probablement plusieurs — le portefeuille
achète des titres américains depuis mars avec des euros versés.

### 6.2 Deux retraits mesurés sont ABSENTS de la base

Le rapport #83 mesurait, et c'était son constat central :

> Deux retraits réels existent, le 2026-07-16 : **−18,83 €** et **−38,65 $**.

**Aucun `WITHDRAWAL` n'est daté du 16/07 dans la base d'aujourd'hui.** La seule
ligne du 16/07 est le `DEPOSIT id 24` (18,72 EUR). Les trois retraits saisis
sont datés du 24/08 (46,75 USD, 22,91 EUR) et du 09/09 (70,00 EUR) — des
montants et des dates différents.

Deux lectures, à trancher : soit ces deux retraits restent à saisir, soit la
mesure de #83 les décrivait autrement qu'ils n'existent. Les intégrer
**aggraverait** les poches (état 3·B du §3.4 : USD à −134,70).

### 6.3 Ce que la levée de `cash_eur` exige réellement

1. Le type `CURRENCY_CONVERSION`, sa validation, son entrée dans les poches.
2. La soustraction des `WITHDRAWAL` dans les poches.
3. **Le montant entrant RÉEL de la conversion du 09/09**, lu sur la
   confirmation du courtier — pas 66,16 (§4).
4. **L'arbitrage sur `id 32`** — jambe EUR re-typée, ou retrait réel (§1.4).
5. **Les conversions historiques** antérieures au 09/09, ~82,51 EUR au minimum.
6. **Le sort des deux retraits du 16/07** (§6.2).
7. **Un relevé courant des deux poches chez le courtier**, sans quoi rien ne
   permet de dire que le solde calculé est juste — seulement qu'il est
   calculable (§3.5).

**Les points 1 et 2 sont du code. Les points 3 à 7 sont de la donnée**, et
aucune PR ne les produit. Purger `UNREPRESENTABLE_MOVEMENTS` en n'ayant fait
que 1 et 2 servirait un `cash_eur` **plausible et faux** — exactement ce que
`portfolio_cash.py:52-56` refuse depuis l'origine.

---

## 7. RECOMMANDATION

### 7.1 Le design : option (a), deux lignes, appariées structurellement

**Option (a)**, pour trois raisons mesurées :

1. **Aucune colonne ne ment.** Chaque jambe est un montant réel dans une devise
   réelle. L'option (b) exige de détourner `quantity` ou `dividend_amount`, sur
   une table dont tous les consommateurs lisent les colonnes par leur nom.
2. **La seconde devise a une colonne.** `currency` est `NOT NULL` et existe par
   ligne. L'option (b) n'a **aucun** emplacement pour elle et doit reposer sur
   « il n'y a que deux devises » — vrai aujourd'hui, faux le jour où ce fichier
   sera oublié.
3. **L'impact front est d'une clé de libellé**, contre une clé plus le rendu de
   trois colonnes.

L'appariement se fait **par (date, type, devises), sans identifiant stocké** :
`CURRENCIES` n'ayant que deux membres, une jambe EUR et une jambe USD de même
date ne peuvent s'apparier qu'entre elles. **Pas de convention dans `notes`** :
le champ est éditable depuis l'écran de saisie, donc un lien qu'on peut effacer
par accident n'est pas un lien.

### 7.2 Le risque d'orpheline se ferme des deux côtés

- **Un endpoint dédié** écrivant les deux jambes dans une seule transaction
  SQL — la porte d'entrée normale, qui rend l'orpheline impossible à créer.
- **Un diagnostic `unpaired_conversion_legs`** dans `cash_diagnostics`, avec
  `cash_eur` maintenu `null` tant qu'il n'est pas vide. C'est le mécanisme de
  `UNREPRESENTABLE_MOVEMENTS`, réemployé pour ce qu'il fait bien : **une porte
  fermée par une mesure, pas par une opinion.** Et il a déjà un client — `id 32`
  sous l'hypothèse B.

### 7.3 Le contrôle de vraisemblance devient une garde

Sur une jambe USD, un `fx_rate_to_eur` déduit **> 1** se refuse en 422. Plus
généralement, un écart supérieur à quelques pour cent au taux du jour se refuse
en nommant les deux nombres. C'est ce contrôle qui aurait attrapé `66,16` avant
qu'il n'entre en base, et la décision (1) l'autorise nommément.

### 7.4 Périmètre de PR proposé — et sa condition d'entrée

**Condition d'entrée : les points 3, 4 et 6 du §6.3 sont tranchés.** Sans le
montant entrant réel et sans l'arbitrage sur `id 32`, la PR écrirait du code
juste au service de données fausses.

Le périmètre, dans l'ordre :

1. **Le type.** `CURRENCY_CONVERSION` dans `TRANSACTION_TYPES`
   (`portfolio.py:43`). Aucune migration.
2. **Sa validation**, dans le bloc des mouvements de trésorerie
   (`portfolio.py:397`, `CASH_MOVEMENTS`) : `net_cash_flow` strictement
   positif, ni `quantity` ni `unit_price`, `fees` interdit (le coût est dans le
   taux), `ticker` posé à `CASH`, et **le contrôle de vraisemblance du taux**
   sur la jambe non-EUR.
3. **`fx_rate_source = "derived"`**, troisième valeur, sans migration.
4. **La neutralité partout** : rien à changer sur six consommateurs, mais **un
   test par consommateur** qui l'exige — la leçon de la PR #84 est que les six
   sont neutres *par liste blanche*, et qu'une liste blanche non testée
   redevient une liste noire au refactor suivant.
5. **L'entrée dans le calcul de cash** (`portfolio_cash.py:121-155`) : les deux
   mouvements de poche opposés, plus **le test de neutralité sur
   `computed_eur`** (§5.2), qui est le verrou de la décision (1).
6. **La soustraction des `WITHDRAWAL` dans les poches** — même endroit, et c'est
   la seconde moitié de la PR #84.
7. **L'endpoint d'écriture des deux jambes** et le diagnostic
   `unpaired_conversion_legs`.
8. **La purge de `UNREPRESENTABLE_MOVEMENTS`** (`portfolio_cash.py:93`) et la
   levée de `cash_eur` — **en dernier, et seulement si les poches mesurées sont
   plausibles.** Le test qui verrouille aujourd'hui le lien tuple↔`null`
   (`test_the_balance_stays_null_while_movements_are_unrepresentable`) devra
   être retourné, pas supprimé.
9. **La note en dur du payload** (`portfolio_cash.py:~196`), périmée depuis le
   2026-08-22 et fausse sur les chiffres (§3.2).
10. **Le front** : `CURRENCY_CONVERSION: 'Conversion'` dans `labels.js`, sans
    quoi la ligne s'affiche en tiret — plus les deux jambes dans le formulaire.

**Les valeurs attendues chiffrées, à écrire dans les tests** — sous l'hypothèse
B et un montant entrant de 81,4806 USD, à corriger dès que le vrai montant
est connu :

```
poche EUR   +114,3400
poche USD    -96,0480      <- ENCORE NEGATIVE
computed_eur inchangé par la conversion (neutralité, §5.2)
cash_eur     null          <- la porte RESTE fermée, et le point 8 ne s'applique pas
```

**C'est le résultat le plus important de ce rapport** : au périmètre proposé,
`cash_eur` ne se lève pas. La PR livre la représentation ; la levée attend la
donnée.

---

## Annexe A — sondes employées

| sonde | nature | écrit ? |
|---|---|---|
| `portfolio_transactions` (MCP, `GET`) | HTTP 200, 32 lignes | non |
| `portfolio_summary` (MCP, `GET`) | HTTP 200, `shape_version: v9` | non |
| `compute_cash` exécuté localement sur les 32 lignes relues | local | non |
| lecture de `models.py`, `routes/portfolio.py`, `services/portfolio_{cash,engine,dca,history,service,benchmark}.py` | local | non |
| lecture de `finterminal-front` : `labels.js`, `TransactionForm.jsx`, `TransactionsTable.jsx` | local | non |

Aucun `POST`, `PUT` ni `DELETE`. Aucune écriture en base. Aucune ligne de code
de production produite. Les sorties des scripts de mesure ont été écrites dans
des fichiers puis relues — aucune mesure n'a été tronquée entre son calcul et
sa lecture.

## Annexe B — ce qui n'a pas été fait, et pourquoi

- **Aucun envoi de `type="CURRENCY_CONVERSION"` à la production.** Le §5 est
  établi par lecture de code et par un test existant qui soumet déjà ce type à
  `compute_positions`.
- **Le montant entrant réel de la conversion n'a pas été deviné.** Le §4 dit
  qu'il vaut approximativement 81,5 USD et pourquoi il ne vaut pas 66,16 ; il ne
  propose pas de chiffre à écrire en base. Un montant plausible inséré à la
  place d'un montant lu serait la faute exacte que la décision (1) évite.
- **`id 32` n'a pas été modifié**, ni proposé à la modification sans arbitrage.
  C'est une ligne d'une table peuplée et non reconstructible.
- **La bande de tolérance du contrôle de vraisemblance n'est pas fixée.** Le
  refus d'un taux `> 1` sur une jambe USD est décidable sans réglage ; une bande
  en pourcentage demande de mesurer des spreads réels, ce qu'aucune donnée
  actuelle ne permet — toutes les lignes sont en `auto`.
- **Aucune contrainte SQL n'est proposée.** `transaction_type` et
  `fx_rate_source` sont des `String` nus, et c'est ce qui rend ce chantier
  possible sans migration. Ajouter un `CHECK` serait un changement de schéma,
  donc un STOP.
