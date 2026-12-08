# Phase 0 — D135 et D140 : quand le cours, la veille et le plan passent-ils à l'échelle d'une division ?

Sonde `scripts/measure_division_echelle.py`, critères commités avant lecture
(`b181670b`) ; gel `division-echelle.json`, **171 passages du 2026-12-07 23:06 au
2026-12-08 14:54 UTC**, en général toutes les cinq minutes (plus grand trou : 36 min,
de 02:48 à 03:25). Panel : 14 lignes qui divisent le 08/12, dont deux américaines
(`RC`, `APRE`), 10 le 09/12, 6 témoins. `CKKRETAIL.NS` n'a jamais répondu : 13 jugées.

## Ce qui a été lu

**E1, l'heure.** Yahoo ne suit pas l'instant de la division mais le premier échange.

| ligne | instant | cours | veille |
|---|---|---|---|
| `RC`, `APRE` | 14:30 | entre 14:29 et 14:34, au premier échange | avec lui |
| `ATORX.ST` | 08:00 | au premier échange, lu à 08:02 | avec lui |
| `0SZ.SG`, `7AL0.SG` | 07:00 | **entre 04:56 et 05:01, deux heures avant**, sans échange | 07:04 et 07:09 |
| `BID.VN` | 02:00 | au premier échange, lu à 02:32 | **jamais** (29 350 à 14:54) |
| `0SZ.DU`, `0SZ.F`, `7AL0.F`, `OSZ.MU`, `0RK9.IL`, `ATORXs.XC` | 07:00 ou 08:00 | **pas de la journée**, aucun échange | non |

`5606.KL` (42 pour 41) n'est pas jugée à l'échelle, son rapport étant trop petit.

**Le plan** connaît la division avant qu'elle vaille : `RC` et `APRE` à 05:01 pour
14:30, `0RK9.IL` et `ATORXs.XC` à 00:03 pour 08:00, `DUB.AX` et `TMX.AX` à 13:00 pour
23:00. C'est chaque fois minuit à la place. Plus petite avance observée sur une entrée
datée : **7 h 56**.

**E2, cours et veille à deux échelles.** Aucune ligne américaine, sur des passages qui
encadrent la bascule (cinq minutes ; la minute où `SITM` l'était le 07/12, 14:29:57,
n'a pas été lue). Trois lignes ailleurs : `0SZ.SG` (+736 % servis, 21 passages),
`7AL0.SG` (+99 900 %, 22) et `BID.VN` (−14 à −16,5 %, 128 passages, toute la séance ;
à la même échelle, 24 500 contre 24 881, soit −1,5 %).

**E3, la règle candidate : refusée.** Elle reconnaît `0SZ.SG` et `7AL0.SG` (43 sur 43),
aucun des 128 passages de `BID.VN`, dont l'échange est POSTÉRIEUR à la division.

**E4, les deux cas existent.** Cours divisé avant l'instant : 42 lectures (`0SZ.SG`,
`7AL0.SG`). Instant passé, cours à l'ancienne échelle : 522 lectures. Le critère dit
alors que raccourcir le cache ne suffit pas : la quantité doit suivre le cours.

**E5, tenu.** Aucun témoin ni ligne du lendemain ne change d'échelle. `ORN.JO` et
`AIXA.DE` ont une veille qui passe au dernier cours à l'ouverture, rien d'autre.

## Décision

**D135 se ferme sans code**, comme E2 l'avait fixé : zéro ligne américaine. Le repli
prévu par E3 (variation `null` tant que l'échange précède la division) aurait effacé la
variation juste de `RC` pendant toute l'avant-séance et laissé celle de `BID.VN`. Cette
autre forme, une veille jamais divisée après l'ouverture, part en **D143**, sur des
titres non lus.

**D140 est codée**, pour `/portfolio/summary` :

- `get_split_events` garde chaque division avec son instant, celles à venir
  comprises ; `get_splits` la compare à l'heure de l'appel. Le plan vit **6 h** au lieu
  de 24, moins que l'avance ci-dessus : il connaît toujours la division à temps.
- Division en vigueur : la ligne n'est valorisée que si le dernier échange lui est
  postérieur. Division à venir : valorisée à l'ancienne échelle, sauf si le cours a
  déjà sauté du rapport. Sinon `valuation_unavailable_reason: "split_scale_unknown"`.

**Rejeu** (`rejeu`), une ligne achetée le 01/12, sur les 2 210 lectures des 13 lignes du
jour :

| règle | valeurs fausses | non valorisées |
|---|---|---|
| plan lu avant l'entrée de la division, gardé toute la journée (pire cas d'avant) | 548 | 0 |
| plan relu à chaque appel, jugé à l'horloge | 564 | 0 |
| règle servie | **0** | 734 |

Les 2 720 lectures des témoins et des lignes du lendemain restent toutes valorisées.
`RC` et `APRE` ne perdent aucune lecture. **La règle a été écrite en connaissant ces
passages** : ce tableau montre qu'elle fait ce qu'elle dit, pas qu'elle tiendra
ailleurs. À rejuger sur les lignes du 09/12 (D143).

## Prix et limites

- 170 des 734 lectures non valorisées auraient été justes à l'horloge (`0SZ.SG` et
  `7AL0.SG` après 07:00) : rien dans la cotation ne les sépare de `0SZ.F`.
- Un titre qui n'échange pas reste non valorisé jusqu'à son premier échange, et avec
  lui le total, le XIRR et la comparaison à l'indice.
- Une cotation sans heure d'échange est jugée à l'horloge, comme avant.
- Le calendrier des dividendes partage cette durée de 6 h : quatre lectures par jour
  au lieu d'une.
- `/portfolio/risk`, la courbe et le stress lisent des séries de clôtures, pas la
  cotation : ils gardent le plan jugé à l'horloge. Leur échelle ce jour-là n'a pas été
  mesurée (pour un titre américain, la série manque et la ligne est nommée, D134).
