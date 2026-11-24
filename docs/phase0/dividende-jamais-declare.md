# Phase 0 — R10-1a : un dividende jamais déclaré peut-il se servir comme un zéro CITÉ ?

Ligne **R10-1a** de `docs/chantiers.md`, découpée de R10-1 le 2026-11-24.

**Ce protocole est commité et poussé AVANT toute lecture des 10-K.** Les
sections 0 à 4 ne bougent plus après ce commit ; la section 5 reçoit la
lecture à l'œil (poussée AVANT d'appliquer la règle), la section 6 les
résultats.

## 0. D'où part la ligne

R10-0 (`croissance-durable.md` §5.4) a fait tomber C1 à 5 titres sur 10 : les
cinq autres n'ont aucun `dividends_paid` servi à l'exercice. Deux mesures
devaient débloquer la ligne :

1. **le trou de RS** — **déjà tranché**, par D14 (`#477`) et D14-b (`#484`) :
   Reliance dépose son dividende depuis 2015 sous un tag maison, absent des
   companyfacts par construction ; aucun tag standard ne le remplace. RS reste
   `missing_inputs`, à juste titre. Rien à remesurer ici.
2. **le dividende jamais déclaré** — TMDX, TTAN, KEX, ARDX n'ont **aucun point**
   `dividends_paid` sur toute leur série. L'absence d'une ligne n'est pas un
   zéro publié (règle 1 de la doctrine). La seule source publiée qui dise
   « zéro » est le texte du 10-K, rubrique 5 (« Market for Registrant's Common
   Equity… »), où l'émetteur écrit sa politique de dividende. **Cette Phase 0
   mesure si une règle écrite d'avance lit ce zéro sans jamais en fabriquer
   un.**

Le cas RS dit le danger : un émetteur qui VERSE un dividende peut n'avoir
aucun tag standard. Une absence de tag n'est donc jamais, seule, une raison de
servir zéro ; le texte doit le dire.

## 1. Panel, choisi par une règle

Source des tags : l'archive companyfacts du pilote (`mesures/companyfacts.zip`,
téléchargée le 2026-11-23), chaque émetteur passé par `build_concept` de
`app/services/xbrl_facts.py` (la chaîne servie).

Éligible : taxonomie `us-gaap`, `net_income` ET `stockholders_equity` servis à
l'exercice **2025**, la ligne `net_income` 2025 venant d'un `10-K`.

- **A — la cible** : TMDX, TTAN, KEX, ARDX (R10-0). TTAN est à l'exercice 2026
  dans R10-0 : il est gardé tel quel, au dernier 10-K.
- **B — non-distributeurs selon les tags** : éligibles sans AUCUN point
  `dividends_paid` sur toute la série, hors A et hors RS. Triés par CIK, **20**
  pris à pas régulier (rang `floor(i × n / 20)`, i = 0 … 19).
- **C — témoins distributeurs** : éligibles avec `dividends_paid` 2025 > 0.
  Même tri, **10** à pas régulier.
- **RS** est lu en plus, nommé à part : le cas qui verse sans tag standard.

