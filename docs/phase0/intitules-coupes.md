# D212-11 — l'intitulé coupé à la ligne du sommaire, ou qui déborde sur la colonne voisine

Sonde : `python -m scripts.measure_intitules_coupes` (rejoue la règle sur les textes gardés dans
`mesures/avis-conseil/`, hors dépôt) ; `--fetch neuf19` lit la SEC, une fois.
Sections 1 à 3 écrites le 2026-12-19, **avant** la lecture du panel `neuf19`.

## 1. Ce qui est relevé

`ticker_governance("RS")` (suivi), relu au MCP le 2026-12-19 : la résolution n° 4 sort « Stockholder
Proposal Requiring ». Le sommaire coupe la ligne là ; le corps écrit « STOCKHOLDER PROPOSAL REQUIRING
DIRECTORS TO DEPART THE BOARD WITHIN NINE MONTHS OF FAILING TO RECEIVE A MAJORITY VOTE ».

Compté sur les 1 693 circulaires déjà lues (5 727 résolutions), en comparant l'intitulé servi au titre
numéroté du corps :

- 118 intitulés servis sont le début d'un titre du corps plus long : une cinquantaine sont coupés
  (« Approve the 2026 »), les autres titres du corps débordent eux-mêmes (« … (Page 44) ») ;
- une centaine d'intitulés servis débordent : la majorité requise (« … The affirmative vote of »), la
  fin d'une citation (« Election of Directors” beginning on page 24 »), la colonne voisine du sommaire
  (« Election of Directors 7 Stock Ownership Guidelines »), « FOR each nominee », « (Item 1 on the
  Proxy Card) » ;
- `RS` n° 2 s'ouvre sur le tiret qui suit son numéro (« - ADVISORY VOTE ON… »).

## 2. Règle

1. Le titre numéroté du corps remplace l'intitulé servi s'il commence par les mêmes mots et que la
   suite en est une : elle s'ouvre par « of », « to », « requesting », « firm »…, ou l'intitulé servi
   s'arrête sur un mot qui en attend un autre (« requiring », « accounting », « authorized »), ou
   c'est un « Stockholder Proposal » nu. Une suite qui finit en suspens ne vaut pas, sauf coupée par
   la borne de 120 caractères.
2. Les débordements listés en section 1 sont retirés, et le tiret de tête. Un nombre suivi d'un mot ne l'est que si le
   titre du corps finit avant lui : « Phillips 66 » et « Scope 3 Target » sont des intitulés.
3. Ce qui reste doit encore être un intitulé ; sinon l'ancien est gardé.

## 3. Critères

- **C0** : `RS` n° 4 sort avec la phrase entière, « contre ».
- **C1** : chaque intitulé changé du panel neuf est relu : il dit la même résolution, plus
  complètement ou plus proprement. Au plus un faux sur cinquante, et au moins dix changements, sinon
  la preuve est dite mince.
- **C2** : aucune résolution ajoutée ou retirée, aucun avis perdu ni inversé, sur le panel neuf comme
  sur les textes d'avant. Seule exception : un intitulé complété qui se révèle un vote de fréquence
  perd son avis (D212-8).
- Panel `neuf19` : 120 circulaires `DEF 14A` de 2025 et 2026 que la recherche plein texte de la SEC
  rend pour « Stockholder Proposal Requesting », « FOR each nominee », « Plurality of votes cast » et
  « Election of Directors beginning on page », moins celles déjà lues, tirées par numéro de dépôt,
  ouvert une fois. Un critère manqué est écrit ici, pas contourné. Si la règle est corrigée en le
  regardant, elle se juge sur `neuf20` (mêmes phrases, 2023 et 2024), mêmes critères.

## 4. Panel `neuf19`, ouvert une fois : C1 et C2 tenus

120 circulaires de 2025 et 2026, 329 résolutions.

- **C1 tenu** : vingt intitulés changent (onze complétés, neuf nettoyés), tous relus, tous la même
  résolution. PPL « Second Amended » retrouve son plan, une proposition d'actionnaire nue son sujet.
  Trois restent imparfaits sans être faux : « … Plurality of Votes Cast », « … AUTHORIZED SHARES OF »
  et « … ACCOUNTING FIRM FOR ».
- **C2 tenu** : aucune résolution ajoutée ou retirée, aucun avis changé.
- La règle n'est pas retouchée après l'ouverture ; `neuf20` n'est donc pas ouvert. Elle l'a été une
  fois avant (« at least a majority »), par un test, sans avoir lu le panel.

## 5. Décision et limites

Livré. **C0 tenu** : `RS` n° 4 sort en entier, « contre ». Sur les 1 814 circulaires lues,
185 intitulés changent (59 complétés, 114 raccourcis, 12 sans leur tiret ou autrement),
aucune résolution ajoutée ou retirée. Aucun avis du conseil ne change.

- Un intitulé de plus de 120 caractères reste coupé à cette borne.
- La fin ne se lit que si le corps titre la résolution avec son numéro.
- Non lus : Tenon Medical (aucune résolution), `CASS` n° 3, « recommends a vote to approve ». Suite :
  **D212-12**.
