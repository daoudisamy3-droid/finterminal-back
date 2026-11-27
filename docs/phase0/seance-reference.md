# D50 — la « séance de référence » de la valorisation

**Constat (2026-11-27 16:33 UTC, MCP).** `ticker_equity_valuation("EOG")` et
`ticker_cost_of_capital("TMDX")` servaient `as_of_session: "2026-11-26"`
(Thanksgiving, aucune séance), à côté d'un cours du 27/11.

**Cause.** `valuation.current_session` rendait `risk.last_closed_session_date`,
une fonction d'horloge : ni férié, ni week-end, ni demi-séance.

**Mesure** (`python -m scripts.measure_seance_reference 2026`, hors réseau,
chaque jour à 17:00 New York) :

- 114 jours sur 365 rendaient une date sans séance : 104 de week-end, 10 fériés
  (01/01, 19/01, 16/02, 03/04, 25/05, 19/06, 03/07, 07/09, 26/11, 25/12) ;
- l'horloge et le calendrier XNYS ne diffèrent que sur ces 114 jours.

**Tranché.** `current_session` rend la dernière séance XNYS close
(`exchange_calendars`, déjà dépendance), demi-séances comprises (13:00). Hors des
bornes du calendrier : l'horloge, journalisée. `last_closed_session_date` ne
change pas : ses autres appelants s'en servent de borne de coupe ou de clé, pas
d'une date affichée. Les trois routes (`cost-of-capital`, `dcf`,
`equity-valuation`) passent par cette fonction.
