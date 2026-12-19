# D212-5 — le numéro de la résolution en chiffres romains, ou après « Number »

Sonde : `python -m scripts.measure_chiffres_romains` (rejoue la règle sur les textes gardés dans
`mesures/avis-conseil/`, hors dépôt) ; `--fetch neuf15` lit la SEC, une fois.
Sections 1 à 3 écrites le 2026-12-19, **avant** la lecture du panel `neuf15`.

## 1. Ce qui est relevé

Trois écritures du numéro, dans les circulaires déjà lues, que `_PROPOSAL_HEADING` ne reconnaît pas :

- « PROPOSAL IV » (`KENNAMETAL`, `NORWOOD`, Dorman) ;
- « ITEM II » (Hanover Insurance) ;
- « PROPOSAL NUMBER TWO » (`LANDSTAR`). La dette disait que Landstar écrit son intitulé sous la
  phrase du conseil : c'est vrai de son encadré, mais ses vrais titres sont au-dessus,
  « PROPOSAL NUMBER ONE - ELECTION OF DIRECTORS ». La cause est la même que les deux autres.

`KO`, nommée en tête de la dette, est réglée depuis D203-10.

## 2. Règle

Le texte est ramené en chiffres avant toute lecture ; titres, renvois et avis du conseil suivent
alors les règles existantes, sans en changer une.

1. « Proposal Number Two » se lit « Proposal No. Two ».
2. « Proposal IV », « Proposals II, III and IV », « Item II » se lisent en chiffres seulement si la
   circulaire titre ainsi au moins « I » et « II », et n'a **aucun** titre du même mot en chiffres
   ou en lettres. Les chiffres romains sont en capitales ; « X » seul dans un modèle de phrase
   (« Proposals X – X ») ne suffit pas.
3. Un intitulé servi qui ne dit aucun sujet de résolution (« How We Count the Votes », `NHI` ;
   « FOLD HERE • DO NOT SEPARATE », Marathon Bancorp) cède à un titre de ce numéro qui en dit un.
   La coche d'un résumé (« FOR ü Election of Directors », `LANDSTAR`) ne fait pas partie du titre.

La règle 3 vaut aussi pour les numéros en chiffres. Sur les 1 377 textes déjà lus elle change 23
intitulés, tous relus : 17 étaient faux ou coupés (« USING THE ENCLOSED PROXY CARD »), les six autres
disent la même chose autrement. Un titre réduit à « Shareholder Proposal » ne remplace rien.

## 3. Critères

- **C0** : `KENNAMETAL`, `NORWOOD` et `LANDSTAR` servent toutes leurs résolutions, sous les
  intitulés de la circulaire.
- **C1** : chaque résolution ajoutée au panel neuf, ou dont l'intitulé change, est relue contre le
  texte : le bon sujet sous le bon numéro, sans exception.
- **C2** : aucune vraie résolution retirée, ni sur le panel neuf ni sur les quatorze d'avant.
- **C3** : chaque avis du conseil ajouté ou changé est celui que le texte donne à ce numéro.
- **C4** : au moins huit sur dix des circulaires du panel neuf qui ne numérotent leurs titres que
  sous ces formes sont servies entières.
- Panel `neuf15` : 80 circulaires `DEF 14A` de **2026** parmi celles que la recherche plein texte
  de la SEC rend pour « Proposal III », « Item III Ratification » et « Proposal Number Two », moins
  celles déjà lues, tirées par numéro de dépôt, ouvert une fois. Un critère manqué est écrit ici,
  pas contourné. Si la règle est corrigée en le regardant, elle se juge sur `neuf16` (mêmes
  phrases, 2025), mêmes critères.

## 4. Panel `neuf15`, ouvert une fois : C1 manqué

80 circulaires de 2026, 37 de cette forme, dont 31 ne servaient **aucune** résolution. 118 retrouvées
au premier passage, aucune retirée (C2 tenu), avis justes (C3 tenu). Mais :

- **C1 manqué**, quatre intitulés faux : `INSE` n° 1 « C of our Annual Report » (l'« Item 1C » d'un
  10-K), `SNNF` n° 4 « STOCKHOLDER PROPOSALS AND NOMINATIONS », `CPIX` n° 1 (une phrase de la carte de
  vote), `IBCP` n° 4 « SUBMITTED FOR YOUR VOTE - » sans sujet ;
- une résolution absente : l'AFL-CIO Housing Trust servait la 1 et la 3, pas la 2, coupée après
  « TO » ;
- des titres en capitales coupés avant la suite (« ADVISORY VOTE ON APPROVAL », `CRI`).

Corrigé :

4. sous un numéro qu'edgartools ne sait pas lire, le titre numéroté du corps l'emporte sur le sien,
   qui vient d'un renvoi dans une phrase, sauf si le sien ne fait que prolonger ce titre ;
5. un titre en capitales continue si la ligne suivante commence par « OF », « FOR », « TO »… en
   capitales ; « ’S », « RESTATED » et « SUBMITTED FOR YOUR VOTE » en fin de ligne appellent la suite.
   « …, as Amended and Restated » est, lui, un titre fini.

La règle 5 vaut pour toutes les circulaires : sur les 1 457 textes lus, elle et la règle 3 changent
une cinquantaine d'intitulés, presque tous coupés (« RATIFICATION OF THE APPOINTMENT »), et aucun
numéro ni aucun avis. Corrigée en regardant ce panel, la règle se juge sur `neuf16` : mêmes phrases,
année **2025**, mêmes critères C1 à C4, ouvert une fois.

## 5. Panel `neuf16`, ouvert une fois : C1 manqué d'un numéro, corrigé

80 circulaires de 2025, 42 de cette forme, dont 34 ne servaient aucune résolution ; plus une seule
n'est vide. 130 résolutions ajoutées, 14 renommées.

- **C0 tenu** : Kennametal, Norwood et Landstar servent leurs trois résolutions.
- **C1 manqué** : `GLBZ` servait une n° 10 qui n'existe pas, lue dans le bulletin de vote jamais
  rempli (« FOR Proposals X – X and for every X YEARS on Proposal X »). Les 129 autres portent le bon
  sujet sous le bon numéro, mais pas toutes un intitulé entier : `MSBB` n° 2 « APPROVAL OF THE MERCER
  BANCORP, INC », `SMBC` n° 2 « ADVISORY (NON-BINDING) », `XELB` n° 2 « … RESTATED 2021 » sont coupés ;
  `NEWT` n° 1 et 3, `CXDO` n° 2 et `BANC` n° 1 débordent sur le texte voisin ; `AFBI` n° 4, un vrai
  vote de fréquence, n'a pas d'intitulé lisible et sort à `null`.
- **C2 tenu** : aucune résolution retirée, sur les dix-sept panels.
- **C3 tenu** : chaque avis ajouté a sa phrase du conseil. `PTOS` n° 6 perd un « pour » qui venait de
  la phrase de la n° 5 ; le conseil y écrit « a vote to approve », que nous ne lisons pas : `null`.
- **C4 tenu** : les 42 sont servies sans trou.

Corrigé : « X » ne vaut dix que si la circulaire titre une résolution « X ». Ce garde ne peut que
retirer un numéro ; rejoué sur les dix-sept panels, il ne change que `GLBZ`. Il n'a pas été jugé sur
un troisième panel neuf.

## 6. Décision et limites

Livré. 324 résolutions retrouvées sur les 1 535 textes, aucune retirée ; 82 circulaires muettes ne le
sont plus. Les intitulés coupés ou qui débordent restent ouverts, sous D212-10 : le numéro, le sujet
et l'avis y sont justes, la phrase ne l'est pas.
