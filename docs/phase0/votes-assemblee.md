# Phase 0 de R43 — les résultats de vote en assemblée (8-K, item 5.07)

Feuille : *Résultats de vote en assemblée (8-K 5.07)* (P3 · Fiche ticker ›
Gouvernance · source SEC · note : « Parsing de texte, effort moyen »).

Protocole écrit et poussé **avant** la lecture du panel (2026-11-24, pilote
local, réveil de 01:48 UTC). Un seul dépôt a été ouvert pour écrire l'analyseur :
le 8-K d'EOG du 2026-05-21 (`0000821189-26-000107`). Il est dans le panel, il est
dit ici, et il ne sert à fixer aucun seuil.

## 0. Ce qui est déjà servi, relevé dans le code avant la mesure

- `/ticker/{s}/governance` (`app/services/governance.py`) sert les
  **résolutions proposées** et la recommandation du conseil, lues dans le
  DEF 14A (`voting_proposals`). Pas un seul chiffre de vote : la circulaire
  part **avant** l'assemblée.
- `ticker_filing_alerts` ne connaît pas l'item 5.07 (neuf types, fermés), et
  `ticker_filings_search(items="5.07")` rend la date et le lien du dépôt. Les
  voix sont dans le **texte** du 8-K, sur `www.sec.gov`, joint depuis le pilote
  depuis le 2026-11-22.
- Trouvé en ouvrant EOG : `Filing.html()` d'edgartools 5.49 lève
  (`homepage.primary_html_document` vaut `None`, la page d'index ne lui donne
  aucun document principal). Le document se lit par la pièce dont
  `document_type` vaut le formulaire (`8-K`), `Attachment.download()`.

La question : **sur les titres suivis, le dernier 8-K 5.07 se trouve-t-il dans
l'index, et ses voix se lisent-elles en tableaux, sans interprétation, au point
d'être servies chiffre par chiffre ?**

## 1. Panel (15 titres)

- Titres suivis cotés aux US (même panel que R35-0 et R42-0) : `EOG`, `CRWD`,
  `TMDX`, `RS`, `MPWR`, `KEX`, `ARDX`.
- Titres suivis étrangers : `TTAM`, `RIO`, `NVO`, `VOXR`. Aucun 8-K attendu
  (mesuré pour RIO : 0 sur 1 001 dépôts) : lus pour **confirmer l'absence**,
  hors de tout dénominateur.
- Témoins : `AAPL`, `JNJ`, `DIS` (grands émetteurs) et `PSX`, dont l'assemblée
  2025 était **contestée** (Elliott) : deux listes de candidats, le cas le plus
  dur pour un tableau.

Dénominateur US : **11**.

## 2. Ce qui est figé (`docs/phase0/votes-assemblee-brut.json`)

Par titre : le CIK ; le nombre de 8-K de l'index et la liste des 8-K (et 8-K/A)
dont la colonne `items` porte `5.07` sur 24 mois (date, numéro d'accès, items) ;
puis, pour le **plus récent** d'entre eux : la durée de lecture, la taille du
document, le texte de l'item 5.07 (de « 5.07 » à l'item suivant ou à la
signature, tronqué à 6 000 caractères, longueur d'origine gardée), et **chaque
tableau** du document, cellule par cellule, texte nettoyé, sans tri.

L'analyse (`docs/phase0/votes-assemblee.json`) se refait sur le gel, sans réseau.

## 3. Ce que l'analyseur appelle un tableau de votes

Un tableau dont une ligne d'en-tête porte `For` **et** `Against` ou `Withheld`
(casse ignorée). Chaque ligne suivante qui porte au moins un nombre est un
**résultat** : un libellé (la première cellule non numérique, sinon
« à reprendre dans le texte » — le cas des tableaux à une ligne d'EOG), puis
chaque nombre rangé sous **son** en-tête : `for`, `against`, `withheld`,
`abstain`, `broker_non_votes`, et le pourcentage **tel que publié** s'il y en a
un. Un tableau dont l'en-tête porte `1 Year`, `2 Years`, `3 Years` est un vote
de **fréquence**, rangé à part. Une cellule `—` ou vide reste `null`, jamais 0.

Aucun résultat n'est jugé : pas de « rejeté », pas de « contestation »,
pas de seuil d'alerte. Un pourcentage n'est servi que s'il est publié.

## 4. Critères, fixés avant la lecture

- **C1 — l'index trouve le dépôt.** Un 8-K 5.07 daté de moins de 400 jours
  (une assemblée par an, plus une marge) chez **9/11** titres US. Échec : la
  feuille se ferme sur une simple date et un lien, déjà servis.
- **C2 — les voix sont en tableaux.** Au moins un tableau de votes reconnu (§3)
  dans le dernier 8-K 5.07, chez **9/11** des titres qui en ont un. Échec : les
  voix ne se servent pas ; un texte libre ne se découpe pas sans interpréter.
- **C3 — la lecture est complète.** Sur tous les résultats lus : part dont
  `for` ET (`against` ou `withheld`) sont des nombres. **Passe à 95 %.** Plus
  un **contrôle à la main** : les résultats d'EOG et de PSX recopiés depuis le
  texte de l'item (§6) doivent être identiques, nombre pour nombre.
- **C3b — les libellés.** Part des résultats qui portent un libellé lu dans le
  tableau. **Aucun seuil** : sous 90 %, la route doit reprendre le libellé dans
  le texte qui précède le tableau, et l'étape de code le dit.
- **C4 — la taille.** Le bloc que la route ajouterait (résultats, fréquence,
  date, lien) pèse moins de **20 000 octets** au pire titre, JSON compact.
  Échec : un outil à part.
- **C5 — la durée.** Lecture médiane d'un dépôt (index de pièces +
  document) **≤ 10 s** : lecture dans la route, en cache. Au-delà : un jeu
  reconstruit par semaine, avec planification, seuil `/health` et surveillant.
- **C6 — l'absence étrangère.** Aucun 8-K 5.07 chez TTAM, RIO, NVO, VOXR : la
  route le dira « pas de 8-K déposé », comme un fait.

## 5. Ce qui sort de la mesure

Écrit sous ce protocole, après la lecture, sans le retoucher.

## 6. Contrôle à la main

Écrit après la lecture.
