# D212 : un pourcentage servi comme un nombre de voix

Causes et règles tirées du panel de travail le 2026-12-16 ; critères écrits le même jour,
règles figées, **avant** de lire le panel neuf.
Rejouer : `python -m scripts.measure_voix_pourcentages`.

## Constat

`ticker_governance("KO")` sert `against` **4.24** pour Herb Allen, à côté de 3 070 951 760 voix
pour. Le 8-K publie 135 974 332 voix contre, et 4,24 dans la colonne suivante, « % AGAINST ».
L'intitulé porte les deux mots, et la lecture reconnaissait « against » avant « % » : la
seconde colonne écrasait la première. `results_total` vaut 12 alors que l'assemblée a voté
19 résolutions : les sept autres, une ligne par sorte de voix avec son pourcentage à côté,
n'étaient pas lues, et rien ne le disait.

Panel de travail : 502 sociétés lues, 365 ont un 8-K 5.07, 1 264 tableaux qui parlent de voix.

| cause | titres | effet |
|---|---|---|
| « % AGAINST » pris pour la colonne des voix, sans signe % dans les cases | `KO` | voix contre fausses |
| seconde colonne « % » (celle des voix retenues) prise pour le pourcentage favorable | `AXTI`, `ESE` | `pct_published` 1,74 au lieu de 98,26 |
| numéro de résolution « (2) » devant le libellé, pris pour les voix pour | `HIW` | 2 voix pour, tout décalé d'un cran |
| une ligne par sorte de voix, avec pourcentages ou ligne de titre | `KO`, `AMC`, `NEO`, `ALK`, `BC`, `HOPE`, `RBCAA` | résolutions absentes |

Une décimale n'est **pas** un signe d'erreur : `KLAC`, `DIOD`, `XENE` et `VERX` publient
réellement des fractions de voix. Aucune règle ne porte donc sur la valeur.

## Règles

- **R1** : un intitulé qui porte « % » ou « percent » est une colonne de pourcentages, quel que
  soit l'autre mot qu'il contient.
- **R2** : `pct_published` est la première colonne de pourcentages qui ne nomme ni les voix
  contre, ni les retenues, ni les abstentions, ni les actions émises (« outstanding »). Le
  signe % peut n'être que dans l'intitulé. De plusieurs sans intitulé, aucun n'est servi.
- **R3** : une colonne de voix répétée ne remplace jamais la première.
- **R4** : un petit nombre (sous 100) en tête de ligne, suivi d'un texte, est un numéro de
  résolution. La ligne est alors rangée sans lui, ou comptée dans `rows_not_read`.
- **R5** : un tableau d'une ligne par sorte de voix peut porter une ligne de titre et des
  pourcentages après le nombre. Il est refusé si une sorte y paraît deux fois.

## Critères

Avant et après les règles, sur le panel de travail (rangs `[0:2500:5]` de la liste de la SEC),
puis sur un **panel neuf** (rangs `[2:2500:5]`), jamais lu.

- **C0** : `KO` sert 19 résultats, Herb Allen à 135 974 332 voix contre et 95,76 %.
- **C1** : toute valeur déjà servie qui change est relue contre son tableau, et la nouvelle est
  sous son intitulé.
- **C2** : chaque nombre servi est écrit dans le tableau d'où il vient.
- **C3** : aucune ligne servie avant ne disparaît, sauf si elle était fausse (comptée alors dans
  `rows_not_read`).
- **C4** : après les règles, aucun résultat n'a une voix non entière sous 100 à côté d'une autre
  au-dessus de 100 000.
- **Refus** : une voix mal rangée. Aucune règle n'est retouchée après lecture du panel neuf sans
  un panel de plus.

## Résultats (`scripts/measure_voix_pourcentages.py`, 2026-12-16)

| | panel de travail | panel neuf |
|---|---|---|
| sociétés lues, dont avec un 8-K 5.07 | 502, 365 | 500, 367 |
| tableaux gelés | 1 264 | 1 238 |
| résultats servis | 3 238 → 3 268 | 3 212 → 3 240 |
| titres dont une voix servie était fausse | 2 (`KO`, `HIW`) | 0 |
| titres dont seul le pourcentage change | 2 (`AXTI`, `ESE`) | 2 (`MSFT`, `POST`) |
| titres qui gagnent des résolutions | 8 | 7 (`IBM`, `PYPL`, `BY`, `AOS`, `PEGA`, `CRVL`, `IMKTA`) |

- **C0 tenu** : `KO` sert 19 résultats, Herb Allen à 135 974 332 voix contre et 95,76 %, lu sur
  le document entier.
- **C1 tenu** : `MSFT` gagne un pourcentage écrit sans signe % ; `POST` en perd trois, qui
  portaient sur toutes les actions émises (R2). Les autres sont au tableau des causes.
- **C2 et C4 tenus**, sur les deux panels.
- **C3 tenu** : une ligne de `HIW` (commissaire aux comptes, 2 voix pour) passe dans
  `rows_not_read` ; sa case des non-votes est vide, et on ne devine pas laquelle manque. `PFG`
  et `BY`, dont les lignes numérotées étaient toutes refusées, sont servis.
- **Le panel neuf ne porte aucune voix fausse** : il montre que les règles ne cassent rien et
  rendent des résolutions, pas que le cas de `KO` est fréquent (1 titre sur 732).
- **Trouvé en gelant** : une cellule qui ne porte qu'une virgule (adresse de la page de garde,
  `HOPE`) faisait lever la lecture d'un nombre. La règle R5 l'aurait exposée en service : corrigé
  avant, avec son test. R2 a été complétée (« outstanding », plusieurs pourcentages) sur le panel
  de travail, avant la lecture du panel neuf.

- **Titres détenus et suivis** (`TTAN`, `EOG`, `TMDX`, `RS`, `MPWR`, `BSX`, `ADBE`, `PODD`,
  `NAVN`) : lus en direct avant et après, résultats identiques. `RIO` et `AIXA` ne déposent
  pas de 8-K.

## Limites

- Restent non lus, sans que le bloc le dise : plusieurs résolutions dans un même tableau (`PFE`,
  `DIOD`, `VLO`, `TGT`), un pourcentage seul sur sa ligne (`NWSA`), une ligne « Vote Results »
  (`DXPE`), des phrases en guise d'intitulés (`WTS`), et `DE`, `EME`, `DTE`, `JBHT`, `PEGA`,
  `PRGS`, non relus un par un. Suite : D214.
- Des libellés portent encore l'issue ou ne nomment rien : « John Collison Elected » (`MSFT`),
  « Shares Voted » (`ORI`). Antérieur à ce lot. Suite : D214.
