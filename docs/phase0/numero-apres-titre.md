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

## 4. Panel `neuf10`, ouvert une fois : C4 manqué

294 circulaires neuves lues (66 des 360 l'avaient déjà été), toutes lisibles au second essai.
Le défaut y est plus rare qu'attendu : huit écrivent un numéro après un titre, deux seulement
n'écrivent leurs numéros que là.

- **C1 tenu, sur un seul cas** : un fonds de Morgan Stanley retrouve « ELECTION OF DIRECTORS ».
  C'est peu pour juger la règle : les 25 autres résolutions ajoutées sont celles des panels déjà
  lus, relues contre leur texte et justes, mais la règle a été écrite en les regardant.
- **C2 tenu** : rien de retiré. Un intitulé change, chez `BW` n° 1 : la fin du titre (« ALL
  DIRECTORS BEGINNING AT… ») laisse place au titre entier. Le premier passage y laissait le
  numéro de page du sommaire (« TO 1 DECLASSIFY ») ; il est retiré depuis.
- **C3 tenu** : trois avis ajoutés (`AEYE` n° 1, `JMSB` n° 1 et 2), chacun dans la phrase du
  conseil qui parle de cette résolution.
- **C4 manqué, une sur deux** : Dollar General ne sert toujours rien. Il écrit « Election of
  Directors (ITEM 1 ON THE BALLOT) », une autre forme, que `FITB` emploie pour un numéro
  **différent** de celui de la résolution. La lire demande sa propre garde et sa propre mesure :
  D212-7.

## 5. Résultat de la règle livrée

1 074 circulaires sur onze panels : **26 résolutions retrouvées chez dix sociétés**, aucune
retirée. `CHDN` en sert 3, `PRK` 5 (**C0**), `AMSC` et `NTST` 4, `IDCC`, `DOOR` et `BUKS` 3,
`TBTC` 2. Quatorze avis du conseil apparaissent sous des résolutions déjà servies (`ECPG`, `CI`,
`INDB`…), tous relus dans leur phrase, aucun n'en remplace un autre.

Ce que ça ne fait pas : des avis du conseil restent `null`, cause non cherchée
(`PRK` n° 2 à 5, `CHDN` n° 2) ; « ITEM 1 ON THE BALLOT » n'est pas lu.
