# La fiche fiscale et les plus-values — ce qui est cité, ce qui ne l'est pas

Fichiers : `app/services/tax_sheet.py`, `app/services/capital_gains.py`. Les
documents officiels sont dans `docs/sources/`.

**Règle commune** : on **cite**, on ne choisit pas (ni option au barème, ni
dispense) et **aucun impôt dû n'est calculé** : il manque le revenu du foyer.
Chaque ligne porte sa source ; ce qu'aucune source ne tranche est « à vérifier ».

**Fiche et échéancier** (`docs/phase0/fiche-fiscale.md`) : taux et échéances
datés de leur lecture ; « rien n'a été retenu en France » n'est conclu que si le
net reçu dépasse 1 − 18,6 % du brut.

**Plus-values, cadre 510 de la 2074** (`docs/phase0/plus-values-2074.md`) :

- la série est l'ISIN ; change au fixing BCE ; calcul en décimal exact ;
- ce n'est **pas** le gain réalisé affiché par le portefeuille, et la réponse le
  dit : l'écart peut aller jusqu'au signe ;
- une ligne incalculable porte `null` et sa raison ;
- à vérifier : date de règlement non saisie, source du change, calcul
  éventuellement déjà fait par le courtier.
