# D65-2a — un type « change » : ce qu'il déplace, mesuré avant le code

**Date** : 2026-11-28. **Décision d'origine** : ticket `#654`, réponse de Daoudi
du 2026-11-28 à 09:58 UTC — « nouveau type FX_CONVERSION (ou lien entre les deux
jambes) exclu de portfolio_dca, vrais retraits suivis dans une métrique « apport
net » séparée. Je requalifie moi-même les paires historiques. »
**Rejouable** : `python -m scripts.measure_type_change` (n'écrit rien).
**Renverse** : `docs/cash-served.md` §2 (« il n'y aura pas de type conversion »),
sur décision de Daoudi et non sur une mesure.

## 1. Deux types, pas un

Une jambe de change ne porte qu'une devise : le relevé du courtier ne voit qu'une
sortie d'euros puis une entrée de dollars (`docs/cash-served.md` §1). Une ligne
garde donc une seule devise, et il faut dire son SENS.

| mécanisme | sens porté par | requalifier un retrait existant | migration |
|---|---|---|---|
| un type `FX_CONVERSION`, montant signé | le signe | changer le type **et** le signe ; un oubli fait ENTRER 72,74 € au lieu de les sortir, et aucune garde ne peut le voir (une entrée positive est valide) | aucune |
| lien entre les jambes (colonne) | la colonne | une colonne de plus sur `transactions` | **`ALTER TABLE` à la main** sur la seule table non reconstructible |
| **`FX_CONVERSION_OUT` + `FX_CONVERSION_IN`, montant positif** | **le type**, comme `DEPOSIT`/`WITHDRAWAL` | **changer le type seul** ; montant, devise, date et taux enregistré restent | aucune (`transaction_type` est un `String` nu) |

Retenu : les deux types. C'est la règle de signe du dépôt (`CASH_MOVEMENTS`,
`docs/withdrawal-type.md` §1) appliquée à un mouvement de plus, et la
requalification est un changement de type par la modification existante
(`PUT /transactions/{id}`, qui conserve le taux quand date et devise ne changent
pas — D62-2).

## 2. Les lecteurs du type, relus dans le code

| lecteur | aujourd'hui | avec les deux types |
|---|---|---|
| `TRANSACTION_TYPES`, `_coherent_with_its_type` | 5 types, gardes de trésorerie sur `CASH_MOVEMENTS` | 7 types ; les deux nouveaux entrent dans `CASH_MOVEMENTS` (positif, ni quantité ni prix, ticker `CASH`) |
| `compute_positions`, `portfolio_service` (splits, dividendes) | liste blanche `SECURITY_TYPES` | rien à faire : écartés |
| `portfolio_cash_flows` (XIRR, comparaison à l'indice) | n'ajoute que `BUY`, `SELL`, `DIVIDEND` | rien à faire : écartés |
| `compute_fee_summary`, historique, fiche d'ordre | `BUY`/`SELL` seuls | rien à faire |
| `compute_dca` | `!= "DEPOSIT"` écarté | rien à faire : **sortent des versements**, c'est la décision |
| **`compute_cash`** | branches `DEPOSIT` / `WITHDRAWAL` ; un type inconnu est IGNORÉ | **à câbler** : sans branche, requalifier la paire de mars ferait disparaître 72,74 € de sortie et 83,93 $ d'entrée du solde |
| import Excel (`_SENS_MAP`) | libellé inconnu = ligne illisible | **à câbler aussi** — écrit « inchangé » ici d'abord, contredit par la suite complète : `test_every_served_transaction_type_has_an_import_label` exige un libellé par type servi, sinon un réimport avec `replace=true` purge les lignes requalifiées sans les réécrire |

## 3. Le livre réel, avant et après l'exemple du ticket

46 lignes, les mêmes que sert le MCP le 2026-11-28. Requalifiées pour la mesure :
`#41` et `#42` (50 € et 22,74 € sortis le 3 mars) en sortie de change, `#43`
(83,93 $ entrés) en entrée de change — l'exemple du ticket, pas une paire devinée.

| | avant | après |
|---|---|---|
| poche EUR | 130,0000 | **130,0000** |
| poche USD | +0,0114 | **+0,0114** |
| versés en mars | 225,08 € | **153,32 €** |
| retraits de mars | 84,78 € | **12,04 €** |
| apport net de mars | — | 141,28 € |

**Le solde ne bouge pas d'un millième**, et c'est le critère : une jambe de change
est un vrai mouvement du compte, elle n'en sort pas. Seuls les versements la
perdent. Juillet reste à 18,72 € versés contre 52,53 € retirés (apport net
−33,81 €) tant que les deux lignes du 16/07 restent des retraits : c'est à Daoudi
de dire, relevé en main, lesquelles sont des changes.

## 4. Découpage

1. **D65-2a** — les deux types côté serveur (saisie, modification, solde) ; le
   suivi des versements les écarte déjà.
2. **D65-1 revue** — l'apport net du mois (versés moins vrais retraits), statut
   toujours jugé sur les versements.
3. **Front** — la saisie et la modification proposent les deux types, puis le
   bloc des versements montre l'apport net. La requalification des lignes
   anciennes vient après, par Daoudi.
