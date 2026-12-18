# D203-23 : un montant imprimé avec un point à la place de la virgule est servi mille fois trop petit (SYBT)

Cause, règle et critères écrits le 2026-12-18, **avant** de lire le panel neuf.
Rejouer : `python -m scripts.measure_point_pour_virgule`.

## Constat

`ticker_governance("SYBT")` sert 71 $ de jetons à l'administratrice Arvin pour un total de 126 565 $. La circulaire
imprime « 71.400 » : 71 400 + 54 000 + 1 165 = 126 565. La faute est celle de l'émetteur, la lecture la prend au mot.

Les 5 307 grilles gelées (2 471 d'administrateurs, 2 836 de dirigeants) portent sept lignes où un point sépare trois
chiffres :

| Titre | Imprimé | Aujourd'hui |
|---|---|---|
| `SYBT` | 71.400 | 71 |
| `AVT` (deux lignes) | 302.400 et 218.400 | 302 et 218, à vérifier |
| `CSBB` | total 399.278 | 399, à vérifier |
| `HY`, `EFX`, `NEE` | 3,484.122, 2,062.694 et 1,575.000 | justes : une virgule précède le point, D216 et D203-15 les lisent |

## Règle

Une case faite d'un à trois chiffres, d'un point et de trois chiffres, sans virgule, est lue avec une virgule **si la même
ligne porte un autre montant écrit avec une virgule**. Un montant en dollars n'a pas trois décimales, et une ligne dont
tous les montants seraient écrits avec un point (un tableau en milliers) ne bouge pas. Le total n'est pas exigé : chez
`CSBB` c'est lui qui est mal écrit, et l'émetteur l'additionne à 10 $ près.

## Critères (fixés avant lecture)

- **C0** : `SYBT` Arvin 71 400 et plus aucune ligne hors total ; `AVT` 302 400 et 218 400 ; `CSBB` total 399 278.
- **C1** : les 5 307 grilles gelées rejouées : seules ces trois sociétés changent, et seulement ces quatre cases.
- **C2** : panel neuf, des circulaires de 2025 rendues par la recherche plein texte de la SEC (les gels portent surtout
  celles de 2026). Chaque case que la règle touche dans un tableau servi est relue : c'est un montant, et celui-là.
- **C3** : une ligne qui tombait sur son total y tombe encore.
- **Refus** : un seul montant servi faux par la règle. Aucune retouche après lecture sans un panel de plus.

La faute est rare (trois sociétés sur environ cinq mille tableaux) : un panel de quelques centaines de circulaires prouve
surtout l'absence de dégât, et peut ne porter aucun cas neuf. Ce sera dit.

## Résultat (2026-12-18)

600 circulaires neuves, déposées de mars à mai 2025, aucune en erreur. Aucune règle retouchée après lecture.

| Critère | Résultat |
|---|---|
| C0 | tenu : `SYBT` Arvin 71 400, `AVT` (Ken Arnold) 302 400 et 218 400, tous trois sur leur total ; `CSBB` (Steiner 2024) total 399 278 |
| C1 | tenu : 5 307 grilles, trois changent. Chez `CSBB` la ligne entière manquait (5 → 6 lignes) ; elle sort à 10 $ de son total, comme l'émetteur l'imprime |
| C2 | tenu : 20 circulaires portent une case de cette forme, deux la portent dans un tableau servi. `NSYS` (Fredregill) : total 68 535 au lieu de 69. `AZZ` (Stovall 2023) : ligne absente, retrouvée, 550 130 d'intéressement. Les deux tombent sur leur total |
| C3 | tenu : aucune ligne juste ne change |

Dans les 18 autres, le point est un vrai point décimal (prix d'exercice, années de service, taux) ou la faute est dans un
tableau que nous ne servons pas (`UBCP`, honoraires d'audit). La règle ne touche que les deux tableaux de paie.

La production servait le défaut : `ticker_governance("AVT")` relu ce jour-là rend 302 $ d'intéressement en 2025.

**Décision de D203-6 changée** : un test tenait une ligne portant « 1.000 » pour illisible et la taisait. Elle est
maintenant servie, parce qu'elle tombe sur son total ; un montant vraiment mal formé (« 1,00 ») la tait toujours.
