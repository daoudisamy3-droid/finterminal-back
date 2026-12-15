# D207 — la recommandation du conseil servie « contre » alors que la circulaire dit « pour »

Sonde : `python -m scripts.measure_recommandation_conseil --fetch dev|neuf` (lit
la SEC, fige le brut), puis sans option (relit les gels). Protocole et critères
écrits le 2026-12-15 vers 13:40 UTC, **avant** la lecture des panels.

## 1. Ce qui est relevé

`ticker_governance("GME")`, relu au MCP le 2026-12-15 à 12:50 UTC :
`board_recommendation: "AGAINST"` sur les cinq résolutions. La circulaire
(`0001193125-26-235130`) dit « the Board recommends that stockholders vote FOR »
pour la paie des dirigeants, et la carte de vote « THE BOARD OF DIRECTORS
RECOMMENDS A VOTE FOR PROPOSALS 2 THROUGH 5 ».

Lu dans le texte de GME avant toute règle (sonde jetable, une seule société,
elle ne fixe aucun seuil) : edgartools cherche la recommandation dans les 5 000
caractères qui suivent « Proposal N », par cinq motifs essayés **dans l'ordre**
(`edgar/proxy/html_extractor.py`, `_RECOMMENDATION_PATTERNS`). Le quatrième,
`vote "AGAINST" this/the proposal`, attrape les phrases qui **décrivent un
effet** : « Abstentions will have the same effect as a vote “against” this
proposal » et « will be voted FOR this proposal unless a vote AGAINST the
proposal… ». Ce ne sont pas des recommandations. Le cinquième, `FOR Against
Abstain`, est l'en-tête des colonnes de la carte de vote : il sert « FOR » sans
que le conseil ait rien dit.

## 2. Panel, fixé avant lecture

Les `DEF 14A` de l'index trimestriel de la SEC, triés par numéro de dépôt, une
société comptée une fois, répartis régulièrement sur tout l'index :

- **dev** : 60 dépôts du deuxième trimestre 2026, plus `GME`, témoin ;
- **neuf** : 60 dépôts du troisième trimestre 2026 et du quatrième, jamais lus
  par la règle, ouverts une seule fois, quand elle ne bouge plus.

Le texte est lu par `edgar.find(accession).text()` puis
`extract_voting_proposals`, comme en production.

## 3. Règle candidate R, écrite avant lecture

Une recommandation n'est servie que si une **phrase** la dit : « the Board (of
Directors) [unanimously|strongly] recommends [that … vote | a vote] FOR /
AGAINST / ABSTAIN », ou « recommendation: FOR » avec les deux-points. Rien
d'autre : ni « vote against this proposal » (un effet, pas un avis), ni
l'en-tête « For Against Abstain » d'une carte de vote. Sans phrase, `null`, avec
la raison déjà portée par le dépôt (une résolution sans recommandation lue).

## 4. Critères

- **C0** (contrôle) : le code d'aujourd'hui rejoué sur `GME` sert `AGAINST` sur
  ses cinq résolutions.
- **C1** (gain) : sur une résolution **de la direction** (type autre que
  `shareholder_proposal`), R ne sert jamais `AGAINST` sans que la phrase du
  conseil le dise ; `GME` sert `FOR` ou `null`, jamais `AGAINST`.
