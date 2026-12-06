# D109 — un symbole qui n'est pas une action reçoit-il une capitalisation ?

## 1. Relevé

En D108-0 (`capitalisation-symbole.json`, `sans_verite`, 2026-12-06 vers
03:35 UTC) : la page de garde de CHS (CIK 823277) ne cote que cinq
préférences (`CHSCL` à `CHSCP`) ; celle d'Entergy nomme `ENJ` et `ENO` comme
des obligations hypothécaires (« Mortgage Bonds … due 2052 »). Ces symboles
passent `is_us_ticker` (cinq lettres au plus), donc `qualify_market_cap` ne
les refuse pas : celui que `listed_first_tickers` retient reçoit le nombre
d'actions de l'émetteur. Un émetteur à UN seul symbole ne passe même pas par
le départage de D108.

## 2. Protocole (écrit et poussé AVANT toute lecture)

`scripts/measure_capitalisation_intitule.py`. Sortie 3, rien d'écrit, si une
source ne répond pas après deux reprises.

**Population.** `company_tickers.json` et `company_tickers_exchange.json` du
jour, comme D107-0 et D108-0 : les symboles cotés `Nasdaq`, `NYSE` ou `CBOE`
qui passent `is_us_ticker`, regroupés par CIK ; pour chaque CIK, le symbole
que retient `listed_first_tickers` (le code servi depuis `#899`). C'est le
symbole qui reçoit la capitalisation. **P** : ceux de ces symboles dont le CIK
a déposé un `10-K` ou un `10-Q` dans la fenêtre (ci-dessous) OU que la
page de garde d'un dépôt de la fenêtre nomme — les seuls où la capitalisation
peut sortir `computed` (`qualify_market_cap` refuse les autres sur la forme).

**Vérité.** Les jeux « Financial Statement and Notes » de la SEC, mois
`2026_08` à `2026_11` (`sub.txt`, `txt.txt`) : une seule source pour tous
les déposants, aucune requête par émetteur. Dans chaque dépôt, chaque fait
`dei:TradingSymbol` est apparié au fait `dei:Security12bTitle` de même
dépôt, même `dimh` (le membre de classe) et même `coreg` (le co-déposant :
`ENJ` et `ENO` sont cotés par une filiale qui dépose avec sa mère). Pour un
symbole nommé par plusieurs dépôts, le plus récent par `filed` l'emporte.
Intitulé rangé par les expressions de D108-0, inchangées :

- **autre papier** s'il contient l'un de `preferred`, `preference`,
  `note(s)`, `debenture(s)`, `bond(s)`, `warrant(s)`, `right(s)`,
  `subordinated`, `senior`, `due <année>`, `each consisting`, un
  pourcentage ;
