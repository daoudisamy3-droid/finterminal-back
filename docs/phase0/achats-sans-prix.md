# D45 — un achat sans prix déclaré par deux dépôts compte-t-il une fois ?

## 1. Le symptôme (D43-2, `docs/phase0/ventes-doublees.md` §6)

Sur le jeu `2026q1`, **8 émetteurs** (`BWIV`, `IRAB`, `ARCI`, `PONO`, `PAAC`,
`AACOU`, `KTWO`, `ZKP`) n'atteignent deux acheteurs que par des parts privées de
SPAC que le sponsor déclare en direct et que son dirigeant déclare « See
Footnote », la note nommant le sponsor ; **le prix est vide des deux côtés**.
`NBRG` et `XSLLU` (même porteur, « Ltd » contre « Limited ») restent doublés
pour la même cause. D43-1 a décidé qu'un prix absent n'est pas une égalité
(`test_a_missing_price_is_not_proof_of_equality`) : la clé de rapprochement
`(date, sens, quantité, prix)` ignore toute ligne au prix vide.

## 2. La décision, écrite avant tout code

**Deux prix vides sont le même chiffre déclaré, et la preuve reste la
déclaration.** Dans la règle C3 de D43-0, l'égalité des chiffres ne prouve rien
(136 paires de mêmes chiffres étaient deux acheteurs) : elle ne sert qu'à
désigner les paires candidates. Ce qui relie deux lignes, c'est ce que les
dépôts déclarent — un déclarant commun, une détention indirecte qui nomme
l'autre déclarant, la même nature indirecte. Un prix vide des deux côtés ne
retire rien à cette preuve ; il ne l'ajoute pas non plus.

**La règle.** La clé candidate devient `(date, sens, quantité, prix)` où un
prix vide n'égale qu'un prix vide. Date, sens ou quantité vides : rien n'est
relié, comme avant. **Un prix vide et un prix déclaré ne sont jamais
rapprochés.** Le reste de C3 est inchangé, et la règle reste partagée avec
`ticker_insiders` (`split_duplicate_transactions`).

Prix nommé : une même détention qui achète deux fois le même jour la même
quantité sans prix, déclarée dans deux dépôts, serait comptée une fois. C'est
ce que K3 lit, paire par paire.

## 3. Critères, écrits et poussés AVANT la lecture du jeu

Jeu : le dernier publié sur les quatre trimestres (celui de D43-2 et D44,
`2026q1`), lu par `read_form345`, le code servi. « Avant » = le code de `main`
(D44 : un prix vide ne relie rien) ; « après » = la règle du §2.

- **K1 — les cas nommés** : chacun des 8 émetteurs du §1 passe **sous deux
  acheteurs** (`count_buyers`).
- **K2 — innocuité, 100 % exigé** : aucun achat AU PRIX DÉCLARÉ ne change de
  sort (même ensemble d'achats gardés), donc la valeur servie de **chaque**
  émetteur est inchangée.
- **K3 — la lecture, 100 % exigé** : chaque paire nouvellement reliée est relue
  (déclarants, détention, nature, notes) et rangée par la classe C1 de D43-0.
  **Aucune** ne doit être `titres_distincts`.
- **K4 — le compte ne monte jamais** : pour chaque émetteur, acheteurs et
  achats après ≤ avant.

K1 à K4 tiennent, ou rien n'entre dans `app/`. Servis sans seuil : le nombre
d'émetteurs à deux acheteurs ou plus avant et après, les doublons écartés en
plus, et `NBRG`, `XSLLU`.

Rejouer : `python -m scripts.measure_achats_sans_prix` (lecture seule,
`SEC_EDGAR_USER_AGENT` requise et jamais imprimée ; sortie 3, rien d'écrit, si
le jeu ne se lit pas).
