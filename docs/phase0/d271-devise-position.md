# D271 — la devise d'une position n'était comparée à rien

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Mesures du 2026-12-25.

La dette était inscrite « latent ». Elle l'était pour MOITIÉ : la comparaison à
la cotation l'est bien, mais le mélange de devises d'ordre, lui, est
**atteignable avec la validation de saisie d'aujourd'hui**.

## 1. Ce que la ligne de dette disait, et ce qui est faux dedans

Elle annonçait « `currency.upper()` qui fait de GBp un GBP » comme un défaut
actif, sur cinq sites (`fund_book.py:495,497,623,665`, `portfolio_dca.py:243`).

**Mesuré, c'est faux aujourd'hui** :

| liste blanche | fichier | valeur |
|---|---|---|
| `BOOK_CURRENCIES` | `app/services/fund_journal.py:117` | `("EUR", "USD")` |
| `TRANSACTION_CURRENCIES` | `app/routes/portfolio.py:162` | `("EUR", "USD")` |

Un ordre en `GBp` sort en **422** avant d'atteindre le moindre `.upper()`, et le
journal du fonds **refuse** une cotation hors EUR/USD. Ces cinq sites sont donc
sûrs **par l'étroitesse de la liste blanche, pas par une comparaison** — un
piège pour le jour où elle s'ouvrira, pas un défaut en cours. Le correctif pose
la comparaison maintenant, pendant qu'elle ne change rien.

Et le point 3 de la dette — « traiter GBp/GBX comme une sous-unité » — était
**déjà réglé** par `app/services/currency_compare.py`, livré en D273.

## 2. Le défaut ATTEIGNABLE : deux devises d'ordre sur une ligne

`app/services/portfolio_engine.py:310` portait, dans la boucle des
transactions :

```python
currency = tx.get("currency") or currency
```

**Le DERNIER ordre lu nommait la ligne.** Mesuré sur deux achats du même titre :

| | ordres | `currency` servi | `total_invested_native` | `pru` |
|---|---|---|---:|---:|
| avant | 100 × 10 USD, puis 50 × 11 EUR | **EUR** | **1 550,0** | **10,33** |
| avant | 50 × 11 EUR, puis 100 × 10 USD | **USD** | 1 550,0 | 10,33 |

1 550 = 1 000 + 550, la somme **brute** de dollars et d'euros, servie sous
l'étiquette de l'un des deux. Le PRU est la moyenne pondérée des deux. Et rien
dans le payload ne disait qu'il y avait eu deux devises.

Ce n'est pas un cas d'école : `TRANSACTION_CURRENCIES` accepte EUR **et** USD,
donc les deux ordres passent la validation de saisie.

### Le correctif, et pourquoi le PREMIER ordre

La devise est fixée au **premier** ordre. Une ligne se nomme par son ouverture :
le dernier ordre peut être une vente partielle, qui ne redéfinit pas la devise
d'une position constituée.

Les devises vues sont servies (`order_currencies`), et sur un mélange
(`currency_mixed: true`) les totaux **natifs** sortent `null` :
`pru`, `total_invested_native`, `realized_pnl_native`,
`dividends_received_native`, `fees_native`, `gross_invested_native`.

**Les totaux en EUROS restent servis, et c'est la moitié de la décision.**
Chacun a été converti au change de SON jour d'ordre, un par un : ils sont
justes. Les annuler aussi aurait fait disparaître une ligne qui existe — nommer
un défaut, pas effacer une donnée. Un test le verrouille, et un défi qui annule
aussi l'euro le fait tomber.

### `cost_basis_eur` — un nombre qui existait déjà et ne sortait pas

`/summary` reconstruisait le coût en euros par
`total_invested_native × weighted_fx_rate`, c'est-à-dire
`cost_basis × (fx_cost / cost_basis)` : **un aller-retour algébrique par un
rapport**, qui lève dès que le numérateur est `null`.

`fx_cost` (`portfolio_engine.py:280`) EST ce coût net en euros, converti achat
par achat, réduit au prorata sur chaque vente. Il est désormais servi sous
`cost_basis_eur`, et `/summary` le lit **uniquement** là où l'arithmétique
d'origine ne peut plus s'appliquer.

Pourquoi pas partout, mesuré :

| tirage | lignes comparées | désaccords `natif × taux` contre `cost_basis_eur` |
|---|---:|---:|
| un seul ordre par ligne | 400 000 | **0** |
| jusqu'à 4 ordres, ventes comprises | 15 679 | **659 (4,2 %)** |

