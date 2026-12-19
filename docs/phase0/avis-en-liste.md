# D212-10 — l'avis du conseil donné en liste, et l'intitulé coupé à « Inc. »

Sonde : `python -m scripts.measure_avis_en_liste` (rejoue la règle sur les textes gardés dans
`mesures/avis-conseil/`, hors dépôt) ; `--fetch neuf17` lit la SEC, une fois.
Sections 1 à 3 écrites le 2026-12-19, **avant** la lecture du panel `neuf17`.

## 1. Ce qui est relevé

`ticker_governance("TMDX")` (suivi), relu au MCP le 2026-12-19 : la résolution n° 3 sort « Amendment
to the TransMedics Group, Inc. », sans avis. La circulaire écrit « … Inc. Amended and Restated 2019
Stock Incentive Plan », et le conseil donne ses quatre avis en liste (« Our Board recommends that you
vote: FOR … (Proposal 3) »).

Compté sur les 1 538 circulaires déjà lues (5 152 résolutions) :

- 538 résolutions sans avis, hors votes de fréquence ; 97 d'entre elles sont dans une circulaire où
  le conseil donne une liste ;
- 67 intitulés finissent par l'avis de la colonne voisine (« Say on Pay … FOR », AbbVie), dont 16
  sans avis servi ;
- 35 intitulés s'arrêtent sur une abréviation, dont une vingtaine avant le nom du plan.

## 2. Règle

1. « The Board recommends that you vote: », puis des lignes « FOR … » ou « AGAINST … ». Une ligne qui
   nomme **une** résolution vaut pour elle, sauf dans une condition (« if there are not sufficient
   votes in favor of Proposal 1 », Harvard Bioscience). Sans aucun numéro, la liste ne vaut que si elle compte
   autant de lignes que la circulaire de résolutions, chacune partageant un mot de sujet avec le
   titre de même rang ; un ajournement ne répond qu'à un ajournement. Une fréquence choisie ne compte
   pas, les cases du bulletin non plus.
2. L'avis écrit au bout de la ligne d'un titre numéroté vaut pour ce titre, et quitte l'intitulé. Un
   titre tout en capitales qui finit par « FOR » est coupé, pas conseillé.
3. Ces deux lectures ne servent que si aucune phrase du conseil n'a donné d'avis à ce numéro. Deux
   avis contraires : `null`.
4. Un intitulé qui approuve ou modifie quelque chose et s'arrête sur « Inc. », « Corp. »… va jusqu'au
   document qu'il nomme (plan, statuts, accord), lu sous son numéro, sinon seulement si le texte n'en
   porte qu'un.

## 3. Critères

- **C0** : `TMDX` n° 3 sort avec le nom du plan et « pour » ; AbbVie 2024 et 2026 ont tous leurs
  avis hors fréquence, les propositions d'actionnaires « contre ».
- **C1** : chaque avis gagné sur le panel neuf est relu avec sa phrase ; au plus 1 % de faux, et
  aucun « pour » faux sur une proposition d'actionnaire.
- **C2** : aucun avis perdu ni inversé, aucune résolution ajoutée ou retirée, sur le panel neuf comme
  sur les textes d'avant.
- **C3** : chaque intitulé changé du panel neuf est relu : il dit la même résolution, sans l'avis ni
  un numéro de page, et ne nomme pas le plan d'une autre. Sans exception.
- Panel `neuf17` : 120 circulaires `DEF 14A` de **2026** que la recherche plein texte de la SEC rend
  pour « Board recommends that you vote » et « Amended and Restated Equity Incentive Plan Proposal »,
  moins celles déjà lues, tirées par numéro de dépôt, ouvert une fois. Un critère manqué est écrit
  ici, pas contourné. Si la règle est corrigée en le regardant, elle se juge sur `neuf18` (mêmes
  phrases, 2025), mêmes critères.
