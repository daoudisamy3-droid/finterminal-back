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

## 4. Panel `neuf17`, ouvert une fois : C1 et C2 tenus, C3 sans objet

120 circulaires de 2026, 420 résolutions, dont 46 sans avis.

- **C1 tenu** : 9 avis gagnés (Xerox n° 1 à 4, Hilton Grand Vacations n° 1 et 3, trois autres),
  relus avec leur phrase, tous justes ; aucun sous une proposition d'actionnaire.
- **C2 tenu** : aucun avis perdu ni inversé, aucune résolution ajoutée ou retirée.
- **C3 non éprouvé** : aucun intitulé de ce panel ne change. La règle n'est pas retouchée.

C3 se juge donc sur `neuf18`, redéfini ici **avant** de l'ouvrir : 50 circulaires de **2025** que la
recherche plein texte rend pour « Inc. Amended and Restated 2019 (2020, 2021, 2022) Equity Incentive
Plan », moins celles déjà lues, tirées par numéro de dépôt, ouvert une fois. C1 et C2 y valent aussi.

## 5. Panel `neuf18`, ouvert une fois : C3 tenu

35 circulaires de 2025 (la recherche n'en rend pas plus de neuves), 155 résolutions.

- **C3 tenu** : huit intitulés changent, tous relus. Six plans retrouvent leur nom (Luminar, Dogwood
  Therapeutics, Xos, Signing Day Sports, DatChat, Mesa Laboratories), deux titres perdent « Page 40 FOR ».
- **C2 tenu** : aucun avis perdu ni inversé. **C1 sans objet** : aucun avis gagné ici.

## 6. Décision et limites

Livré, règle inchangée depuis l'ouverture du premier panel. **C0 tenu** : `TMDX` n° 3 sort « Amendment
to the TransMedics Group, Inc. Amended and Restated 2019 Stock Incentive Plan », « pour » ; AbbVie a
tous ses avis hors fréquence, ses propositions d'actionnaires « contre ». Sur les 1 693 circulaires
lues, 90 avis retrouvés, aucun perdu ni inversé, 96 intitulés corrigés, aucune résolution ajoutée ou
retirée. Coût : 0,7 s au pire, sur un texte de 2,4 millions de caractères.

- Le gain est modeste : 716 résolutions restent sans avis, votes de fréquence compris.
- La preuve sur les textes neufs est mince : 9 avis et 8 intitulés.
- Non lus : Tenon Medical (numéros dans les phrases et au sommaire seulement), « recommends a vote to
  approve », une liste sans numéro qui ne compte pas autant de lignes que de résolutions. Les intitulés
  qui débordent sur le texte voisin ne changent pas. Suite : **D212-11**.
