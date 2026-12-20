# D234 : les cumuls de 12, 16, 24, 28 et 36 semaines

Protocole écrit et commité **avant** la lecture de l'archive et de Yahoo (§1 à
§4) ; les résultats sont ajoutés après, sans toucher aux seuils.

    python -m scripts.measure_cumuls_semaines --extract   # relevé sur l'archive SEC
    python -m scripts.measure_cumuls_semaines --fetch     # gel Yahoo
    python -m scripts.measure_cumuls_semaines             # relit et juge

## 1. Le défaut

`xbrl_ttm` ne lit un cumul de 10-Q que s'il dure 80 à 100, 170 à 195 ou 260 à
285 jours. Les trimestres de `PEP` durent 12 semaines : ses cumuls de 24 et 36
semaines (168 et 252 jours) ne sont pas vus. Deux effets :

- la fenêtre s'arrête au premier trimestre, et sort refusée une fois trop vieille ;
- **avant** ce refus, elle est servie comme la dernière alors qu'un 10-Q plus
  récent est déposé. Un premier trimestre de 16 semaines (111 jours) n'est pas vu
  non plus : c'est alors l'exercice clos qui sort « dernier rapport déposé ».

## 2. La règle candidate

Dans `xbrl_ttm` seulement, un cumul de 10-Q strict qui commence au lendemain de
la clôture est lu dès qu'il dure de **80 à 285 jours**, sans trou entre les trois
fourchettes. Les cinq preuves de D228 ne changent pas (même balise, même dépôt,
même durée à 10 jours près, comparatif d'origine concordant, pas d'échelle de
mille). Les fourchettes de `xbrl_quarters`, donc les trimestres servis par
`ticker_fundamentals`, ne bougent pas.

## 3. Ce qu'on compte

Sur les 5 804 émetteurs du relevé de D228 (même archive, 2026-11-23) :

- ceux qui ont, depuis leur dernière clôture, au moins un cumul hors des trois
  fourchettes. Pour tous les autres, les deux règles lisent les mêmes lignes :
  la sortie est identique par construction ;
- pour ceux-là, les cinq postes avant et après.

Contre Yahoo : tous ceux d'entre eux cotés NYSE ou Nasdaq dont une case change,
pas un tirage. Comme à D228, une case n'est jugée que si l'exercice concorde déjà
(1 % ou 1 M$). Yahoo range ces clôtures à une fin de mois voisine : l'arrêté
retenu est le plus proche, à 20 jours au plus.

## 4. Critères, fixés avant la lecture

| critère | quoi | seuil |
|---|---|---|
| C1 | cases changées, comparables, concordantes avec Yahoo | ≥ 95 % |
| C2 | nombre de ces cases | ≥ 30 |
| C3 | `PEP`, résultat net douze mois : arrêté au 10-Q de septembre 2026, concordant | oui |
| C4 | cases servies avant et refusées après sans qu'un 10-Q plus récent l'explique | 0 |
| C5 | résultat net prouvé chez les émetteurs concernés, actif ≥ 1 Md$ | ≥ 80 % |

C1, C2, C3 et C4 tiennent : la règle est codée. C5 tombe seul : codée, la
couverture est écrite. C1, C3 ou C4 tombe : rien n'est codé. C2 tombe seul :
non tranché, rien n'est codé.
