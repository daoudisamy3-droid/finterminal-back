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

Écrit sous ce protocole, après la lecture, sans le retoucher. Lu le 2026-11-24
entre 01:50 et 01:55 UTC depuis le pilote (gel final : `read_at` 01:55:01) (`--fetch`, code 0, 15/15 titres
lus), `python -m scripts.measure_votes_assemblee` pour rejouer l'analyse.

**Sous l'analyseur poussé avec le protocole (`fcfb840`), C3 échouait : 89/98.**
Les neuf manquants sont tous chez RS, et la cause est un défaut de l'analyseur,
pas de la source : l'en-tête du libellé, « Nominee for director », était lu
comme une colonne `for` et décalait les neuf lignes d'un cran. Trois autres
formes, trouvées en relisant le gel, sortent du §3 tel qu'écrit ; elles sont
ajoutées après la lecture, et chacune est épinglée par un test sur le titre
qui l'a montrée (`tests/test_measure_votes_assemblee.py`) :

| forme | titre | ce qu'elle cassait |
|---|---|---|
| en-tête du libellé qui contient « for » | RS | 9 lignes décalées (C3) |
| tableau **couché**, une ligne par sorte de voix (« For \| 49,138,056 ») | KEX | 4 résolutions sur 5 non lues |
| « One Year » en toutes lettres | ARDX | vote de fréquence non reconnu |
| premier « 5.07 » du document = un renvoi de l'item 5.02 | KEX | texte de l'item pris au mauvais endroit (C3c seulement) |

Après ces corrections, sur le gel final :

| critère | mesuré | verdict |
|---|---|---|
| C1 — dépôt de moins de 400 jours | **11/11** (le plus vieux : AAPL, 2026-02-24) | passe |
| C2 — au moins un tableau de votes | **11/11** | passe |
| C3 — résultats complets | **102/102** ; contrôle à la main (§6) identique | passe |
| C3b — libellé lu dans le tableau | **76/102** (74,5 %) | sous 90 % : le libellé se reprend dans le texte |
| C4 — bloc au pire | **3 023 o** (DIS, 16 résultats) | passe, largement |
| C5 — durée de lecture | médiane **0,16 s**, max 0,25 s au premier gel (le gel final, relu sous cache HTTP, dit 0,05 s) | passe : lecture dans la route |
| C6 — aucun 8-K 5.07 étranger | TTAM, RIO, NVO, VOXR : **0** | passe |

**Ce que C2 cache, et que seul le comptage à la main voit (§6) : RS écrit trois
de ses quatre résolutions en phrases** (« The vote was 39,282,052 for;
1,528,970 against; and 68,313 abstentions »). Ses neuf administrateurs sont en
tableau, le vote sur la rémunération, le commissaire aux comptes et la
troisième résolution ne le sont pas. Sur 105 résultats que les onze
assemblées publient, **102** sont lus ; les trois manquants sont ceux-là.
C3c (nombres de l'item hors des tableaux, sans seuil) les signale chez RS
(9 nombres) ; ailleurs il ne relève que le nombre d'actions en circulation
(EOG, CRWD, PSX, ARDX) et ne compte pas pour une résolution.

**Le témoin disputé (PSX, assemblée du 2025-05-21, lue hors dénominateur)** :
les **huit** candidats des deux listes sont lus, `For` et `Withhold` complets
(12/12 résultats). Mais la ligne qui sépare les listes (« Company's Nominees »,
« Elliott's Nominees ») ne porte aucun nombre et tombe : **le gel sait de
quelle liste vient un candidat, l'analyseur ne le dit pas.** Et le vote de
fréquence y est écrit « Voted Three Year », au singulier, que l'analyseur ne
reconnaît pas.

**Conclusion pour la suite.** Les voix se servent, chiffre par chiffre, telles
que publiées : 10 assemblées sur 11 entièrement, RS aux trois quarts. Lecture
synchrone dans la route (0,25 s au pire, un dépôt par an), bloc de 3 Ko.

- **R43-1 (back)** : dans `/ticker/{s}/governance` et `ticker_governance`, un
  bloc `meeting_votes` lu dans le dernier 8-K 5.07 (date, lien, résultats tels
  que publiés, pourcentage seulement s'il est publié, vote de fréquence à
  part). Ce qui reste à trancher **dans les tests** de R43-1, sur ce gel : le
  libellé d'un tableau sans libellé (26 résultats sur 102) repris dans le
  texte qui le précède ; la ligne de liste d'un scrutin disputé gardée comme
  en-tête de groupe ; « Three Year » au singulier. Une résolution écrite en
  phrases **n'est pas servie** : le bloc le dit (`tables_only: true`) au lieu
  de laisser croire que la liste est entière. Aucun « adopté » / « rejeté » :
  le texte le dit, la route ne le recopie pas. Pas d'outil MCP neuf.
- **R43-2 (front)** : l'affichage dans Détention › Gouvernance.

## 6. Contrôle à la main

Fait le 2026-11-24 sur le texte de l'item figé (`item_text`), assemblée par
assemblée : résultats que le texte publie contre résultats lus.

| titre | assemblée | publiés | lus | écart |
|---|---|---|---|---|
| EOG | 2026-05-20 | 9 administrateurs + 2 | 11 | — |
| CRWD | 2026-06-17 | 2 + 3 | 5 | — |
| TMDX | 2026-05-20 | 8 + 3 | 11 | — |
| RS | 2026-05-20 | 9 + 3 | 9 | **3 en phrases** |
| MPWR | 2026-06-11 | 2 + 2 | 4 | — |
| KEX | 2026-04-27 | 3 + 4 | 7 | — |
| ARDX | 2026-06-16 | 3 + 3, plus la fréquence | 6 + 1 | — |
| AAPL | 2026-02-24 | 8 + 4 | 12 | — |
| JNJ | 2026-04-23 | 12 + 3 | 15 | — |
| PSX | 2026-05-13 | 4 + 2 | 6 | — |
| DIS | 2026-03-18 | 11 + 5 (la 5ᵉ résolution retirée, sans voix) | 16 | — |

**Nombre pour nombre**, EOG et PSX : les 11 et 6 résultats lus sont identiques
au texte (EOG, John D. Chandler : 463 782 715 pour, 2 696 345 contre, 202 456
abstentions, 23 613 040 non-votes de courtiers, 99,42 % publié ; PSX,
commissaire aux comptes : 347 828 980 / 3 118 895 / 912 709, pas de colonne
de non-votes, lue `null`). Et sur tout le panel, chacun des **391** nombres
lus (≥ 1 000) se retrouve dans le texte de l'item, sauf six chez KEX — ses
résolutions 4 et 5 tombent après la coupe de `item_text` (le texte s'arrête
au renvoi « described above in Item 5.02 »), et les six nombres sont bien
dans les tableaux du document.
