# D43-0 — les mêmes ventes d'initiés comptées deux fois, sous deux noms

## 1. Le symptôme (MCP `ticker_insiders('TTAN')`, relu le 2026-11-27 à 11:20 UTC)

Six ventes des 22 et 23/06/2026 sortent à l'identique (date, quantité, prix)
sous `William J.G. Griffith` et sous `ICONIQ Strategic Partners V, L.P. / … /
ICONIQ Strategic Partners V TT GP, Ltd.` : 85, 115, 39 739, 53 295, 590 et 791
titres, soit **94 615 titres et 6,0 M$** de chaque côté, sur 52,0 M$ servis.
`n_sellers` = 7. Verdict `DISTRIBUTION` (69,1 bps pour un seuil de 10).

Hypothèse **non vérifiée** à l'écriture : un administrateur et le fonds qu'il
représente déclarent chacun les mêmes titres.

## 2. Critères, écrits et poussés AVANT toute lecture d'un Form 4

**C1 — la nature, paire par paire.** Une « paire candidate » est deux lignes
servies pour un même titre avec la même date, le même sens (P ou S), la même
quantité et le même prix, sous deux déclarants différents. Pour chaque paire, le
XML des deux Form 4 est lu à la SEC (numéro d'accès, déclarants
`reportingOwner`, case `directOrIndirectOwnership`, `natureOfOwnership`, notes).
Chaque paire est rangée dans UNE classe :

- `meme_depot` : les deux lignes viennent du même numéro d'accès (le service
  lit deux fois un dépôt) ;
- `memes_titres` : deux dépôts, la ligne est en détention **indirecte** (`I`)
  d'au moins un côté, et ce que les dépôts déclarent (nature de la détention,
  notes) désigne **le même porteur** des titres ;
- `titres_distincts` : ce qui est déclaré désigne des porteurs différents
  (par exemple deux détentions directes `D` de deux personnes) ;
- `indetermine` : ce qui est déclaré ne permet pas de trancher.

**C2 — la décision, fixée d'avance par la classe.**

- `meme_depot` : un dépôt se lit une fois ; corriger la lecture.
- `memes_titres` : une transaction n'a eu lieu qu'une fois. Elle compte **une
  fois** dans les titres, les montants et le nombre de cessions ou d'achats ; le
  doublon est **écarté et compté** à part (jamais retiré en silence). Le nombre
  de vendeurs (ou d'acheteurs) distincts compte le porteur une fois.
- `titres_distincts` : rien ne change, ce sont deux transactions.
- `indetermine` : rien n'est écarté (une égalité de chiffres n'est pas une
  preuve) ; la paire est comptée et nommée dans la mesure.

**C3 — une règle lisible dans le dépôt, éprouvée sur un panel.** Égalité de
date, de prix et de quantité ne suffit pas : la règle retenue pour D43-1 doit
s'écrire avec des champs du Form 4. On compte, sur le panel, les paires
candidates par classe : la clé « chiffres égaux » seule se trompe sur toute
paire `titres_distincts`, et c'est ce compte qui dit si une règle plus fine est
nécessaire. Panel choisi par une règle, le même que D42-0 : portefeuille et
watchlist du 2026-11-27, plus le premier pair (`ticker_peers`) de chacun ;
mêmes bornes que le service (180 jours, 50 dépôts au plus par titre).

**C4 — les achats.** Le même doublon côté achats fabriquerait un second
acheteur, donc un `ACCUMULATION` (seuil : deux acheteurs distincts). Compté sur
le même panel : paires candidates côté P, et titres dont le verdict changerait
sans les doublons `memes_titres`. Sur le jeu trimestriel des achats groupés
(`aggregate_insider_buys`), compter les achats d'un même émetteur déclarés à
l'identique (date, quantité, prix) sous deux déclarants, et les émetteurs qui
passeraient sous deux acheteurs sans eux.

