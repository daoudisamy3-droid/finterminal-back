# R101 — pourquoi les volumes Reg SHO sont fractionnaires

`/ticker/{symbol}/short-volume` sert des volumes non entiers — AAPL à
**5 853 520,655614** — et **61,8 %** des lignes du consolidé sont dans ce cas.
Le module le dit déjà, et dit aussi pourquoi il ne les arrondit pas : *« la
cause n'a pas été mesurée, donc elle n'est pas expliquée ici, et surtout elle
n'est pas corrigée »*. Ce lot mesure la cause.

## Ce que la mesure précédente a déjà établi

- la somme de nos trois places de déclaration **égale le fichier consolidé que
  FINRA publie sur son CDN**, à 0,0 près, sur les 12 324 symboles de la séance
  du 2026-12-09 ;
- donc **les décimales ne viennent pas de notre arithmétique**. Ce lot n'a pas à
  re-chercher un `float` fautif chez nous.

## L'hypothèse à éprouver, et ce qui la tuerait

**Hypothèse : ce sont de vraies fractions d'action, réellement négociées.** Le
courtage au montant — « pour 50 € d'une action qui en vaut 500 » — produit des
exécutions en fractions d'action, déclarées aux facilités de FINRA comme le
reste.

Trois prédictions, chacune réfutable, et une seule suffit à tuer l'hypothèse :

- **C1 — l'histoire.** Le courtage fractionné s'est répandu à partir de 2019-2020.
  Si la cause est là, le taux de lignes fractionnaires doit être **proche de zéro
  sur une séance de 2015-2016** et élevé aujourd'hui. **Si une séance de 2015
  porte déjà 60 % de lignes fractionnaires, l'hypothèse est morte.**
- **C2 — le prix.** On achète en fractions ce qui est cher. Le taux de lignes
  fractionnaires doit donc **croître avec le prix de l'action**. **S'il est plat,
  ou s'il décroît, l'hypothèse est morte.**
- **C3 — l'ampleur.** Une somme de miettes sous l'action donne une partie
  décimale **sans structure**, à peu près uniforme sur [0, 1). **Si les décimales
  se massent sur quelques valeurs — des quarts, des millièmes, un diviseur
  régulier — c'est un artefact de calcul et non des miettes**, et l'hypothèse est
  morte.

## La règle de décision, posée AVANT de mesurer

- **On n'arrondit QUE si la cause dit que l'entier est la vérité.** Si les
  fractions sont réelles, les arrondir fabriquerait un chiffre faux pour le
  confort de l'œil — et le dépôt proscrit exactement cela.
- **Si la cause reste indéterminée, on ne touche à rien et on écrit ce qu'on a
  éliminé.** Un arrondi posé faute de mieux serait pire que la question ouverte,
  parce qu'il la refermerait sans réponse.
- Dans les deux cas, **la cause entre dans le payload ou dans la description de
  l'outil**, pas seulement dans un document : c'est le lecteur de l'API qui bute
  sur le chiffre.

## Ce que ce lot ne fera pas

- **Il ne martèlera pas FINRA.** Le CDN sert un fichier par séance ; quelques
  fichiers suffisent à trancher C1, et le besoin de C2 tient dans un seul. « On
  ne mesure pas un fournisseur en le martelant. »
- **Il ne changera pas la forme servie** sans que la cause le commande.
- **Il ne déduira pas la cause de la documentation seule.** Si la documentation
  FINRA affirme quelque chose que les fichiers contredisent, ce sont les
  fichiers qui gagnent — c'est déjà arrivé sur `daysToCoverQuantity`, dont la
  métadonnée annonçait un défaut à 0 quand le plancher mesuré est 1.

## C1 — l'hypothèse est RÉFUTÉE, et la réfutation est plus utile que la question

Taux de lignes à `short_volume` fractionnaire, mesuré sur les fichiers
consolidés du CDN de FINRA (`CNMSshvolYYYYMMDD.txt`) :

| séance | symboles | `short_volume` | `short_exempt` | `total_volume` |
|---|---:|---:|---:|---:|
| 2019-12-16 | 8 116 | **0,0 %** | 0,0 % | 0,0 % |
| 2024-12-16 | 10 260 | **0,0 %** | 0,0 % | 0,0 % |
| 2025-12-10 | 11 222 | **0,0 %** | 0,0 % | 0,0 % |
| 2026-02-10 | 11 357 | **0,0 %** | 0,0 % | 0,0 % |
| 2026-02-17 | 11 410 | **0,0 %** | 0,0 % | 0,0 % |
| 2026-02-18 | 11 355 | **0,0 %** | 0,0 % | 0,0 % |
| 2026-02-19 | 11 248 | **0,0 %** | 0,0 % | 0,0 % |
| **2026-02-20 (vendredi)** | 11 269 | **0,0 %** | 0,0 % | 0,0 % |
| **2026-02-23 (lundi)** | 11 346 | **62,8 %** | 0,1 % | **92,0 %** |
| 2026-02-24 | 11 259 | 60,8 % | 0,1 % | 91,5 % |
| 2026-03-03 | 11 420 | 61,3 % | 0,1 % | 91,2 % |
| 2026-03-10 | 11 325 | 60,8 % | 0,1 % | 91,5 % |
| 2026-04-10 | 11 325 | 60,7 % | 0,2 % | 91,1 % |
| 2026-06-10 | 11 579 | 62,7 % | 1,6 % | 93,0 % |
| 2026-12-09 | 12 324 | 61,9 % | 0,9 % | 96,6 % |

(2015-12-14 : `AccessDenied` — le CDN ne remonte pas jusque-là.)

