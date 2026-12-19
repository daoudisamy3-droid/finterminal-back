# D203-26 (3) : l'annuelle cachée par une convocation, quand l'index ne suffit pas

Suite de `mauvaise-circulaire.md` (D203-18). Règle et critères écrits le 2026-12-19 **avant** de lire un document.
Rejouer : `python -m scripts.measure_circulaire_lue`.

## Constat

D203-18 choisit la circulaire sur l'index seul, et laisse trois trous connus : un rapport annuel glissé entre
l'annuelle et la convocation (`ATCH`, `BENF`, `BRTX`, `FEED`, `NSLR`, `WETH`), une annuelle jamais balisée, et une
convocation ou un complément balisés (`JAGX`, `CCAQ`, `OPK` en 2024). L'index ne dit pas ce qu'est un document ; son
texte le dit.

## Règle

- **R1, quand lire** : la dernière `DEF 14A` n'est pas balisée, n'est pas celle d'un fonds (`811-`, `814-`), et une autre
  `DEF 14A` ou `DEFR14A` a été déposée au plus 300 jours avant elle, ou après elle. Sinon rien n'est lu et rien ne change.
- **R2, ce qu'on lit** : dans les 20 000 premiers caractères, les mentions d'assemblée annuelle et d'assemblée
  extraordinaire ; dans tout le texte, « summary compensation table ».
  *Annuelle* : un tableau de paie, et au moins autant de mentions « annual » que « special ».
  *Convocation* : aucun tableau de paie, et plus de mentions « special » que « annual ».
- **R3, le choix** : si la dernière est une annuelle, elle est prise. Si c'est une convocation, on lit les autres (d'abord
  celle que D203-18 choisit, puis de la plus récente à la plus ancienne, trois au plus) et la première annuelle est
  prise. Dans tout autre cas, le choix de D203-18 reste.
- **R3 bis** (ajoutée après le panel 2026, avant d'ouvrir 2024) : si la dernière est une annuelle mais que D203-18 a
  choisi une autre annuelle, ce choix reste. `INTC`, `GT`, `MRBK` et `SUIG` déposent l'annuelle puis, au plus neuf jours
  après, sa révision complète et balisée : la première écriture quittait la révision.
- **R4** : un document illisible ou une SEC muette laisse le choix de D203-18.

## Panels

Le gel de D203-18 (`mauvaise-circulaire-panels.json`). **2026** sert à mettre au point : ses cas sont nommés plus haut.
**2024** est le panel neuf : les documents de ses sociétés au choix inchangé n'ont jamais été lus. La règle ne se retouche
pas après l'avoir ouvert.

## Critères

- **C0** : les six sociétés au rapport glissé, `JAGX` et `CCAQ` passent à une circulaire annuelle, ou la raison est nommée ;
  `OPK` en 2024 sert son annuelle ; `MOD`, `FFAI`, `ANVS`, `JSPR`, `LKFN` gardent le choix de D203-18 ; `ATXG`, `ELAB`, `RHEP`,
  `VTSI` gardent leur nouvelle annuelle.
- **C1** : pour chaque société dont le choix change, dans les deux panels, le début du document écarté est relu : aucun
  n'est la circulaire annuelle d'un exercice plus récent que celui du document pris.
- **C2** : sur quinze sociétés changées au plus (2026), la chaîne complète sert des dirigeants chez au moins 85 %, et
  aucune n'en sert moins qu'avant.
- **C3** : trois documents lus au plus en dehors de la dernière ; le temps ajouté est mesuré.
- **Refus** : une seule société à qui la règle ferait servir un exercice plus ancien que celui qu'elle sert aujourd'hui.

## Résultats (2026-12-19)

Règle non retouchée après l'ouverture de 2024 (`circulaire-lue.json`, textes dans `circulaire-lue-2026.json` et
`circulaire-lue-2024.json`, chaîne dans `circulaire-lue-lecture.json`).

| Critère | Résultat |
|---|---|
| C0 | tenu : `ATCH`, `BENF`, `BRTX`, `FEED`, `WETH` et `JAGX` passent à leur annuelle, `OPK` aussi en 2024. `NSLR` ne change pas (fonds, dossier `814-`), `CCAQ` non plus (ses deux circulaires sont des convocations). Les cinq témoins de D203-18 et les quatre nouvelles annuelles ne bougent pas |
| C1 | tenu : 26 sociétés changent sur 192 lues en 2026, 73 sur 351 en 2024. Les 99 documents écartés sont 98 convocations et le complément d'`OPK`. Chacun a été contrôlé par un extrait et par le compte de ses mentions d'élection et d'auditeurs, huit relus plus avant ; aucun n'est une annuelle |
| C2 | tenu : 14 sociétés sur 15 servent des dirigeants, contre 0 avant ; aucune n'en perd. `ABVC` reste à 0 (tableau non lu, cause non cherchée) |
| C3 | tenu : trois autres documents au plus, 0,86 s en médiane, 1,7 s au 95e centile, 4,4 s au pire, attente du débit comprise (456 lectures, panel 2026) |

## Limites

- Une dernière circulaire balisée n'est pas relue, même si elle convoque une assemblée extraordinaire : non mesuré.
- Au-delà de 300 jours entre l'annuelle et la convocation, rien n'est lu.
- `HCTI`, `HOST`, `MDCX`, `TSGB`, `AGXI`, `BNBX` et deux coquilles d'acquisition : la dernière est une convocation, l'autre
  circulaire ne porte pas le titre « summary compensation table ». Rien ne change.
- `FLNT` en 2026 : la dernière ne tranche pas (ni paie, ni convocation extraordinaire), son annuelle de la veille reste cachée.
- L'API s'arrête à 6 s de lecture et garde alors le choix de l'index, sans cacher la réponse sept jours.
