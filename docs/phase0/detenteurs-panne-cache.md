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

## D69, mesuré le 2026-11-28

Même script, avec une vraie erreur HTTP (`curl_cffi` 0.7.4,
`Response.raise_for_status`, version épinglée par `requirements.txt`) et une base
qui lève.

| panne simulée | gardé avant D69 | gardé après D69 |
|---|---|---|
| erreur HTTP 500 | rien | rien |
| base qui lève (ticker US) | composite, **604 800 s**, `no_breadth_row` | composite non gardée, `breadth_read_failed` |

La ligne « erreur HTTP 500 » du tableau D68 était **fausse** : la sonde attachait
une `response` factice à l'exception. La vraie n'en porte pas, donc le
`e.response.text` de `_fetch_and_parse` lève `AttributeError`, la jambe échoue et
D68 la couvre. Une garde de test rougira si une montée de version change cela.

Reste gardé 7 jours : une réponse 200 sans aucun détenteur (c'est une réponse).
Les entrées déjà écrites expirent d'elles-mêmes, pas de bump de clé. Hors US, un
échec de base ne change pas la réponse (`out_of_us_coverage`), elle est gardée.
