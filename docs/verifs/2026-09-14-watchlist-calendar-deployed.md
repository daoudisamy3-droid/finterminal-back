# Vérification prod — le panneau calendrier de la watchlist (PR #98)

**Date de la sonde** : 2026-09-14, 09:34:18Z.
**Commit vérifié** : `8f9145c` — *feat(watchlist): the earnings calendar panel,
where the two routes' disagreement is the flag (#98)*. Merge 09:26:07Z,
déploiement Railway `production` enregistré à 09:26:11Z, statut `success`.
**Sondes** : `curl` direct sur `https://finterminal-back-production.up.railway.app`,
avec la clé partagée. Uniquement des `GET` et le `tools/list` MCP. **Aucune
écriture**, ni en base ni dans le cache Redis. Réponses complètes écrites en
fichier, puis lues : aucune troncature entre la mesure et sa lecture.

**Verdict : le code est en ligne, la règle tient sur la watchlist réelle, et le
coût déployé ne change aucune décision.**

---

## 1. Le détecteur — pourquoi un 405 n'aurait rien prouvé

Piège de la PR #92 : `DELETE /api/v1/portfolio/watchlist/{symbol}` capte tout
segment sous `/watchlist/`. Avant le déploiement, `GET /watchlist/calendar`
tombait sur ce motif et sortait en **405**, et un `DELETE` mal routé en ferait
autant après. Le code HTTP ne départage pas les deux états.

Trois preuves qui, elles, départagent, et une seule suffirait :

| détecteur | avant #98 | mesuré |
|---|---|---|
| `openapi.json` : méthodes sur `/api/v1/portfolio/watchlist/calendar` | chemin absent | **`["get"]`** ✅ |
| `GET /watchlist/calendar` | 405 | **200**, corps `shape_version: "v1"`, `statuses: ["confirmed","estimated","single_source"]` ✅ |
| `tools/list` du serveur MCP | 45 outils | **46**, `watchlist_calendar` présent ✅ |

Le chemin `{symbol}` reste déclaré **en `delete` seul** dans l'OpenAPI servie :
le GET littéral `/calendar` est bien enregistré avant le motif, sans lui voler de
méthode.

## 2. `tools/list` côté serveur

`POST /mcp` (`initialize`, puis `notifications/initialized` → 202, puis
`tools/list`), `serverInfo: finterminal 1.12.4`, réponse JSON sans session.

- **46 outils publiés**, soit le compte du code : `grep -c "@server.tool()"` rend
  1 (`mcp_server.py`) + 24 (`mcp_tools_ticker.py`) + 21 (`mcp_tools_data.py`).
- Outils watchlist : `watchlist`, `watchlist_metrics`, **`watchlist_calendar`**.

La mesure porte sur le **serveur**. La liste mise en cache par un client déjà
connecté peut rester à 45 tant qu'il ne s'est pas reconnecté : ce n'est pas un
défaut de déploiement.

## 3. Le payload sur la watchlist réelle

`GET /api/v1/portfolio/watchlist/calendar` → **200**. `as_of: 2026-09-14`,
`count: 8`, `total: 8`, `max_symbols: 100`. Les six corps (1 premier appel + 5)
sont **identiques octet pour octet**.

| titre | `status` | dates servies (route) | `spread_days` | cause |
|---|---|---|---:|---|
| `RS` | **`confirmed`** | 2026-10-21 (calendar + surprises) | — | — |
| `TMDX` | **`estimated`** | 2026-10-27 (calendar) · 2026-10-29 (surprises) | 2 | — |
| `KEX` | **`estimated`** | 2026-10-27 (calendar) · 2026-10-29 (surprises) | 2 | — |
| `MPWR` | **`estimated`** | 2026-10-28 (calendar) · 2026-10-29 (surprises) | 1 | — |
| `ARDX` | **`estimated`** | 2026-10-28 (calendar) · 2026-10-29 (surprises) | 1 | — |
| `TTAN` | **`estimated`** | 2026-12-02 (calendar) · 2026-12-03 (surprises) | 1 | — |
| `AIXA.DE` | **`single_source`** | 2026-10-29 (surprises) | — | `other_route_does_not_cover_listing` |
| `6525.T` | **`single_source`** | 2026-11-09 (surprises) | — | `other_route_does_not_cover_listing` |

