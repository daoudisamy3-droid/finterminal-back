# Phase 0 D79 - la devise des comptes tels que publies

Protocole ecrit et committe AVANT la lecture du panel (2026-11-29).

## 1. La question

Relu au MCP le 2026-11-29 : `ticker_presented_statements("EOG")` ne sert aucune
devise, ni sur `data`, ni sur les colonnes, ni sur les lignes. La lecture
(`XBRL.get_statement`, edgartools installe) porte `units` par periode : un
identifiant d'unite, a resoudre dans `XBRL.units` du depot.

## 2. Panel

Les 21 titres de D76 (13 de R34-0 et 8 neufs), 20-F et 40-F compris (RIO, NVO,
SHEL, VOXR), cinq depots annuels chacun, lus par le chemin du job.

## 3. Criteres, fixes avant la lecture

| | mesure | regle appliquee selon le resultat |
|---|---|---|
| U1 | cellules servies dont l'unite se resout | toute cellule sans unite lue est servie `null`, jamais completee par la voisine |
| U2 | cellules publiees : l'unite lue sur la ligne contre l'unite des faits sans dimension de meme concept, periode et valeur | un seul desaccord : l'unite se prend sur le fait, pas sur la ligne |
| U3 | identifiants d'unite absents de `XBRL.units` | servis `null` |
| U4 | unites distinctes par etat ; lignes dont l'unite change d'une colonne a l'autre ; retraitements reliant deux unites | une seule devise partout n'autorise PAS a la servir au niveau du titre ; deux unites differentes ne se comparent jamais |
| U5 | poids du payload (JSON compact) avec une liste d'unites par ligne | sous le plafond MCP de 200 Ko, sinon une forme plus courte |

Rendu d'une unite : la mesure XBRL sans son prefixe (`iso4217:USD` -> `USD`,
`xbrli:shares` -> `shares`), un quotient en `USD/shares`. Aucune traduction,
aucune deduction depuis le pays ou le formulaire.

Rejeu : `python -m scripts.measure_etats_presentes_devise --fetch` (SEC), puis
sans argument (gel).

## 4. Amendement, ecrit apres la premiere lecture et avant la seconde

U1 a U4 passent (9 152 cellules sur 9 152, 0 desaccord sur 24 995), mais aucune
unite par action ne ressort : EOG, benefice par action 9,17, rendu `USD`.
`_extract_units` (edgartools installe) cherche la premiere mesure AVANT de
chercher la division, et trouve celle du numerateur : un quotient devient une
unite simple. U2 comparait deux lectures de la meme table, il ne pouvait pas le
voir.

| | mesure | regle |
|---|---|---|
| U6 | table des unites de la bibliotheque contre les elements `unit` du document d'instance depose | un seul ecart : les unites se lisent dans le document, pas dans `XBRL.units` |

## 5. Resultats (seconde lecture, 2026-11-29, 21 titres, 101 depots)

| | resultat | consequence |
|---|---|---|
| U1 | 9 152 cellules servies sur 9 152 ont une unite | aucune absente aujourd'hui ; la regle `null` reste |
| U2 | 24 995 valeurs publiees controlees, 0 desaccord | l'unite se prend sur la ligne |
| U3 | 0 identifiant non resolu | - |
| U4 | 0 ligne ne change d'unite entre colonnes, 0 retraitement entre deux unites | la garde « deux unites ne se comparent pas » ne retire rien |
| U5 | 66 409 octets au pire titre (CRWD) | une liste `units` par ligne, sous le plafond |
| U6 | **197 unites sur 1 273 declarees sont fausses dans la bibliotheque**, toutes des quotients (`USD/shares`, `USD/bbl`, `USD/MMBTU`, `DKK/USD`...), sur les 21 titres | les unites se lisent dans le document d'instance |

Cellules servies par unite : `USD` 8 394, `DKK` 390, `USD/shares` 218,
`shares` 140, `DKK/shares` 10. Les trois 20-F en dollars (RIO, SHEL, TTAM)
sortent en `USD`, NVO en `DKK` : rien n'est deduit du formulaire ni du pays.

Servi : `rows[].units`, aligne sur `values`. Le jeu deja ecrit n'a pas la cle ;
le job relit une fois chaque ligne qui en manque.

Verifie par la vraie lecture du job (`sec_read`) le meme jour : EOG, benefice
par action 9,17 `USD/shares` ; NVO, chiffre d'affaires 309 064 M `DKK`.

Limite : panel sans emetteur ayant change de devise de presentation ; la garde
de comparaison n'est prouvee que par un test, pas par un cas reel.
