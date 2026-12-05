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

## Résultat (2026-12-05, `croissance-base-perte.json`) : passe

11 titres, 38 périodes à pourcentage publié.

| critère | lu |
|---|---|
| C1 base lue | 38/38 = 100 % |
| C2 base cohérente avec le publié | 37/38 = 97,4 % |
| C3 requêtes ajoutées | 0 |

Base négative ou nulle : **6 périodes sur 38**, sur trois titres.

| titre, période | `yearAgoEps` | `avg` | `stockTrend` publié |
|---|---|---|---|
| `NAVN` `0y` | −0,0034 | 0,26221 | 78,1206 |
| `ARDX` `+1y` | −0,21319 | 0,18944 | 1,8886 |
| `ARDX` `0y` | −0,26 | −0,21319 | 0,18 |
| `ARDX` `+1q` | −0,15 | −0,045 | 0,70 |
| `ARDX` `0q` | 0,0 | 0,01082 | 0,0 |
| `AIXA.DE` `+1q` | −0,19 | 0,3234 | 2,7021 |

Le seul écart de C2 est `ARDX` `0q` : sur une base nulle la source publie `0,0`,
qui n'est pas une croissance. Le drapeau le couvre.

**Relevé ajouté après la lecture, sans seuil** : le tableau d'`earnings_estimate`
n'a pas de colonne de devise ; le brut déjà en mémoire porte
`earningsEstimate.earningsCurrency` par période (`EUR` sur `AIXA.DE`, `USD` sur
`NAVN`, `JPY` sur `6525.T`, absent sur `RIO` `0q` et `+1q`). Servi tel quel,
`null` quand absent.

**Décision.** `stock_trend` reste la valeur publiée. À côté : `stock_base_eps`,
`stock_estimate_eps`, `eps_currency`, `base_not_positive`, et
`base_unavailable_reason` quand la base n'est pas servie.
