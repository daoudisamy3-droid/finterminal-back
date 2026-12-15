# D202 : un salaire médian servi qui est le total d'un dirigeant

Constat et critères écrits le 2026-12-15, **avant** la retouche et avant de lire
les gels. Rejouer : `python -m scripts.measure_mediane_dirigeant` (aucune lecture
réseau).

## Constat (MCP, 2026-12-15)

`ticker_governance("TIPT")` : `pay_ratio.median_employee_compensation` **8 215 284**,
`ratio` `null` (`coverage.pay_ratio: false`). Le même payload sert, dans
`executive_compensation`, **8 215 284** comme total 2025 de Michael G. Barnes. Une
médiane de salariés ne peut pas être, au dollar près, la paie d'un dirigeant
nommé : la lecture a pris un total du tableau. Sans ratio publié, la garde de D173
(ratio contre total sur médiane) ne joue pas.

## Règle candidate

La médiane sort à `null` avec `median_unavailable_reason: "executive_total"` quand
elle égale, **à moins d'un dollar**, le total d'un dirigeant servi (n'importe quel
exercice du tableau des rémunérations) ou un total balisé `ecd:PeoTotalCompAmt`.
Aucun chiffre n'est réattribué.

## Critères

- **C1** : sur les médianes des gels de D171 et de D173, compter celles égales à un
  total de dirigeant. Chacune est relue contre sa grille.
- **C2** : aucune médiane juste retirée. Une médiane est juste si son passage figé
  la publie ; une seule médiane juste retirée refuse la règle.
- **C3** : les médianes à 1 % d'un total sans lui être égales sont listées et
  gardées (hors de portée).
- **Limite assumée** : les gels ne portent des médianes que sur une centaine de
  titres ; `TIPT` n'en fait pas partie, il se vérifie au MCP après déploiement.

## Résultats (`scripts/measure_mediane_dirigeant.py`, gels rejoués)

- 44 médianes lues (gels de D171 et de D173), 38 avec une grille de dirigeants.
- **C1** : aucune médiane égale à un total. **C2** passe sans objet : la règle ne
  retire rien à tort. **C3** : aucune médiane à 1 % d'un total sans l'égaler.
- Les gels ne contiennent donc pas le cas : la règle est jugée sur `TIPT`, lu au MCP
  le 2026-12-15 (médiane 8 215 284 = total 2025 de Michael G. Barnes, ratio `null`),
  et par deux tests (égalité exacte retirée ; 8 215 000 gardée).
- **Limite** : l'égalité exacte n'attrape pas une médiane tirée d'une autre colonne
  que le total. Un salaire médian d'un salarié peut en théorie égaler un total par
  hasard, à une probabilité négligeable sur sept chiffres.
- À relire au MCP après déploiement : `ticker_governance("TIPT")` doit servir
  `median_employee_compensation: null`, `median_unavailable_reason: "executive_total"`.
