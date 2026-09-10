# Le type `WITHDRAWAL` — cinquième type, et il n'entre dans aucun calcul de titre

**Périmètre livré** : le type retrait, multidevise, saisissable et **inerte**.
**Branche** : `feat/withdrawal-type`. **Base** : `main`.
**Rapport de mesures** : `docs/phase0/retrait-multidevise.md` (option **(b)**).

> `CLAUDE.md` porte la même doctrine mais **n'est pas versionné** — décision
> actée en `.gitignore:13-16`, qui renvoie explicitement la doctrine mesurée
> vers `docs/`. Ce fichier est donc l'exemplaire de référence de la PR ; le
> `CLAUDE.md` du poste a été mis à jour à l'identique.

---

## 0. Aucune migration, et c'est ce qui a rendu ce chantier possible

`transaction_type` est un `String` **nu** en base — aucun `CHECK`, aucun `ENUM`
Postgres. L'énumération vit dans `app.routes.portfolio.TRANSACTION_TYPES` et
nulle part ailleurs. Ajouter un type est donc **une valeur de plus dans un
tuple Python** : aucun `ALTER`, aucune colonne, aucune recréation. La table
`transactions` est peuplée et non reconstructible ; elle n'a pas été touchée.

La **devise** n'a demandé aucun travail non plus : `currency` est `NOT NULL`
par ligne depuis l'origine, avec `fx_rate_to_eur` et `fx_rate_source`. C'est le
résultat qui a fait choisir l'option (b) : elle coûte **moins** que l'option
« retrait en EUR seulement » (pas de garde de devise à écrire, à tester, puis à
lever) et elle en fait **plus** — le seul jour de retrait connu, le 2026-07-16,
porte un retrait en euros **et** un en dollars.

## 1. La règle de signe

**Le montant saisi est POSITIF. Le sens sortant est porté par le TYPE.**
Strictement symétrique de `DEPOSIT`.

```
WITHDRAWAL  net_cash_flow = +18.83  EUR   -> 18,83 € SORTENT
DEPOSIT     net_cash_flow = +18.72  EUR   -> 18,72 € ENTRENT
```

La garde vit au même endroit que celle de `DEPOSIT`, dans le bloc
`CASH_MOVEMENTS` de `_coherent_with_its_type` (`app/routes/portfolio.py`) : un
`WITHDRAWAL` à montant **négatif ou nul est refusé**, en 422.

Pourquoi pas un `net_cash_flow` négatif, comme sur un achat ? Parce que le sens
dépendrait alors d'un caractère : la même sortie de 18,83 € s'écrirait `+18.83`
ou `-18.83` selon l'appelant, et aucune addition en aval ne saurait laquelle
elle lit. La réciproque est désormais vraie dans les deux sens — un dépôt n'est
pas un retrait négatif non plus.

## 2. Les trois listes noires converties en liste blanche

C'était le point de vigilance nommé par la Phase 0, et le vrai contenu de cette
PR. Trois filtres s'écrivaient `!= "DEPOSIT"` / `== "DEPOSIT": continue`. Ils
étaient justes tant qu'il n'existait **qu'un seul** type non-titre, et faux à la
minute où un cinquième type est arrivé.

| fichier:ligne (avant) | rôle | avant | après |
|---|---|---|---|
| `app/services/portfolio_engine.py:185` | groupement de `compute_positions` | `== "DEPOSIT": continue` | `not in SECURITY_TYPES: continue` |
| `app/services/portfolio_service.py:731` | collecte des tickers envoyés à yfinance | `!= "DEPOSIT"` | `in SECURITY_TYPES` |
| `app/services/portfolio_service.py:750` | groupement du rapprochement de dividendes | `== "DEPOSIT": continue` | `not in SECURITY_TYPES: continue` |

La liste blanche est **une seule définition partagée**, dans le moteur :

```python
SECURITY_TYPES: frozenset[str] = frozenset({"BUY", "SELL", "DIVIDEND"})
```

**`and != "WITHDRAWAL"` aurait suffi à faire passer tous les tests de retrait —
et aurait reproduit le défaut au type suivant.** Une liste noire devient fausse
toute seule ; une liste blanche exige qu'on vienne l'ouvrir. C'est ce que
verrouille `test_the_filter_is_a_WHITELIST_and_not_a_blacklist_of_two` : il
soumet un sixième type inconnu (`CURRENCY_CONVERSION`) et exige qu'il ne
fabrique aucune position. Il échoue sur une liste noire.

