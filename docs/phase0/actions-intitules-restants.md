# D208 : les actions manquent quand la colonne s'appelle « RSUs », « Stock Grants » ou « Fees Paid in Stock »

Constat, règles et critères écrits le 2026-12-16, **avant** la retouche et avant de
lire le panel neuf. L'inventaire, lui, vient des tableaux gelés.
Rejouer : `python -m scripts.measure_actions_intitules_restants`.

## Constat

Tableaux gelés servis sans aucune action alors que deux lignes au moins restent
sous leur total publié. Deux familles, selon ce que l'intitulé dit :

| famille | exemples |
|---|---|
| l'intitulé dit « actions » ou « unités », seul ou sur plusieurs colonnes | « RSUs » (`VTRS`), « Stock Grants » (`RXO`), « Fees Paid in Stock » (`ULH`, `KRMD`, `CNNE`, `JBHT`), « Restricted Shares » (`KG`), « Phantom Unit Awards » (`WLKP`), « Unit Awards » (`ARLP`), « RSUs and PSUs Awards » (`ORMP`), « Equity Retainer Stock Grant » (`WNEB`), « Stocks Award » (`HIT`), « Share Awards » et « RSU Awards » (`FTAI`), « RSU awards » et « PSU awards » (`ALLO`), « Stock Awards » et « RSU awards » (`OSS`) |
| l'intitulé ne tranche pas entre actions et options | « Equity Awards » (`ORI`, `BRKR`, `REI`, `CDP`, `USNA`, `EPD`, `CACC`, `AHRT`, `ROL`, `NMRK`, `REPX`…), « Stock Compensation » (`GALT`, `ORN`, `AATC`), « Awards » (`GRML`), « Performance-Based Awards » (`GLPI`) |

**Seule la première est traitée ici.** La seconde demande un champ qui ne tranche
pas, donc un contrat neuf côté route et côté écran : D208-2.

## Règles

- **R1** : un intitulé ENTIER de la première famille est une colonne d'actions. Un
  intitulé qui porte « # », « option », « SAR », « warrant » ou « profits » ne l'est
  jamais ; « equity » non plus, sauf suivi de « stock grant ».
- **R2** : plusieurs colonnes d'actions sont servies par leur somme, comme en D195-3.
- **R3** : la relecture ne joue que si une ligne servie ne tombe pas sur son total.
  Elle n'est gardée qu'aux conditions de D199 et D211 (`_only_gains`) : aucune ligne
  perdue, aucun montant servi ne change, ce qui est ajouté tombe sur son total.

**Ajoutée après le premier passage sur les gels, avant la lecture du panel neuf** :

- **R4** : R3 refusait `ULH`, `KRMD`, `CNNE` et `WNEB`, parce qu'un montant servi y
  change. Ce montant est FAUX : deux colonnes s'appellent « Fees… », et la seconde, payée
  en actions, prenait la place de la première. Un montant servi peut donc changer si
  toutes les lignes du tableau relu tombent sur leur total, avec les mêmes personnes et
  les mêmes totaux. Seuls les honoraires et les actions peuvent changer, et la somme
  d'une ligne ne baisse jamais : sans cela, `NWBI` perdait 999 848 $ publiés hors de son
  total, et `CPHI` voyait une prime passer en autres avantages.

La mesure pose la grille AVANT la chaîne et y ajoute D195-3 : sans cela, des tableaux
déjà justes en production (`FELE`, `BL`) paraissaient à corriger.

## Critères

Sans et avec les règles, ligne à ligne, sur tous les tableaux gelés, puis sur un panel
neuf (rangs SEC 5901 à 6300, absents de tout gel, non lu avant la retouche).

- **C0** : W. Don Cornwell (`VTRS`) porte 225 007 ; Drew Wilkerson (`RXO`, 2025)
  6 339 646 ; Shyam Gidumal (`FTAI`) 201 972, la somme de ses deux colonnes.
- **C1** : une ligne qui tombait sur son total y tombe toujours, aucun de ses montants
  ne change.
- **C2** : aucun tableau ne perd de ligne.
- **C3** : aucun montant non vide ne change, sur aucune ligne.
- **C1 et C3 réécrits avec R4** : un montant servi ne change que dans un tableau où toutes
  les lignes tombent ensuite sur leur total ; chacun est nommé et relu contre sa grille.
- **C5** : tout montant neuf sur une ligne qui ne tombe pas sur son total est nommé et
  relu contre sa grille.
- **C6** : chaque tableau changé est relu : les colonnes prises pour des actions sont
  nommées, et aucune n'est une colonne d'options ou de numéraire.
- **C7** : aucun doublon (nom, exercice) nouveau.
- **Refus** : un montant neuf qui n'est pas celui des colonnes publiées. Aucune règle
  n'est retouchée après lecture du panel neuf.

## Résultats (`scripts/measure_actions_intitules_restants.py`, 2026-12-16)

| | gelés | panel neuf (rangs 5901 à 6300) |
|---|---|---|
| tableaux | 4 945 | 209 |
| tableaux changés | 23 | 0 |
| lignes qui tombent sur leur total | 38 492 → 38 645 | 913 → 913 |

- **C0 tenu.** Constat relu en production le même jour : `ticker_governance("ULH")` sert
  14 987 $ d'honoraires à Grant E. Belanger, pour 58 346 $ publiés, et rien aux cinq
  administrateurs payés en numéraire seulement.
- **C2, C5 et C7 tenus** sur les deux panels.
- **C1 et C3 tels qu'écrits d'abord ne tiennent pas** ; réécrits avec R4, ils tiennent.
  Onze tableaux changent un montant servi : `KRMD`, `ULH`, `CNNE`, `CHCT`, `GNE`, `BBAI`,
  `HSTM`, `WNEB` (des honoraires payés en actions servis comme du numéraire), `SKYW`,
  `OCFC`, `MCS` (une seule de deux colonnes d'actions servie comme le tout : 917 000 $
  pour 3 055 000 $ chez le directeur général de `SKYW`).
- **C6 tenu** : les intitulés retenus sont nommés dans le JSON (`gained`, `titles`), aucun
  n'est une colonne d'options ou de numéraire. Les onze tableaux ci-dessus et les autres
  ont été relus contre leur grille.

## Limites

- **Le panel neuf ne porte aucun cas** : il montre l'absence de casse, pas que la règle
  est juste ailleurs que sur les gels.
- `fees_earned` à `null` veut dire ici « rien en numéraire » : chez `CHCT`, quatre
  administrateurs sur cinq ont tout pris en actions, et leurs honoraires sont dans
  `stock_awards`, comme l'émetteur l'intitule.
- `OCFC` ne sert toujours qu'un exercice sur trois.
- Refusés, inchangés : `ALLO`, `ORMP`, `BYRN`, `UEIC`, `NVTS`, `SHO`, `ARCT` (une ligne au
  moins que l'émetteur n'additionne pas lui-même, ou mal lue), `ENBP` (21 $ d'écart),
  `VNOM` et `FOXF` (une colonne d'attribution reste non lue), `NWBI`, `CPHI`, `JBHT`.
- `BC` et `FF`, hérités de D199, ne sont pas traités.
- Les intitulés qui ne tranchent pas, « Equity Awards » d'abord : D208-2.
