# Phase 0 — D94 : le multiple du titre sort vide sans dire pourquoi

Mesuré au MCP le 2026-12-05 vers 10:30 UTC (`ticker_relative_valuation`, titres
détenus et suivis servis par la route). Rejouable :
`python -m scripts.measure_raison_cible_vide`.

| | |
|---|---|
| titres | 9 |
| cases (4 multiples) | 36 |
| cibles vides | 13 |
| vides sans aucune raison | 4 (`TTAN`, `NAVN`, `ARDX` P/E ; `MPWR` EV/EBITDA) |
| vides avec la seule raison des PAIRS | 9 |

`reason` parle de la médiane des pairs. Sur les 13 cases, aucune ne disait
pourquoi la valeur du TITRE manque : `current_multiples` calculait la raison puis
ne rendait que la valeur.

## Tranché

- `target_reason` par multiple, `null` quand la cible est servie ; `reason`
  inchangé, aucune valeur changée.
- Montant non publié ou non lu : `missing_inputs`. Fondamentaux ou chargement en
  échec : `issuer_data_unavailable`.
- Le bloc des pairs est caché sous `relative_valuation_peers` : c'est SA version
  qui passe à `v4`. La file nommait la clé `relative_valuation`, dont le contenu
  ne change pas.