Mesuré avant correction, sur le livre réel plus les deux retraits réels :
`compute_positions` sortait une position fantôme sous `CASH`, et
`portfolio_service` partait demander à yfinance **les splits ET le calendrier de
dividendes de `CASH`** — deux allers-retours réseau garantis sans réponse à
chaque appel de la page.

## 3. Les sept consommateurs — attendu et test qui le prouve

| # | consommateur | comportement attendu face à un `WITHDRAWAL` | le test qui le prouve |
|---|---|---|---|
| **1** | `compute_positions` (`portfolio_engine.py`) | **Aucune position**, écarté **avant** le groupement. C'était le défaut le plus grave : liste noire → position fantôme `CASH / +0,00 €` dans les positions clôturées. | `test_a_withdrawal_creates_NO_position_at_all`, `test_withdrawals_alone_produce_an_empty_portfolio_not_a_ghost_one`, `test_the_real_positions_are_byte_identical_with_the_withdrawals_added`, `test_the_filter_is_a_WHITELIST_and_not_a_blacklist_of_two` |
| **2** | `portfolio_cash_flows` / XIRR | **Exclu**, exactement comme `DEPOSIT`. Ignoré « en silence » avant ce chantier ; l'exclusion est désormais un contrat testé. | `test_the_xirr_is_byte_identical_with_and_without_the_withdrawals` **et** `test_counting_the_withdrawal_in_the_xirr_would_DESTROY_the_rate` (§4) |
| **3** | `compute_fee_summary` | **Aucun ordre, aucun brut, aucun frais.** Un retrait n'est pas un ordre ; le compter diluerait le ratio « ordres avec frais / ordres ». | `test_a_withdrawal_is_not_an_order_and_carries_no_gross` |
| **4** | `compute_cash` (`portfolio_cash.py`) | **Non soustrait**, et `cash_eur` reste `null`. Enregistré comme un fait, pas encore consommé. Ignoré « en silence » avant ce chantier. | `test_the_cash_components_are_untouched_by_a_withdrawal`, `test_the_balance_is_still_null_because_the_CONVERSION_is_still_missing` **et** `test_subtracting_the_withdrawals_would_move_the_balance_AWAY_from_reality` (§4) |
| **5** | `compute_dca` | **Inchangé.** Un retrait n'est pas un versement : le mois de juillet porte le versement #24 **et** les deux retraits, et sa cadence ne doit pas bouger. | `test_the_dca_cadence_is_unchanged_by_a_withdrawal`, `test_a_withdrawal_is_not_a_first_deposit_and_opens_no_month` |
| **6** | `build_history` | **Aucun effet sur la courbe.** Elle vaut des titres détenus, et `CASH` ne cote nulle part. Un livre de retraits seuls sert `no_transaction`, pas une courbe à zéro. | `test_a_withdrawal_adds_no_line_to_the_value_curve`, `test_a_book_of_withdrawals_only_has_no_curve_and_says_why` |
| **7** | splits / dividendes / rapprochement (`portfolio_service.py`) | **Jamais envoyé à une source de marché**, et aucune ligne de rapprochement ouverte. Second défaut de liste noire, à deux appels réseau par page. | `test_the_withdrawal_ticker_never_reaches_a_market_data_source` |
| — | `portfolio_benchmark` | **Inchangé**, parce qu'il rejoue **les mêmes flux** que le XIRR. Un retrait n'a jamais été placé ; le rejouer vendrait des parts d'indice à sa date. | `test_the_benchmark_replays_the_same_flows_and_the_withdrawal_is_not_one` |

## 4. Les deux consommateurs « silencieux » — pourquoi les ignorer est CORRECT

Un test qui constate qu'ils n'explosent pas ne prouverait rien. Chacun porte
donc **deux** tests : l'un montrant que le chiffre servi ne bouge pas, l'autre
**chiffrant ce que compter le retrait ferait**, pour que l'exclusion soit un
choix mesuré et non un accident de formulation.

### 4.1 XIRR — aucun signe n'est défendable

Le rendement servi est celui des **titres**, pas celui du compte : c'est déjà
pourquoi les cinq `DEPOSIT` sont exclus des flux, et un retrait en est le
symétrique exact. Chiffrer clôt le débat sur son signe :

