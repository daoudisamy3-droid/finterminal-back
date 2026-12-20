# D234 : les cumuls de 12, 16, 24, 28 et 36 semaines

Protocole écrit et commité **avant** la lecture de l'archive et de Yahoo (§1 à
§4) ; les résultats sont ajoutés après, sans toucher aux seuils.

    python -m scripts.measure_cumuls_semaines --extract   # relevé sur l'archive SEC
    python -m scripts.measure_cumuls_semaines --fetch     # gel Yahoo
    python -m scripts.measure_cumuls_semaines             # relit et juge

## 1. Le défaut

`xbrl_ttm` ne lit un cumul de 10-Q que s'il dure 80 à 100, 170 à 195 ou 260 à
285 jours. Les trimestres de `PEP` durent 12 semaines : ses cumuls de 24 et 36
semaines (168 et 252 jours) ne sont pas vus. Deux effets :

- la fenêtre s'arrête au premier trimestre, et sort refusée une fois trop vieille ;
- **avant** ce refus, elle est servie comme la dernière alors qu'un 10-Q plus
  récent est déposé. Un premier trimestre de 16 semaines (111 jours) n'est pas vu
  non plus : c'est alors l'exercice clos qui sort « dernier rapport déposé ».

## 2. La règle candidate

Dans `xbrl_ttm` seulement, un cumul de 10-Q strict qui commence au lendemain de
la clôture est lu dès qu'il dure de **80 à 285 jours**, sans trou entre les trois
fourchettes. Les cinq preuves de D228 ne changent pas (même balise, même dépôt,
même durée à 10 jours près, comparatif d'origine concordant, pas d'échelle de
mille). Les fourchettes de `xbrl_quarters`, donc les trimestres servis par
`ticker_fundamentals`, ne bougent pas.

## 3. Ce qu'on compte

Sur les 5 804 émetteurs du relevé de D228 (même archive, 2026-11-23) :

- ceux qui ont, depuis leur dernière clôture, au moins un cumul hors des trois
  fourchettes. Pour tous les autres, les deux règles lisent les mêmes lignes :
  la sortie est identique par construction ;
- pour ceux-là, les cinq postes avant et après.

Contre Yahoo : tous ceux d'entre eux cotés NYSE ou Nasdaq dont une case change,
pas un tirage. Comme à D228, une case n'est jugée que si l'exercice concorde déjà
(1 % ou 1 M$). Yahoo range ces clôtures à une fin de mois voisine : l'arrêté
retenu est le plus proche, à 20 jours au plus.

## 4. Critères, fixés avant la lecture

| critère | quoi | seuil |
|---|---|---|
| C1 | cases changées, comparables, concordantes avec Yahoo | ≥ 95 % |
| C2 | nombre de ces cases | ≥ 30 |
| C3 | `PEP`, résultat net douze mois : arrêté au 10-Q de septembre 2026, concordant | oui |
| C4 | cases servies avant et refusées après sans qu'un 10-Q plus récent l'explique | 0 |
| C5 | résultat net prouvé chez les émetteurs concernés, actif ≥ 1 Md$ | ≥ 80 % |

C1, C2, C3 et C4 tiennent : la règle est codée. C5 tombe seul : codée, la
couverture est écrite. C1, C3 ou C4 tombe : rien n'est codé. C2 tombe seul :
non tranché, rien n'est codé.

## 5. Premier protocole : non tranché (lu le 2026-12-20)

13 émetteurs sur 5 804 ont un tel cumul, 6 changent : `PEP`, `DPZ`, `BRID`, `FDX`,
`FDXF`, `QVCG`. C2 échoue (3 cases comparables pour 30) et C3 aussi
(`not_same_close`). La cause est dans mon protocole : Yahoo range le 5 septembre
au 30, soit 25 jours pour 20 admis. Les valeurs, elles, sont déjà vues (`PEP`
10 896 M$ des deux côtés) : elles ne peuvent plus servir à juger.

## 6. Second protocole, écrit et commité avant sa lecture

    python -m scripts.measure_cumuls_semaines_rejeu --replay   # archive SEC
    python -m scripts.measure_cumuls_semaines_rejeu --fetch    # trimestres Yahoo
    python -m scripts.measure_cumuls_semaines_rejeu            # relit et juge

