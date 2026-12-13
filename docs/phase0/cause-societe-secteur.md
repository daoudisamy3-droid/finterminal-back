# D167 — la cause de la société face au secteur (2026-12-13)

Relevé au MCP, rejouable : `python -m scripts.measure_cause_societe_secteur`.

Neuf titres détenus ou suivis déposant en `us-gaap` (`RIO` est en IFRS : bloc
secteur `not_applicable` ; `AIXA` ne dépose pas à la SEC).

- Taux de distribution et couverture du dividende : **7 vides sur 9**, tous
  `missing_inputs` (`dividends_paid` non lu). `EOG` et `MPWR` sont calculés.
- Variation du nombre d'actions : 9 calculées sur 9.
- Aucun cas de perte ni de dividende nul dans ce relevé : ces deux branches ne
  sont couvertes que par les tests.

`RS` verse un dividende et il n'est pas lu (`#477`, `#484`) : la cause servie
est « poste non publié ou non lu », jamais « pas de dividende ».

**Décidé** : quand le secteur compte vingt sociétés et que la société est vide,
`reason` porte la `reason` du bloc de l'exercice, sinon son `status`. Sous vingt,
la raison du secteur reste. L'écran n'a pas encore de libellé pour
`missing_inputs` (F127).
