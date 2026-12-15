# D194-1 — des noms de dirigeants encore mêlés à une fonction

Causes, règles et critères écrits le 2026-12-15, **avant** la retouche et avant de
lire le panel J. Rejouer : `python -m scripts.measure_noms_colles_d194`.

D194 est découpée : ici les **noms**. Les paies non lues (`PARR` 2025 du directeur
général, salaire de `WSBC`) sont D194-2.

## Les causes (cases lues dans les gels déjà commités)

| titre | case publiée (début) | servi |
|---|---|---|
| `KALU` | `Advisor to the CEO; Former` | une personne « Advisor to the » |
| `BL` | `Founder & former Co-CEO` | une personne « Founder & former » |
| `QCRH`, `RDW`, `RXRX` | `…Helling, former CEO`, `Khan,current Chief` | nom suivi de « former » / « current » |
| `WEN`, `ONDS` | `Tanner (9) (former`, `Huston(6) (COO` | nom suivi d'une parenthèse |
| `DXPE`, `TRMK` | `YeeSecretary`, `Tate, Jr. Secretary` | « Secretary » collé |
| `TRMK`, `NWN`, `DNOW` | `Owens Treasurer and Principal`, `Berge Deputy General Counsel`, `Chang VP,` | début d'intitulé resté au nom |
| `VIR`, `TBBK`, `CBL` | `MBAExecutive`, `Egan(3) MD,`, `Lebovitz,Director,` | idem |
| `EFOR` | `Hanson \| Chief Executive Officer` | barre verticale au nom |

`PARR` (« Refining and Logistics » servi comme une personne) n'a pas la même
cause : le recollement de D177 est sauté pour tout le tableau parce que sa
première ligne (le directeur général) n'est pas du dernier exercice, celle de 2025
n'ayant pas été lue. Laissé à D194-2.

## Les règles

- **R1** : une case qui commence par « Advisor to » ou « Founder » est une ligne
  d'intitulé.
- **R2** : « former » / « current » après une virgule, et « (former », « (COO »,
  coupent.
- **R3** : « Secretary » collé à une minuscule ou après « Jr. », « Treasurer and
  Principal », « Deputy General Counsel », « VP, », « MD, » après un appel de
  note, « Executive » après « MBA », « Director, » après une virgule coupent.
- **R4** : la barre verticale coupe et se retire.

## Les panels

- **Vus** : tous les gels de gouvernance déjà commités.
- **J** (neuf) : sociétés de rang 601 à 1000 de `company_tickers.json`, absentes
  de tout gel. Sa lecture « avant » est prise avant la retouche, sans être lue.
  Deux premiers tirages (rangs 2901 à 3100, puis 601 à 760) n'ont rien écrit,
  moins de 20 tableaux ; aucune de leurs grilles n'a été lue.

## Les critères

- **C0** : les seize titres du tableau (`PARR` exclu) servent le nom seul.
- **C1** : aucun montant, aucune ligne perdue ou ajoutée ; seuls des noms et des
  intitulés changent.
- **C2** : chaque nom servi après est écrit dans le tableau.
- **C3** : aucun couple (nom, exercice) en double créé par la retouche.
- **C4** : chaque nom changé, sur les deux panels, est relu à la main.
- **Refus** : une personne qui disparaît ou une ligne donnée à la mauvaise
  personne : la règle fautive n'est pas appliquée. Aucune règle n'est retouchée
  après lecture du panel J.

## Résultats (2026-12-15)

| | vus | J (neuf) |
|---|---|---|
| tableaux lus | 1 580 | 24 |
| tableaux changés | 21 | 0 |

- **C0 tenu** : les seize titres servent le nom seul (test, rouge avant).
- **C1, C2, C3 tenus** : aucun montant ni ligne changé, chaque nom écrit dans le
  tableau, aucun doublon.
- **C4 tenu** : chaque nom changé relu, aucune personne ne disparaît. Au-delà des
  seize, cinq tableaux visés par aucune ligne sont corrigés aussi (`ATRO`, `SXC`,
  `FELE`, `TXNM`, `SEZL`, `TSN` : « VP » ou « former » retirés du nom).
- **Limite** : J ne porte que 24 tableaux et aucune des formes visées ; il montre
  qu'il n'y a pas de casse, pas que les règles couvrent des formes neuves.
- **Restent** (D194-2) : `PARR` (« Refining and Logistics », paie 2025 du
  directeur général), salaire de `WSBC`, et les intitulés de `WERN`, `MRVI`, `HE`,
  `GEO`, dont les grilles gelées ne rendent aucune ligne.
