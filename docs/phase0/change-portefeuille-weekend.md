# D119 — Portefeuille : le change lu marché fermé

Mesuré le **dimanche 2026-12-06 de 19:36 à 20:07 UTC** (avant la réouverture de
22:00 UTC), depuis le pilote local. Rejouable :

    python -m scripts.measure_change_portefeuille_weekend --fetch   # relit Yahoo et la BCE, fige le JSON
    python -m scripts.measure_change_portefeuille_weekend           # relit le gel

Gel : `docs/phase0/change-portefeuille-weekend.json`. Les critères sont dans
l'en-tête du script, commités et poussés (`7078a4e4`) avant la première lecture ;
aucun amendement. T' = dernière barre d'une heure commencée le vendredi avant
17:00 à New York (`last_bar_before_weekly_close`).

## Ce qui est mesuré

| critère | résultat | verdict |
|---|---|---|
| F champs `exchangeTimezoneName` et `quoteType: CURRENCY` dans `.info` | 14 / 14 paires | passe |
| P `EURUSD=X`, quatre passages à dix minutes, écart à T' (1,0830716) | −0,0758 %, puis −0,0649 % trois fois ; médiane **0,0649 %** | passe (≥ 0,02 %) |
| T T' lisible, à moins de 2 % du fixing BCE | 14 / 14 lisibles ; 12 comparées, écart maximal 0,275 % (USD) ; TWD et SAR sans fixing | passe |
| C treize autres paires `EUR<C>=X` à ≥ 0,02 % de T' | **11 / 13**, jusqu'à −0,161 % (SEK) ; CNY et DKK sous le seuil | passe |

**Limite de P** : trois cotations distinctes seulement (19:36, 19:46 et 19:48 UTC),
et deux cours distincts, un seul week-end. Avec les deux lectures déjà connues, non
comptées (−0,0108 % le vendredi à 22:29, −0,108 % le dimanche à 19:12), l'écart
varie d'une heure à l'autre alors que les actions, elles, ne bougent plus.

## Règle appliquée

- `FXService._fetch_quote`, lu par `get_eurusd_snapshot` (portefeuille, saisie) et
  `get_eur_cross_quote` (équivalent en euro) : une cotation publiée marché fermé
  (`weekend_quote_day`) cède la place à T', et son heure aussi (début de la barre,
  comme `markets_forex`) ;
- T' illisible : la cotation de week-end reste servie, avec sa vraie heure ;
- marché ouvert : rien ne change, aucune requête de plus.

## Trouvé en vérifiant le résultat, pas par les critères

`get_eurusd_daily_series` (courbe et performance du portefeuille) lisait une
**barre quotidienne datée du dimanche** : une sur 5 972 (`period=max`), celle du
jour, que Yahoo pose marché fermé. La fin du vendredi étant l'ouverture de la barre
suivante, le vendredi 04/12 valait **1,0816657** au lieu de T' 1,0830716
(−0,130 %), et le dimanche comptait comme une séance de change. Les barres de
week-end sont maintenant écartées ; le vendredi prend le relevé, donc T'.
Aucune barre de week-end plus ancienne : le passé de la série ne bouge pas.

## Vérifié en direct par le service après le code (dimanche vers 20:20 UTC, sans cache)

Relevé 1,0830716 au 04/12 à 21:00 UTC, le cours que sert `markets_forex` ; GBP, SEK,
KRW et SAR à T' ; série : 04/12 à 1,0830716, aucune ligne du week-end.

## Ce que ça ne fait pas

- la réouverture du dimanche (22:00 à 00:00 UTC) : la cotation y est servie comme
  en semaine, et date encore le vendredi de la série, comme avant ;
- `get_eurusd_rate_current`, repli sans heure quand `.info` échoue, est inchangé ;
- `portfolio_risk` prend le fixing BCE : non concerné.
