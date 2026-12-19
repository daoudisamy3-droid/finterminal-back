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
