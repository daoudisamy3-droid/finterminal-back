# D220 — le bénéfice net de la circulaire, balisé à la mauvaise échelle

Sonde : `python -m scripts.measure_benefice_circulaire --fetch companyfacts.zip`
(fige le brut depuis l'archive publique de la SEC), puis sans option (moitié
« dev ») ou `--moitie neuf`.

## 1. Ce qui est relevé

`ticker_governance("JAKK")`, lu au MCP le 2026-12-19 vers 03:08 UTC en relisant
D203-25 : `pay_vs_performance.years[].net_income` vaut 38 113 000 000 $ pour 2023.
Le rapport annuel publie 38 113 000. D217 et D218 n'ont vérifié que la paie et les
rendements.

## 2. La preuve

La SEC range côte à côte, sous le même concept `us-gaap:NetIncomeLoss`, le montant
de la circulaire (forme `DEF 14A`) et celui du rapport annuel (`10-K`). Aucun seuil
d'invraisemblance n'est donc utile : on compare deux publications de la même société
pour le même exercice.

Population : toute société de l'archive du 2026-11-23 dont une circulaire balise un
bénéfice net. CIK pair = « dev », impair = « neuf ».

## 3. Règle, écrite sur la moitié « dev »

1. **Preuve** : le bénéfice de la circulaire vaut, à 1 % près, une puissance de dix
   d'au moins 100 fois (ou un centième) celui d'un rapport annuel du même exercice,
   et aucun rapport annuel n'en est à moins d'un facteur dix. Le signe n'est pas lu
   (Duos imprime sa perte sans signe).
2. **Même circulaire, même ordre de grandeur** : Interactive Strength 2025 publie
   -23 698 pour -23 968, au même facteur que ses deux autres exercices.
3. **Exercice sans rapport annuel à sa date** : il sort si tous les exercices
   comparés de la circulaire sont faux (Onto, dont l'exercice finit un 1er janvier).

Le montant sort à `null`, nommé `net_income` dans `scale_errors`. Il n'est pas
remplacé par celui du rapport annuel, déjà servi par les fondamentaux.

## 4. Critères, écrits avant de lire la moitié « neuf »

- **C1** — aucun montant égal à celui d'un rapport annuel du même exercice n'est retiré.
- **C2** — chaque société retirée est relue : le montant retiré et celui du rapport
  annuel ont les mêmes chiffres, ou la règle 2 ou 3 le couvre. Au plus une erreur.
- **C3** — les montants gardés à plus d'un facteur dix du rapport annuel sont nommés,
  au plus 1 % des exercices.
- **C4** — la moitié « neuf » porte au moins dix sociétés touchées ; sinon la règle
  n'est pas confirmée.

Commit du protocole : `cb868118`, poussé avant la lecture de la moitié « neuf ».

## 5. Résultat (lecture du 2026-12-19)

| | dev | neuf |
|---|---|---|
| sociétés | 929 | 922 |
| exercices | 3 774 | 3 792 |
| égaux au rapport annuel | 2 362 | 2 331 |
| **sociétés dont un bénéfice est retiré** | **56** | **58** |
| exercices retirés | 195 | 194 |
| dont égaux à un rapport annuel (C1) | 0 | 0 |
| gardés à plus d'un facteur dix (C3) | 5 | 18 (0,47 %) |

Comptes refaits le 2026-12-19 (`exercice-voisin.md`, § 7). Les quatre critères tiennent, règle inchangée. C2 : sur les 194 exercices neufs, 181
ont les trois mêmes premiers chiffres que le rapport annuel ; les 13 autres, relus,
sont un arrondi (RxSight, 66,8 pour 66 756 000) ou la règle 2 (Clarus, -15 788 pour
-10 146 000, en milliers comme ses autres exercices).

**114 sociétés sur 1 851, soit 6 %.** La plupart publient trop petit, pas trop grand :
FedEx 4 433 $, Medtronic 4 801 $, Arista 3 511 $, PG&E 2 593 $. JAKKS n'était que la
plus visible.

Par la vraie route, depuis le poste : `JAKK`, `ANET`, `PCG`, `FDX` sortent à `null`
sur tous leurs exercices ; `EOG` et `TMDX` ne changent pas. Le contrôle coûte 0,2 à
0,34 s (deux lectures `companyconcept`).

Quand la SEC ne répond pas à ces deux lectures, le bénéfice n'est pas vérifié : il
sort à `null`, `degraded_fields` nomme `net_income`, et la réponse n'est pas mise en
cache.

## 6. Ce que ça ne fait pas

- **Elastic et American Superconductor** balisent en plus chaque bénéfice un an trop
  tôt (le -203 848 d'Elastic, daté 2021, est celui de 2022). L'échelle est fausse
  aussi, mais l'exercice ne correspond plus. Corrigé par D220-2 (`exercice-voisin.md`).
- Harte Hanks est décalée d'un an, elle aussi (D220-2). Cohu, MIND Technology, Kelly, Treace, Ecovyst, Harmonic, EchoStar, TechTarget, Valaris
  publient un autre montant que le bénéfice de l'exercice, Tvardi un chiffre de moins.
  Rien n'y prouve une échelle.
- Une société sans rapport annuel à la SEC n'a pas de témoin : son bénéfice reste servi.
