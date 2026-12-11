# Phase 0 de D146 — la ligne du jour d'un ETF sectoriel, après la cloche

Le soir, Marchés › Secteurs montre la séance d'avant : la ligne du jour est
nommée « en cours » jusqu'à minuit à New York et la route l'écarte. La servir
suppose qu'elle ne bouge plus. C'est ce que cette Phase 0 mesure.

**État au 2026-12-11 : sonde et critères écrits, aucun soir lu. Aucun verdict.**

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

## Lu

Un tour le 2026-12-11 à 05:03 UTC, après minuit à New York : il ne vaut que
référence de la séance du 10/12, qui n'a aucune lecture du soir et ne sera pas
jugée. `XLK` 154,20 contre 160,87, soit −4,15 %.

## Au même passage

`ticker_technicals` écarte la même ligne : si C1 tient, la question se pose
pour lui, et il ne change pas sur cette seule mesure.