## 3. Mesure (2026-11-27, `scripts/measure_ventes_doublees.py`, gel `ventes-doublees-mesure.json`)

Critères poussés à 11:09 UTC (`d7e88c8`), sonde lancée ensuite. 18 symboles,
15 avec des Form 4 lus (`RIO` et `BGL` sans Form 4, `AIXA` inconnue de la SEC),
aucun dépôt illisible, toutes les lignes servies appariées à leur XML.

**C1 — nature, sur le panel : 33 paires candidates, 32 `memes_titres`, 1
`titres_distincts`, 0 `meme_depot`, 0 `indetermine`.** Toutes sur deux titres :

- **`TTAN`, 6 paires.** Le Form 4 de Griffith déclare la ligne en détention
  indirecte, « By ICONIQ Strategic Partners V, L.P. » (ou V-B) ; le Form 4
  conjoint d'ICONIQ la déclare en direct, et sa note dit que « Divesh Makan and
  William J.G. Griffith are the sole equity holders » du commandité. Même vente,
  déclarée par le fonds et par l'administrateur qui le contrôle.
- **`NAVN`, 26 paires.** Lightspeed dépose **deux** Form 4 pour chaque vente
  (« This Form 4 is the first of two Forms 4 filed relating to the same
  events », plus de dix déclarants), et l'administrateur Arif Janmohamed la
  déclare une troisième fois, « By Lightspeed Opportunity Fund, L.P. ». Huit
  ventes paraissent trois fois, deux paraissent deux fois.
- **La paire `titres_distincts`** : `TTAN`, 2026-09-17, 3 147 titres à 57,07 $
  sous Vahe Kuzoyan et sous Ara Mahdessian, deux détentions directes, chacune
  « tax withholding obligation » de sa propre attribution. Deux transactions.

| servi au MCP le 2026-11-27 | `TTAN` | sans doublons | `NAVN` | sans doublons |
|---|---|---|---|---|
| lignes de vente | 94 | 88 | 40 | 22 |
| vendeurs distincts | 7 | 6 | 7 | 5 |
| titres vendus | 681 588 | 586 973 | 8 155 780 | 3 136 228 |
| montant vendu | 52,04 M$ | 46,04 M$ | 167,44 M$ | 67,03 M$ |
| intensité (bps de capitalisation) | 69,1 | 61,1 | 251,8 | 100,8 |
| verdict | `DISTRIBUTION` | inchangé | `DISTRIBUTION` | inchangé |

L'intensité « sans doublons » est calculée sur la capitalisation servie
(7,53 Md$ et 6,65 Md$). **Le verdict tient sur les deux titres ; ce qui est
faux est le montant (+13 % et +150 %), les titres, le nombre de vendeurs et
les lignes affichées.**

**C2 — décision, par le critère fixé d'avance : `memes_titres`** → la
transaction compte une fois, le doublon est écarté et compté, le porteur compte
pour un vendeur.

**C3 — la règle, lue dans les dépôts.** La clé « chiffres égaux » seule se
trompe déjà sur le panel (la paire Kuzoyan / Mahdessian), et sur le jeu
trimestriel elle se trompe **une fois sur trois** (C4). La règle retenue, celle
de la sonde (`propose`), ne lit que des champs du Form 4 : deux lignes de même
date, sens, quantité et prix, dans deux dépôts différents, sont la même
transaction si

1. un déclarant (`rptOwnerCik`) figure dans les deux dépôts ; ou
2. une des deux est en détention indirecte (`I`) et sa nature ou ses notes
   nomment un déclarant de l'autre dépôt ; ou
3. les deux sont indirectes avec la même nature de détention.

Deux détentions directes de déclarants différents ne sont jamais fusionnées.
Le reste est `indetermine` et **gardé**.

**C4 — achats.** Panel : aucune paire côté achats. Jeu `2026q1` (5 919 achats
`P` hors zéro, 1 125 émetteurs, 503 avec deux acheteurs ou plus) : 261 lignes
répétées d'un dépôt à l'autre, 414 paires candidates.