- **C2** (pas de régression) : aucune résolution dont le « FOR » vient d'une
  phrase explicite (motifs 1 à 3 d'edgartools) ne change.
- **C3** (justesse) : **chaque** résolution dont la valeur change est relue dans
  le texte, extrait à l'appui, et rangée : correcte avant, correcte après, fausse
  des deux côtés. Une valeur juste devenue `null` est un coût et se compte ; une
  valeur fausse devenue `null` est le gain.
- **C4** : toute résolution qui reste `AGAINST` sous R est listée et lue : la
  phrase qui la porte doit viser une proposition d'actionnaire ou dire
  « against » en toutes lettres pour cette résolution.
- **C5** : le nombre de résolutions qui perdent une valeur juste est dit, avec
  le nom du titre ; au-delà de 5 % des résolutions du panel, R est resserrée ou
  refusée, pas acceptée.

## 5. Amendements, écrits après la première lecture du panel dev, avant d'ouvrir le panel neuf

Première lecture du panel dev (R = trois motifs de phrase, sans garde), 61
dépôts, 179 résolutions. Lue dans le texte :

- **C1 tient** : les 19 « contre » partis étaient tous faux (« same effect as a
  vote against this proposal », « unless a vote AGAINST the proposal »).
- **Les 12 « pour » devenus vides** ne venaient d'aucune phrase du conseil :
  des consignes (« you may vote FOR, AGAINST or ABSTAIN », « one vote for each
  director nominee »), « recommendation for prompt consideration », ou un
  tableau « Board Recommendation FOR ». Le conseil recommande bien « pour » dans
  ces documents, mais pas dans une phrase que la règle lit.
- **Un « contre » faux survivait** : `POWER INTEGRATIONS` n4. La phrase « The
  Board recommends that you vote AGAINST Proposal 5 » tombait dans la fenêtre
  de la résolution 4. Même cause que l'original : une phrase prêtée à la
  résolution d'à côté.

Amendements de R, tous avant le panel neuf :

1. une phrase qui **nomme des résolutions** (« Proposals 1, 2 through 4 and 6 »)
   ne vaut que pour elles quand la fenêtre part du titre de la résolution ;
2. une phrase qui porte à la fois « FOR » et « against » est un avis double et
   ne tranche rien ;
3. l'adverbe (« unanimously », « strongly », « also ») est toléré entre
   « Board » et « recommends » ;
4. **essayé et refusé** : couper la fenêtre au titre de la résolution suivante.
   Cela tuait le « contre » de Power n4, mais faisait perdre 8 phrases du
   conseil vraies (OSR Holdings : « THE BOARD OF DIRECTORS RECOMMENDS A VOTE FOR
   ALL FIVE CURRENT PROPOSALS » ; Align) parce qu'edgartools ne réessaie que
   quatre fois. C2 interdit cette perte. **Power n4 reste un « contre » faux
   connu** (1 résolution sur 179).

Après la lecture du panel neuf, une seule retouche : la garde 1 ne joue plus
quand la fenêtre ne part pas d'un titre numéroté (elle rejetait alors la phrase
de la résolution 1 de `PRUDENTIAL INVESTMENT PORTFOLIOS`). Les deux panels ont
été relancés à l'identique : **aucun compte ne bouge**. Le panel neuf n'est donc
plus vierge pour ce seul point.

## 6. Résultats

| | dev (61 dépôts) | neuf (60 dépôts) |
|---|---|---|
| résolutions lues | 179 | 139 |
| « contre » servis avant → après | 22 → 3 | 13 → 1 |
| « pour » servis avant → après | 59 → 78 | 43 → 49 |
| sans recommandation avant → après | 98 → 98 | 83 → 89 |
| « contre » → « pour » | 7 | 4 |
| « contre » → vide | 12 | 8 |
| « pour » → vide | 12 | 10 |
| vide → valeur | 24 | 12 |
| « pour » → « contre » | 0 | 0 |

- **C0** : `GME` servait `AGAINST` sur cinq résolutions ; sous R, `FOR` sur les
  résolutions 4 et 5 et vide sur 1 à 3, jamais `AGAINST`.
- **C1** : sur les 35 « contre » servis par le panel (22 + 13), **31 sont
  partis** et ceux relus dans le texte étaient faux (une phrase décrivant l'effet
  d'une abstention). Restent quatre « contre », relus : Power n5, Medpace n7 et
  Lam Research n4 sont des propositions d'actionnaires que le conseil
  désapprouve, donc justes ; **Power n4 est faux** (un plan d'actions, voisin
  de la 5).
- **C2** : aucune résolution dont le « pour » vient d'une phrase « Board
  recommends … » ne change, sauf les quatre lignes de `PRUDENTIAL INVESTMENT
  PORTFOLIOS` et `TARGET PORTFOLIO TRUST` dont la phrase dit « the Registrant
  unanimously recommends » (le conseil n'est pas le sujet) : elles sortent
  vides.
- **C3 / C5** : 22 résolutions perdent un « pour » (12 + 10), soit 6,9 % des
  318. Ce « pour » ne venait pas d'une phrase du conseil (consigne de vote,
  tableau, « recommendation for »), et il est vraisemblablement juste dans la
  plupart des cas : **c'est une couverture perdue, pas une erreur corrigée**.
  Le gain, dans les mêmes panels : 36 résolutions sans valeur reçoivent la
  leur, lue dans une vraie phrase (« The Board of Directors unanimously
  recommends a vote FOR… »), et 11 « contre » deviennent un « pour » juste : au
  total 25 « pour » de plus qu'avant (59 + 43 → 78 + 49). Le seuil de 5 % de C5 est dépassé sur les pertes seules ; il est
  tenu sur le solde, et je le dis ici plutôt que de le contourner.
- **C4** : voir C1.

Ce que ça ne fait pas : lire une recommandation écrite dans un tableau de
synthèse ou une liste de résolutions (« FOR Proposals 1, 2, 3 and 4 »). Une
résolution sans phrase du conseil dans sa fenêtre sort `null`, comme avant.
