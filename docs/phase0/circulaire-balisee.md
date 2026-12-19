# D203-27 : l'annuelle cachée par une lettre, ou par une convocation balisée

Suite de `circulaire-lue.md` (D203-26). Règle et critères écrits le 2026-12-19 **avant** de lire une circulaire
balisée et avant de rouvrir 2024. Rejouer : `python -m scripts.measure_circulaire_balisee`.

## Constat

D203-26 laisse deux trous.

1. **Le texte ne tranche pas.** 24 sociétés en 2026, 31 en 2024. En 2026, 17 d'entre elles ont une annuelle juste
   avant ; le début de leur dernière circulaire a été relu. Aucune n'est l'annuelle de l'exercice : neuf convocations
   extraordinaires qui citent le tableau de paie en passant (`ATYR`, `GOVX`, `TTSH`…), sept pièces de moins de 11 000
   caractères (`FLNT` 926, `GTBIF` 927, `MIR` 1 990, `PW` 4 271…) et `AREC`, seconde assemblée de l'année en 15 714
   caractères, sans paie.
2. **La dernière est balisée.** Elle n'est jamais relue, alors qu'une convocation peut l'être. Sur le gel de D203-18, 311
   sociétés en 2026 et 107 en 2024 ont une dernière circulaire balisée et une autre à moins de 300 jours.

## Règle

- **R1** : une dernière circulaire balisée est lue aussi, si une autre `DEF 14A` ou `DEFR14A` la **précède** de 300 jours au
  plus. Une révision déposée après elle ne déclenche rien.
- **R2** : plus de mentions « special » que « annual » dans les 20 000 premiers caractères suffit à faire une convocation,
  même si le tableau de paie est cité.
- **R3** : un texte de moins de 20 000 caractères sans tableau de paie est une *pièce* (lettre, bulletin, couverture).
  Comme une convocation, on ne la garde que si aucune annuelle n'est trouvée. Un texte vide ne dit rien.
- **R4** (ajoutée sur 2026, avant d'ouvrir 2024) : l'en-tête masqué d'un document balisé (`ix:header`) est retiré avant
  de compter. Chez `COHU` et `LFWD`, il occupait les 20 000 premiers caractères à la place de la couverture.
- Le reste de D203-26 ne change pas : trois autres documents au plus, 6 s au plus, SEC muette → choix de l'index.

- **R5** (ajoutée **après** 2024, qui a montré la faute) : « annual & special meeting » compte comme « annual and special
  meeting ». `LEXX` convoquait ainsi sa nouvelle annuelle, et la règle l'écartait. C1 est donc manqué sur 2024, et R2 se
  rejuge sur un troisième panel.

## Panels

Le gel de D203-18. **2026** met au point. **2024** est le panel neuf : ses circulaires balisées n'ont jamais été lues, et de
ses 31 indécises seules les dates et les longueurs ont été vues. La règle ne se retouche pas après l'avoir ouvert.

**2022** (ajouté après la faute de 2024, critères inchangés, écrit avant lecture) : les circulaires de 2021 et 2022, même
construction que les deux autres, aucune jamais lue. Presque rien n'y est balisé : il juge R2, R3 et R5, pas R1.

## Critères

- **C0** : `FLNT`, `MIR`, `PW` et `GTBIF` passent à leur annuelle ; aucun des choix corrigés par D203-26 ne revient en arrière.
- **C1** : pour chaque société dont le choix change, le début du document écarté est relu : aucun n'est la circulaire
  annuelle d'un exercice plus récent que celui du document pris.
- **C2** : sur quinze sociétés changées au plus (2026), la chaîne complète : aucune ne sert moins de dirigeants ni un
  exercice plus ancien qu'avant, et au moins 85 % servent des dirigeants.
- **C3** : le nombre de sociétés à qui l'on lit un document de plus est compté, et le temps ajouté mesuré.
- **Refus de R1** si elle ne corrige aucune société dans les deux panels : on ne paie pas une lecture pour rien. R2 et R3
  se jugent à part.

## Résultats (2026-12-19)

`circulaire-balisee.json`, textes dans `circulaire-balisee-{2026,2024,2022}.json`, chaîne dans
`circulaire-balisee-lecture.json`. Le gel de 2024 a été lu avant R5 : `LEXX` y reste notée à tort comme une convocation.

| Critère | Résultat |
|---|---|
| C0 | tenu : `FLNT` passe à son annuelle. `MIR`, `PW` et `GTBIF` y étaient déjà, choisis par l'index : le constat les citait à tort. Aucun choix de D203-26 ne revient en arrière |
| C1 | 2026 : 30 changements, 30 justes. **2024 : manqué**, 10 justes sur 11 (`LEXX`). Après R5, sur le panel 2022 jamais lu : 19 changements sur 274 sociétés, 19 justes, règle non retouchée |
| C2 | tenu : 15 sociétés sur 15 servent des dirigeants, aucune n'en perd ni ne recule d'un exercice |
| C3 | 258 sociétés sur 4 539 (2026) se font lire un document de plus : 0,1 à 0,3 s d'ordinaire, 3,5 s pour `FLEX`, le plus lourd (9,9 Mo) |
| R1 | gardée : 27 des 30 changements de 2026 et 2 des 11 de 2024 lui sont dus |

**Ce que ça change vraiment** : sur les 30 de 2026, 13 avaient un dernier document sans aucune paie. Les 17 autres
convocations citent le tableau de paie ; les neuf qui sont dans la chaîne servaient déjà les mêmes exercices, recopiés. Chez
celles-là, le gain est le document annuel et ses résolutions (`AEON` : un dirigeant et deux administrateurs de plus).

## Limites

- Les résolutions de la convocation écartée ne sont plus servies : `later_filing` en donne le lien, comme depuis D203-18.
- R1 n'est jugée sur un panel neuf que par 46 circulaires balisées et deux changements (`TRNR`, `CNXC`).
- Au-delà de 300 jours, ou sans aucune annuelle reconnue, la dernière reste servie (`BNC`, `HCTI`, `TSGB`…).
