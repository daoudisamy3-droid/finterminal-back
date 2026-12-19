# D212-14 — le titre du corps collé à l'avis du conseil (Mastercard)

Sonde : `python -m scripts.measure_titre_colle_a_l_avis` (rejoue la règle sur les textes gardés dans
`mesures/avis-conseil/`, hors dépôt) ; `--fetch neuf25` lit la SEC, une fois.
Sections 1 à 3 écrites le 2026-12-19, **avant** la lecture du panel `neuf25`.

## 1. Ce qui est relevé

`ticker_governance("MA")` sert la résolution n° 2 sans intitulé et ne sert pas la n° 4.

La file accusait le sommaire, qui met deux « Proposal N: » par ligne. Compté sur les 2 161 circulaires
déjà lues : **douze** ont cette forme, et les onze autres sont servies entières (dix) ou incomplètes pour
une autre raison (`0001193125-25-072821`, § 5) : le titre du corps y suffit. Ce n'est donc pas la cause.

Chez Mastercard, le titre du corps porte l'avis dans sa colonne de droite :
« Proposal 2: Advisory approval of Mastercard's executive compensation      The Board unanimously
recommends that stockholders vote FOR… ». Les blancs réduits, la ligne est une phrase du mode
d'emploi, et elle est écartée. Aucun des cinq titres du corps n'est retenu.

## 2. Règle

Une ligne qui s'ouvre par un numéro de résolution suivi d'un deux-points ou d'un tiret, et dont la
colonne de droite (blanc d'au moins quatre espaces) commence par « The Board » ou « Our Board » et
recommande, donne pour titre sa première colonne. Elle doit nommer un sujet, ne pas être coupée, ne
pas citer une autre résolution. Ce titre passe **après** tous ceux que la lecture trouvait déjà.

## 3. Critères

- **C0** : `MA` (0001141391-26-000021) sert cinq résolutions, toutes avec l'intitulé du corps, avis
  FOR, FOR, FOR, AGAINST, AGAINST.
- **C1** : chaque ligne changée est relue, sur les textes d'avant comme sur le panel neuf : aucun
  intitulé faux, aucune résolution inventée.
- **C2** : aucune résolution perdue, aucun avis perdu ni inversé.
- Panel `neuf25` : 100 circulaires `DEF 14A` de 2025 et 2026 que la recherche plein texte de la SEC rend
  pour « Board unanimously recommends that stockholders vote AGAINST this proposal », « Board unanimously
  recommends that shareholders vote AGAINST this proposal » et « unanimously recommends that stockholders
  vote FOR each nominee to serve as director », moins celles déjà lues, tirées par numéro de dépôt ; plus
  les circulaires de Mastercard de 2022 à 2025, comptées à part. Ouvert une fois. Moins de cinq
  circulaires touchées hors Mastercard : la preuve est dite mince. Un critère manqué est écrit ici.

## 4. Résultats (2026-12-19)

**Textes déjà lus (2 161)** : 7 ont cette forme, **1 touchée** (Mastercard 2026, `0001141391-26-000021`),
1 résolution ajoutée (la n° 4, « Consideration of a stockholder proposal regarding shareholder right to
act by written consent », AGAINST), 1 renommée (la n° 2, sans intitulé avant, « Advisory approval of
Mastercard’s executive compensation », FOR). Aucune retirée, aucun avis changé.

- **C0 tenu** : Mastercard 2026 sert cinq résolutions, toutes avec l'intitulé du corps, FOR, FOR, FOR,
  AGAINST, AGAINST.
- **C2 tenu** : 0 résolution perdue, 0 avis changé, sur les deux jeux.

**Panel `neuf25`** : la recherche plein texte n'a rendu que **13** circulaires neuves (les autres étaient
déjà lues), plus les 4 de Mastercard 2022 à 2025 : 17 textes. **4 touchés, tous Mastercard**, 12
résolutions ajoutées, 4 renommées (la n° 2 de chaque année), 0 avis changé. **Hors Mastercard : 0
circulaire touchée, donc la preuve est dite mince** (critère écrit d'avance : moins de cinq) ; la règle
n'est établie que sur Mastercard, cinq années de suite, et ne casse aucune des 2 174 autres.

- **C1 tenu pour 14 lignes sur 16, avec une limite connue** : chaque intitulé relu est celui du corps.
  Deux (Mastercard 2025, n° 4 et n° 6) sortent coupés à « … limit liability of » et « … implement other » :
  c'est le plafond de 120 caractères que la lecture applique déjà à tout intitulé, pas la règle neuve. Un
  titre coupé nomme encore la résolution, ce que « sans intitulé » ne faisait pas.
