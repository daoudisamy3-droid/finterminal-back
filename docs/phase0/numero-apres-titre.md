# D212-6 — le numéro de la résolution écrit après son intitulé

Sonde : `python -m scripts.measure_numero_apres_titre` (rejoue la règle sur les textes gardés
dans `mesures/avis-conseil/`, hors dépôt) ; `--fetch neuf10` lit la SEC, une fois.
Sections 1 à 3 écrites le 2026-12-16, **avant** la lecture du panel `neuf10`.

## 1. Ce qui est relevé

`ticker_governance("CHDN")`, relu au MCP le 2026-12-16 vers 18:10 UTC : une seule résolution
servie sur trois. La circulaire écrit « ELECTION OF DIRECTORS (Proposal No. 1) » ; tous nos
lecteurs attendent le numéro en tête. Sur les 780 circulaires des dix panels de D212-2 à D212-4,
33 écrivent au moins un numéro ainsi. Vingt-quatre l'écrivent aussi en tête et sont déjà lues.
**Neuf perdent des résolutions** : `CHDN` (2 sur 3), `PRK` (4 sur 5), `BUKS` (2 sur 3), et rien
du tout chez `IDCC`, `AMSC`, `NTST`, `DOOR`, `TBTC` et un fonds de Morgan Stanley.

## 2. Règle

1. Un numéro entre parenthèses, seul en fin de ligne (suivi au plus d'une page ou de « : »),
   donne un titre. L'intitulé est sur sa ligne, ou au-dessus tant que la ligne continue : jamais
   une phrase, un filet ni une page. Il passe les gardes de D212-3 et D212-4.
2. Il ne sert que pour un numéro que la lecture d'avant n'a pas nommé, le corps avant le sommaire.
3. Le conseil est cité sous ces titres comme sous les autres (`board_advice`).
4. Là où rien n'était servi, la liste est entière ou absente, comme avant.

## 3. Critères

- **C0** : `CHDN` sert trois résolutions, `PRK` cinq, aux intitulés de la circulaire.
- **C1** : chaque résolution ajoutée au panel neuf est relue contre le texte : le bon sujet
  sous le bon numéro, sans exception.
- **C2** : aucune résolution retirée ; un intitulé changé doit être meilleur.
- **C3** : chaque avis du conseil ajouté ou changé est celui que le texte donne à ce numéro.
- **C4** : au moins huit sur dix des circulaires qui n'écrivent leurs numéros qu'après leurs
  titres sont servies entières.
- Panel `neuf10` : 360 dépôts `DEF 14A` du deuxième trimestre **2025**, même tirage que
  D212-2, moins ceux déjà lus, ouvert une fois. Le défaut touche 1 circulaire sur 90 : un panel
  de 60 n'en montrerait pas. Un critère manqué est écrit ici, pas contourné.
