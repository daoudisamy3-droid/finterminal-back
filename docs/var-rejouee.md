# La VaR 95 % rejouée — la méthode servie, pas la VaR annoncée

Fichier : `app/services/var_backtest.py`, bloc `value_at_risk.backtest` de
`/api/v1/portfolio/risk`. Mesures : `docs/phase0/var-backtest.md` (lot 17).

**Décision** : chaque séance, la VaR 95 % est recalculée sur les 189 précédentes
et comparée à la perte réalisée.

- C'est la méthode appliquée **aux poids actuels** sur l'historique, et le
  payload le dit : aucune VaR passée n'est gardée.
- Servie à partir de **250 jours testés**, sinon `null` avec sa raison : à 100
  jours le test ne voit presque rien.
- Kupiec, Christoffersen et le feu de Bâle sont recopiés d'arch 9 (le dépôt
  épingle arch 8), portage vérifié contre rugarch.
- Le feu de Bâle se lit à `p = 0,05`, sans valeur par défaut : celle d'arch
  (0,01) mettrait un modèle juste au rouge.
- La **puissance** est servie à côté : un test qui ne rejette pas écarte une
  erreur grossière, pas une erreur fine.