| classe (règle de C3) | paires | relu à la main |
|---|---|---|
| `memes_titres` | 267 | `SABR` (Constellation, dépôt refait en conjoint), `AHCO` (One Equity Partners et Richard Cashin), `GAM` (même déclarant, deux dépôts) : justes |
| `titres_distincts` | 136 | `HTGC` : quatre administrateurs payés en actions, 7 317 titres chacun ; `OSUR`, `FMBM` : justes |
| `indetermine` | 11 | `NBRG`, `XSLLU` : même porteur, manqué (« Ltd » contre « Limited ») ; `REEMF` : « See Remarks », les remarques ne sont pas dans le jeu ; `GSM` : deux époux, rien de déclaré ne les relie |

Émetteurs qui passeraient sous deux acheteurs (donc hors du seuil d'un achat
groupé) : **20** par la clé naïve, **14** par la règle. Les 6 d'écart sont des
achats `titres_distincts` ou `indetermine` que la clé naïve aurait fusionnés.

**Vu en lisant, hors critère : le dépôt conjoint.** `aggregate_insider_buys`
compte chaque déclarant d'un dépôt comme un acheteur. 241 dépôts d'achats sont
conjoints (1 002 déclarants), et **56 émetteurs** n'atteignent deux acheteurs
ou plus que par **un seul** dépôt (`MLYS` : 5 acheteurs, un dépôt de
Lightspeed). C'est le même défaut (une détention, plusieurs noms) sous une autre
forme ; `ticker_insiders` ne l'a pas, edgartools joignant les déclarants d'un
dépôt en un seul nom.

## 4. Pour la suite

**D43-1 (`ticker_insiders`)** : appliquer la règle de C3 aux lignes servies ;
le doublon sort de `transactions` et du signal, et se compte (champ additif du
signal, comme `n_zero_share_excluded`) ; la ligne gardée est celle en détention
directe s'il y en a une (le porteur). Saut de `_SMART_MONEY_CACHE_VERSION`.
Le service lit le Form 4 par edgartools : vérifier d'abord qu'il expose
déclarants (CIK), nature de détention et notes par ligne ; sinon relire le XML
du dépôt, déjà téléchargé par `filing.obj()`. Normaliser les formes de société
(« Ltd »/« Limited », « L.L.C. »/« LLC ») avant de comparer les noms : 2 des 11
indéterminés du jeu trimestriel tombent ainsi.

**D43-2 (`aggregate_insider_buys`)** : même règle sur le jeu trimestriel, notes
lues dans `FOOTNOTES.tsv`. 14 émetteurs passent sous le seuil.

**D44 (dépôt conjoint)** : décider avant tout code si les déclarants d'un même
dépôt sont un seul acheteur (56 émetteurs touchés sur 503).

## 5. D43-1, rejoué avec le code servi (2026-11-27)

`_fetch_smart_money_sync` sur le panel du §3, mêmes bornes : `TTAN` **88 lignes**,
6 vendeurs, 586 973 titres, 46,04 M$ (6 lignes écartées) ; `NAVN` **22 lignes**,
5 vendeurs, 3 136 228 titres, 67,03 M$ (18 écartées). Aucune ligne écartée sur
les autres titres lus. La double vente Kuzoyan / Mahdessian reste.

Deux précisions que le code ajoute à la règle de C3, les deux dans le sens
« garder » ou « nommer le porteur » :

- une nature « See … » (renvoi à une note) n'est pas un porteur commun : la
  condition 3 ne la lit pas ;
- sur `TTAN`, cinq paires sur six sont indirectes **des deux côtés** (le tableau
  du §3 disait le fonds « en direct » : vrai pour la seule ligne de 85 titres).
  La ligne gardée est alors celle du dépôt qui compte parmi ses déclarants
  l'entité que sa nature nomme : le fonds, pas l'administrateur.

