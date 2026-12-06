# D120 — La variation du jour quand la veille de Yahoo est le cours lui-même

Mesuré le **dimanche 2026-12-06 à 21:16 UTC**, depuis le pilote local, sur les
32 symboles des trois instantanés de Marchés et `^NZ50`. Rejouable :

    python -m scripts.measure_variation_dimanche --fetch   # relit Yahoo, fige le JSON
    python -m scripts.measure_variation_dimanche           # relit le gel

Gel : `docs/phase0/variation-dimanche.json`. Critères dans l'en-tête du script,
poussés (`cb389c53`) avant la lecture ; aucun amendement. Connu avant de les
écrire, par le gel de D118 : le défaut sur les neuf matières premières, et
l'accord du pourcentage sur quatre d'entre elles.

## Ce qui est mesuré

| critère | résultat | verdict |
|---|---|---|
| C1 `previousClose` égal au cours, pourcentage non nul | **9 / 9** matières premières | défaut présent |
| C2 veille déduite de `regularMarketChangePercent` à 0,02 % de la ligne précédente du contrat coté | **9 / 9** | passe |
| C3 même pourcentage que cours / `previousClose` quand la veille est distincte (0,01 point) | **16 / 16** (13 indices, 2 paires, `^NZ50`) | passe |

| symbole | servi | pourcentage de Yahoo | ligne du 03/12 du contrat → cours |
|---|---|---|---|
| `GC=F` | 0 % | +0,329 % | 3 770,90 → 3 783,30 |
| `SI=F` | 0 % | −0,561 % | 46,383 → 46,123 |
| `CL=F` | 0 % | −1,434 % | 84,36 → 83,15 |
| `BZ=F` | 0 % | −1,410 % | 92,94 → 91,63 |
| `NG=F` | 0 % | −2,050 % | 3,659 → 3,584 |
| `HG=F` | 0 % | −0,7023 % | 5,6955 → 5,6555 |
| `ZW=F` | 0 % | −0,848 % | 589,50 → 584,50 |
| `ZC=F` | 0 % | −1,022 % | 465,00 → 460,25 |
| `PL=F` | 0 % | −0,273 % | 1 353,30 → 1 349,60 |

Aucun indice, aucune paire de change n'est confondu. `.info` ne répare rien : sa
`regularMarketPreviousClose` est confondue elle aussi sur les neuf.

## Règle appliquée

- veille égale au cours à 1e-6 près : `percent_change` est le pourcentage de
  Yahoo, `previous_close` et `change` s'en déduisent, `change_basis` vaut
  `yahoo_change_percent` ;
- pourcentage nul : 0 reste servi, c'est une mesure ;
- pourcentage absent : `null`, `previous_close_unavailable` ;
- veille distincte du cours : rien ne change, `change_basis: "previous_close"`.

Aucune requête de plus. La ligne précédente du contrat n'est pas la base servie :
un jour férié sans ligne la fausse (D59). Caches : `markets` `v8`,
`portfolio/macro-context` `v6`.

Vérifié par le vrai service, sans cache, à 21:18 UTC : les neuf matières
premières rendent la colonne de Yahoo ; les indices et les paires gardent leur
veille.

## Limites

- **aucune lecture en séance** : le marché rouvrait à 23:00 UTC, et `^NZ50`,
  prévu comme témoin ouvert, portait encore sa cotation du vendredi. La règle
  n'agit que si la veille égale le cours ; en séance, elle suppose donc que le
  pourcentage vaut alors 0, ce qui n'a pas été observé ;
- le pourcentage est arrondi par Yahoo à trois ou quatre décimales : la veille
  déduite est juste à 0,0005 % près (or : 3 770,894 pour 3 770,90) ;
- l'heure exacte où la veille bascule n'est pas connue : entre 19:30 et 20:33
  UTC ce dimanche pour le blé. La règle n'en dépend pas ;
- un seul dimanche mesuré. `ticker_quote` et le repli TwelveData ne sont pas visés.
