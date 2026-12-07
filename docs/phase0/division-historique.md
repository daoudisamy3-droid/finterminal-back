# Phase 0 — D134 : l'historique amputé par une division d'actions

Lectures du lundi 2026-12-07. Trois sondes, critères écrits dans leur en-tête et
commités avant chaque lecture :

| sonde | gel | ce qu'elle lit |
|---|---|---|
| `measure_division_du_jour` | `division-du-jour.json`, `division-du-jour-formes.json` | 15 titres, quatre passages de 14:31 à 14:40 UTC |
| `measure_division_historique` | `division-historique.json` | 208 titres, divisions du 23/11 au 16/12 et 19 témoins |
| `measure_division_refus` | `division-refus.json` | le code livré, sur les amputés et un panel neuf |

## Ce qui arrive

La veille et le jour d'une division, Yahoo rend une à sept lignes quotidiennes
ou hebdomadaires, en 200, quelle que soit la profondeur demandée. Le mensuel et
l'horaire restent entiers.

## Durée (D1)

Vérité retenue, qui ne regarde pas la division : au moins 20 jours de plus dans
les barres d'une heure que dans les clôtures quotidiennes, sur trois mois.

| division datée | amputés | entiers | non jugés |
|---|---|---|---|
| du 23/11 au 03/12 (J−14 à J−4) | 1 (`RLYB`) | 98 | 15 |
| vendredi 04/12 (séance précédente) | 0 | 10 | 1 |
| lundi 07/12 (le jour) | 11 | 4 | 3 |
| mardi 08/12 (le lendemain) | 2 | 6 | 0 |
| du 09/12 au 16/12 | 0 | 37 | 1 |

Deux séances donc, la veille et le jour, et l'historique est revenu à la
suivante. C'est une lecture de plusieurs titres au même instant, pas le suivi
d'un même titre. Tous les amputés sont des titres américains ; les lignes hors
des États-Unis des 07 et 08/12 sont entières quand elles sont jugées. Le retour
se compte donc sur les seuls américains : entiers **4 sur 4** jugés pour le
04/12, 5 sur 5 pour le 03/12, 6 sur 6 pour le 02/12. La veille ne repose que sur
2 titres (`APRE`, `RC`), amputés tous les deux. `RLYB` n'a
plus de cours quotidien depuis le 20/11 et reste amputé.

## Reconnaissance (D2 à D4)

Soupçon sans requête : moins de la moitié des jours de semaine attendus, depuis
le début de la période ou la première cotation. Preuve, au seul soupçon : un
mois civil clos, à volume mensuel non nul, dont la série a moins de la moitié.

- D2 : **14 amputés sur 14** reconnus ;
- D3 : **0 faux positif** sur 174 séries entières. `DDTDA.AX` (une clôture en un
  an, quatre jours d'échange) est soupçonné et reste servi : rien ne le prouve ;
- D4 : 0 témoin sans division amputé sur 19.

## Le code livré, sur le vrai réseau

70 titres, quotidien en `1mo`, `5y`, `max` et hebdomadaire en `1y` : les 14
amputés sont refusés à toutes les lectures quotidiennes, `YMAT` (panel neuf,
division du 07/12) aussi, confirmé par ses barres d'une heure, et 55 titres ne
sont jamais refusés. **Critère non tenu en hebdomadaire sur 2 titres sur 14** :
`ACP` et `RC` font lever yfinance lui-même avant que la série n'arrive ; ils
sortent en 503 ordinaire, sans la raison.

## Décision

- **Refuser en nommant**, pas reconstruire : `HistoryTruncatedError`, 503
  `history_truncated`, le message cite la division (date, rapport) si le
  calendrier de Yahoo la porte, et dit « cause non établie » sinon.
- **Pas de repli** sur FMP ni TwelveData ce jour-là : leur échelle le jour d'une
  division n'est pas mesurée, et un passé non divisé devant un cours divisé
  serait une fausse chute.
- Écarté : diviser la dernière série entière (il faudrait la garder hors du
  cache d'un jour) et rebâtir le quotidien depuis l'horaire (deux ans au plus,
  sans dividendes). Deux séances d'absence nommée ne les justifient pas.

## Ce qui change pour un portefeuille

Une ligne détenue qui divise sort sans série pendant ces deux séances : non
valorisée sur la courbe (`unpriced_lines`), `source_unavailable` dans le risque.
Lu dans le code, et vérifié sur `SITM` au chargement des séries ; aucune ligne
réelle n'a divisé ce jour-là. Avant, une seule clôture y entrait sans réserve.

## Non mesuré

Une série entière mise en cache avant l'amputation peut rester servie jusqu'à
la rotation de la clé, à l'ancienne échelle. La variation du jour avant
l'ouverture est la ligne D135.