Pour chacun : le DERNIER 10-K déposé (edgartools `Company(cik).get_filings(form="10-K").latest()`),
son texte de la rubrique 5 (`TenK["Item 5"]`). Un titre en erreur réseau se
relit deux fois (vingt secondes d'écart, le piège edgartools de R47-0b) ;
s'il le reste, il est nommé, jamais remplacé.

## 2. Ce qui est figé

Pour chaque titre : CIK, nom, groupe, numéro du dépôt, date, exercice, taille
de la rubrique 5 (`null` + raison si edgartools ne la rend pas), et **toutes
les phrases de la rubrique 5 qui contiennent `dividend`** (coupe sur `.`,
`;` et les sauts de ligne, espaces réduits). Rien d'autre du texte.

## 3. La règle, écrite d'avance

Sur les phrases figées, en minuscules :

- **`paid`** — une phrase dit un versement : `paid (cash |quarterly |regular )?dividends? (of|totaling|aggregating)`,
  `(declared|paid) (a |an )?(quarterly|regular|special|annual|cash) (cash )?dividend`,
  `dividends? (paid|declared) (per share|of \$)`, ou un montant `\$\s?\d` dans
  une phrase avec `dividend` et sans négation (`not`, `no`, `never`).
  **Amendement, poussé avant toute lecture** (relu sur le seul texte de la
  règle) : dans les trois premiers motifs, le verbe ne compte pas s'il suit
  immédiatement `never `, `not ` ou `or ` — sans quoi « have never declared
  or paid cash dividends » sortirait `paid` par le deuxième motif.
- **`never`** — une phrase avec `never` puis `(declared|paid)` puis `dividend`
  dans la même phrase, OU `(have|has) not (declared|paid)` … `dividends?`
  … `(since|in our|in its) (inception|history)`.
- **`not_now`** — une phrase `(have|has|did) not (declared|paid|declare|pay)`
  … `dividends?`, ou `(do|does) not (currently )?pay` … `dividends?`, sans le
  complément d'histoire de `never`.
- **`silent`** — aucune des trois.

Précédence : `paid` passe devant tout (un seul versement écrit suffit à
interdire le zéro), puis `never`, puis `not_now`. Un zéro servi le serait sur
`never` ou `not_now` seulement.

## 4. Règle de décision, écrite d'avance

La vérité est la **lecture à l'œil** des phrases figées (§5), poussée avant
d'appliquer la règle, en quatre classes : `never` (l'émetteur n'a jamais versé),
`not_now` (aucun versement à l'exercice, sans dire « jamais »), `paid`,
`unclear` (rien, ou la rubrique renvoie ailleurs).

- **Z1 — aucun faux zéro.** Sur A ∪ B ∪ C ∪ RS, aucun titre dont la vérité est
  `paid` ou `unclear` ne sort `never` ou `not_now`. **Un seul suffit à faire
  tomber la règle** : un zéro faux est une valeur fabriquée.
- **Z2 — tous les témoins tenus.** Les 10 de C et RS sortent `paid` ou
  `silent`. Sinon la règle lit mal un versement, et rien ne se conclut.
- **Z3 — couverture.** Parmi les titres de B dont la vérité est `never` ou
  `not_now`, la règle en rend au moins **80 %** dans une de ces deux classes.
  En dessous, le zéro cité ne couvrirait qu'une minorité des non-distributeurs.
- **Z4 — lisibilité.** edgartools rend une rubrique 5 non vide sur au moins
  **90 %** des titres lus. En dessous, la source n'est pas servable telle quelle.

**Conséquence, écrite d'avance.** Z1 à Z4 tiennent → R10-1b code le bloc de
croissance durable dans `/quality`, avec `dividends_paid` = 0 **cité**
(phrase, dépôt, date) seulement quand AUCUN tag n'est servi à l'exercice ET que
la règle sort `never` (tous exercices) ou `not_now` (l'exercice du 10-K lu).
Une seule tombe → C1 de R10-0 reste à 5 sur 10, sa décision tient (« R10 ne
passe pas au code ») : R10-1b et R10-2 passent « non servables sur mesure »,
comme R18-1 après R18-0c. Changer C1 après lecture serait ajuster le critère
au résultat.

Ce lot n'écrit rien dans `app/`, aucune route, aucun outil.

## 5. Lecture à l'œil

Panel construit le 2026-11-24 depuis l'archive (`--panel`, 11 min) : 20 609
émetteurs lus, aucun illisible ; **2 772** éligibles sans aucun point
`dividends_paid` (B), **1 762** avec un dividende 2025 servi (C). Rubriques 5
lues le même jour vers 16:15 UTC (`--fetch`, 35 titres, aucune erreur réseau).

La vérité est dans `dividende-jamais-declare-verite.json`, écrite sur les
seules phrases figées et **poussée avec le gel (`6a719aa`) avant d'appliquer la
règle**. Quatre phrases sont des fragments : edgartools coupe certaines
rubriques au saut de ligne du document, au milieu d'une phrase (Oruka, Actelis,
Jupiter, IMA Tech) ; la négation est alors hors du fragment, et la vérité dit ce
que le fragment dit en substance (`not_now`, ou `never` quand « since our
inception » y est).

## 6. Résultats

Rejouer : `python -m scripts.measure_dividende_jamais_declare` →
`dividende-jamais-declare.json`.

| groupe | lus | vérité `never` / `not_now` | règle dans le zéro | vérité `paid` | `unclear` |
|---|---|---|---|---|---|
| A | 4 | 3 | 2 (TMDX `never`, KEX `not_now`) | 0 | 1 (TTAN) |
| B | 20 | 16 | **4** | 0 | 4 |
| C | 10 | 0 | 0 | 8 | 2 |
| RS | 1 | 0 | 0 | 1 | 0 |

- **Z1 — tient** : aucun faux zéro sur 35 titres.
- **Z2 — tient** : les 10 témoins et RS sortent `paid` ou `silent` (RS :
  « paid quarterly cash dividends … for 66 consecutive years »).
- **Z3 — TOMBE : 4 sur 16 (25 %)**, il fallait 80 %. Deux causes, mesurées :
  - **8 des 12 manqués sortent `paid` à tort** à cause du graphique de
    performance que la rubrique 5 porte presque toujours : « The graph assumes
    an investment of **$100** (with reinvestment of all **dividends**) ». Le
    quatrième motif (un montant en dollars dans une phrase avec `dividend`,
    sans négation) le prend pour un versement. Même cause sur ARDX dans A.
  - **les 4 autres sortent `silent`** sur un fragment coupé (Oruka, Actelis,
    Jupiter, IMA Tech) : la coupe d'edgartools retire la négation de la phrase.
- **Z4 — TOMBE : 30 sur 35 (85,7 %)**, il fallait 90 %. Rubrique 5 non rendue
  pour TTAN (dernier 10-K déposé le 2026-09-08), AMD, Beam Global, Picard
  Medical, Webster Financial.

**La direction des erreurs est la bonne** — la règle ne fabrique aucun zéro,
elle en perd — mais deux critères écrits d'avance tombent.

### 6.1 Décision, appliquée telle qu'écrite au §4

C1 de R10-0 reste à **5 sur 10**, sa décision tient : **R10-1b (le bloc dans
`/quality`) et l'affichage passent « non servables sur mesure »**. Corriger le
quatrième motif (exclure « $100 … reinvestment ») après lecture serait ajuster
la règle au résultat ; la doctrine (R18-0c) veut qu'une règle réécrite se
remesure sur un **panel neuf**, et Z4 tomberait de toute façon tant
qu'edgartools ne rend pas la rubrique 5 d'un titre sur sept.

**Rouvrir seulement si** : une règle réécrite (graphique de performance exclu,
phrase reconstituée sur la rubrique entière et non par ligne) est mesurée sur
un panel neuf tiré de la même archive par la même règle (rangs décalés), ET la
rubrique 5 est lisible sur au moins 90 % des titres (autre lecteur que
`TenK["Item 5"]`, à mesurer d'abord).

Ce que la mesure apprend en plus : **un émetteur sans aucun tag de dividende
n'est pas forcément un non-distributeur**, mais sur ce panel aucun des 20 de B
n'en verse (aucune vérité `paid`) ; le cas RS (tag maison) reste l'exception
connue.
