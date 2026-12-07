# Lot 29-0 — Phase 0 : les plus-values au format de la 2074

Rejouable : `python -m scripts.measure_plus_values_2074` (hors réseau, sur le
gel 22-0, le gel de change D62-0, le relevé `plus-values-2074-servi.json` et les
sources déposées) → `docs/phase0/plus-values-2074.json`. Mesuré le 2026-12-01.

Le résumé du lot 29 tient en trois phrases : « PMP en EUR en `Decimal`, test sur
l'exemple BOFiP (= 103). Tout FIFO est refusé. » **Les trois tiennent**, mais
elles laissent ouvertes quatre questions que les documents tranchent, et le
compte montre que **le P&L réalisé affiché aujourd'hui n'est pas le résultat
fiscal**, jusqu'au signe. Rien ici n'est un conseil fiscal : la fiche reproduira
le calcul du formulaire, elle ne choisit pas à la place du déclarant.

## 1. Les sources, toutes joignables depuis le poste

| ce qu'il établit | source |
|---|---|
| PMP obligatoire, inchangé par les ventes ; exemple **103 €** et **1 050 €**, puis **105 €** et **600 €** | BOFiP BOI-RPPM-PVBMI-20-10-20-40 § 20 et § 50 |
| PMP calculable compte par compte | même texte, § 40 |
| cours d'achat converti « au taux de change applicable à la date de l'opération » | BOI-RPPM-PVBMI-20-10-20-20 § 170 (version du 26/10/2026) |
| cours de cession converti de même | BOI-RPPM-PVBMI-20-10-10-10 § 20 |
| frais d'acquisition « correspondant aux titres cédés », frais de cession déduits | BOI-RPPM-PVBMI-20-10-20-10 § 40-50 ; 20-10-10-10 § 260-270 |
| les lignes 512 à 524 du cadre 510 | formulaire 2074 « réalisées en 2025 », page 2 |
| 512 = date de **règlement-livraison** ; PMP obligatoire ; exemple 105 € / 2 250 € | notice 2074-NOT, page 11 |
| dispense si « vos banques ont calculé pour vous toutes vos plus ou moins-values » | même notice, page 4 |

Transcriptions : `docs/sources/bofip-plus-values-pmp-2026-12-01.md`,
`impots-formulaire-2074-2026.md`, `impots-notice-2074-2026.md`.

**Limite de date** : formulaire et notice portent les cessions **2025** ; les
ventes du compte sont de 2026, leur formulaire paraîtra au printemps 2027.

## 2. Le calcul, contre les trois exemples publiés

`cessions_2074` rend les lignes 512 à 524, une par vente, en `Decimal` :

