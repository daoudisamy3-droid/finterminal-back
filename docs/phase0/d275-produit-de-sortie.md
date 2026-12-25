# D275, point de tête — le produit d'une ligne soldée après une division

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Mesures du 2026-12-25. Les deux autres points du lot sont dans
`docs/phase0/d275-commission-et-base-du-stop.md`.

## Le défaut

```python
proceeds = float(qty) * float(price) * float(fx)   # fund_limits.py, ligne 183
```

`qty` est gelée à l'entrée ; `price` est `exit_price`, gelé lui aussi, mais lu
dans une série que yfinance a **rétro-ajustée des divisions** entre les deux.
Les deux nombres ne sont pas dans la même base.

## La mesure — un 4:1 à cours inchangé

Un titre qui se divise par quatre pendant que son cours est divisé par quatre
exactement ne fait ni gagner ni perdre un centime à son porteur. Scénario joué à
travers le vrai job du soir : entrée le 20 à 110 USD, division le 21, sortie le
21 à 27,50 USD, fixing 0,8 EUR/USD.

| | servi avant | juste | écart |
|---|---:|---:|---:|
| produit de la sortie | **250,00 €** | 1 000,00 € | **−750,00 €**, facteur 4 |
| flux de trésorerie servi | 247,50 € | 990,00 € | — |
| trésorerie du fonds | **9 237,50 €** | 9 980,00 € | **−742,50 €** |
| **rendement réalisé** | **−75,000000 %** | 0,000000 % | **−75 points** |

742,50 € et non 750 : le frais de vente de 1 % (`#1317`) porte sur le montant
vendu, donc l'écart arrive diminué du frais.

### Le rendement réalisé n'était PAS dans la dette

`realized_return` divise `exit_price × fx_sortie` par `entry_price × fx_entrée`
— deux prix gelés dans deux bases différentes. Sur ce scénario il sert
**−75,000000 %** pour un titre qui n'a pas bougé, et c'est le **chiffre de tête
de la notation**. Second consommateur du même défaut, trouvé en traitant le
premier ; la dette ne citait que le produit de sortie.

## Le correctif : LIRE, ne pas recalculer

**Aucune de ces fonctions ne reçoit de plan de division.** La valorisation de la
séance de sortie porte déjà les deux nombres justes :

- `value_eur` = quantité **remise à l'échelle** × clôture de sortie × change
  (D239) ;
- `cost_eur` = quantité gelée × prix d'entrée × change d'entrée.

Trois faits vérifiés par mesure, pas déduits :

| vérification | résultat |
|---|---|
| la séance de sortie est-elle valorisée ? | **oui** — `exposed_on` inclut les deux bornes |
| `close_native` de cette marque vaut-il `exit_price` ? | **identiques** (27,5 / 27,5) |
| `value_eur` vaut-il le produit juste ? | **1 000,0000 contre 1 000,0000**, écart `+0,000000` |

Donc : `fund_limits` lit `mark["value_eur"]`, et `realized_return` lit
`value_eur / cost_eur`. La quantité s'y simplifie comme elle se simplifiait dans
le rapport de prix.

**C'est la règle que `fund_snapshot` invoque déjà trois paragraphes plus haut**,
pour `cash_impact_eur` : *« deux calculs de trésorerie divergeraient sur le cas
limite sans qu'aucun test ne casse »*. Elle s'appliquait à la ligne d'à côté.

### Ce que ça change pour `fund_snapshot`

Rien à sa signature : elle **reste pure**, mêmes paramètres. C'est pourquoi le
test qui figeait ici le constat « point ouvert » était mal visé — il épinglait
les **paramètres** de la fonction, donc il serait resté **vert** après le
correctif, en continuant d'affirmer que le point n'était pas fait. *Un test qui
épingle une signature teste la signature, pas le comportement* — même leçon que
la constante lue des deux côtés en D278.

### L'horloge de la sortie

`exit_resolved_at` était pris sur `datetime.now()` pendant que `session_date`
venait du `now` injecté. Mesuré : `exit_date` au **2026-10-21** et
`exit_resolved_at` au **2026-12-25**, dans le même enregistrement. Corrigé comme
à l'entrée (D239). En production les deux coïncident.

## Le trou réellement atteignable, après trois essais

Un test existant fabriquait le cas « produit inconnu » de deux façons, toutes
deux **inatteignables** :

1. `exit_price = None` — déjà rejeté par la porte d'état : sans prix de sortie,
   la ligne est **ouverte**. Le test l'avait consigné lui-même.
2. `exit_fx_rate_to_eur = None`, « le cas d'une BCE muette (D240) » —
   **inatteignable pour exactement la même raison** : `_resolve_exit` rend
   `False` avant l'`UPDATE` quand le change manque, donc prix et change sont
   écrits ensemble ou pas du tout. Le test passait parce que le produit était
   alors **recalculé depuis ce champ** ; en le lisant dans la marque, le faux
   trou s'est refermé.
3. **La valorisation de la séance de sortie absente** — aucune clôture servie ce
   jour-là, ou le plan de divisions non lu (D239). Le seul cas où une ligne
   soldée existe sans que son produit soit connu.

## Vérification

| contrôle | résultat |
|---|---:|
| `tests/test_d275_produit_de_sortie.py` | **12 tests** |
| périmètre large, `-m "not network"` | **1 834 passés, 13 ignorés, 0 échec** |

### Huit défis

| défi | tombés |
|---|---:|
| le produit est recalculé depuis la quantité gelée | 5 |
| une marque absente vaut zéro au lieu de refuser | 3 |
| le rendement réalisé ignore la marque | 2 |
| la notation ne passe plus la marque | **0 → 1** |
| un coût nul fabrique un rendement | 1 |
| le frais ne s'applique plus qu'à une jambe | 1 |
| l'horloge murale revient sur la sortie | 2 |
| **contre-test** : le produit est multiplié par 4 partout | 10 |

### Le défi 4 est tombé à ZÉRO, pour la même raison que le défi 7 de D239

`realized_return` recevait bien la marque dans ses tests unitaires, mais **rien
ne vérifiait que `_role_block` la lui passe**. Retirer l'argument aux deux
appels de la notation ne faisait tomber aucun test — alors que c'est exactement
par là que le −75 % arrive à l'écran.

Le test qui manquait a dû être écrit avec **25 lignes soldées**, parce que
`MIN_CLOSED_FOR_HIT_RATE` vaut 25 : en dessous, la notation **retient** la mesure
et sert `None`. Un seul scénario de bout en bout ne pouvait donc pas prouver le
câblage — ce qui explique pourquoi il manquait.

**Deux lots de suite, la même forme : l'unité est verrouillée, le branchement ne
l'est pas.** C'est désormais la question à poser à chaque défi qui ne fait rien
tomber : est-ce le test qui est faible, ou le scénario qui manque ?

## Scripts de mesure

- `d275_mesure.py` — les cinq vérifications, rejouables
- `d275_defis.py` — les huit défis
