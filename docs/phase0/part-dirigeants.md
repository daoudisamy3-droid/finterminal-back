# Phase 0 de D97 — la part détenue par les dirigeants, servie sur les titres américains

Rejouable : `python -m scripts.measure_part_dirigeants` (relit le gel) ;
`--fetch` relit Yahoo et la SEC depuis le poste.

## 1. Le défaut, mesuré le 2026-12-05 vers 13:30 UTC

`ticker_tear_sheet` lit `insiders_pct` dans `ticker_profile`. Sur les titres
américains ce profil est servi par FMP, qui ne porte pas ce chiffre : la fiche
écrit `null` / `not_served_by_source` sur 9 titres américains sur 9
(`app/services/tear_sheet.py`, `_profile`, clé `None`). Yahoo le publie
(`heldPercentInsiders`), dans le même relevé `info` que `/holders` lit déjà
pour la part des institutions.

## 2. Protocole — fixé AVANT la lecture

**Panel (choisi par une règle, pas à la main)** : les positions ouvertes de
`portfolio_summary` (`RIO`, `AIXA.DE`, `EOG`, `TMDX`, `TTAN`), les titres de
`watchlist` (`NAVN`, `6525.T`, `RS`, `MPWR`, `KEX`, `ARDX`), et le premier
pair servi par `ticker_peers` pour chacun (`BGL`, `ELG.DE`, `OXY`, `AXGN`,
`ACIW` — premier pair de `TTAN` et de `NAVN` —, `285A.T`, `RGLD`, `ADI`,
`MATX`, `OLMA`), lus au MCP le 2026-12-05. 20 titres. `AIXA` (doublon de
cotation de `AIXA.DE`) n'entre pas.

**La route qui servira le chiffre** : `/holders` (`ticker_holders`). Elle
lit déjà `yfinance.get_info` pour `heldPercentInstitutions` ; la part des
dirigeants sort du MÊME relevé, au même instant, avec la même convention
d'unité que sa voisine (pourcentage, `× 100`). La fiche relit alors ses deux
chiffres d'actionnariat dans un seul outil, sur tous les marchés, au lieu
d'un chiffre qui dépend de la source qui a répondu au profil.

**P1 — couverture** : `heldPercentInsiders` publié sur au moins 15 des
20 titres, et sur au moins 8 des 10 titres américains du panel
hors ADR (`RIO`, `BGL` sont des émetteurs étrangers cotés à New York).

**P2 — bornes** : une valeur recevable est un nombre fini entre 0 et 1
inclus. Hors bornes → la route la sert `null` avec sa raison, jamais bornée
ni corrigée. Le nombre de valeurs hors bornes est compté ; une seule suffit à
écrire la garde.

**P3 — témoin** : la définition de Yahoo n'est pas publiée avec le chiffre.
Sur `EOG`, `RS` et `KEX`, la ligne « all directors and executive officers as
a group » du tableau de propriété du dernier DEF 14A (17 CFR 229.403) est
relue, et comparée. Concordance : écart au plus de 2 points de pourcentage,
OU rapport entre 0,5 et 2 (les deux dates diffèrent ; une part sous 1 % se
publie souvent `*`, alors seul l'ordre « moins de 1 % » est comparé).
**Deux témoins sur trois doivent concorder**, sinon on ne sert pas : le
chiffre ne serait pas ce que son libellé dit, et la ligne passe `BLOQUÉ`.

**P4 — même relevé** : `heldPercentInstitutions × 100` doit égaler, au
centième, `aggregate.institutional_ownership_pct` servi par `ticker_holders`
sur au moins un titre relu au MCP le même jour — preuve que la route lit
bien le relevé mesuré ici.

## 3. Résultats

Voir `docs/phase0/part-dirigeants.json` et §4 (écrit après la lecture).
