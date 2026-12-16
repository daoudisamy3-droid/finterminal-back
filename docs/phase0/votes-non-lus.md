# D214 : des tableaux de votes entiers ne sont pas lus

Causes et règles tirées des deux panels de D212 (désormais « de travail ») le 2026-12-16 ;
critères écrits le même jour, **avant** de lire le panel neuf.
Rejouer : `python -m scripts.measure_votes_non_lus`.

## Constat

Sur les 2 502 tableaux gelés par D212 (732 assemblées), **133 ne rendent aucun résultat**. La
ligne de dette en nommait treize sociétés ; il y en a bien plus (`C`, `SBUX`, `SHOP`, `ORLY`,
`DAL`, `HUM`, `SYY`…).

| cause | exemples |
|---|---|
| cellules d'espacement (caractère invisible) comptées comme des valeurs vides | `C`, `ORLY`, `UDR`, `UGI`, `RH`, `SHO`, `CAG`, `KNSA` |
| pourcentages glissés entre les voix, ou intitulé sur deux étages | `SHOP`, `TGT`, `BPRE`, `ACN`, `CP`, `APD`, `CDP` |
| colonne en plus : total, voix exprimées, fin de mandat, « uncast » | `MRVL`, `SYY`, `CPRI`, `LIF`, `SPXC`, `WK`, `ICFI`, `CBSH` |
| non-votes écrits « -0- », « -- », « Not Applicable » | `DAL`, `HUM`, `SBUX`, `SCI`, `CVBF`, `UNF` |
| intitulé non reconnu : « Shares Voted For Proposal », « Non Votes », « BNV » | `DE`, `DTE`, `PRGS`, `WTS`, `FBK`, `JBHT` |
| plusieurs résolutions empilées, ou une colonne par candidat | `PFE`, `VLO`, `DIOD`, `PEGA` |
| pourcentage ou commentaire sur sa propre ligne | `TGT`, `NWSA`, `DXPE`, `EME` |

## Règles

- **R1** : une cellule d'espacement n'est pas une valeur ; en fin de ligne seulement, elle peut
  tenir la place d'une colonne vide.
- **R2** : un pourcentage sans colonne à lui est écarté du rangement ; celui qui suit seul les
  voix pour est `pct_published`.
- **R3** : une colonne qui n'est pas une sorte de voix garde sa place sans être servie.
- **R4** : « -0- » est un zéro publié ; tirets et « Not Applicable » sont une absence (`null`).
- **R5** : des résolutions empilées se séparent sur une ligne de titre ou un nom ; une sorte lue
  deux fois sans séparation fait refuser tout le tableau, comme avant.
- **R6** : un libellé ne porte ni l'issue (« Elected » dans sa case) ni une unité (« Shares
  Voted »). Plusieurs résultats sans nom ne prennent pas tous le même texte.
- **R7** : un tableau de votes refusé est compté (`tables_not_read`).

Dans tous les cas, une ligne dont le nombre de valeurs ne tombe pas sur ses colonnes est comptée,
jamais rangée au hasard.

## Critères

Avant et après, sur le document entier ; panel neuf = rangs `[1:2500:5]`, jamais lu.

- **C1** : toute voix déjà servie qui change ou disparaît est relue contre son tableau ; aucune
  ne doit être perdue si elle était juste.
- **C2** : chaque nombre servi est écrit dans le document.
- **C3** : recoupement indépendant des règles : quand le document publie un total, ou un
  pourcentage pour, il doit retomber sur les voix servies (pour / (pour + contre ou retenues),
  avec ou sans abstentions, à 0,1 point ; total à l'unité). Écart : relu un par un.
- **C4** : au moins 80 % des tableaux non lus du panel neuf deviennent lus.
- **Refus** : une seule voix mal rangée sur le panel neuf. Aucune règle n'est retouchée après sa
  lecture sans un panel de plus.

## Premier panel neuf : C4 manqué, règles complétées

Rangs `[1:2500:5]`, 376 assemblées, 1 307 tableaux. Aucune voix fausse, aucune voix perdue (3 393
résultats inchangés), mais **54 tableaux récupérés sur 82, soit 66 %** : C4 n'est pas tenu. Causes
de forme : numéro devant le titre (`CVX`), nombre avant le mot (`BFH`), ligne de total (`SSB`),
appels de note (`STT`), « None », tiret long (`MGRC`, `RLI`). Les règles les couvrent désormais
(une ligne de total n'est admise que si elle vaut la somme des voix), donc ce panel ne peut plus
les juger : **les mêmes critères sont rejoués sur un second panel neuf**, rangs `[3:2500:5]`,
écrit ici avant de le lire.
