# Lot 15-0 — la porte de limites : sur quoi se calcule un « 20 % » ?

Mesuré le 2026-11-29 vers 23:00 UTC, depuis le pilote local. Rejouable hors
réseau : `python -m scripts.measure_porte_limites` relit
`docs/phase0/porte-limites.json` (livre et fiche d'ordre figés par le MCP).

## 1. Le texte et ce qu'il ne dit pas

Résumé du lot 15 (`docs/lots-14-29.md`, copie du commentaire de Daoudi sur
`#704`) : « fichier de limites unique (20 % par ligne, 40 % par secteur, frais
1 %, −15 %), `check_proposal()` PASS/REVIEW/BLOCK appelé par `record_proposal`,
état ALLOWED/REDUCING/HALTED. Frais 1 % = REVIEW, jamais BLOCK. »

Trois choses ne s'y lisent pas, et chacune change le code :

1. **l'assiette** des 20 % et 40 % : le livre fictif n'a **aucun capital**
   (`fund_journal` ne porte qu'un montant par ligne, `DEFAULT_NOTIONAL_EUR` =
   1 000 €) ;
2. **le −15 %** : perte du livre depuis son plus haut, ou perte d'une ligne
   depuis son entrée (le même chiffre est le pré-mortem du lot 11a) ;
3. **REDUCING** : ce qui y fait entrer et ce qu'il interdit.

## 2. Ce que le livre sert aujourd'hui

`fund_book` : **0 ligne**, `value_eur: null`. Aucune proposition n'a jamais été
inscrite. Une Phase 0 sur des lignes réelles n'est donc pas possible : la mesure
porte sur la règle, rejouée sur dix propositions `BUY` au montant par défaut,
un titre neuf chacune, deux par secteur. Une proposition bloquée n'est pas
inscrite, comme le fera `record_proposal`.

## 3. L'assiette tranche tout

| assiette | admises sur 10 | ce qui se passe |
|---|---|---|
| A — valeur du livre APRÈS la proposition | **0** | la première ligne pèse 100 % d'un livre vide, elle est bloquée, le livre reste vide : **aucune ligne ne peut jamais s'ouvrir** |
| B — capital déclaré, 5 000 € | 10 | dès la 6ᵉ ligne la somme des « poids » dépasse 100 % (120 % à la 6ᵉ, 200 % à la 10ᵉ) : ce ne sont plus des poids |
| C — le plus grand des deux | 10 | 20 % tant que le livre est sous le capital, puis vrais poids (16,7 % à la 6ᵉ, 10 % à la 10ᵉ) |

**5 000 € n'est pas un choix** : c'est le plus petit capital qui laisse passer
une ligne au montant par défaut du livre (1 000 € / 20 %). Un capital plus
grand se déclare dans le fichier de limites.

L'assiette A, la lecture littérale, est **refusée par la mesure** : elle
ferme le livre. Entre B et C, C est la seule qui garde un sens de « poids »
quand le livre dépasse son capital ; le texte ne dit pas si le capital est
aussi un plafond d'engagement (B + refus au-delà), et ce plafond n'est pas
dans le résumé.

## 4. Les frais : la limite ne mord pas au montant par défaut

Frais observé (fiche d'ordre, 14 ordres payés sur 19) : **0,9971 €** par
ordre, soit **0,0997 %** d'une ligne de 1 000 €. Le seuil de 1 % n'est franchi
que sous **99,71 €** (199,41 € avec conversion de devise, servi par la fiche).
Le frais servi par la fiche est une **borne basse** (`limit_exceeded` vaut
`true` ou `null`) : la porte ne peut dire REVIEW que sur la borne basse ; en
dessous, elle dit « frais sous 1 % au moins pour la part connue », jamais
« coût complet sous 1 % ».

## 5. Ce que le code devra respecter, quel que soit l'arbitrage

- un titre **sans secteur** dans `universe` (`load_sector_map` rend `None`)
  ne passe pas la limite de secteur en silence : REVIEW avec sa raison ;
- un livre dont une ligne n'est pas valorisée (`unpriced_lines`) n'a pas de
  poids connu : REVIEW nommé, jamais un poids calculé sans elle ;
- `EXIT` réduit toujours l'exposition : il n'est jamais bloqué par une limite
  de poids.

## 6. Suite

Ticket d'arbitrage `#714` ouvert le 2026-11-29 (assiette, −15 %, REDUCING), avec
l'option appliquée par défaut : **assiette C, capital 5 000 € ; −15 % = perte
du livre depuis son plus haut → HALTED ; une limite dépassée par la dérive des
cours → REDUCING (tout BUY bloqué, EXIT admis).** Le code (15-1) attend sa
réponse.
