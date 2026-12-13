# Phase 0 de la dette D161 — actions émises, sans le tag des actions émises

**Protocole écrit et commité le 2026-12-13, avant la lecture de l'archive.** Les
critères ne bougent plus une fois la lecture faite. Déjà connus en l'écrivant :
les 243 exercices contredits de D160 (`actions-emises.md`), dont Boeing, et
International Paper fin 2019. Ces deux émetteurs sont exclus de tous les comptes.

    python -m scripts.measure_actions_emises_sans_tag --archive mesures/companyfacts.zip

## 1. La question

D160 ne soupçonne un nombre d'actions que s'il égale `CommonStockSharesIssued`
**dans le même rapport**. Un émetteur qui ne dépose pas ce tag lui échappe. La
page de garde et les actions propres suffisent-elles à dénoncer la valeur ?

Grandeurs et sigles de D160 (T servi, N actions propres, C page de garde, W
moyenne pondérée de base), toutes du même rapport annuel, plus :

- **S = T − N**, la soustraction, ici prise sur T puisque I manque ;
- **W+1**, la moyenne pondérée de l'exercice suivant (période qui commence dans
  les 7 jours après la clôture), prise dans le premier rapport qui la porte.

## 2. Les règles jugées

- **R1** : |C/T − 1| > 5 % et |C/S − 1| ≤ 2 %.
- **R2** : R1, et W déposé, plus proche de S que de T.

Deux populations, chacune avec N > 0 et une page de garde à un seul nombre,
datée de 1 à 150 jours après la clôture :

- la **cible** : I absent de ce rapport à cette clôture. Les émetteurs que D160
  contredit déjà sont comptés à part, hors critères ;
- la **population étiquetée** : I est dans le rapport, la règle est appliquée
  **sans le regarder**, puis I dit la vérité. T à 0,5 % près de I : la règle a
  raison. Sinon : **faux positif**, un rachat ou une annulation entre la clôture
  et la page de garde, ou autre chose ; tout écart compte contre la règle.

W et W+1 ne jugent que s'ils valent entre 0,5 et 2 fois T. Une moyenne déposée en
milliers serait toujours « plus proche de S », donc toujours en faveur de la
règle ; D160 en a trouvé. Les écartés sont comptés.

## 3. Critères

| id | question | condition |
|---|---|---|
| K0 | assez de cas | cible : 30 exercices et 10 émetteurs au moins |
| K1 | la règle se trompe-t-elle là où la vérité est connue ? | population étiquetée : raison dans **≥ 95 %** |
| K2 | la moyenne de l'exercice est-elle d'accord ? | cible : W plus proche de S que de T dans **≥ 95 %** |
| K3 | la moyenne de l'exercice suivant est-elle d'accord ? | cible : W+1 plus proche de S que de T dans **≥ 95 %** |

Chaque part exige 30 exercices et 10 émetteurs, sinon elle n'est pas tenue.

- **R1 tenue** (K0 à K3) : retrait sur R1.
- R1 refusée, **R2 tenue** (K0, K1 et K3, K2 n'ayant plus de sens puisque W entre
  dans la règle) : retrait sur R2.
- Les deux refusées : rien ne change dans `app/`.

**Retirer seulement**, comme D160 : S n'est jamais servie. Les autres exercices
d'un émetteur contredit suivent la règle déjà codée pour D160 (retirés, sauf ceux
que la page de garde confirme et ceux qui diffèrent des actions émises déposées).

## 4. Résultats

Lu le **2026-12-13** depuis le pilote local sur `mesures/companyfacts.zip`
(téléchargée le 2026-11-23, 20 609 membres), après le commit `963b1e07` du
protocole. Mesure dans `actions-emises-sans-tag.json`. 16 355 exercices portent
T, N > 0 et une page de garde utilisable, dont 928 sans I.

| critère | R1 | R2 | requis |
|---|---|---|---|
| K0 : la cible | **27 exercices, 7 émetteurs** | **19 et 7** | 30 et 10 |
| K1 : raison là où I dit la vérité | 95,8 % (254 sur 265, 87 émetteurs) | 98,1 % (208 sur 212, 66) | 95 % |
| K2 : la moyenne de l'exercice est d'accord | 19 sur 19, 7 émetteurs | sans objet | 95 %, 30 et 10 |
| K3 : la moyenne suivante est d'accord | 17 sur 17, 6 émetteurs | 15 sur 15, 6 émetteurs | 95 %, 30 et 10 |

**Verdict : `none`. Rien ne change dans `app/`.** Aucun témoin ne contredit la
règle sur la cible, mais il y a trop peu de cas pour la généraliser. Abaisser K0
après lecture serait ajuster le critère au résultat.

Les sept émetteurs de la cible : Occidental Petroleum (2009, 2011 à 2016), Everest Group
(2015 à 2025), Affiliated Managers (2017 à 2019), Ferguson (2022, 2023), Omnicare
(2013, 2014), Safeway (exercice 2009), CPI Corp. (exercice 2011). International
Paper est exclu d'avance ; Oconee Federal et Tellurian sont déjà contredits par
D160. Les moyennes d'Everest, déposées en millions ou en milliers jusqu'en 2021,
n'ont pas jugé (7 exercices).

Les 11 faux positifs de R1 (relus sur le gel, aucun seuil retouché) : quatre sont
Everest, dont le tag des actions émises est dans une autre unité ; les sept autres
sont surtout des actions propres **déjà déduites** de T, avec une page de garde plus
basse (Bath & Body Works, Sotheby's, Vera Bradley). Ce risque est donc réel, et
c'est lui que la moyenne de l'exercice écarte le plus souvent (R2).

## 5. Ce que ce refus laisse servir

Relu au MCP le 2026-12-13 : `ticker_valuation_bands("EG")` sert 74,4 M d'actions,
une capitalisation de **28,9 Md$** et un P/E courant de **18,2**, quand
`ticker_quote("EG")` donne **14,4 Md$** à la même clôture du 11/12, et que la page
de garde du 10-K 2025 porte 54,3 % du nombre servi. Le P/E serait proche de 9.

Suite, dette **D162** : juger la même règle sur une population pas encore lue,
les rapports **trimestriels** (10-Q), avec des critères fixés avant lecture.
