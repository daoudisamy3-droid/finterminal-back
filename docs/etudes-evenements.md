# Études d'événements par titre (R82-1)

`app/services/event_study.py` (pur), servi par
`GET /api/v1/ticker/{symbol}/event-study?type=earnings|dividends|fed|filings` et
l'outil MCP `ticker_event_study`. Méthode et mesures :
`docs/phase0/etudes-evenements.md`.

## Ce qui est repris tel quel

120 séances d'estimation finissant à -11, modèle de marché, résultats passés
exclus et comptés, fenêtre (-1, +1), moyenne à partir de quatre événements. Les
tests rejouent le gel de la Phase 0 : mêmes cumuls que la sonde sur les douze
titres et les quatre types.

## Ce que le code a dû décider

- **L'indice est celui du marché de cotation**, sans le mapping du portefeuille
  que `/risk-metrics` consulte d'abord : il range RIO, coté à New York, sous le
  FTSE, dont la séance finit au milieu de celle qu'on étudie. Les deux routes
  peuvent donc nommer deux indices différents pour RIO et NVDA.
- **Heure de clôture : New York et Francfort seulement**, les deux places du
  panel. Ailleurs, un événement daté à l'heure sort dans `not_measured`
  (`close_hour_not_measured`) ; un détachement, daté au jour, reste mesurable.
  Francfort vaut 17 h 30 ici, et non les 18 h de `risk.py`, qui sont une marge
  pour lire une barre finie.
- **Dix ans de cours**, la lecture que `/risk-metrics` fait déjà (la Phase 0 en
  avait douze).
- **L'ampleur est servie avec son point de comparaison** (`ordinary`) : elle est
  toujours positive, donc un jour de Fed ressemblerait à un effet. EOG : 3,22 %
  autour de la Fed, 2,88 % un jour ordinaire.
- **Plusieurs dépôts d'une même séance sont un seul événement.**
- **Aucune date de résultats dans la série n'est pas « aucun résultat »** (RIO :
  onze dates chez Yahoo, toutes avant 2017) : `confounded_with_earnings` et
  `ordinary` sortent `null`, avec la raison.
- **Pas de cache propre** : toutes les lectures en ont déjà un.

## Lu sur les vraies sources, le 2026-12-13 depuis le poste

Sept titres et quatre types, 0,5 à 1,7 s, 60 Ko au plus lourd (MARA, 110 séances
de dépôts). Résultats, cumul moyen et ampleur : TMDX +4,37 % ± 3,85 et 16,59 %
(ordinaire 4,51 %) ; EOG -0,62 % ± 0,69 et 3,34 % (2,88 %) ; AIXA.DE +1,54 % ±
1,93 et 9,64 % (3,57 %).

## Limites

- L'index SEC ne rend que les dépôts récents : JPM n'a que sept événements. Le
  début de la liste est dans `sources.events_from`.
- L'erreur-type suppose des événements indépendants ; `overlapping_windows`
  compte ceux qui ne le sont pas.
- Les jours de clôture avancée (13 h à New York) suivent la règle de 16 h.
- Une moyenne au-delà de deux erreurs-types n'est pas une preuve : quatre types
  sur plusieurs titres font beaucoup d'essais, et certains passent par hasard.
