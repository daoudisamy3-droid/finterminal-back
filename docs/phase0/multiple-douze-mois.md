# D228 : le multiple « courant » est celui du dernier exercice clos

Protocole écrit et commité **avant** la lecture de l'archive et de Yahoo (§1 à
§4) ; les résultats sont ajoutés après, sans toucher aux seuils.

    python -m scripts.extract_douze_mois --archive mesures/companyfacts.zip   # relevé SEC
    python -m scripts.measure_douze_mois --fetch A                            # gel Yahoo
    python -m scripts.measure_douze_mois                                      # relit et juge

## 1. Le défaut

`ticker_valuation_bands` divise le cours du jour par les comptes du dernier
EXERCICE. `GOOGL` : P/E 25,8 au percentile 50, contre 14,5 sur douze mois et un
percentile de 0 (audit du 2026-12-19, B2 ; 40 titres sur 103 à plus de 25 %).

## 2. La règle candidate

Pour un poste de flux, sous la balise `T` qui porte le dernier exercice :

    douze mois = exercice + cumul de l'année en cours − même cumul un an plus tôt

Aucun quatrième trimestre n'est recalculé (R2-0, C3 : 89 % seulement). La
fenêtre n'est **prouvée** que si :

1. le cumul en cours est déposé en 10-Q strict sous `T`, commence au lendemain de
   la clôture (3 jours de tolérance) et dure trois, six ou neuf mois ;
2. il va jusqu'à la dernière fin de trimestre que l'émetteur a déposée, tous
   postes confondus ;
3. le cumul d'il y a un an est dans le MÊME dépôt, commence avec l'exercice et
   dure autant (10 jours de tolérance) ;
4. ce comparatif égale (1 %) celui du 10-Q d'origine quand celui-ci existe :
   sinon les comptes ont été retraités et l'exercice est peut-être sur
   l'ancienne base ;
5. aucun des deux cumuls n'est à une échelle de mille de l'autre.

Sans 10-Q depuis la clôture, les douze mois SONT l'exercice. Tout le reste sort
`null` avec sa raison ; l'exercice reste servi, sous son nom.

## 3. Ce qu'on compte

- Toute l'archive (exercice clos depuis 2025) : fenêtres prouvées et refus par
  raison, pour les cinq postes `net_income`, `operating_cash_flow`, `capex`,
  `operating_income`, `depreciation_amortization`.
- Contre Yahoo (`ttm_income_stmt`, `ttm_cashflow`), seulement quand l'arrêté est
  le même jour ET que l'exercice concorde déjà à 1 % : on juge la fenêtre, pas
  une différence de définition. Écart toléré : 1 % ou 1 M$.
- Panels : émetteurs cotés NYSE ou Nasdaq, actif d'au moins un milliard, rangés
  par empreinte SHA-256 du symbole. **A** = les 60 premiers, pour régler.
  **B** = les 60 suivants, lus une seule fois, pour juger.

## 4. Critères, fixés avant la lecture (jugés sur B)

| critère | quoi | seuil |
|---|---|---|
| C1 | cellules comparables concordantes avec Yahoo | ≥ 95 % |
| C2 | nombre de cellules comparables | ≥ 100 |
| C3 | résultat net : fenêtres prouvées sur toute l'archive, actif ≥ 1 Md$ | ≥ 80 % |
| C4 | témoin `GOOGL`, résultat net douze mois | 235 694 M$ à 1 % |

C1, C2 et C4 tiennent : la règle est codée. C3 tombe seul : codée aussi, la
couverture est écrite. C1 ou C4 tombe : rien n'est codé.
