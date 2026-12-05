# D90, Phase 0 — un payload de risque rangé sous une séance que la source n'a pas close

Script : `python -m scripts.measure_risque_cloture` (hors réseau, sur le gel) ;
`--fetch` refige les séries Yahoo du portefeuille dans `risque-cloture.json`.
Mesuré le 2026-12-05 entre 01:47 et 02:10 UTC, nuit de vendredi à samedi.

## Le symptôme, au MCP

- 01:47 UTC, `portfolio_risk` : `as_of` 2026-12-04, `RIO`, `AIXA`, `AIXA.DE`,
  `EOG`, `TMDX` en `priced_at` 2026-12-03, `TTAN` au 04 (77,08 $).
- ~02:05 UTC, même payload (`computed_at` 01:47:18 : c'est l'entrée du cache).
  `ticker_ohlcv("RIO")` et `("TTAN")` servent la ligne du 04 avec `Close` `null`
  et un volume ; la clôture de `TTAN` du 03 y vaut 71,32 $.

## M1 — les payloads rangés sous une séance, et leur durée

| payload | clé de durée | secondes |
|---|---|---|
| `portfolio_risk` | `risk` | 604 800 |
| stress historique du portefeuille | `portfolio_stress` | 604 800 |
| volatilité d'un titre | `risk` | 604 800 |
| cônes de volatilité | `risk` | 604 800 |
| mesures de risque d'un titre | `risk_metrics` | 604 800 |
| valorisation relative | `relative_valuation` | 86 400 |
| valorisation | `valuation` | 900 |
| série Yahoo `1d` ouverte (D54-1, la référence) | `ohlcv_daily_open` | 600 |

Les cinq premiers sont atteints de la même façon : le payload est calculé sur
des séries que D54-1 garde dix minutes quand leur dernière ligne n'a pas de
clôture, puis rangé pour 7 jours sous la clé de la séance. La valorisation
(15 min) ne l'est pas. La valorisation relative (24 h) n'a pas été lue ici.

## M2 — combien de temps vit la clé d'une séance

Un pas par heure sur 14 jours : **15 clés distinctes, 24 h de vie au plus**, et
5 clés datées d'un samedi ou d'un dimanche. `last_closed_session_date` est une
horloge : la clé tourne chaque jour civil à 16:00 New York, week-end compris.
La file disait « la clé ne tourne que lundi à 16:00 » : **faux**, le retard
servi dure au plus 24 h. Le défaut reste : 24 h sur une clôture que la source
n'a pas, ou sur un chiffre qu'elle ne sert plus.

## M3 — le calendrier

- XNYS et XNAS : **5 281 séances chacun** de 2006-12-05 à 2027-12-03, **écart
  0** (C1 tient). La source donne un fuseau, pas une place ; pour cette question
  l'ambiguïté New York est sans effet.
- Jours où New York cote et Francfort non, 2025-2026 : **9** (21/04, 01/05,
  24/12, 26/12, 31/12/2025 ; 06/04, 01/05, 24/12, 31/12/2026). Rejoués avec
  une ligne XETRA à jour la veille : **0** pris pour un retard (C3 tient).

## M4 — la règle, sur le gel de 01:55 UTC

Règle fixée avant lecture : une ligne est en retard s'il existe une séance
publiée `d` de sa place avec dernière clôture < `d` <= séance de la clé.

| cotation | dernière clôture | dernière ligne | clôture | en retard |
|---|---|---|---|---|
| RIO | 2026-12-03 | 2026-12-04 | `null` | oui |
| AIXA.DE | 2026-12-03 | 2026-12-04 | `null` | oui |
| EOG | 2026-12-03 | 2026-12-04 | `null` | oui |
| TMDX | 2026-12-03 | 2026-12-04 | `null` | oui |
| TTAN | 2026-12-03 | 2026-12-04 | `null` | oui |

**C2 est tombé dans sa première écriture**, une liste fixe (les quatre lignes
du payload de 01:47) : huit minutes après que le payload eut valorisé `TTAN`
au 04/12 à 77,08 $, Yahoo servait `TTAN` au 04/12 sans clôture. La règle
n'était pas en cause, la liste si. C2 se lit désormais « la règle nomme
exactement les lignes dont la dernière clôture précède la séance », et tient.
Ce que ce fait ajoute : une clôture servie par Yahoo peut **disparaître**, donc
un payload rangé 7 jours sur une ligne « à jour » n'est pas non plus à l'abri.
Ce cas-là (une ligne présente puis retirée) n'est pas fermé par D90-1.

**Non mesuré** : l'heure à laquelle Yahoo comble la clôture (toujours `null`
à 02:05 UTC, cinq heures après la cloche de New York).

Les fixtures du dépôt portent déjà le défaut : `closes_AIXA_DE.json` s'arrête
au 18/08/2026 et `closes_EOG.json` au 19/08 ; sous la clé du 19, la règle nomme
`AIXA` (`tests/test_risk_session_check.py`).

## M5 — le stress historique, au MCP (D90-2)

2026-12-05 à 02:26:58 UTC, `portfolio_historical_stress` (forme `v2`) : `as_of`
2026-12-04, `weights.per_line_sessions` rend `RIO`, `EOG`, `TMDX`, `TTAN` au 04
et `AIXA`, `AIXA.DE` au **03**, payload rangé 7 jours. La source a donc comblé
les quatre lignes de New York entre 02:05 (§M4) et 02:26, pas celle de
Francfort. D90-2 applique `session_check_block` aux dernières clôtures des
lignes (les épisodes, passés, n'en dépendent pas ; `^GSPC` n'est pas jugé),
avec `portfolio_stress` pour durée pleine. Forme `v3`.

## M6 — les trois payloads d'un titre, au MCP (D90-3)

2026-12-05 à 02:45 UTC, sur `AIXA.DE` : `ticker_volatility` (`v3`),
`ticker_volatility_cones` (`v1`) et `ticker_risk_metrics` (`v1`) servent tous
trois `as_of` **2026-12-03** (calculés à 02:45:42-43), quand `ticker_ohlcv` sert
la ligne du 04 avec `Close` `null` et un volume de 730 082. Chacun est rangé
7 jours sous la séance du 04. `EOG`, New York, est à jour au 04 à la même
minute.

La règle de D90-1 s'applique au titre, et à l'indice pour les mesures de
risque, avec une précaution : l'indice se juge à la dernière séance que SA
place a pu clore, jamais à celle de la clé (à 19:00 à Francfort, New York
cote encore). Formes : volatilité `v4`, cônes `v2`, mesures de risque `v2`.
Une place non tabulée (Tokyo, `6525.T`) n'est pas jugée : `lines_not_checked`,
`complete: null`, durée de 7 jours inchangée.

**Non fermé** : un indice dont la place clôt après celle du titre entre dans le
payload à sa veille et y reste jusqu'à la rotation de la clé, sans que ce soit
un retard de la source (comportement inchangé, `session_check` ne le compte
pas).

## Ce que la mesure tranche pour le code (D90-1)

1. Calendrier publié par fuseau, pour les deux places de `_MARKET_CLOSE_LOCAL`
   et elles seules ; une autre place est « non jugée », jamais « à jour ».
2. Une ligne en retard : payload gardé 600 s (`risk_open`, la valeur d'une
   série ouverte) et nommé dans `session_check.lines_behind`. Une séance
   complète garde ses 7 jours. Aucune clôture reportée ni inventée.
3. Les quatre autres payloads de M1 suivent dans des lignes à part (D90-2,
   D90-3) : un lot par PR.
