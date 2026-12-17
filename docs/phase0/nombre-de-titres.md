# D210-5 : un nombre d'actions servi comme des dollars, un montant servi comme un nom

Causes et règles tirées des gels le 2026-12-17 ; critères écrits le même jour, règles figées,
**avant** de lire le panel neuf.
Rejouer : `python -m scripts.measure_nombre_de_titres`.

## Constat

La dette annonçait deux tableaux **refusés** (`GLPI`, `RGR`) et un risque. Rejouées, les 2 471
grilles d'administrateurs gelées montrent que le risque était déjà **en production** :

| défaut servi | titres | exemple |
|---|---|---|
| des titres détenus servis comme des dollars | `CHRW`, `ATOS`, `VTVT` | Shu-Chih Chen (`ATOS`, relu au MCP le 2026-12-17) : 41 055 options détenues pour 107 563 $ reçus |
| un montant servi comme **nom** | `AROW`, `DXYN`, `METC`, `CCFN`, `ISBA` | `AROW`, relu au MCP : « 116,465 » à la place de Tenée R. Casaccio |

Deux causes, toutes deux dans la reconnaissance des colonnes par edgartools :

- de deux colonnes « Stock Awards » ou « Option Awards », il garde la **dernière**. C'est
  souvent celle des titres détenus à la clôture (« Option Awards Outstanding »), après le total ;
- toute colonne qui dit « director » est pour lui celle des **noms**, et il garde aussi la
  dernière : « Total Director Compensation », « Director's Restricted Stock Awards », « Fees
  deferred under Directors Plan ».

## Règles

