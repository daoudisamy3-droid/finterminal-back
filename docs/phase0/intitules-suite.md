# D187 — les intitulés encore collés aux noms

Règles et critères écrits le 2026-12-14, **avant** la retouche et avant de lire le
panel G. Rejouer : `python -m scripts.measure_intitules_suite`.

## Les causes (lues dans les grilles déjà gelées)

| titre | servi | ce que porte la cellule |
|---|---|---|
| `FHN` | **quatre paies 2025 sous « D.B. Jordan »**, dont trois d'autres dirigeants | `H. DmuchowskiSEVP—Chief Financial Officer` : « SEVP » inconnu, la cellule finit par « Officer », elle passe pour un intitulé de la personne d'avant |
| `AM` | `Yvette K. Schultz (Sr.` | intitulé entre parenthèses, « (Sr. Vice President » |
| `AAON` | `Gary D. FieldsSpecial Advisor to the` | « Special Advisor » collé |
| `FLR` | `Alvin C. Collins Business` | « Business Group President » coupé à « Group » |
| `PACS` | `Jason MurrayDirector` | « Director » collé |
| `TFX` | `Cameron P. HicksCorporate` | « Corporate Vice President » coupé à « Vice » |
| `MKL` | `Michael R. Heatonformer`, `Simon Wilsonb` | « former » en minuscules ; lettre d'appel de note |
| `CVLT`, `CGNX` | `CCO`, `Head of Corporate M&A` | intitulé seul sur la ligne de l'exercice suivant |
| `BRKR` | `Bruker BioSpin Group` | suite de « President, » : la ligne d'avant finit par une virgule |

## Les règles (R9)

1. Coupent un nom collé, en plus de D185 : « SEVP », « Special Advisor »,
   « Business Group », « Corporate » devant « Vice President », « Director » collé
   sans espace, « former » collé sans espace devant une fonction.
2. La parenthèse coupe aussi sur « Sr. Vice », « Senior », « Executive », « Vice »,
   « EVP », « SVP ».
3. Un sigle de fonction en capitales (`C` + une à trois lettres + `O`), seul ou
   suivi d'une virgule, de « and » ou de « & », est un intitulé ; « Head of »
   aussi. « Cao » en minuscules est un nom et n'est pas touché.
4. Sur la ligne de l'exercice suivant, un « nom » neuf reste à la personne en cours
   si l'intitulé publié au-dessus finit par une virgule.
5. Une lettre minuscule finale est ôtée d'un nom seulement si la note de cette
   lettre, sous le tableau, cite le nom de famille sans elle (`MKL` : note « b »,
   « Mr. Wilson is paid in GBP »).

## Les panels

- **Vus** : les gels de gouvernance déjà commités.
- **G** (neuf) : sociétés de rang 1601 à 1800 de `company_tickers.json`, absentes
  de tout gel. Sa lecture « avant » est prise avant la retouche, sans être lue.

## Les critères

« Avant » = la chaîne de lecture en production (cache `v19`).

- **C0** contrôle : les dix titres du tableau montrent le défaut avant, plus après.
- **C2** : aucune ligne ni aucun montant perdu, ajouté ou changé.
- **C3** : aucun couple (nom, exercice) en double que la retouche aurait créé.
- **C4** : chaque nom servi après est écrit dans le tableau.
- **C5** : **chaque** nom changé, relu à la main dans sa cellule.
- **Refus** : une seule personne qui disparaît, ou une seule ligne donnée à la
  mauvaise personne, sur n'importe quel panel : la règle fautive n'est pas
  appliquée.
- Les intitulés restants sur G sont nommés ; aucune règle n'est retouchée après
  lecture de G.

## Hors périmètre, vu dans les mêmes grilles

- `LOAR` écrit prénom et nom sur deux lignes (`Glenn` / `D’Alessandro`) : les
  recoller demande une autre règle.
- `MKL`, `TFX`, `PACS`, `FHN`, `AM` : les exercices antérieurs, décalés d'une
  colonne entière, sont perdus, et `AM` et `PACS` servent un **exercice 2000** lu
  dans un montant (« 200,075 »). Dette D189.
