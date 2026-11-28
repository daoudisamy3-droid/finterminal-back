# Phase 0 — ce que le cache des détenteurs garde quand Yahoo tombe (D68)

Mesuré le 2026-11-28, hors réseau : `python -m scripts.measure_holders_panne_cache`
(vraie `get_holders`, vrai `YFinanceService`, cache en mémoire, `yfinance` 0.2.66).

| panne simulée | servi | gardé avant D68 | gardé après D68 |
|---|---|---|---|
| erreur qui remonte (délai dépassé) | listes vides | composite, **604 800 s** | rien |
| erreur HTTP 500 | listes vides | composite et les deux jambes, 604 800 s | **inchangé** |

## Ce que ça a tranché

Une jambe qui lève : le payload est servi et n'est pas gardé. Une réponse vide
sans exception reste gardée 7 jours. Prix : tant qu'une jambe lève, chaque appel
la relit chez Yahoo ; les jambes qui ont répondu ont leur propre cache.

## Non traité (D69)

- `yfinance` avale lui-même les erreurs HTTP (`scrapers/holders.py`,
  `_fetch_and_parse`) et rend des tableaux vides : aucune exception, donc rien à
  distinguer d'ici sans changer la lecture.
- `_fetch_breadth` avale aussi une erreur de base, et le payload
  `no_breadth_row` est alors gardé 7 jours. Lu dans le code, non mesuré.

En production, le même jour : `ticker_holders` sur EOG, TTAN, TMDX et AIXA.DE
sert des détenteurs. Aucune entrée vide observée, pas de changement de clé.
