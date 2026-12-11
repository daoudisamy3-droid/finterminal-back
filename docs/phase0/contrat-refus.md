# D149 — contrats bien nommés refusés en production

Critères écrits le 2026-12-11 à 12:51 UTC, avant la collecte du script.

## Ce qui est relevé au MCP (`markets_commodities`)

| appel | cours datés | refusés |
|---|---|---|
| 12:16 (vérification de D148) | — | `BZ=F` |
| 12:47 | 12:34 | `SI=F`, `CL=F`, `BZ=F`, `HG=F`, `ZC=F` |
| 12:51 | 12:40 | `BZ=F` |

## Question et critères

Le script rejoue la chaîne de l'application depuis le poste, tours de suite,
neuf symboles en parallèle, sans cache.

- R1 : si des refus hors désaccord apparaissent puis disparaissent au tour
  suivant, la panne est passagère à la source et une reprise se justifie.
- R2 : sans aucun refus de ce genre, la panne n'est pas reproduite d'ici : la
  seule preuve de son caractère passager est le tableau ci-dessus, et la branche
  prise en production reste à lire au MCP.

## Ce qui a été lu

- 12:51:57 à 12:52:48, 40 tours : `BZ=F` seul refusé, 40 fois, 9 réponses sur 9.
  Ce relevé a été écrasé par le suivant, le script réécrivant son fichier.
- 12:54:40 à 12:55:08, 40 tours, à la suite de trois tours de contrôle (gel
  `contrat-refus.json`) : au 23e tour, **les neuf contrats refusés ensemble** sur
  « Too Many Requests. Rate limited. » (`.info` illisible), puis les 17 tours
  suivants ne rendent plus aucun symbole.

## Verdict

La branche « lecture en échec » est reproduite, et par une limite de débit de la
source — provoquée ici par la rafale de la sonde. **Que la production ait pris
cette branche à 12:47 n'est pas établi.** R1 n'est pas tenu tel qu'écrit (la
disparition au tour suivant n'a pas été vue) ; le caractère passager vient du
tableau du MCP (4 refus à tort, plus aucun 6 minutes après au plus).

D'où : la branche prise est servie (`futures_contract_refusal`), un refus de
lecture est gardé 60 s au lieu de 300, et il est repris une fois, **sauf** sur la
limite de débit, où redemander aussitôt ne ferait qu'ajouter un appel. L'effet
de la reprise en production n'est pas mesuré.
