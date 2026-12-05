# D100 — la base de la croissance attendue du BPA

## Protocole, écrit avant la lecture

**Déjà vu au MCP le 2026-12-05** (donc pas une preuve neuve) : `NAVN` `0y`
`stock_trend` 78,1206 sur `yearAgoEps` −0,0034 ; `ARDX` `+1y` 1,8886 sur
−0,21319 ; les deux se recalculent en `(avg − base) / |base|`.

**Question.** La base de chaque période (`yearAgoEps` d'`earnings_estimate`)
est-elle lisible dans le même relevé que `growth_estimates`, et est-elle bien la
base du pourcentage publié ?

**Panel**, par règle : positions ouvertes et titres suivis, relevés au MCP le
2026-12-05 (`portfolio_summary`, `watchlist`), symbole de cotation, sans doublon.

**Lecture.** Un seul objet `yf.Ticker` par titre : `growth_estimates`, puis
`earnings_estimate`. Les requêtes HTTP parties pendant la seconde lecture sont
comptées.

| critère | seuil |
|---|---|
| C1 — périodes `0q`, `+1q`, `0y`, `+1y` à `stock_trend` servi dont `yearAgoEps` est lu | 90 % |
| C2 — parmi elles, `(avg − base) / \|base\|` à moins de 0,02 × max(1, \|publié\|) du publié | 90 % |
| C3 — requêtes ajoutées par la lecture d'`earnings_estimate` | 0 |

Passe : la route sert la base à côté du pourcentage. Refus de C2 : la base n'est
pas celle du pourcentage, on ne sert rien. Décompte sans seuil : périodes à base
négative ou nulle. `LTG` n'a pas de ligne dans `earnings_estimate` : hors C1.

Aucun seuil sur une base « petite », aucun recalcul servi.

    python -m scripts.measure_croissance_base --fetch   # lit Yahoo et fige
    python -m scripts.measure_croissance_base           # rejuge le gel
