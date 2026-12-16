# D212-3 — des résolutions sautées, sans intitulé, ou qui n'en sont pas

Sonde : `python -m scripts.measure_resolutions_sautees` (rejoue la règle sur les
textes gardés dans `mesures/avis-conseil/`, hors dépôt) ; `--fetch neuf4` lit la SEC.
Sections 1 à 3 écrites le 2026-12-16, **avant** la lecture du panel `neuf4`.

## 1. Ce qui est relevé

`ticker_governance("KO")`, relu au MCP le 2026-12-16 vers 16:14 UTC : la n° 8 a un
intitulé fait de tirets, la n° 7 manque. Causes, lues dans `extract_voting_proposals`
d'edgartools : deux intitulés identiques sur quarante caractères passent pour un
doublon ; la n° 8 est suivie d'un filet, pris pour son titre.

Les 302 circulaires des quatre panels de D212-2, relues pour compter :

- une quarantaine ne servent **aucune** résolution. Presque toutes écrivent le numéro
  en lettres (« PROPOSAL ONE ») : `NEWMONT`, `TARGA`, `ANTERO`, `DIODES` ;
- une vingtaine servent une **fausse** résolution : « Item 7, Management's Discussion
  and Analysis » est une rubrique du rapport annuel (`ALIGN`, `ROBLOX`, `AMPHENOL`),
  et « 22 » ou « 25 » un numéro de page ;
- une vingtaine d'intitulés s'arrêtent au milieu (« RATIFICATION OF ») ou n'ont pas de
  lettres (`KO` n8, `HUNTINGTON INGALLS` n3).

## 2. Règle

Les titres numérotés sont ceux de D212-2 (`_PROPOSAL_HEADING`, chiffres ou lettres).

1. Un intitulé est recevable s'il a dix lettres, se lit comme un titre (au moins
   60 % de ses mots longs en majuscule initiale), ne nomme pas une autre résolution et
   ne porte pas deux numéros de page. Un titre coupé sur un mot qui en appelle un autre
   (« OF », « INDEPENDENT ») continue à la ligne suivante. Le corps passe avant le sommaire.
2. Un numéro absent est ajouté s'il suit un numéro servi et a un intitulé recevable.
   « Item N » exige en plus un avis du conseil : c'est aussi le nom d'une rubrique.
3. Rien n'était servi : la liste est rendue de 1 à n sans trou, ou pas du tout ; un avis
   du conseil sur un numéro au-delà la fait refuser.
4. Un intitulé servi sans lettres, coupé ou qui nomme une autre résolution est remplacé
   par un intitulé recevable, s'il y en a un.
5. Un numéro servi après un trou, sans avis du conseil, n'est pas une résolution : retiré.

## 3. Critères

- **C0** : `KO` sert huit résolutions, la 7 sur les ingrédients, la 8 sur la durabilité.
- **C1** : chaque résolution ajoutée sur le panel neuf est relue : aucun intitulé d'un
  autre sujet, aucun numéro faux.
- **C2** : chaque résolution retirée est relue : aucune vraie.
- **C3** : au moins 80 % des circulaires du panel neuf sans aucune résolution, et dont
  les titres numérotés commencent à 1, en retrouvent la liste.
- **C4** : hors règles 4 et 5, aucune résolution déjà servie ne change.
- Panel `neuf4` : 60 dépôts `DEF 14A` du deuxième trimestre **2024**, même tirage que
  D212-2, ouvert une fois. Un critère manqué est écrit ici, pas contourné.

## 4. Amendements, écrits avant d'ouvrir `neuf4`

La règle a été relue ligne par ligne sur les 302 circulaires déjà connues. Changé :

1. un titre peut laisser son premier mot seul sur sa ligne (« ELECTION / OF DIRECTORS »,
   `ACORN`, `DRAGONFLY`) : les lignes se recollent ;
2. une ligne de sommaire s'arrête à sa ligne (`ANTERO` n3 recevait le titre suivant), et
   un titre suivi d'une page passe après les autres (`ABACUS` n3, sommaire périmé) ;