Un dépôt aux lignes non appariées à son XML, ou au XML illisible, n'écarte rien.

**Non mesuré** : un doublon dont le prix ou la quantité diffère d'un dépôt à
l'autre (arrondi, prix moyen recalculé) échappe à la clé ; les dépôts au-delà
des 50 plus récents ; les Form 4 amendés.

## 6. D43-2, rejoué sur le jeu trimestriel avec le code servi (2026-11-27)

`python -m scripts.measure_achats_groupes_doublons` (gel
`achats-groupes-doublons-mesure.json`) : le jeu `2026q1` lu par `read_form345`,
la règle de `ticker_insiders` (`split_duplicate_transactions`) appliquée émetteur
par émetteur, notes lues dans `FOOTNOTES.tsv`.

| `2026q1` | avant | après |
|---|---|---|
| achats `P` non nuls | 5 919 | 5 744 (175 écartés) |
| émetteurs à deux acheteurs ou plus | 503 | 497 |

**6 émetteurs passent sous deux acheteurs, et non 14** comme le §3 l'annonçait :
`FLNT`, `TPVG`, `SABR`, `ABX`, `EMPD`, `CAQ`, tous dans la liste du §3. Les huit
autres sont, tous, des parts privées de SPAC achetées **sans prix déclaré**
(`BWIV`, `IRAB`, `ARCI`, `PONO`, `PAAC`, `AACOU`, `KTWO`, `ZKP` : le sponsor
déclare en direct, son dirigeant « See Footnote », la note nomme le sponsor). La
sonde du §3 rapprochait deux prix vides ; le code ne le fait pas, par la
décision de D43-1 (`test_a_missing_price_is_not_proof_of_equality`), gardée
ici et ouverte en D45.

Un écart trouvé au rejeu et corrigé : **à égalité, le dépôt gardé suivait
l'ordre des lignes du jeu.** Sur `TPVG`, deux dirigeants déclarent chacun
« By TriplePoint Capital LLC » les mêmes neuf achats ; l'un était gardé pour
certains jours, l'autre pour les autres, et la même détention restait deux
acheteurs. Les achats d'un émetteur sont triés par numéro de dépôt avant la
règle (le §3 triait déjà ainsi). Avant ce tri, `RMCF` passait de 8 acheteurs à 1
et `LOGC` de 11 à 1 : un dépôt conjoint et un dépôt seul d'un même déclarant,
le gardé décidant du compte — c'est la question de D44, que ce lot ne tranche
pas (sur `RMCF`, le tri garde le dépôt conjoint, comme le §3 ; `RMCF` et
`LOGC` restent au-dessus de deux).

Servi au MCP le 2026-11-27 (`screener_insider_cluster_buys`, jeu `2026q1`,
instantané du 2026-09-18) : `SABR` à **3 acheteurs, 2 achats, 24,67 M$** ; le
code rend **1 acheteur, 1 achat, 12,34 M$** (la même vente de Constellation
Software, déposée puis refaite en dépôt conjoint). À relire au MCP après que
l'étape `insiders` aura été relancée en production (instantané servi du
2026-09-18, aucune planification écrite).

Relus du §3 : `AHCO` 12 → 7 achats (5 écartés), `SABR` 2 → 1, `GAM` 11 → 9,
`HTGC` 24 → 23 (11 acheteurs gardés) ; `NBRG` et `XSLLU` ne bougent pas (leurs
achats n'ont pas de prix, même cause que D45) ; `GSM`, `REEMF`, `OSUR`, `FMBM`
inchangés.

**Vu en lisant, hors critère : `REEMF`** sert 4,8 × 10¹⁵ $ d'achats. Deux
lignes de 100 149 060 titres déclarent 24 035 774,4 « par action » : le montant
total est dans la case du prix (0,24 $). Ouvert en D46.