**L'hypothèse prévoyait une montée progressive à partir de 2019-2020, avec le
courtage au montant. Elle est morte sur ce tableau.** 2019 et 2024 sont à
**0,0 %**, et la bascule tient en **une séance** : zéro le vendredi 2026-02-20,
**62,8 % le lundi 2026-02-23**. Trouvée par dichotomie en huit fichiers.

La cause n'est donc pas un changement de ce que les gens négocient — on
négociait déjà en fractions en 2019 — **mais un changement de ce que FINRA
publie.** Les fractions existaient et étaient arrondies avant d'être déclarées.

### La documentation confirme, et elle ajoute l'essentiel

Le *Short Sale Volume Daily Data User Guide* de FINRA énonce que les trois champs
de volume peuvent porter des décimales **à partir du 2026-02-23**, à **six
décimales** pour les titres NMS, et avertit que les fichiers de part et d'autre
de cette date ne se comparent pas sans précaution.

Et la *Trade Reporting Notice* du 14/01/2026 tranche la décision de ce lot à
notre place : la quantité doit être portée *« exactly as calculated up to six
digits after the decimal, **without rounding up** »*.

> **Arrondir contredirait le régulateur sur le champ même qu'il publie.** La
> règle de décision posée avant la mesure disait « on n'arrondit que si la cause
> dit que l'entier est la vérité » ; la cause dit l'inverse, explicitement.

C'est aussi le seul cas de ce dépôt où la documentation du fournisseur et les
fichiers **sont d'accord** — à comparer au `daysToCoverQuantity` du short
interest, dont la métadonnée annonçait un défaut à 0 quand le plancher mesuré
est 1.

## C3 — la structure confirme des quantités réelles, pas un artefact

Sur les **19 524** valeurs fractionnaires de la séance du 2026-12-09 (`short` et
`total`, 12 324 symboles) :

| contrôle | résultat |
|---|---|
| nombre de décimales | **6, et 6 uniquement** — 19 524 sur 19 524 |
| incohérences `short > total` | **0** |
| dénominateurs | tous diviseurs de 10⁻⁶ (`1/1000000`, `1/500000`, `1/250000`…) |

Distribution de la partie décimale, par dixième :

| intervalle | part |
|---|---:|
| [0,0 – 0,1) | 11,05 % |
| [0,1 – 0,2) | 10,40 % |
| [0,2 – 0,3) | 9,77 % |
| [0,3 – 0,4) | 9,91 % |
| [0,4 – 0,5) | 9,97 % |
| [0,5 – 0,6) | 9,59 % |
| [0,6 – 0,7) | 9,62 % |
| [0,7 – 0,8) | 9,68 % |
| [0,8 – 0,9) | 9,32 % |
| [0,9 – 1,0) | 10,69 % |

**Écart maximum entre dixièmes : 1,73 point.** C'est une distribution
pratiquement uniforme, sans massage sur des quarts ni sur un diviseur régulier.
La troisième prédiction est donc **confirmée** : ce sont des quantités réelles,
sur une échelle fixe au **millionième d'action**, et non le reste d'une division.

L'ordre des trois champs le dit aussi : `total_volume` est fractionnaire sur
**92 à 97 %** des lignes, `short_volume` sur **61 %**, `short_exempt` sur **0,1
à 1,6 %**. C'est exactement ce qu'on attend d'une agrégation : plus un champ
agrège d'exécutions, plus il a de chances d'en contenir une fractionnaire.

## C2 — non mesuré, et je le dis plutôt que de l'arrondir

La deuxième prédiction — le taux de lignes fractionnaires croît avec le prix de
l'action — **n'a pas été mesurée**. Elle aurait demandé un prix par symbole sur
12 324 symboles, donc une seconde source, et elle est devenue **secondaire** dès
que C1 a montré une bascule en une séance : la cause est un changement de
déclaration, pas un changement de comportement, et le prix ne départagerait plus
rien d'essentiel.

Je la laisse écrite comme non faite. Elle reste la seule façon de vérifier que
les fractions viennent bien du courtage au montant **plutôt que** d'une autre
source d'exécution fractionnaire.

## La décision, et ce qu'elle ajoute au payload

**On n'arrondit rien.** La cause le commande, et le régulateur l'écrit.

**Et la mesure a révélé un second défaut, qui n'était pas dans l'énoncé du
lot** : la fenêtre de l'API FINRA est une **année glissante**, donc elle a
chevauché le 2026-02-23 **de février 2026 à février 2027**. Une série longue
servie aujourd'hui mêle deux régimes de déclaration : des entiers arrondis avant,
des quantités exactes après. Le guide de FINRA avertit lui-même qu'il faut en
tenir compte.

C'est donc **servi**, pas seulement documenté :

| champ | contenu |
|---|---|
| `coverage.fractional_from` | `2026-02-23` |
| `coverage.crosses_fractional_boundary` | la série servie enjambe-t-elle la date |
| `coverage.sessions_before_fractional` | combien de séances sont du côté entier |

**Rien ne réconcilie les deux côtés, et c'est délibéré** : arrondir la partie
récente pour l'aligner sur l'ancienne détruirait de la donnée réelle, et
reconstituer les fractions du passé est impossible — elles ont été perdues à la
déclaration. Même contrat que les ruptures de série du short interest, où le
signal est nommé et le lecteur décide.

## Vérifications

| contrôle | résultat |
|---|---|
| tests du lot | **9 passent** |
| périmètre `short_volume`, `reg_sho`, `mcp_ticker` | **66 passent** |
| fichiers du CDN lus | **13**, espacés de 2 s, nom de client générique |