La règle candidate du §2 ne change pas. On rejoue le passé : pour chaque 10-Q dont
un cumul est hors des fourchettes et finit depuis décembre 2025, on ne garde que
les faits déposés ce jour-là au plus tard, et on calcule les cinq postes. Les
arrêtés déjà lus au §5 sont **exclus**. Témoin : la somme des quatre trimestres de
Yahoo qui finissent au même mois (la règle de D228). Une case n'est jugée que si
l'exercice concorde déjà, comme avant.

| critère | quoi | seuil |
|---|---|---|
| E1 | cases neuves, comparables, concordantes | ≥ 95 % |
| E2 | nombre de ces cases | ≥ 30 |
| E3 | cases servies avant et refusées après sans 10-Q plus récent, rejeu compris | 0 |

Les trois tiennent : la règle est codée. Sinon rien n'est codé, et il n'y aura pas
de troisième protocole sur ces mêmes titres.

## 7. Second protocole : trop peu de cases (lu le 2026-12-20)

E1 passe (21 cases sur 22, 95,45 %) et E3 aussi (aucune case perdue). **E2 échoue** :
22 cases pour 30. Yahoo ne garde que quelques trimestres, donc 42 cases n'ont pas
quatre trimestres en face. Le seul écart est le résultat opérationnel de `DPZ`
(981 M$ contre 969). Conformément au §6, rien n'est codé sur cette lecture, et ces
titres ne jugent plus rien.

## 8. Troisième protocole, écrit et commité avant sa lecture

    python -m scripts.measure_cumuls_semaines_depots

Ce qui manque est le nombre, pas la concordance. Il se prend sur **d'autres
émetteurs** (tous ceux des §5 et §7 sont exclus) et sans Yahoo : jusqu'en 2020 les
10-K publiaient le quatrième trimestre isolé, donc quatre trimestres isolés
contigus et publiés donnent les douze mois sans aucun cumul. Toute l'archive,
toutes les années, résultat net et résultat opérationnel (un flux de trésorerie
n'est jamais publié par trimestre isolé). La règle est celle du §2, rejouée avec les
seuls faits déposés au jour du 10-Q. Concordance : 1 %, sans tolérance en dollars.

| critère | quoi | seuil |
|---|---|---|
| F1 | cases concordantes | ≥ 95 % |
| F2 | nombre de cases | ≥ 30 |
| F3 | nombre d'émetteurs | ≥ 5 |

Les trois tiennent, avec E1 et E3 déjà passés : la règle est codée. Sinon, seul le
refus est codé : un 10-Q plus récent dont le cumul n'est pas lu rend `null`,
jamais l'ancienne fenêtre.

## 9. Résultats du troisième protocole (lus le 2026-12-20)

| critère | mesuré | verdict |
|---|---|---|
| F1 | 177 cases concordantes sur 181, **97,79 %** | passe |
| F2 | 181 cases | passe |
| F3 | 22 émetteurs | passe |

Durées jugées : 44 cumuls de 16 semaines, 75 de 24, 62 de 36. Dix autres cases sortent
refusées par les preuves de D228 (comparatif retraité ou absent), comme prévu. Les
quatre écarts (CIK 1563407, 1584701, 1852633 deux fois) vont de 1,4 à 13,8 % ; leur
cause n'est pas cherchée. **Décision : la règle est codée.**

Trois protocoles pour une règle : le premier avait un défaut d'appariement, le
second trop peu de cases. La règle n'a pas bougé, et chaque lecture a porté sur
des cases neuves.

**Effet au 2026-11-23** (§5) : 6 émetteurs sur 5 804 changent. `PEP`, `DPZ` et
`BRID` avancent de deux trimestres, `FDX` et `FDXF` (un cumul de quatre mois) d'un
arrêté. `QVCG` perd sa fenêtre du 30 juin : un 10-Q plus récent existe, sans
comparatif dans le même dépôt. Sept autres (`KR`, `ACI`, `FLO`, `AAP`, `CAVA`,
`JACK`, `RRGB`) ont un premier trimestre de 16 semaines : rien ne change pour
eux ce jour-là, mais entre ce dépôt et le suivant c'est l'exercice clos qui sortait
« dernier rapport déposé ».

## 10. Ce que ça ne fait pas

- Les trimestres isolés servis par `ticker_fundamentals` (`quarters_10q`) gardent
  leurs fourchettes : un premier trimestre de 16 semaines y manque encore (D235).
- Quelques mois du calendrier seulement sont observés dans l'archive du
  2026-11-23 ; `COST` et `AZO`, entre deux exercices ce jour-là, n'y changent pas
  mais sont dans le rejeu (§7).
