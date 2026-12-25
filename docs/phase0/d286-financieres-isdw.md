# D286 — les 0,22 % de services financiers d'ISDW.L

Mesure du 2026-12-25 22:42 UTC, rejouable : `docs/phase0/measure_d286_financials.py`.

| relevé | `financial_services` | `communication_services` |
|---|---:|---:|
| octobre (fixture du test) | 0,0 | 0,0022 |
| 2026-12-25 | **0,0022** | 0,0009 |

- Les dix premières lignes (36 % du fonds, plus petite : CVX 1,59 %) sont toutes
  classées par Yahoo en technologie, énergie, santé, consommation. **Aucune n'est
  financière** : les 0,22 % sont dans les 64 % non servis. La recoupe par les
  lignes ne peut donc pas trancher entre « classement grossier » et « vrai
  changement de composition ».
- Le fonds n'a que deux relevés lisibles (octobre, aujourd'hui) : pas de série
  sur plusieurs séances, rien à mesurer de plus tant que la source ne sert pas
  l'historique.
- Ce que la mesure tranche quand même : un zéro de Yahoo n'était **pas** la
  signature du filtre AAOIFI (qui s'applique à des ratios de bilan, pas à un
  secteur Yahoo). L'affirmation est retirée de la mise en garde servie et du
  test ; la clé reste servie, un zéro servi n'étant pas un trou.
- Reste ouvert, et c'est le prix : la nature des 0,22 % (société diversifiée
  rangée en financières, ou changement réel) n'est pas établie.