3. « requires », « Vote FOR » et « Other Matters » ne sont pas d'un intitulé (`QUANTUM`) ;
4. un intitulé servi qui finit par « FOR » porte l'avis, il n'est pas coupé (`WHIRLPOOL`) ;
5. un numéro juste après un trou d'un seul rang, sous un titre « Proposal », reste servi
   (`SITE CENTERS` n4, vraie) ;
6. un titre qui commence par deux mots en capitales est recevable (`KO` n8).

## 5. Panel `neuf4`, ouvert une fois : C1 et C4 manqués

60 circulaires : 20 résolutions ajoutées, **deux faux intitulés** (`FIRST INTERSTATE` n3
« Non-GAAP Financial Measures », n4 « Appendix B - Proxy Card », lignes voisines d'un
sommaire en deux colonnes) : C1 manqué. `PERMIAN` n2 perdait un intitulé juste, « …, IF
PROPOSAL 1 IS APPROVED » : C4 manqué. `IMAX` et `5E` ne rendaient que leur première
résolution sans le dire. C2 tenu (cinq retirées, aucune vraie), C3 tenu (7 sur 8). Corrigé :

7. un numéro suivi d'un numéro de page n'a pas d'intitulé sur cette ligne ;
8. « if Proposal 1 is approved » n'est pas le titre d'une autre résolution ;
9. rien n'était servi et le numéro suivant a un titre qu'on ne lit pas : liste refusée ;
10. « Item No. 2 » compte comme « Proposal » (une rubrique s'écrit « Item 2 ») ;
11. la coupe est cherchée avant le raccourci à 120 caractères (`5E` n2).

Ce panel n'est plus vierge. Panel `neuf5` : 60 dépôts du **troisième trimestre 2024**,
même tirage, critères C1 à C4 inchangés, écrits avant de l'ouvrir.

Ajouté avant d'ouvrir `neuf5`, en relisant `neuf4` : la page se retire ligne par ligne
(`CONSOLIDATED` n1), et un titre qui finit par une virgule continue (`QUALCOMM` n3).

## 6. Panel `neuf5`, ouvert une fois, règle inchangée ensuite

60 circulaires, 148 résolutions servies avant, 158 après.

- **C1** tenu : 17 ajoutées, toutes relues, aucune fausse (`LOGITECH` 13, `METHODE` 3,
  `DIGITAL ALLY` 1, la seule de son assemblée).
- **C2** tenu : 7 retirées, aucune vraie (numéros de page de `TRIO`, `CANOPY`, `PLANET GREEN`).
- **C3** tenu : trois circulaires sur trois. Les douze encore vides n'ont aucun titre
  numéroté en chiffres ou en lettres : surtout des fonds, et `KENNAMETAL` (« PROPOSAL IV »).
- **C4** tenu : cinq intitulés remplacés, tous coupés.

## 7. Résultats de la règle livrée

| | dev (122) | neuf (60) | neuf 2 (60) | neuf 3 (60) | neuf 4 (60) | neuf 5 (60) | total (422) |
|---|---|---|---|---|---|---|---|
| circulaires sans résolution | 28 → 12 | 7 → 5 | 11 → 7 | 7 → 4 | 12 → 4 | 15 → 12 | 80 → 44 |
| résolutions ajoutées | 53 | 5 | 18 | 14 | 28 | 17 | 135 |
| fausses retirées | 11 | 5 | 2 | 5 | 5 | 7 | 35 |
| intitulés remplacés | 12 | 9 | 14 | 12 | 10 | 5 | 62 |

**C0** tenu, relu en direct à la SEC : `KO` sert ses huit résolutions. Titres détenus et
suivis relus : `MPWR` passe d'une à trois ; `EOG`, `CRWD`, `TMDX`, `TTAN`, `PODD`, `ARDX`,
`ADBE`, `BSX` ne changent pas. `NEM` passe de zéro à trois, `PG` n5 est complété.
Coût : 0,02 à 0,09 s de plus par circulaire.

Ce que ça ne fait pas : lire un numéro romain (`KENNAMETAL`, `NORWOOD`) ; un intitulé écrit
sous la phrase du conseil (`LANDSTAR`) ou tout en minuscules (`RENN`) ; un document sans
titre numéroté (`TEXAS INSTRUMENTS`). Une liste déjà servie et encore trouée n'est pas
signalée. Les dirigeants de `KO`, toujours vides, sont à part (D212-4).