- sinon **action** s'il contient `common`, `ordinary`, `beneficial
  interest` ou `limited partner` ;
- sinon **non rangé**.

Vérité **établie** pour un symbole de P si son intitulé est rangé (action ou
autre papier).

**Règle candidate N** (une requête par passage) : l'annuaire de Nasdaq
Trader, `nasdaqtraded.txt` du jour (toutes les places américaines, colonne
`Security Name`, lignes `Test Issue = Y` écartées), symbole apparié sur la
colonne `Symbol`. N déclare **autre papier** un symbole dont le nom contient
l'une des expressions « autre papier » ci-dessus ; sinon N ne dit rien
(symbole absent ou nom sans ces mots : la capitalisation reste calculée).

**Règle T** : la vérité elle-même, lue en production (les quatre jeux
mensuels, ou le dernier, à l'étape trimestrielle `classification`). Son coût
(octets, secondes de lecture) est mesuré ici.

**Critères.**

- **C0** (la vérité suffit-elle) : établie sur au moins 85 % de P. Sinon,
  rien de concluant : la ligne passe `BLOQUÉ`.
- **C1** (N ne retire pas de vraies actions) : parmi les symboles de P dont
  la vérité est **action**, N en déclare « autre papier » au plus 0,5 %, et
  chacun est listé.
- **C2** (N voit les autres papiers) : parmi les symboles de P dont la vérité
  est **autre papier**, N en déclare au moins 90 %, ET chacun des témoins
  présents dans P : `CHSCP`, `CHSCL`, `CHSCM`, `CHSCN`, `CHSCO`, `ENJ`,
  `ENO`. Ceux qu'il manque sont listés et lus.
- **C3** : N passe C1 et C2 → N est retenue (un fichier de 1 Mo par passage).
  Sinon, T est retenue si son coût mesuré tient dans l'étape trimestrielle
  (moins de 1,5 Go téléchargés et moins de 10 min de lecture) ; sinon aucune
  règle, la ligne passe `BLOQUÉ` avec la mesure.
- **C4** : quelle que soit la règle, un symbole déclaré autre papier sort
  `non_common_share_ticker`, montant `null` — le statut existe déjà et dit
  exactement cela. Jamais un intitulé deviné du symbole seul ; un symbole que
  la règle ne connaît pas garde le calcul d'aujourd'hui.

Mesuré aussi, sans critère : combien de symboles de P reçoivent aujourd'hui
une capitalisation sur un autre papier (vérité **autre papier**), dont
combien d'émetteurs à un seul symbole.

## 3. Première lecture (2026-12-06 vers 04:45 UTC) : la vérité est fausse

Les jeux s'appellent `sub.tsv` et `txt.tsv`, pas `.txt` : nom corrigé, rien
d'autre. Quatre mois, 793 Mo, 33 701 dépôts. Première lecture : P = 4 630,
vérité établie sur 4 492, dont **125** « autre papier » — et parmi eux
`MSFT`, `IBM`, `BAC`, `CAT`, `B` (Barrick), `PM`. Lus un à un, ce ne sont
pas des émetteurs mal servis, ce sont **trois défauts de la sonde** :

1. un symbole nommé sur plusieurs lignes d'une même page de garde (`MSFT`
   sur son action ET sur ses obligations) ne gardait qu'UN intitulé, au
   hasard de l'ordre du fichier ;
2. un symbole à espaces ou à barre (`EFC PR B`, `VNO/PM`) était découpé au
   mot, et nommait `B` ou `PM` ;
3. la page de garde d'un AUTRE émetteur (une filiale de crédit qui cote ses
   obligations sous `CAT` ou `GM`) parlait pour le symbole.

## 4. Correction de la vérité, écrite APRÈS la première lecture

Ce qui change, et pourquoi ce n'est pas ajuster la mesure au résultat :
aucun seuil, aucune règle comparée (N, T) et aucune expression de rangement
ne bougent. Seule la lecture de la vérité est corrigée, et dans le sens de
la définition déjà écrite en D108-0 (ensemble `A` : un symbole est une
action si L'UN de ses intitulés en est une) :

1. tous les intitulés d'un symbole sur le dépôt le plus récent sont gardés,
   action si l'un d'eux en est une ;
2. un fait `TradingSymbol` se coupe à la virgule et au point-virgule
   seulement ; un symbole à espaces ou à barre reste entier, et il ne passe
   pas `is_us_ticker` ;
3. un symbole n'est lu que sur un dépôt où son émetteur dépose, seul ou
   comme co-déposant (colonne `aciks` de `sub.tsv` : les filiales d'Entergy
   déposent avec leur mère, la colonne `coreg` y est vide — essayée
   d'abord, elle perdait `ENO`, `EAI`, `EMP` et `GPJA`).

Les trois sont épinglés hors réseau
(`tests/test_measure_capitalisation_intitule.py`). Ces corrections ont été
faites en voyant le résultat : c'est écrit ici, et la liste finale est
relue ligne par ligne (§5) plutôt que crue sur son total.

## 5. Lecture finale (04:53 UTC)

`capitalisation-intitule.json`, rejouable depuis le gel sans réseau.

| | valeur | seuil | |
|---|---|---|---|
| P (symboles retenus, déposants 10-K / 10-Q ou nommés) | 4 621 | | |
| vérité établie | 4 493 (97,2 %) | 85 % | **C0 passe** |
| N déclare « autre papier » une vraie action | 4 / 4 478 (0,09 %) | 0,5 % | C1 passe |
| N voit les autres papiers | 9 / 15 (60 %) | 90 % | **C2 échoue** |
| témoins présents (`CHSCL`, `ENO`) | 2 / 2 | tous | |
| coût de T | 793 Mo, 10,4 s de lecture | 1,5 Go, 10 min | passe |

**Retenue par C3 : T, la page de garde elle-même.** N échoue à C2.

Les 15 « autre papier » de la vérité, lus un à un :

- **neuf émetteurs dont le symbole retenu est une obligation ou une
  préférence**, tous vus par N : `CHSCL` (CHS, cinq
  préférences), `ENO`, `EAI`, `ELC`, `EMP` (obligations hypothécaires des
  filiales d'Entergy), `GPJA` (Georgia Power, dette subordonnée), `ATHS`
  (Athene, dette subordonnée), `NRUC` (National Rural Utilities, dette
  subordonnée), `TPTS` (Terra Property Trust, obligation garantie). **Huit
  sur neuf n'ont qu'un symbole** : `listed_first_tickers` ne les départage
  pas, et D108 n'y pouvait rien ;
- deux certificats de dépôt (`AMRN`, `NNDM` : « American Depositary
  Shares », le mot `right(s)` de leur intitulé les range ici) et une unité
  de SPAC (`BHAIU`) : ce ne sont pas des actions ordinaires non plus, N ne
  les voit pas ;
- **trois vraies actions mal rangées par la vérité** : `FRT` et `BYFC`, dont
  l'intitulé d'action porte « with associated / including attached …
  purchase rights » (un plan de droits attaché à l'action) — le mot `rights`
  les range « autre papier » ; et `RGS`, dont la page de garde n'apparie à son
  symbole QUE la ligne « Rights to Purchase Series A Junior Participating
  Preferred Stock ». T les priverait de capitalisation : trois sur 4 478
  (0,07 %), le même ordre que les quatre erreurs de N.

Les quatre erreurs de N (C1) lisent le NOM de la société, pas celui du
titre : `BKD` et `SNDA` (« Senior Living »), `OBAI` (« Our Bond, Inc. »),
`GBAB` (« … Municipal Bond … Trust »). L'annuaire Nasdaq colle le nom de
l'émetteur et celui du titre dans une seule colonne : aucune expression ne
les sépare sans deviner.

Sans critère : 93 intitulés non rangés (fonds indiciels et crypto-actifs —
« Shares », « ETF Shares » —, « Capital Stock » de `CHE` ou `CPB`,
« Registered Shares » de `GRMN` et `BG`, « CommonStock » collé) ; 35
symboles de P sans intitulé dans la fenêtre.

### Ce que la production sert pour ces neuf (MCP `screener`, 05:10 UTC)

La sonde mesure un symbole RETENU, pas une capitalisation SERVIE : il faut
encore un nombre d'actions, et que l'émetteur soit dans `financial_metrics`.
Relu au MCP par code SIC (cours du 2026-12-04), chaque code lu en entier :

| symbole | SIC | servi ? | statut servi |
|---|---|---|---|
| `CHSCL` | 5150 | oui | `share_count_unavailable` — CHS n'a pas d'actions ordinaires |
| `NRUC` | 6159 | oui | `share_count_unavailable` — une coopérative |
| `EAI`, `ELC`, `EMP`, `ENO`, `GPJA` | 4911 | non (51 lignes) | — |
| `ATHS` | 6311 | non (29 lignes) | — |
| `TPTS` | 6798 | non (279 lignes) | — |

**Aucune des neuf ne reçoit aujourd'hui une capitalisation servie.** Un
émetteur dont aucun titre coté n'est une action n'a, en pratique, pas
d'actions ordinaires à compter : `resolve_shares` ne trouve rien, et le
refus existant le couvre déjà.

En revanche, la même lecture montre un cas que la sonde ne pouvait pas
voir : **`SWKHL`** (SWK Holdings, « 9.00% Senior Notes due 2027 », SIC
6159) sort à **305 M$ `computed`**, cours du **2026-11-02**, actions au
**2026-03-16**. SWK n'a rien déposé d'août à novembre, donc il est hors de
P : ce n'est pas un défaut d'intitulé lisible, c'est un émetteur qui a
cessé de déposer et dont seule l'obligation cote encore. Ligne à part
(D110).

## 6. Décision

**D109-0 tranche : rien à coder pour cette ligne aujourd'hui.** Si un code
était écrit, la règle serait T (la page de garde, C3) ; N échoue à C2. Mais
le défaut décrit par D109 ne produit aucune capitalisation servie : les deux
émetteurs du périmètre sont déjà `null`, faute d'actions ordinaires. Écrire
un stockage d'intitulés mensuel pour zéro ligne servie serait un coût sans
mesure qui le justifie.

**À rouvrir** si une capitalisation `computed` apparaît sur un symbole dont
la page de garde dit « autre papier » : la sonde se rejoue
(`python -m scripts.measure_capitalisation_intitule --fetch`), et ce
paragraphe dit ce que le code devra trancher, pour qu'il ne le découvre pas :

- **où vit l'intitulé entre deux passages** : l'étape `market` est
  quotidienne, les jeux sont mensuels (56 à 333 Mo). Lire 793 Mo chaque jour
  est hors de question ; garder le rangement exige un stockage, donc une
  colonne (`ALTER TABLE` à la main, `docs/no-nominal-ddl.md`) ou une table
  neuve (`create_all`, sans DDL manuel) ;
- **les trois actions à plan de droits** (`FRT`, `BYFC`, `RGS`) : changer
  l'expression de rangement est une règle réécrite après lecture, donc à
  mesurer sur un panel NEUF — le jeu `2026_12`, publié début janvier, jamais
  lu ici ;
- **un symbole sans intitulé** garde le calcul d'aujourd'hui : rien n'est
  deviné du symbole.

## 7. Limites

- Population approchée par les fichiers SEC du jour, comme D107-0 et
  D108-0 ; le périmètre de production (`financial_metrics`) n'est pas
  lisible du poste.
- La fenêtre couvre quatre mois : un émetteur qui n'a rien déposé d'août à
  novembre (exercice décalé, retard) n'a pas d'intitulé.
- `AMRN` et `NNDM` déposent des 10-K mais cotent des certificats de dépôt :
  leur capitalisation est le cours d'un certificat multiplié par des actions
  ordinaires, faux d'un facteur inconnu — le défaut que `qualify_market_cap`
  refuse déjà chez un déposant 20-F. T les écarterait aussi ; ce n'est pas
  l'objet de la ligne. Servis ou non : non relu ici.
- Le relevé de production est fait par code SIC : un émetteur classé sous un
  autre code que celui de son dernier dépôt échapperait à la lecture.
