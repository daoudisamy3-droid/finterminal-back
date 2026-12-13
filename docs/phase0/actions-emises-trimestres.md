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
