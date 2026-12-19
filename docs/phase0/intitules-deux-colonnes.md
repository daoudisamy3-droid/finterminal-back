# D212-13 — l'intitulé continué par la colonne d'à côté (TETRA)

Sonde : `python -m scripts.measure_intitules_deux_colonnes` (rejoue la règle sur les textes gardés dans
`mesures/avis-conseil/`, hors dépôt) ; `--fetch neuf23` lit la SEC, une fois.
Sections 1 à 3 écrites le 2026-12-19, **avant** la lecture du panel `neuf23`.

## 1. Ce qui est relevé

`ticker_governance("TTI")`, lu au MCP le 2026-12-19 : la résolution n° 2 sort « Advisory Vote to
Approve Executive AUDIT COMMITTEE REPORT », la n° 3 « Ratification of Selection of EXECUTIVE
OFFICERS », la n° 4 « Ratification of Amendment No. 1 to II. ».

Ce n'est pas le titre de la section suivante, comme la file le supposait. Le sommaire de TETRA est sur
**deux colonnes**, séparées par plus de 70 espaces. edgartools réduit toute suite d'espaces à une seule
avant de lire : la colonne de droite devient la fin de l'intitulé.

Compté sur les 2 061 circulaires déjà lues : **160 intitulés servis dans 85 circulaires** traversent
un blanc d'au moins quatre espaces (le plus petit mesuré : cinq). Trois formes :

- le sommaire à deux colonnes, intitulé souvent coupé (`TTI`, et un émetteur à neuf résolutions sur dix) ;
- le bulletin de vote (« Extension Amendment Proposal FOR AGAINST ABSTAIN »), surtout des SPAC ;
- le tableau de synthèse (« Election of directors Majority of votes cast ☑ FOR EACH NOMINEE », « … Page »).

## 2. Règle

1. Un intitulé servi qui traverse un blanc d'au moins quatre espaces **partout** où le texte l'écrit
   s'arrête à ce blanc. S'il est écrit une fois d'un trait, il est juste et ne bouge pas.
2. Si ce qui reste est coupé, ou si le titre numéroté du corps le prolonge, le titre du corps est servi,
   à condition de ne pas traverser lui-même le blanc.
3. Ce qui reste doit nommer un sujet de résolution et faire quinze caractères, la borne
   d'edgartools ; sinon rien ne change (« (All Funds) │ Election of Board Members » de DWS est un
   intitulé entier ; « Election │ Page » n'en donne aucun).

## 3. Critères

- **C0** : `TTI` sort « ADVISORY VOTE TO APPROVE EXECUTIVE COMPENSATION », « RATIFICATION OF SELECTION OF
  INDEPENDENT REGISTERED PUBLIC ACCOUNTING FIRM » et « APPROVE AMENDMENT NO. 1 TO TAX BENEFITS
  PRESERVATION PLAN ».
- **C1** : chaque intitulé changé est relu, sur les textes d'avant comme sur le panel neuf : il dit la
  même résolution, plus proprement. Au plus un faux sur cinquante ; moins de dix changements sur le
  panel neuf, et la preuve est dite mince.
- **C2** : aucune résolution ajoutée ou retirée, aucun avis perdu ni inversé. Seule exception : un
  intitulé complété qui se révèle un vote de fréquence perd son avis (D212-8).
- Panel `neuf23` : 100 circulaires `DEF 14A` de 2025 et 2026 que la recherche plein texte de la SEC rend
  pour « Extension Amendment Proposal », « Majority of votes cast », « Audit Committee Preapproval
  Policies » et « Ratification of Selection of Independent Registered », moins celles déjà lues,
  tirées par numéro de dépôt, ouvert une fois. Un critère manqué est écrit ici, pas contourné. Si la
  règle est corrigée en le regardant, elle se juge sur `neuf24` (mêmes phrases, 2023 et 2024).

## 4. Textes d'avant, puis panel `neuf23`, ouvert une fois

- Textes d'avant : 132 intitulés changés dans les 85 circulaires comptées. Deux étaient mal jugés
  (« Advisory Vote to Approve » gardé coupé, « … Additional Non- » sans son trait d'union) : la règle 2 a
  été précisée **avant** l'ouverture du panel neuf, pas après.
- **C1 tenu** sur `neuf23` (100 circulaires) : onze intitulés changent chez six sociétés, tous relus, tous
  justes. Mastercard servait « Election of directors Management Committee members Proposal 2:
  Advisory approval of Mastercard's executive compensation » : il reste « Election of directors ».
- **C2 tenu** : aucune résolution ajoutée ou retirée, aucun avis changé. `neuf24` n'est pas ouvert.

## 5. Décision et limites

Livré. **C0 tenu.** Sur les 2 161 circulaires lues, 151 intitulés changent chez 84 circulaires, tous relus :
aucun ne dit une autre résolution. Aucun avis ne change.

- Deux phrases qui n'étaient déjà pas des intitulés le restent, plus courtes (« Plurality — the two (2)
  director nominees who… », « The votes cast in favor of the proposal must exceed… »), et « FOR, AGAINST,
  or ABSTAIN for each Director Nominee » aussi.
- Un intitulé coupé que le corps ne titre pas reste tel quel, colonne voisine comprise
  (0000950170-25-042901 n° 2, 0001308179-23-000730 n° 3 et 4).
- Vu chez Mastercard, pas traité : le sommaire met **deux résolutions sur une ligne**, la n° 2 est servie
  sans intitulé et la n° 4 manque. Suite : **D212-14**.
