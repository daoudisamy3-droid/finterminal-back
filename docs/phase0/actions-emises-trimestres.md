# Phase 0 de la dette D162 — la règle de D161, jugée sur les rapports trimestriels

**Protocole écrit et commité le 2026-12-13, avant la lecture des 10-Q.** Les
critères ne bougent plus une fois la lecture faite. Déjà connu en l'écrivant : tout
`actions-emises-sans-tag.md`, donc les sept émetteurs que la règle désigne sur
leurs rapports **annuels**. Aucun 10-Q n'a été lu.

    python -m scripts.measure_actions_emises_trimestres --archive mesures/companyfacts.zip

## 1. La question

D161 : sans le tag des actions émises, la page de garde et les actions propres
suffisent-elles à dénoncer un nombre d'actions ? Aucun témoin contre, mais 27
exercices et 7 émetteurs pour 30 et 10 requis. La même règle, mêmes seuils, est
jugée ici sur des rapports jamais lus.

## 2. La population

Un trimestre par ligne, tout venant du **même 10-Q** (T servi, N actions propres,
C page de garde, I actions émises, W moyenne pondérée ; S = T − N) :

- la date du bilan n'est **pas** une clôture d'exercice : un 10-Q reprend aussi le
  bilan annuel précédent, déjà jugé par D161 ;
- la page de garde porte un seul nombre, daté de 1 à 75 jours après ce bilan ;
- W est la moyenne du trimestre (75 à 120 jours, pour couvrir les calendriers de
  12 et de 16 semaines), W+1 celle du trimestre qui commence dans les 7 jours
  après, dans le premier rapport qui la porte. Elle manque souvent après le
  troisième trimestre : le quatrième n'est pas déposé seul ;
- un rapport déposé pour deux codes SEC compte une fois.

W et W+1 ne jugent que s'ils valent entre 0,5 et 2 fois T, comme à D161.

Exclus de tous les comptes : Boeing, International Paper, et **Everest**, le cas
qui a ouvert cette dette. Les émetteurs que D160 contredit déjà sont comptés à
part. Les six autres émetteurs de D161 **comptent** : leurs 10-Q n'ont pas été lus ;
leur nombre sera donné, pour qu'on voie ce que la lecture apporte de neuf.

## 3. Les règles, inchangées

- **R1** : |C/T − 1| > 5 % et |C/S − 1| ≤ 2 %.
- **R2** : R1, et W déposé, plus proche de S que de T.

## 4. Critères

Un émetteur revient jusqu'à trois fois par an. Chaque part se lit donc **deux
fois** : par rapport, et par émetteur, un émetteur étant « d'accord » si plus de la
moitié de ses rapports jugés le sont. Les deux parts doivent tenir.

| id | question | condition |
|---|---|---|
| K0 | assez de cas | cible (sans I) : 30 rapports et 10 émetteurs au moins |
| K1 | la règle se trompe-t-elle là où I dit la vérité ? | raison (T à 0,5 % près de I) dans **≥ 95 %** des rapports et des émetteurs |
| K2 | la moyenne du trimestre est-elle d'accord ? | cible : W plus proche de S que de T dans **≥ 95 %** des deux |
| K3 | la moyenne du trimestre suivant est-elle d'accord ? | cible : W+1 plus proche de S que de T dans **≥ 95 %** des deux |

Chaque part exige 30 rapports et 10 émetteurs, sinon elle n'est pas tenue.

- **R1 tenue** (K0 à K3) : retrait sur R1.
- R1 refusée, **R2 tenue** (K0, K1, K3) : retrait sur R2.
- Les deux refusées : rien ne change dans `app/`, et la dette **se ferme** : il n'y
  a plus de population à lire, et pas de liste d'émetteurs tapée à la main.

## 5. Ce qu'un trimestre contredit vaut pour la clôture annuelle

**Rien à lui seul.** Les 10-Q servent à juger la règle, pas à retirer un exercice :
l'application ne sert que des clôtures annuelles, et un émetteur peut corriger son
tag d'un rapport à l'autre. Un exercice n'est retiré que si **son propre 10-K**
remplit la règle tenue. Les exercices voisins suivent alors ce que D160 a codé :
retirés, sauf ceux que leur page de garde confirme et ceux qui diffèrent des
actions émises déposées.

**Retirer seulement** : S n'est jamais servie.

## 6. Résultats

Lu le **2026-12-13** depuis le pilote local sur `mesures/companyfacts.zip`
(téléchargée le 2026-11-23, 20 609 membres), après le commit du protocole. Mesure
dans `actions-emises-trimestres.json`. 43 441 trimestres portent T, N > 0 et une
page de garde utilisable, dont 2 549 sans I.

| critère | R1 | R2 | requis |
|---|---|---|---|
| K0 : la cible | 41 rapports, 10 émetteurs | 38 rapports, **9 émetteurs** | 30 et 10 |
| K1 par rapport | 96,4 % (637 sur 661) | 97,2 % (527 sur 542) | 95 % |
| K1 par émetteur | **89,8 %** (114 sur 127) | 95,7 % (89 sur 93) | 95 % |
| K2 : la moyenne du trimestre | 38 sur 38, **9 émetteurs** | sans objet | 95 %, 30 et 10 |
| K3 : la moyenne suivante | **24 sur 25, 8 émetteurs** | **24 sur 25, 8 émetteurs** | 95 %, 30 et 10 |

**Verdict : `none`. Rien ne change dans `app/`, et la dette se ferme** (§4).

- **R1 est refusée sur le fond** : I lui donne tort chez un émetteur sur dix, ce que
  le compte par rapport (96,4 %) cachait. Même en lui rendant les cinq émetteurs à
  T presque égal à I (relus plus bas), elle resterait à 93,7 % au mieux.
- **R2 n'est pas contredite, elle n'est pas prouvée** : il lui manque un émetteur à
  K0, cinq rapports et deux émetteurs à K3. Abaisser le seuil maintenant serait
  ajuster le critère au résultat.

Les dix émetteurs de la cible : quatre de D161 (Affiliated Managers, Occidental,
Ferguson, CPI Corp.) et **six neufs** (Oceaneering, 12 trimestres ; Agilent, 2 ;
PrimeEnergy, Sterling Bancorp, Corporate Property Associates 16 et LyondellBasell,
1 chacun). Deux émetteurs, Oceaneering et Affiliated Managers, portent 24 des
41 rapports. Everest, exclu, est désigné sur 42 trimestres, sa moyenne d'accord
42 fois sur 42.

Relu sur le gel, hors critère : sur les 15 déclenchements que R2 perd à K1, 14 ont
un T à moins de 1,3 % des actions émises (Faro, Gibraltar, Akamai, Cheesecake
Factory, Forward), donc au-delà des 0,5 % écrits. La moyenne y donne raison à la
règle. C'est noté, pas recompté.

## 7. Ce que ce refus laisse servir

Relu au MCP le 2026-12-13 : `ticker_valuation_bands("EG")` sert toujours
74,4 M d'actions, **28,9 Md$** et un P/E de **18,2** ; `ticker_quote("EG")` donne
**14,4 Md$** à la même clôture du 11/12 (388,30 $). Oceaneering, l'autre émetteur
très présent, n'est pas touché : aucun nombre de clôture annuelle, donc la moyenne
diluée, 3,26 Md$ contre 3,21 Md$ dans la cotation.

Une autre voie ne passe pas par la cause : **deux capitalisations que nous servons
déjà se contredisent du simple au double**, et l'écran ne le dit pas. Nommer cet
écart ne demande ni règle sur les tags ni liste d'émetteurs. Dette **D163**.