- **ligne 520 = PMP HORS frais.** Le formulaire sépare 521 (prix global) et 522
  (frais d'acquisition) ; le moteur actuel met les frais dans le PRU. La ligne
  523 (= 521 + 522) redonne le même total, mais 520 et 522 seraient faux.
- **ligne 522 = frais d'acquisition au prorata des titres cédés** (§ 40), tenus
  comme le PMP : la moyenne par titre ne bouge pas à la vente.
- **la série est l'ISIN** (« titres de même nature »), pas le ticker (§ 4).

Les deux exemples du BOFiP passent en enchaînant (103 € → 1 050 € ; stock de
250 à 103 € → 105 € → 600 €), celui de la notice aussi (105 € → 2 250 €). FIFO
donnerait 1 750 € à l'exemple 1 : un test le refuse.

## 3. Le compte : quatre ventes, et l'écran ne dit pas le résultat fiscal

Quatre ventes en 2026, toutes sur des lignes soldées : CRWD (03-05), NVO
(03-16), VOXR (08-06, deux ordres). Ligne 524 au change enregistré sur chaque
transaction (`auto`, la barre Yahoo du jour) et au fixing BCE du jour (gel D62-0),
contre le `realized_pnl_eur` servi le 2026-12-01 à 01:13 UTC :

| titre | servi à l'écran | 2074, change enregistré | 2074, fixing BCE | servi − 2074 |
|---|---|---|---|---|
| CRWD | +0,90 € | +0,96 € | +0,82 € | −0,06 € |
| **NVO** | **−1,72 €** | **+0,13 €** | −0,64 € | **−1,86 €** |
| VOXR | −6,76 € | −6,07 € | −5,90 € | −0,69 € |
| **total** | **−7,58 €** | **−4,98 €** | **−5,71 €** | −2,60 € |

- *(Corrigé par D132 le 2026-12-07 : le servi est maintenant la colonne « change
  enregistré », au centime près ; l'écart restant est celui du fixing BCE.)*
- **Le servi convertit le résultat en dollars au change du JOUR DE LA LECTURE**
  (`portfolio_service.py`, `realized_native * spot_to_eur`). Il bouge donc
  chaque jour pour une vente close depuis des mois, et il ignore le change
  gagné ou perdu entre l'achat et la vente. Sur NVO l'écart vaut 1,86 € et
  **retourne le signe** : une perte à l'écran, un gain sur la 2074 au change
  enregistré (le dollar est passé de 0,855 € à l'achat à 0,8745 € à la vente).
- **Le jeu de change pèse 0,73 € sur 4,98 €** (15 %), et 0,77 € sur NVO seul,
  où il retourne encore le signe (+0,13 € contre −0,64 €). Aucun texte déposé
  ne nomme la source du « taux de change applicable » : c'est un point « à
  vérifier », et le jeu retenu se nomme dans la réponse (comme au lot 28).
- **VOXR, deuxième ordre** : 0,007 titre vendu 0,03 € pour 1,00 € de frais.
  Ligne 518 négative (−0,97 €) ; le formulaire n'en dit rien. Servi tel quel,
  « à vérifier ».
- Toutes les ventes soldent leur ligne : sur ce compte, PMP et FIFO donnent le
  même total par titre et ne diffèrent que dans le partage entre les deux
  ordres VOXR. Seul l'étalon publié distingue les deux méthodes.

## 4. La « même nature » : AIXA et AIXA.DE sont une seule série

Le moteur tient le PRU par **ticker** ; l'ISIN `DE000A0WMPJ6` est saisi sous
AIXA (trois achats de mars) et AIXA.DE (un achat de septembre). PMP hors frais :
**31,4472 €** et **35,60 €** par ticker, **33,5222 €** par ISIN. Une vente
d'AIXA.DE aujourd'hui serait déclarée avec un prix de revient faux de 2,08 €
par titre. Rien de vendu : le défaut attend, il ne mord pas encore.

## 5. Ce que la Phase 0 décide pour 29-1

- **Par vente** : les lignes 512 à 524 du cadre 510, série = ISIN, PMP hors
  frais en 520, frais au prorata en 522, chaque montant au change de **son**
  opération. Calcul en `Decimal`, arrondi au centime à l'affichage seulement.
- **Le change** : le fixing BCE du jour de l'opération (jeu `ecb_reference`,
  celui du lot 28), nommé dans la réponse ; un jour sans fixing → `null` et sa
  raison, jamais le jour voisin en silence.
- **Une vente au-delà du stock** est refusée et nommée, jamais calculée sur un
  stock négatif.
- **Un split** entre l'achat et la vente : la quantité de la vente est dans la
  base de son jour. 29-1 réutilise `split_factor` du moteur pour ramener les
  achats à cette base (le coût ne s'ajuste pas) ; aucun cas sur le compte
  (CRWD a été divisé après sa vente).
- **Servi « à vérifier »** : la date de règlement-livraison (ligne 512) n'est
  pas saisie, seule la date d'ordre l'est — elle ne change l'année qu'aux
  derniers jours de décembre ; la source du change ; une ligne 518 négative ;
  la dispense (cas n° 1) si XTB calcule lui-même les plus-values, ce que rien
  dans FinTerminal ne dit (`ifu_2561_ter` du lot 27).
- **Deux ordres le même jour sur le même ISIN** : la date n'a pas d'heure ;
  achat avant vente, nommé. Aucun cas sur le compte.
- **Aucun impôt dû** n'est servi : le taux dépend de l'option barème ou PFU et
  du foyer. Rien à l'écran de la page Portefeuille ne change à 29-1 : l'écart
  entre le P&L affiché et le résultat fiscal se dit dans la réponse de la
  route, il ne se corrige pas en silence dans le servi existant.

## 6. 29-1 : ce qui est servi, et ses limites

`GET /api/v1/portfolio/capital-gains`, outil `portfolio_capital_gains`, calcul
dans `app/services/capital_gains.py` (la sonde 29-0 l'importe, son JSON ne
bouge pas). Essai du 2026-12-01 sur le carnet figé, BCE et Yahoo en direct :
quatre lignes, 0,82 / −0,64 / −4,89 / −1,00 €, total −5,71 € (§3), 3 Ko.

- **Un achat sans fixing** rend `null` toutes les ventes de sa série jusqu'à ce
  que le stock retombe à zéro : son coût entre dans chaque PMP suivant.
- **Après une vente au-delà du stock**, les ventes suivantes de la série sont
  refusées aussi : le carnet est incomplet.
- **Une opération sans ISIN** rend incalculables les séries de son ticker.
- **Une source de splits qui lève** est nommée (`splits_unavailable`). Une
  source qui répond vide à tort ne se distingue pas d'une absence de split.
- **Pas de total par année** : il se lit ligne à ligne.
