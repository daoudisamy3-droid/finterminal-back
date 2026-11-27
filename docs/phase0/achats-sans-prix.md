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

## 4. Mesure (2026-11-27, `scripts/measure_achats_sans_prix.py`, gel `achats-sans-prix-mesure.json`)

Critères poussés à 13:38 UTC (`cb25f23`), sonde lancée ensuite. Jeu `2026q1`
(dépôts du 2026-01-02 au 2026-03-31), 1 125 émetteurs acheteurs.

| `2026q1` | avant (D44) | après (D45) |
|---|---|---|
| émetteurs à deux acheteurs ou plus | 416 | **407** |
| achats écartés comme doublons, en plus | — | **14** |

- **K1 tient** : les 8 émetteurs nommés passent à **1** acheteur (`IRAB` 3 → 1,
  les sept autres 2 → 1).
- **K2 tient** : aucun achat au prix déclaré ne change de sort, aucune valeur
  servie ne bouge (les 14 lignes écartées n'avaient pas de prix, donc pas de
  valeur).
- **K3 tient — 14 paires relues, 14 `memes_titres`, 0 `titres_distincts`** :
  - **12 paires** : un dirigeant déclare « See footnote », et la note dit
    « reflects the N private units owned by <sponsor> », le sponsor déclarant les
    mêmes N parts en direct (`BWIV`, `PONO`, `PAAC`, `XSLLU`, `AACOU`, `KTWO`,
    `ARCI`, `ZKP`, deux fois `IRAB` et deux fois `NBRG` : deux dirigeants pour
    un sponsor) ;
  - **2 paires `PALOU`** : Anna Maria Staples déclare seule puis signe le dépôt
    conjoint de Paloma Capital Group (déclarant commun), même note « the sponsor
    acquired … 350 000 units ». `PALOU` reste au-dessus de deux.
- **K4 tient** : aucun compte d'acheteurs ni d'achats ne monte.

**9 émetteurs passent sous deux acheteurs** : les 8 de K1, plus `NBRG` (3 → 1,
la cause annoncée en D43-2). **`XSLLU` reste à 2** : un doublon écarté (4 → 3
achats), mais l'acheteur restant n'est pas décomposé ici.

**`ticker_insiders`** partage la règle (`split_duplicate_transactions`) : le
panel de D43-0 n'avait aucune paire d'achats ; il n'est pas rejoué, donc ce
que la règle change aux ventes sans prix de la fiche n'est **pas mesuré**
(les tests fixent le sens : rien sans déclaration qui relie, jamais un prix
vide contre un prix déclaré). Saut de `_SMART_MONEY_CACHE_VERSION`
(v6 → v7) pour que le cache de 6 h ne serve pas l'ancienne règle.

**En production** : rien ne change pour les achats groupés avant que l'étape
`insiders` soit relancée (instantané servi du 2026-09-18) :
`python -m scripts.refresh_discovery_metrics --stage insiders`.