Les deux chemins coïncident au bit près sur un ordre unique, et divergent sur
une **vente partielle** : la vente réduit `fx_cost` et `cost_basis` par deux
opérations distinctes, qui ne perdent pas le même bit. Écart de l'ordre de
1e-12 sur 1e4. Les quatre lignes du portefeuille réel ont plusieurs ordres :
lire `cost_basis_eur` partout aurait déplacé `invested_eur` sur chacune, pour
rien. Le chemin d'origine est donc gardé là où il s'applique, et un contre-test
l'exige sur un cas de divergence recopié tel quel.

## 3. Le défaut LATENT : la cotation contre la position

`qty × price` est un montant dans la devise de la **cotation** ; il était servi
sous l'étiquette `currency`, celle des **ordres**. Les deux n'étaient comparées
nulle part.

`_get_quote` sert maintenant `quote_currency`, lu dans le **même `.info`** que
le prix — aucun appel de plus, et surtout aucun désaccord possible entre le prix
et sa devise. C'est la règle que `total_return` applique déjà à
`history_metadata`.

La comparaison passe par `currency_compare.compare` (D273) et entre dans la
chaîne de raisons existante, après le prix absent :

| statut | ligne valorisée ? | `valuation_unavailable_reason` |
|---|---|---|
| `match` | oui | `null` |
| `unknown` | **oui** | `null` |
| `currency_mismatch`, `quote_is_a_minor_unit_…`, `major_unit` | non | `quote_currency_differs_from_position_currency` |
| deux devises d'ordre | non | `order_currencies_mixed` |

**`unknown` ne bloque PAS, et c'est un arbitrage assumé.** La devise de cotation
est un confort de contrôle, pas une condition de service : une source muette sur
ce seul champ ne doit pas vider le portefeuille. Un défi qui la fait bloquer
fait tomber un test, et un contre-test fait tomber une garde qui refuserait
tout.

### La casse est lue, jamais normalisée

Deux lectures de la même colonne, qui ne servent pas à la même chose :
`currency` normalisée, parce qu'elle est une **clé** dans `spot_to_eur` ;
`devise_position` **brute**, parce que la comparaison se joue sur la casse —
`GBp` et `GBP` ne diffèrent que par une minuscule, et c'est tout ce qui sépare
un penny d'une livre. Normaliser avant de comparer effacerait exactement ce
qu'on cherche à voir. Même règle à la lecture de la devise d'ordre
(`_lire_devise`) et de la devise de cotation (`_devise_cotee`) : jamais
`.upper()`, jamais la chaîne vide.

## 4. Rien ne bouge sur le portefeuille d'aujourd'hui

Vérifié le 2026-12-25 sur les 46 transactions réelles : **chaque ticker de titre
porte une seule devise d'ordre**. Seul `CASH` en porte deux (EUR et USD), et
`SECURITY_TYPES` l'écarte avant tout groupement.

Et les devises de cotation coïncident : `AIXA.DE` sert `currency: "EUR"` face à
des ordres en euros ; RIO, EOG, TMDX et TTAN cotent en USD face à des ordres en
dollars. **Aucun chiffre servi ne change.** Les deux gardes sont posées avant
que le cas se présente.

Le cas qui les déclenchera : une ligne cotée hors EUR/USD achetée via un
courtier qui règle en dollars — NXT.L en GBp sous des ordres en USD serait
servie à **~75 fois** sa valeur.

## 5. Une table de sous-unités, et elle existait DÉJÀ

`risk_metrics.normalize_currency` portait `{GBp: GBP, GBX: GBP, ZAc: ZAR,
ILA: ILS}` depuis le chantier du rendement total. **D273 en a écrit une seconde
dans `currency_compare` sans voir la première.** Deux tables des mêmes quatre
sous-unités, dans deux modules, qui auraient divergé à la cinquième.

C'est la règle que le dépôt applique déjà à `total_return` — une seule
implémentation, réexportée, jamais recopiée — et elle a failli être enfreinte
**sur une table de quatre lignes**, c'est-à-dire précisément là où recopier ne
coûte rien sur le moment. `normalize_currency` lit désormais
`currency_compare.MAJOR_OF` ; comportement identique sur les quatre codes et
hors table (`.upper()`), vérifié.

Les deux fonctions partagent la table et **pas** la conclusion, et c'est
délibéré : un rendement est un **rapport**, donc le facteur 100 se simplifie et
`GBp` vaut `GBP` ; `currency_compare` sert des **montants**, où il ne se
simplifie pas. Un test exige les deux.

## 6. Ce que la suite a dit, et ce qu'un grep n'aurait pas trouvé

`SUMMARY_SHAPE_VERSION` passe **v20 → v21**. Quatre tests l'épinglent :
`test_d266_dividendes_change.py`, `test_portfolio_cash.py`,
`test_portfolio_fees.py` et **`test_portfolio_xirr.py`**. Les trois premiers
sont tombés ensemble ; **le quatrième n'est apparu qu'au tour suivant**, et le
balayage par valeur (`grep -rn '"v20"'`) ne l'a montré qu'une fois les trois
autres corrigés. La leçon de `CLAUDE.md` sur les compteurs d'outils, vue sur une
autre constante : un relevé par grep ne prouve rien tant que la suite entière
n'a pas tourné.

