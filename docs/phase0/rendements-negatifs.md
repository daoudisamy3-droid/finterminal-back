# D218 — des rendements négatifs servis comme la valeur de 100 $ investis

Sonde : `python -m scripts.measure_rendements_negatifs --fetch` (lit la SEC, fige
le brut), puis sans option (relit le gel avec la règle servie).

## 1. Protocole, écrit avant la lecture des cadres et des circulaires

Connu avant de lire (relevé de D217) : 59 valeurs négatives du rendement de la
société et 9 de celui des pairs dans les cadres `ecd` ; `SLQT`, `LEXX`, `CBL`.

Population : toute société des cadres `ecd` de la SEC, exercices 2021 à 2026.
Panel lu circulaire par circulaire : toutes celles dont un rendement est négatif,
plus 60 témoins répartis régulièrement parmi les autres.

Question : quand une valeur est négative, les autres exercices de la même colonne
sont-ils aussi en pourcentage ? La réponse se lit dans la case imprimée (signe `%`,
parenthèses) et dans l'intitulé, jamais dans la seule allure des nombres.

Critères :

- **C1** — une valeur négative n'est jamais servie : aucune base 100 ne descend
  sous 0.
- **C2** — les autres exercices d'une colonne ne sortent que si la circulaire
  prouve qu'ils partagent l'unité fausse. La règle retenue ne retire aucune valeur
  vraie relue à la main ; une colonne au signe isolé garde ses autres exercices.
- **C3** — aucun témoin touché sur 60.
- **C4** — rien n'est converti ; chaque retrait est nommé par `scale_errors`.
- **C5** — une société qui publie un pourcentage sans jamais être négative est
  comptée si la balise ou la case le prouve, sinon dite non prouvée.

## 2. Ce que la lecture montre (2026-12-18)

2 146 sociétés, 2 123 avec un rendement. Lues : les **29** dont un rendement est
négatif, 372 dont un rendement est sous 20, 60 témoins ; aucune en erreur.

**Un rendement très bas ne prouve rien** : GlucoTrack à 0,05 ou Jaguar Health à
0,01 sont des titres effondrés. Seul le signe, ou la balise, prouve.

**Les positifs d'une colonne négative sont faux aussi.** Recalcul depuis les cours
Yahoo ajustés (contrôle fait une fois, hors sonde) :

| titre | exercice | publié | 100 $ valaient | en pourcentage |
|---|---|---|---|---|
| `WLDN` | 2025 | 155,65 | 255,8 | 155,8 cumulé |
| `JSPR` | 2024 | 343 | 442,7 | 342,7 cumulé |
| `OSBC` | 2025 | 106,78 | 206,8 | 106,8 cumulé |
| `INMB` | 2023 | 77,6 | 177,6 | 77,6 cumulé |
| `DAKT` | 2024 | 93,14 | 150,6 | 93,1 sur un an |
| `SCCO` | 2023 | 49,1 | 155,5 | 50,1 sur un an |

Chez `UG`, `RKDA`, `CTGO` et `PRSI`, aucun des trois calculs ne retombe sur le
chiffre publié. Les cours d'`AIMD` n'ont pas été rendus : non contrôlé.

**`SLQT` a décalé ses balises d'une colonne** : son bénéfice net est balisé comme
son rendement, et son rendement (141,54, 122,05, 43,13, retrouvés dans les cours à
0,1 près) comme celui des pairs. Le tableau n'a pas de colonne de pairs.

## 3. Règle

1. Un seul rendement négatif, société ou pairs : les deux colonnes de la circulaire
   sortent à `null`, tous exercices. Elles sont sous le même intitulé, et `SLQT`
   montre que l'une peut être fausse sans être négative.
2. Une échelle balisée négative : `FLNT` imprime 36,7 et balise 0,367. `null`.

## 4. Résultat

| critère | |
|---|---|
| C1 | tenu : 29 sociétés sur 29, aucune valeur négative restante |
| C2 | **tenu sauf un doute** : `OGEN` 2025, 0,66 publié pour 0,5 recalculé. C'est peut-être une vraie valeur de 100 $, à côté d'un -18 qui n'en est pas une. Retirée |
| C3 | tenu : 0 témoin sur 60 touché par D218 (deux l'étaient déjà par D217) |
| C4 | tenu : rien de converti, tout est nommé |
| C5 | une société prouvée par sa balise, `FLNT`. Un pourcentage jamais négatif et sans échelle reste indétectable : non compté |

Ancienne règle contre nouvelle sur les 8 734 exercices : 29 sociétés changent, plus
`FLNT` (les cadres n'ont pas les échelles).

## 5. Ce que ça ne fait pas

- `CBL`, pairs 2024 à 9 387 entre 89,47 et 96 : virgule sans doute oubliée, la seule
  société sur 2 146 à monter puis redescendre de plus de dix fois. Reste servi : une
  règle pour une société serait taillée sur son cas. L'écran n'affiche pas les pairs.
- La phrase à l'écran parle d'une « échelle fausse » ; ici c'est l'unité. F143.
- `JSPR` ne montre rien en production : une circulaire d'assemblée extraordinaire y
  est lue à la place de l'annuelle (D203-17).