Sources par route : `earnings_calendar` = **finnhub** sur les six titres US ;
`earnings_surprises` = **yfinance** sur les huit. Sur `AIXA.DE` et `6525.T`,
`earnings_calendar` rend `source: "none"` avec `skipped_sources:
{"finnhub": "non_us_listing"}` : Finnhub est sauté avant appel, et le titre sort
en `single_source`, pas en échec.

Contrôles de contrat, sur les huit items :

- **aucun champ `date` ni `next_date` au premier niveau** d'un item : aucune date
  élue ;
- `estimated` sert **les deux dates**, chacune avec sa route, triées par date ;
- `status` non nul ⟺ `dates` non vide ⟺ `unavailable_reason` nul (aucun `null`
  sur ce panel).

Les quatre titres du jalon (`ARDX`, `KEX`, `MPWR`, `TMDX`) sont tous
`estimated`, à 1 ou 2 jours d'écart. Le rejeu contre les communiqués reste daté
**du 27 septembre au 14 octobre 2026**.

**Observation, sans diagnostic** : la PR annonce « FMP d'abord aux US » sur
`/earnings-surprises`, or les six titres US sont servis par **yfinance**. Le
payload ne dit pas si FMP a été essayé et a échoué ou s'il n'avait pas de date
future. Aucun impact sur le statut : aucun titre ne sort en
`same_underlying_source`, puisque les deux routes nomment deux fournisseurs
distincts.

## 4. Le coût de l'endpoint déployé

Même poste client que la PR (edge Railway `ams1`), appels séquentiels.

**Aller-retour de référence** : `GET /api/v1/health` ×5 → 0,119 à 0,144 s.

| appel | total |
|---|---:|
| 1er appel après déploiement | **2,12 s** |
| 2 | 0,50 s |
| 3 | 0,29 s |
| 4 | 0,24 s |
| 5 | 0,24 s |
| 6 | 0,28 s |

**Ce que vaut le « à froid ».** C'est le premier appel observé, et il n'est pas
démontrablement froid sur tout. Le namespace `earnings_dates_v2` de
`/earnings-surprises` n'existait pas avant 09:26Z : cette route était donc
froide, sauf consultation de fiche titre dans les 8 minutes. En revanche
`/earnings-calendar` garde sa clé et son TTL d'une heure, et l'extraction des
fixtures (avant 09:20Z) a pu en réchauffer une partie (`KEX`, `RS`, `TTAN`,
`AIXA.DE`, `6525.T`). Un second froid exigerait de purger Redis en production,
ce que la consigne exclut. L'échantillon compte **n = 1**.

**Comparaison aux chiffres de la PR**, obtenus par composition client des deux
routes (8 requêtes en vol) :

| | PR, composition client, 8 titres | **endpoint déployé, 8 titres** | écart |
|---|---:|---:|---:|
| à froid | 1,74 s / 1,81 s | **2,12 s** (n = 1) | +0,3 s |
| à chaud | 0,45 s / 0,46 s | **0,24 à 0,29 s** en régime (0,50 s au 2ᵉ appel) | −0,2 s |

- **À chaud, l'endpoint fait mieux**, et c'est l'effet attendu : la composition
  client payait un aller-retour par appel, 16 appels derrière 8 slots, là où
  l'endpoint n'en paie qu'un. 0,24 à 0,29 s moins ~0,13 s d'aller-retour laisse
  ~0,1 à 0,15 s de travail serveur sur 16 lectures de cache.
- **À froid, l'endpoint ne fait pas mieux.** C'est cohérent avec la
  structure : en parallèle, la composition ne payait déjà qu'environ **un**
  aller-retour pour son appel le plus lent, et le froid suit cet appel
  (`earnings_dates` yfinance), pas le transport. Les +0,3 s sur un seul
  échantillon ne sont pas attribuables. Même composition de panel (6 titres
  US, 2 hors US), mais d'autres émetteurs.

**Est-ce que l'écart change quelque chose ? Non.** Le froid mesuré laisse une
marge d'environ ×9 sous le timeout de 20 s du front. Le panneau reste à la
demande, jamais chargé avec le tableau. Aucune règle de statut ne dépend du
temps. Les chiffres du docstring de `watchlist_calendar` et de
`docs/watchlist-calendar.md` §4 restent exacts **pour ce qu'ils disent être** :
une composition client. La mesure déployée les complète sans les contredire.
