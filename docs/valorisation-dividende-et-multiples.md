# DDM, residual income et multiples justifiés (`/equity-valuation`)

Fichier : `app/services/equity_models.py` (logique pure) ; le fetch et le cache
vivent dans `app/services/valuation.py`. Mesures :
`docs/phase0/ddm-residual-income.md` (R36, `#342`) et
`docs/phase0/multiples-justifies.md` (R38, `#348`).

- **La croissance que le cours suppose se lit d'abord** (Gordon inversé). Un
  point de croissance déplace la valeur de Gordon d'un tiers en médiane : la
  valeur directe n'est jamais servie seule, toujours avec sa grille à 1, 2 et 3 %.
- **Le coût des fonds propres est servi aussi sur un bilan non classé** : le
  MEDAF ne lit pas le bilan, et les banques n'en avaient aucun.
- **Deux bases de dividende** (douze mois et dernier versement annualisé), la
  base nommée.
- **Aucune croissance par défaut pour un multiple justifié** : la croissance
  durable dépassait le coût des fonds propres sur les six distributeurs
  mesurés. Elle est servie comme un constat.
- Une valeur négative (résultat résiduel négatif) est servie avec son signe,
  jamais bornée.
- Un terme absent donne un `null` nommé. **Aucun chiffre n'est un prix à
  atteindre.**