Et une doublure de test portait une incohérence que rien ne lisait :
`_quote` estampille `currency: "USD"` par défaut, et
`test_portfolio_all_lines.py:145` servait ce dollar à une ligne AIXA achetée en
**euros**. Les six autres appels `AIXA_DE=_quote(...)` du dépôt portaient déjà
`currency="EUR"` : **la convention existait, un site ne la suivait pas, et
aucun test ne lisait le champ pour le dire.** C'est la garde de ce chantier qui
l'a lu.

## 7. Défis — quatorze, dont trois mal visés et un mal posé

| défi | tests tombés |
|---|---:|
| le DERNIER ordre nomme de nouveau la ligne | 1 |
| le mélange n'est plus détecté | 2 |
| les totaux EUR annulés aussi (garde trop large) | 1 |
| `.upper()` à la lecture de la devise d'ordre | 2 |
| la chaîne vide compte comme une devise | 1 |
| `unknown` bloque la valorisation | 1 *(0 au premier essai)* |
| `.upper()` sur la devise de cotation | 1 |
| la table recopiée de nouveau dans `risk_metrics` | 1 |
| les deux raisons confondues | 1 |
| **contre-test** : la garde de devise refuse tout | 3 |
| `cost_basis_eur` lu sur toutes les lignes | 1 *(0 au premier essai)* |
| le mélange passe avant le prix absent | 1 *(0 au premier essai)* |
| `cost_basis_eur` jamais servi | 2 |

**Trois défis sont tombés à ZÉRO au premier essai, et chacun pour la même
raison : le test ne pouvait pas les voir.**

1. `unknown` — le test **recopiait la règle** (`refuse = statut not in (MATCH,
   UNKNOWN)`) au lieu de la lire dans le code. Il passait inchangé quand on
   retirait `UNKNOWN` de la garde. Réécrit pour appeler `/summary`.
2. `cost_basis_eur` partout — le contre-test pinnait une ligne à **un seul
   achat**, où les deux chemins coïncident au bit près (400 000 tirages,
   0 écart). Réécrit sur une **vente partielle**.
3. l'ordre des raisons — le seul cas de mélange **avait un prix**, donc l'ordre
   ne changeait rien. Réécrit avec un prix absent ET deux devises.

Et un quatorzième défi a été **retiré comme mal posé** : « `cost_basis_eur`
converti au taux moyen » réécrivait le nombre en sa propre identité algébrique
(`cost_basis × (fx_cost / cost_basis)` est `fx_cost`), donc ne reposait aucun
défaut. Un défi qui ne change pas la valeur ne teste rien, et le compter comme
un succès aurait été pire que de ne pas l'écrire.

La règle, cinquième et sixième formes : **un test qui recopie la règle teste la
copie ; un test dont le cas ne rencontre pas la garde ne teste rien. Les deux se
reconnaissent au même signe — un défi qui ne fait tomber aucun test.**

## 8. Fichiers

| fichier | rôle |
|---|---|
| `app/services/portfolio_engine.py` | premier ordre, `order_currencies`, `currency_mixed`, `cost_basis_eur` |
| `app/services/portfolio_service.py` | `quote_currency`, `_devise_cotee`, deux raisons, lecture de `cost_basis_eur` |
| `app/services/risk_metrics.py` | la table de sous-unités n'est plus recopiée |
| `tests/test_d271_devise_position.py` | 19 tests |
| `tests/test_portfolio_all_lines.py` | la doublure dit enfin la devise de sa ligne |
| 4 fichiers | `SUMMARY_SHAPE_VERSION` v20 → v21 |

**2 109 tests passent** sur le périmètre portefeuille, moteur, risque, devises,
dividendes, fonds et MCP. Seul échec : `test_isin_ticker.py`, **antérieur au
chantier** — vérifié en remisant les modifications, il échoue à l'identique sur
la base.

## 9. Ce qui reste ouvert

Les autres consommateurs de `compute_positions` — `/risk`, `/stress`,
`/history`, `/benchmark`, `/dca` — héritent **gratuitement** de la garde sur le
mélange d'ordres, puisqu'elle est dans le moteur. Ils ne comparent pas la devise
de **cotation** : chacun charge ses prix par son propre chemin. Le marqueur est
disponible (`currency_compare.compare`) et la raison est nommée ; le câbler
demande une mesure par chemin, et aucun n'est atteignable tant que
`TRANSACTION_CURRENCIES` vaut `("EUR", "USD")`.
