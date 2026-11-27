# D44 — les déclarants d'un dépôt conjoint sont-ils un seul acheteur ?

## 1. Le symptôme (D43-0, `docs/phase0/ventes-doublees.md` §3, hors critère)

`aggregate_insider_buys` compte chaque déclarant d'un dépôt comme un acheteur.
Sur le jeu `2026q1` : 241 dépôts d'achats conjoints, 1 002 déclarants, et
**56 émetteurs** n'atteignaient deux acheteurs ou plus que par **un seul**
dépôt (`MLYS` : 5 « acheteurs », un dépôt de Lightspeed). `ticker_insiders` n'a
pas ce défaut : edgartools joint les déclarants d'un dépôt en un seul nom, donc
une ligne, donc un initié.

## 2. La décision, écrite avant tout code : tranchée par le texte publié

**Oui, et ce n'est pas une préférence de produit : c'est la règle de dépôt.**
17 CFR 240.16a-3(j) (`docs/sources/ecfr-17-cfr-240-16a-3-2026-11-27.md`) ne
permet le dépôt conjoint qu'à des personnes « beneficial owner of **the same**
equity securities », ou à un groupe dont les détentions sont additionnées. Une
ligne d'un Form 4 conjoint est donc **une** transaction sur **une** détention,
déclarée au nom de chacun ; compter cinq acheteurs, c'est compter cinq fois la
même décision. Aucun ticket d'arbitrage : la doctrine n'en ouvre pas pour une
question qu'un texte publié tranche.

**La règle.** Pour un émetteur et un jeu, deux déclarants sont **le même
acheteur** quand ils signent ensemble un dépôt dont un achat est gardé (après
D42 et D43). Le lien est transitif : un dirigeant qui achète seul puis signe un
dépôt conjoint avec le fonds qu'il gère est relié au fonds. Le nombre servi
(`insider_buyers`) est le nombre de ces groupes. Ce qu'elle ne fait pas :

- elle ne relie pas deux dépôts séparés qui ne partagent aucun déclarant — c'est
  la règle C3 de D43, qui reste seule juge de « separately » ;
- elle ne touche ni le nombre d'achats, ni la valeur, ni les dates : un dépôt
  conjoint n'a qu'une ligne par transaction, déjà comptée une fois ;
- elle ne relie rien d'un émetteur à l'autre (un fonds qui achète deux titres
  reste un acheteur sur chacun).

Prix nommé : la transitivité peut réunir deux personnes qui ont aussi acheté
chacune pour leur compte (un gérant et son fonds). C'est voulu — elles ont
déclaré une détention commune — et c'est mesuré en §4 (`RMCF`, `LOGC`).

## 3. Critères, écrits et poussés AVANT la lecture du jeu

Jeu : le dernier publié sur les quatre trimestres (celui de D43-2, `2026q1`),
lu par `read_form345`, le code servi. « Avant » = le code de `main` (D43-2) ;
« après » = la règle du §2.

- **K1 — le cas nommé** : `MLYS` passe de 5 acheteurs à **1**.
- **K2 — innocuité, 100 % exigé** : aucun émetteur dont **tous** les achats
  gardés viennent de dépôts à un seul déclarant ne change de compte.
- **K3 — le compte ne monte jamais** : pour chaque émetteur, après ≤ avant.

K1 à K3 tiennent, ou rien n'entre dans `app/`. Servis sans seuil, pour la
lecture : le nombre d'émetteurs à deux acheteurs ou plus avant et après, ceux
qui passent sous deux (comparés aux 56 de D43-0, mesurés avant D43-2), et
`RMCF`, `LOGC`, `TPVG`, `SABR`.

Rejouer : `python -m scripts.measure_achats_conjoints` (lecture seule,
`SEC_EDGAR_USER_AGENT` requise et jamais imprimée ; sortie 3, rien d'écrit, si
le jeu ne se lit pas).
