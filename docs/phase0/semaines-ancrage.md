# D128 — La semaine en cours quand Yahoo n'ouvre pas ses semaines le lundi

Mesuré le **lundi 2026-12-07 à 08:18 UTC**, depuis le pilote local, sur le panel du
passage 2 de D127-0 : 140 séries lues, 2 illisibles (`ACALW.PA`, `ACALV.PA`). Rejouable :

    python -m scripts.measure_semaines_ancrage --fetch   # relit Yahoo, fige
    python -m scripts.measure_semaines_ancrage           # relit le gel

Gel : `semaines-ancrage.json`. Critères dans l'en-tête du script, poussés avant la lecture
(`4d923f0c`).

## Ce qui est mesuré, en `1wk` sur `max`

| critère | résultat | verdict |
|---|---|---|
| A1 séries hors lundi | **6 sur 140** | informatif |
| A2 ancrage constant dans la série | **6 / 6** | passe |
| A3 bougie close = séances de [date, date + 6], à 0,01 % | **205 / 205** | passe (95 %) |
| A3 en regard, séances de la semaine ISO | **0 / 205** | distingue bien |
| A4 séries du lundi : date + 6 = dimanche ISO | **134 / 134** | passe |

| série | première bougie | jour | dernière bougie |
|---|---|---|---|
| `^GSPC` | 1928-01-01 | dimanche | 2026-11-29 |
| `^DJI` | 1992-01-01 | mercredi | 2026-12-02 |
| `^NZ50` | 2003-01-01 | mercredi | 2026-12-02 |
| `AMZN.MX` | 2008-01-01 | mardi | 2026-12-01 |
| `AMZN.NE`, `NFLX.NE` | 2026-12-04 | vendredi | la même, seule bougie servie |

Sans `^GSPC` et `^DJI`, connus avant les critères, A3 fait 102 / 102 (`^NZ50`, `AMZN.MX`).

## Le défaut, vu ce jour-là

La bougie du 2026-12-02 de `^DJI` et de `^NZ50` court jusqu'au mardi 08/12. Yahoo y
ajoutait déjà la séance néo-zélandaise du 07/12. L'ancienne règle la finissait au dimanche
ISO, le 06/12, et la disait close. `bucket` annonçait « ouverte le lundi ».

## Règle appliquée

- une bougie `1wk` couvre sa date et les six jours suivants, aux deux bords ;
- hors lundi, `partial_candles.bucket` nomme le jour d'ouverture lu sur la dernière bougie ;
- lundi et `1mo` : rien ne change. Bloc calculé à chaque requête, aucun cache à changer.

Par la vraie route, à la même heure : `^DJI`, `^NZ50` et `AMZN.MX` nomment leur semaine en
cours ; `^GSPC` (semaine du 29/11 close), `^IXIC` et `^DJI` sur `1y` ne nomment rien ;
`RIO.L` garde sa semaine du 07 au 13/12. `^NZ50` sur `25y` est ancré le mercredi lui aussi :
`max` n'est pas la seule fenêtre touchée.

## Limites

- `AMZN.NE` et `NFLX.NE` n'ont qu'une bougie : leur « vendredi » est la date servie, pas un
  ancrage prouvé. La bougie est nommée en cours par excès, jusqu'à six jours après ;
- `^GSPC` n'a pas été lu pendant une séance de New York du lundi : sa semaine du 06/12
  arrivait vide de Yahoo et yfinance la retire ;
- les corrections de prix (D121, D123, D127) ne s'appliquent toujours pas hors lundi :
  `AMZN.MX` sort avec un plus bas `null`, nommé `unavailable` (ligne D129).
