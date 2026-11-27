# Phase 0 — D33 : le total du passif, reconstruit par différence, redonne-t-il celui que l'émetteur publie ?

Rejouable, hors réseau :

    python -m scripts.measure_passif_reconstruit --archive mesures/companyfacts.zip

Résultats figés : `docs/phase0/passif-reconstruit.json`.

## Le défaut

Relu au MCP le 2026-11-27 à 00:52 UTC : `ticker_tear_sheet("EOG")` (détenu) et
`("KEX")` (watchlist) servent `altman_z.value` `null`, `missing_inputs:
["liabilities[2025]"]`. Le concept `liabilities` (`app/services/xbrl_facts.py`)
ne lit que le tag `Liabilities`, que ces émetteurs ne déposent pas. La
reconstruction « total passif + fonds propres − fonds propres » a été
**refusée sans mesure d'écart** au lot qualité (`quality-scores.md` §1.2) :
total non publié, et le choix des fonds propres changerait le chiffre.

Cette mesure ne rouvre pas ce refus. Si elle passe ses critères, la question
« servir un total reconstruit et nommé, ou garder `—` » part à Daoudi en
ticket `arbitrage` ; sinon D33 passe `BLOQUÉ`. Rien dans `app/` dans les deux
cas.

## Le protocole, fixé AVANT la lecture

**Archive** : `mesures/companyfacts.zip` (bulk SEC du 2026-11-23), lue fichier
par fichier, taxonomie `us-gaap`, unité `USD` seulement.

**Le bilan retenu par émetteur** : le dernier dépôt annuel domestique
(`DOMESTIC_ANNUAL_FORMS` : 10-K, 10-K/A, 10-KT, 10-KT/A) **déposé depuis le
2024-01-01** qui porte `LiabilitiesAndStockholdersEquity` ; dans ce dépôt
(même `accn`), la date de clôture la plus récente de ce tag. Toutes les autres
valeurs se lisent dans **le même dépôt et à la même date**, jamais ailleurs.
Un tag présent deux fois avec deux valeurs différentes à cette date rend la
ligne **ambiguë** (comptée, écartée).

**La reconstruction**, écrite avant lecture :

    L* = LSE − E − T

- `LSE` = `LiabilitiesAndStockholdersEquity` ;
- `E` = `StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest`
  s'il est déposé ; sinon `StockholdersEquity` + `MinorityInterest` (ce
  dernier compté 0 s'il n'est pas déposé, et le cas est compté à part) ;
  ni l'un ni l'autre : **non reconstructible** ;
- `T` (fonds propres temporaires, « mezzanine ») =
  `TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterest`
  s'il est déposé ; sinon la somme de ceux déposés parmi
  `TemporaryEquityCarryingAmountAttributableToParent` et
  `RedeemableNoncontrollingInterestEquityCarryingAmount` ; aucun : 0.

**Population A (jugée)** : les bilans retenus qui portent aussi `Liabilities`
(même dépôt, même date) et dont `L*` se calcule. Écart relatif
`e = |L* − L| / L`, `L` = `Liabilities` publié. `L ≤ 0` : ligne écartée et
comptée.

**Population B (celle qui manque)** : les bilans retenus **sans**
`Liabilities`. On y calcule `L*` sans juge, et on contrôle l'encadrement
`LiabilitiesCurrent ≤ L* ≤ LSE` quand `LiabilitiesCurrent` est déposé. `EOG`
et `KEX` (CIK lus dans l'archive, pas de mémoire) y sont nommés.

### Critères, écrits avant la lecture

- **C1 — la reconstruction redonne le total publié** : dans A, au moins
  **95 %** des lignes à `e ≤ 1 %`. La part à `e ≤ 0,1 %` (arrondi de
  présentation) est donnée à côté, sans seuil.
- **C2 — elle se calcule là où elle manque** : dans B, `L*` se calcule pour
  au moins **80 %** des lignes, **et** pour `EOG` et `KEX`.
- **C3 — elle reste vraisemblable là où elle manque** : dans B, parmi les
  lignes où l'encadrement se contrôle, au moins **98 %** le respectent.

**D33-0 passe** si C1, C2 et C3 tiennent. Sinon `BLOQUÉ`, la cause nommée.

### Ce qui est donné à côté, sans critère

- l'effet sur le Z″ servi, le seul score dont le passif est le dénominateur
  d'un terme (`x4 = fonds propres / passif`, coefficient 1,05) : pour chaque
  ligne de A, `ΔZ″ = 1,05 × StockholdersEquity × |1/L* − 1/L|` ; nombre de
  lignes à `ΔZ″ ≥ 0,10` (les seuils servis 1,10 et 2,60 sont à 1,50 l'un de
  l'autre) ;
- les vingt plus grands écarts de A, avec les tags déposés, pour nommer les
  causes ;
- la part de A où `MinorityInterest` manque alors que l'écart dépasse 1 %.

### La limite, nommée avant la lecture

A n'est pas B. Les émetteurs qui déposent `Liabilities` peuvent présenter
leur bilan autrement que ceux qui ne le déposent pas (une ligne propre que la
formule n'attrape pas, par exemple). C1 juge la formule là où on peut la
juger ; C3 n'est qu'un garde-fou de vraisemblance sur B, pas un juge. La
réponse à Daoudi le dira.
