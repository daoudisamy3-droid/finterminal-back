# Phase 0 de D146 — la ligne du jour d'un ETF sectoriel, après la cloche

Le soir, Marchés › Secteurs montre la séance d'avant : la ligne du jour est
nommée « en cours » jusqu'à minuit à New York et la route l'écarte. La servir
suppose qu'elle ne bouge plus. C'est ce que cette Phase 0 mesure.

**État au 2026-12-15 : R2a tenue sur la séance du 14/12, la route sert la séance
du jour une heure après la cloche.**

## Mesurer

Les critères, fixés avant toute lecture du soir, sont dans l'en-tête de
`scripts/measure_ligne_du_soir.py`, qui les applique. Un réveil entre 22:00 et
05:00 UTC (l'après-midi et la soirée de New York) lance :

    .venv/Scripts/python -m scripts.measure_ligne_du_soir collecte

Une séance se juge avec, pour les onze ETF, une lecture entre 22:00 et 01:00
UTC, une entre 01:00 et 05:00, et une après 05:00 (la référence), heures
d'hiver et séance pleine. La référence se lit au plus trois séances plus tard.
Le gel (`ligne-du-soir.json`) reste sur le disque entre deux réveils et se
commite avec le verdict.

## Lu le 11 et le 12/12 (275 lectures, 0 erreur), séance du 11/12

| lecture (UTC, le 11 puis le 12) | ligne du 11/12 chez la source |
| --- | --- |
| 21:54 → 00:53 | présente sur les onze |
| 01:04 → 02:00 | **absente sur les onze** : la série s'arrête au 10/12 |
| 02:24 → 05:00 | présente sur les onze |

- **C0** tenu : la séance est jugée.
- **C1 échoué** : 33 fautes, toutes « ligne absente » (les onze à +244, +278 et
  +300 minutes). Aucune ligne présente à 60 minutes ou plus ne s'écarte de la
  référence.

Le trou commence vers 20:00 à New York, fin des échanges après la cloche ; la
cause n'est pas établie. Sa fin exacte est entre 02:00 et 02:24 UTC.

## R2, écrite après cette lecture, jugée après elle

Servir la séance D une heure après la cloche du calendrier publié **quand la
ligne D est là** ; quand elle manque, la réponse reste celle d'aujourd'hui (la
séance d'avant, avec sa date). Une ligne absente ne fabrique aucune valeur.

- **R2a** : sur les séances à partir du 2026-12-14, jugées selon C0, aucune
  lecture du soir à 1 h ou plus qui porte la ligne D ne s'écarte de la
  référence.

Lundi 14/12 : une lecture entre 22:00 et 01:00 UTC, une entre 01:00 et 05:00, la
référence le 15/12 après 05:00 ; puis `python -m scripts.measure_ligne_du_soir`
(bloc `r2`). R2a tenue : la route change. R2a refusée : D146 passe non servable.

## Lu le 14 et le 15/12 (418 lectures au total, 0 erreur), séance du 14/12

132 lectures du soir, de 22:00 à 03:28 UTC (+60 à +388 minutes), référence à
05:00 UTC : **aucune ligne absente, aucune fausse**. R2a tenue. Le trou du 11/12
ne s'est pas reproduit ; la branche « ligne absente » reste, elle a été vue.

## Ce qui est en ligne

- `/markets/sector-performance` sert la séance D quand la cloche XNYS publiée est
  passée d'une heure, que D est la date du jour à New York et que la source porte
  la ligne. Sinon la réponse est celle d'avant (séance précédente, datée).
- La lecture du soir a sa propre entrée de cache (`_settled_<D>`) : une série lue
  à 16:05 ne sert pas de clôture à 18:00. Sans la ligne D, elle vit 10 minutes et
  non 24 h.
- Non jugé : une séance écourtée (la règle suit la cloche publiée) ni un soir de
  rééquilibrage ; R2 n'a été jugée que sur une soirée.

## Au même passage

`ticker_technicals` écarte la même ligne : la question se pose pour lui, et il
ne change pas sur cette seule mesure.