- **R1** : une colonne d'attributions qui compte des titres est écartée : « number of »,
  « unvested », « … outstanding », « … held », sans « $ ». « # » seul ne suffit que si une autre
  colonne porte la même attribution : `SGI` écrit « Stock Awards # » au-dessus de ses dollars, et
  `MHK` « Total(#) » au-dessus de son total.
- **R2** : après la colonne des noms, « director » n'en désigne pas une seconde ; avec « total »
  et sans « fee », c'est le total.
- **R3** : une ligne dont le « nom » n'a aucune lettre n'est jamais servie.
- **R4** : R1 et R2 ne jouent que si rien n'est servi ou si une ligne ne tombe pas sur son total.
  Le tableau relu n'est gardé que si chaque ligne changée retombe sur son total, avec les mêmes
  noms et sans changer un total servi ; si rien n'était servi, entier ou pas du tout. Lues
  partout, elles ôtaient ses honoraires à `ARR` et servaient « Chairman of the Board » comme une
  personne chez `AIM` : mesuré sur les gels, d'où R4.

## Critères

Le panel neuf est cherché **par la forme** (recherche plein texte de la SEC, huit phrases, trente
sociétés par phrase, circulaires du 2025-12-17 au 2026-12-16) parmi les sociétés jamais gelées ni
relues par les lots de gouvernance : au hasard, la forme ne touche qu'un tableau sur deux cents.
Chaque circulaire est lue entière, avec la chaîne d'avant le lot et la nouvelle.

- **C0** : lus en direct à la SEC, `ATOS`, `VTVT`, `GLPI` et `RGR` servent chaque administrateur
  sur son total.
- **C1** : aucun tableau dont chaque ligne tombait sur son total ne change, gels et panel neuf.
- **C2** : chaque tableau changé du panel neuf est relu contre sa circulaire : chaque montant est
  sous son intitulé en dollars, chaque nom est une personne.
- **C3** : aucun total servi ne change, et toute ligne ajoutée ou changée tombe sur son total.
- **C4** : sur le panel neuf, plus aucun nombre de titres servi comme un montant, ni montant servi
  comme un nom. Les lignes servies hors de leur total sont relues une par une.
- **C5** : la relecture ajoute moins de 3 s au pire (plafond de 18 s de la route).
- **C6** : le panel neuf porte au moins trois tableaux corrigés ou retrouvés ; sinon la règle n'est
  pas prouvée hors des gels, et c'est dit.
- **Second panel** (`neuf_2`), écrit après le premier et avant d'être lu, règles **inchangées** :
  le premier ne portait que 63 circulaires et une seule colonne de titres, trop peu pour juger.
  Celui-ci prend toutes les sociétés dont un lot précédent servait déjà les administrateurs sans
  geler leur tableau : cette règle ne les a jamais vues, et rien ne les choisit pour leur forme.
  Mêmes critères C1 à C6.
- **Refus** : un seul montant faux ajouté. Aucune règle n'est retouchée après lecture du panel
  neuf sans un panel de plus.

## Résultats (`scripts/measure_nombre_de_titres.py`, 2026-12-17)

| | gels | panels de D210 | premier panel neuf | second panel neuf |
|---|---|---|---|---|
| tableaux ou circulaires | 2 471 | 1 193 | 63 | 870 |
| servis faux, corrigés | 8 (`CHRW`, `ATOS`, `VTVT`, `AROW`, `DXYN`, `METC`, `CCFN`, `ISBA`) | 0 | 0 | 1 (`CCI`) |
| absents, retrouvés | 3 (`EVH`, `BCIC`, `NNDM`) | 2 (`GLPI`, `RGR`) | 0 | 0 |
| tableaux justes qui changent | 0 | 0 | 0 | 0 |

- **C0 tenu**, lu en direct : `ATOS`, `VTVT`, `GLPI`, `RGR`, et les dix autres titres du tableau.
  Chaque administrateur des quatorze sociétés tombe sur son total. `METC` sortait vide sur sa
  grille gelée ; sur la page, ses huit administrateurs sont servis.
- **C1 tenu** : aucun tableau déjà juste ne change. Vérifié aussi en direct sur `EOG`, `CRWD`,
  `TMDX`, `TTAN`, `ARDX`, `BSX`, `ADBE`, `PODD`, `NAVN`, `RS`, `MPWR`.
- **C2 et C3 tenus** : le seul tableau changé du second panel est Crown Castle (`CCI`) : « 541,435 »
  redevient P. Robert Bartolo, 135 000 + 379 990 + 26 445 = 541 435. Ses douze lignes tombent sur
  leur total, et aucun total servi ne change.
- **C4 tenu** sur les 933 circulaires : aucun montant servi comme un nom, et aucun tableau à colonne
  de titres ne porte une ligne qui dépasse son total.
- **C5 tenu** : 1,4 s de plus au pire (`CITR`), moins de 0,7 s ailleurs. Le relevé du panel
  affiche 7 s (`BLK`), pris sous charge parallèle ; les temps retenus ici sont mesurés seuls.
- **C6 MANQUÉ, deux fois** : aucun cas au premier panel, un seul au second, pour trois demandés. Et
  ce cas prouve R2 (les noms), pas R1 (les titres) : **hors des gels, R1 n'a pas de cas neuf**. La
  forme est rare, et ses porteurs étaient déjà gelés. R4 borne le risque : rien ne change sans
  retomber sur le total publié.

## Limites

- `AROW` : « Dividends Paid on Unvested Restricted Stock Awards » (1 442 $) est compté avec les
  actions reçues, parce que son intitulé les nomme. Le total est juste, ce partage est le nôtre.
- `AIM` reste vide, relu en direct. `PTC` l'est sur sa grille gelée (« Janice Chaffin | Board
  Chair ») ; non vérifié en direct.
- 16 des 870 sociétés du second panel ont une ligne hors de son total. Ce lot ne les
  change pas, et leur cause n'a pas été cherchée (`AMN`, `BRX`, `CRH`, `CVS`, `EXC`, `FMCB`,
  `MSEX`, `RPRX`, `SCHW`…). Elles sont laissées à D210-6.
- R1 et R2 ne valent que pour les administrateurs ; les tableaux de dirigeants ne sont pas touchés.
