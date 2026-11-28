# Le solde de liquidités est servi — et il n'y aura pas de type conversion

**Date de la décision** : 2026-09-13.
**Branche** : `fix/cash-withdrawal-pockets`.
**Renverse, sur un point précis** : `docs/phase0/currency-conversion.md` (PR #85).
**Renversée à son tour sur le §2, le 2026-11-28** (ticket `#654`, décision de
Daoudi) : la paire reçoit ses types, `FX_CONVERSION_OUT` et `FX_CONVERSION_IN`,
pour sortir les changes des versements. Le §1 tient toujours : chaque ligne
garde une seule devise. Cf. `docs/phase0/type-change.md`.

> `CLAUDE.md` porte la même doctrine mais **n'est pas versionné** — décision
> actée en `.gitignore:13-16`, qui renvoie explicitement la doctrine mesurée
> vers `docs/`. Ce fichier est l'exemplaire de référence ; le `CLAUDE.md` du
> poste a été mis à jour à l'identique.

---

## 1. LE FAIT NOUVEAU

Le relevé du courtier montre que **toutes les conversions de devise se font sur
le compte PERSONNEL de l'utilisateur, hors du compte de courtage.**

Côté courtage, il n'existe que des **entrées** et des **sorties**, chacune dans
**une seule devise**. Il n'y a jamais, dans le périmètre de cette table, un
mouvement portant deux devises à la fois.

C'est un fait sur le produit, pas une préférence de modélisation. Et il rend
sans objet tout le §2 du rapport Phase 0 conversion, qui instruisait comment
faire tenir deux devises dans une ligne ou dans une paire liée.

## 2. LA DÉCISION — pas de type `CURRENCY_CONVERSION`

**Il n'y aura pas de sixième type.** La recommandation du rapport Phase 0
conversion est **caduque sur ce point**, et le rapport reste en place :
supprimer une mesure parce que sa conclusion a changé priverait le dépôt de la
trace du raisonnement.

Une conversion se représente par une **paire de types existants** :

```
WITHDRAWAL  CASH  <devise sortante>  <montant sorti>     positif
DEPOSIT     CASH  <devise entrante>  <montant entré>     positif
```

Le sens est porté par le TYPE, les deux montants sont strictement positifs.
C'est la même règle que celle de la PR #84, appliquée à un mouvement de plus.

### Ce que la caducité ne touche pas

Le rapport Phase 0 conversion garde deux résultats qui valent toujours :

1. **Le contrôle de vraisemblance du taux** (§4) : sur une ligne USD, un
   `fx_rate_to_eur` déduit supérieur à 1 affirme qu'un dollar vaut plus qu'un
   euro. Le chiffre `66,16 / 70,00 = 1,058041` était bien faux, et le
   raisonnement qui l'a montré reste bon.
2. **Les six consommateurs déjà neutres** (§5) : la liste blanche
   `SECURITY_TYPES` de la PR #84 tient pour tout type non-titre, y compris ceux
   qui n'existeront jamais.

### Pourquoi le tuple a été SUPPRIMÉ et non vidé

`UNREPRESENTABLE_MOVEMENTS` nommait des mouvements que le **modèle** ne savait
pas porter. Le relevé a montré que le modèle les portait déjà : ce qui manquait
était la **donnée**.

Un tuple vide aurait laissé croire qu'une porte existe encore, et qu'elle est
ouverte. Il n'y a plus de porte — il y a trois raisons qui **mesurent** au lieu
de déclarer (§5).

## 3. CE QUE LA PR CHANGE

### 3.1 Les retraits sont soustraits des poches

`portfolio_cash.py` : une branche `WITHDRAWAL` strictement symétrique de
`DEPOSIT`. `net_cash_flow` est positif sur les deux, donc la seule différence
est le signe de l'opération sur la poche.

C'est la **seconde moitié de la PR #84**, qui avait livré un retrait
*enregistré et inerte* — délibérément : le soustraire seul faisait passer le
solde de −9,18 € à −61,71 € contre +99,25 € réels, donc l'éloignait de la
réalité tant que des entrées manquaient. Le rapprochement du relevé a levé
cette condition.

`withdrawals_eur` et `withdrawals_count` rejoignent les composantes, et
`computed_eur` les soustrait — sans quoi il resterait un total dont il manque
une moitié.

### 3.2 `cash_eur` est servi, et c'est un SOLDE

```
cash_eur = poche EUR + (poche USD × spot du jour)
```

Le spot est **injecté** depuis `portfolio_service`, et c'est exactement
`usd_to_eur_now` — celui que le payload sert déjà en `fx_rate_eurusd`, daté par
`fx_as_of`. Un second appel de change aurait servi deux taux différents dans le
même payload sans que rien ne le dise. `portfolio_cash` reste stdlib pur et
testable sans réseau.

### 3.3 Deux nombres EUR, deux questions

| champ | ce qu'il mesure | conversion | mesuré |
|---|---|---|---|
| **`cash_eur`** | un **SOLDE** : ce qui est sur le compte | poche non-EUR au **spot du jour** | **130,01 €** |
| `computed_eur` | un **FLUX** : la somme des mouvements | chaque mouvement au taux de **son jour** | 131,41 € |

**L'écart de 1,40 € est la dérive de change RÉALISÉE** sur les mouvements en
dollars — entrés à un taux, sortis à un autre. La poche USD étant vide, c'est
tout ce qu'il reste de cette histoire. Ni l'un ni l'autre n'est faux : le solde
à afficher est `cash_eur`, le chiffre à rapprocher d'un relevé est
`computed_eur`, et les deux restent servis côte à côte.

### 3.4 La note du payload

Elle racontait l'état du 2026-08-22 et elle était devenue **fausse sur les
chiffres** : elle annonçait « calculé -9,18 EUR contre 115,91 USD » et « un
type WITHDRAWAL seul ÉLOIGNERAIT le calcul » dans un payload où le calculé
valait +130 €. Remplacée par une note qui décrit le calcul courant.

## 4. LES DEUX POCHES, MESURÉES — et le centime

Mesure faite **hors code** d'abord, par arithmétique nue sur les 46
transactions, avant d'écrire le moindre test.

| | poche EUR | poche USD |
|---|---|---|
| **A — depuis `net_cash_flow` saisi** (le montant du relevé) | **130,0000000000** | **0,0000000000** |
| **B — ordres recomposés** (ce que fait `compute_cash`) | 130,0000007787 | **0,0113903984** |
| B sans soustraire les retraits (l'état d'avant) | 314,4800007787 | 99,3113903984 |

**La poche EUR tombe sur 130,00 € RONDS**, et ce n'est pas une coïncidence :
c'est la signature d'un rapprochement réussi — chaque mouvement du relevé a sa
ligne, et les montants saisis sont ceux du relevé.

### Le centime de la poche USD est attribué, pas arrondi

`compute_cash` **recompose** les ordres (`quantité × prix ± frais`) au lieu de
lire `net_cash_flow`. Sur les achats l'écart est du bruit flottant (~1e-7).
**Sur les quatre ventes il est réel** : le courtier arrondit le produit d'une
vente fractionnaire, et le relevé porte l'arrondi là où la formule porte le
produit exact.

| ordre | net saisi | recomposé | écart |
|---|---|---|---|
| `id 21` SELL VOXR | 43,75 | 43,75778813 | −0,00778813 |
| `id 10` SELL NVO | 98,08 | 98,08347289 | −0,00347289 |
| `id 3` SELL CRWD | 25,98 | 25,98009995 | −0,00009995 |
| `id 22` SELL VOXR | −1,12 | −1,11997000 | −0,00003000 |
| **total** | | | **−0,01139097** |

Les quatre ventes expliquent **la totalité** des 0,01139 mesurés.

**La formule n'a pas été changée pour faire tomber le zéro rond.** Lire
`net_cash_flow` donnerait exactement 0,00 — c'eût été plus joli et hors
périmètre, et surtout ç'aurait masqué une information vraie : le relevé du
courtier et le produit quantité × prix ne coïncident pas au centième sur une
vente fractionnaire. Un test le dit et l'attribue ligne par ligne.

### Un zéro mesuré se sert

**+0,0114 USD est un ZÉRO MESURÉ, pas une absence.** La poche se sert et ne
devient jamais `null` :

- un `null` dirait « je ne sais pas ce qu'il y a sur le compte dollar » — faux,
  on le sait au millième ;
- un zéro forcé dirait « il n'y a rien » — vrai au centime, mais affirmé plus
  fort que la mesure ;
- le chiffre mesuré dit ce qu'il est : **un compte dollar vidé, à onze
  millièmes près.**

Et la poche valant un centime, `cash_eur` est **quasi insensible au spot** : il
bouge de moins d'un dixième de centime entre 1,00 et 1,30 d'EUR/USD. C'est ce
qui permet d'affirmer 130,01 € à deux décimales dans un test sans dépendre d'un
appel réseau.

## 5. CE QUI PEUT ENCORE RENDRE LE SOLDE INSERVABLE

Trois raisons, et aucune n'est un zéro :

| raison | quand | pourquoi pas un chiffre |
|---|---|---|
| `fx_unknown` | une poche étrangère est non nulle et le spot manque | servir les seuls euros en taisant la poche dollar rendrait un nombre plausible et **incomplet** |
| `no_deposit_recorded` | aucun versement | rien qui ressemble à un compte alimenté. La raison du §13.7, conservée : elle redeviendra la bonne sur un portefeuille neuf |
| `negative_computed_balance` | le solde sort négatif | on ne dépense pas des liquidités qu'on n'a pas. Un négatif **prouve** qu'un mouvement manque, sans jamais prouver l'inverse |

**Un taux manquant sur UNE transaction ne ferme plus la porte.** Il rend `null`
les six composantes en euros — qui convertissent — mais **pas les poches**, qui
ne convertissent rien. Le solde reste donc servi. C'est la dissociation que
cette PR introduit, et elle est testée.

Le livre daté du 2026-08-22 (26 lignes, aucun retrait) tombe désormais sur
`negative_computed_balance`. C'est le meilleur argument pour la suppression du
tuple : **le filet qui reste est celui qui prouve quelque chose.**

## 6. LES CONSOMMATEURS DE `cash_eur`

### 6.1 Le front n'a rien à changer

`finterminal-front`, `CashLine.jsx:40` :

```jsx
  if (!isMissing(cashEur)) {
    return ( … {formatCurrency(cashEur, 'EUR')} … );
  }
```

**La branche existe déjà**, et son commentaire anticipait exactement ce jour :
« Le jour où le back saura le calculer, il servira un nombre et cette
branche-là s'affichera — c'est le CHIFFRE qui change, pas un avertissement qui
disparaît. » L'écran affichera « Liquidités 130,01 € ».

Le chemin dégradé est entièrement gardé — `{reason && …}`,
`{movements.length > 0 && …}`, `diagnostics?.pockets_native ?? {}` — donc la
disparition de `unrepresentable_movements` ne casse rien.

### 6.2 Deux dettes front, hors périmètre de cette PR back

1. `CASH_UNAVAILABLE_REASONS` (`labels.js:81-83`) ne mappe que
   `unrepresentable_movements`. Les trois raisons survivantes ne sont pas
   mappées : `cashUnavailableReasonLabel` rendrait `null`, et l'écran dirait
   « non représentable » **sans dire pourquoi**. Cosmétique, jamais un crash —
   et la branche ne se prend plus sur le livre réel.
2. `UNREPRESENTABLE_MOVEMENTS` (`labels.js:92-95`) devient du code mort.

### 6.3 `shape_version` — bump documentaire, aucun cache protégé

`SUMMARY_SHAPE_VERSION` passe de **v9 à v10**, et la règle du dépôt est écrite
à côté de la constante (`portfolio_service.py:79-83`) :

> **Bump DOCUMENTAIRE, et il faut le dire pour que personne ne croie qu'il
> protège quelque chose : cette version n'entre dans AUCUNE clé de cache et le
> payload est reconstruit à chaque appel. Elle existe pour que deux payloads de
> formes différentes ne portent pas le même numéro.**

Le bump est donc **obligatoire et sans effet protecteur**. C'est un changement
de contrat au même titre que le v7 (`dividends_native` pouvant valoir `null`),
et symétrique de lui : un consommateur qui testait `cash_eur === null` pour
afficher « non représentable » doit désormais lire
`cash_unavailable_reason`. Ce qui protège réellement le front ici n'est pas un
numéro — c'est que ce champ ait **toujours** existé à côté du solde.

**`PORTFOLIO_SHAPE_VERSION` (`/risk`) n'est PAS bumpé** : `/risk` ne sert pas
de solde de liquidités, et sa clé de cache embarque `positions_fingerprint`,
que rien ici ne touche.

## 7. CE QUI RESTE HORS PÉRIMÈTRE

- **La formule des ordres.** `compute_cash` continue de recomposer
  `quantité × prix ± frais`. Passer à `net_cash_flow` ferait tomber la poche USD
  sur 0,00 exactement et rapprocherait le calcul du relevé — c'est un chantier
  à lui seul, qui touche aussi `compute_fee_summary` et le XIRR, et qui demande
  de décider ce qu'on fait des quatre lignes où les deux sources divergent.
- **Les deux dettes front du §6.2.**
- **Toute contrainte SQL.** Aucun changement de schéma dans cette PR.
- **Le type `CURRENCY_CONVERSION`**, définitivement (§2).
