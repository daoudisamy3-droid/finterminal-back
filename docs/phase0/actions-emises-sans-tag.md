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