| variante | XIRR |
|---|---|
| **retrait exclu — ce qui est servi** | **+47,68 %** |
| retrait compté en flux **sortant** (négatif) | **−32,24 %** |
| retrait compté en flux **entrant** (positif) | **+187,87 %** |

**52,54 € de trésorerie déplacent le rendement de 80 à 140 points** sur un
portefeuille de 217 €, sans qu'un seul titre ait été acheté ni vendu. Ce n'est
pas une imprécision, c'est un autre nombre. La bonne réponse au débat sur le
signe est de ne pas mettre le retrait dans le XIRR.

Le compter tout en continuant d'exclure les versements serait le pire des trois
choix : le XIRR compterait les **sorties** de liquidités sans compter les
**entrées**.

### 4.2 Cash — soustraire éloignerait le solde de la réalité

`compute_cash` enregistre le retrait sans le consommer, et c'est délibéré :

| | calculé | écart au relevé réel (+99,25 €) |
|---|---|---|
| **retrait non soustrait — ce qui est servi** | **−9,18 €** | **−108,43 €** |
| retrait soustrait | −61,71 € | **−160,97 €** |

Le solde **s'éloigne**. La raison est que le terme dominant manque encore :
~219 $ d'entrées non enregistrées sur la seule poche USD, contre 52,54 € de
retraits. Soustraire la petite moitié d'un écart en laissant la grande
produirait un chiffre **plus faux** dans un champ qui s'appelle « solde ».

`UNREPRESENTABLE_MOVEMENTS` **est la porte**, et `CURRENCY_CONVERSION` y reste :
`cash_eur` reste donc `null`.
`test_the_balance_is_still_null_because_the_CONVERSION_is_still_missing`
verrouille l'entrelacement, pour que personne ne retire `WITHDRAWAL` de ce
tuple sans avoir d'abord câblé la soustraction.

> Le rapport de Phase 0 écrit −160,96 € là où ce doc écrit −160,97 € : il
> sommait deux équivalents euro **déjà arrondis** (−18,83 et −33,70), là où les
> tests convertissent le montant natif par son taux
> (38,65 × 1/1,14666 = 33,7066). Un centime, du côté du calcul de la ligne.

## 5. Ce qui reste explicitement HORS PÉRIMÈTRE

- **La conversion de devises (EUR↔USD interne au courtier) — type NON COUVERT,
  chantier à venir.** Ce n'est pas un oubli mais le terme **dominant** de
  l'écart de cash. `CURRENCY_CONVERSION` reste dans
  `UNREPRESENTABLE_MOVEMENTS`, et **ajouter `WITHDRAWAL` n'ouvre pas cette
  porte et n'a jamais été censé l'ouvrir**. Ce sixième type demande sa propre
  Phase 0 : une conversion n'a ni ticker, ni sens unique, ni un seul montant
  mais deux.
- **Le solde de liquidités servi.** Il dépend du point précédent.
- **La soustraction du retrait dans `compute_cash`.** Suite naturelle, mais
  §4.2 montre qu'elle dégraderait le chiffre tant que la conversion manque.
- **`_SENS_MAP` de l'import Excel** n'a **pas** été câblé pour le retrait : il
  se saisit par l'API. Un synonyme non reconnu est déjà compté en ligne
  illisible, donc bruyant — pas silencieux.
- **`CURRENCIES = ("EUR", "USD")` n'a pas bougé.** Une troisième devise
  appliquerait le taux du dollar à une monnaie qui n'est pas le dollar.
  `test_a_withdrawal_in_a_third_currency_is_still_refused` le verrouille.
- **Aucun flux net fusionné**, jamais. La table ne porte que des flux réels, un
  par un, à leur date réelle.

## 6. Les fixtures sont réelles

Les deux retraits des tests sont **les deux retraits réels du 2026-07-16**,
déjà présents dans `tests/test_portfolio_cash.py` sous leur équivalent euro :
**18,83 €** et **38,65 $** (au change du jour, 1,14666). Ils sont ajoutés au
livre réel des 26 transactions (`transactions_2026_08_23.json`), qui reste la
seule source des chiffres de référence. `null` et `0` ne sont jamais confondus,
dans aucun des deux sens.
