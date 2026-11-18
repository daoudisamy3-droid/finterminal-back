# R64-0 — Simulateur d'objectif (valeur future, mensualité, durée) : Phase 0

Feuille : P3 · Outils, « Simulateur d'objectif : valeur future, mensualité,
durée », calcul interne, saisie libre, méthode Exceljet FV, PMT, NPER.
Rejouable : `python -m scripts.measure_simulateur_objectif` (relit le gel
`docs/phase0/simulateur-objectif.json`).

**Ce document est écrit et poussé AVANT toute lecture de valeur.** Les critères
ci-dessous ne bougent plus après ce commit ; un écart se dit au §5, jamais en
réécrivant le §3.

## 1. La question

Rien n'est servi aujourd'hui pour répondre à « combien j'aurai », « combien
verser par mois » ou « en combien de temps ». Le front ne calcule rien lui-même
(son `CLAUDE.md` : « The front computes no return ») : le calcul vivra donc au
back, dans un module pur servi par une route et un outil MCP, puis un formulaire
côté front. Avant d'écrire une ligne dans `app/`, il faut savoir :

1. si la forme fermée d'Excel reproduit les exemples **publiés** par Exceljet ;
2. si elle tient contre une simulation **période par période** écrite
   indépendamment, sur toute une grille, signes et versement en début de période
   compris ;
3. ce qu'elle devient quand le taux tend vers zéro (division par `r`) ;
4. quelle **convention de taux** servir : Exceljet divise le taux annuel par
   douze (`taux/12`), alors qu'un rendement annoncé « 7 % par an » se lit
   d'ordinaire en taux effectif ;
5. quels cas n'ont **pas de réponse** (objectif inatteignable) et comment les
   nommer, sans `NaN` ni exception.

Hors du lot, quoi qu'il arrive : aucun taux proposé par défaut (le rendement est
SAISI par le lecteur, jamais suggéré), aucune inflation, aucune fiscalité,
aucun conseil.

## 2. Ce qui est figé avant la lecture

**Les trois formules** (convention de signe d'Excel : l'argent qui sort est
négatif ; `r` taux par période, `n` nombre de périodes, `t` = 1 si le versement
tombe en début de période, 0 sinon) :

- `FV = -(pv·(1+r)^n + pmt·(1+r·t)·((1+r)^n − 1)/r)` ; à `r = 0` :
  `-(pv + pmt·n)` ;
- `PMT = -(pv·(1+r)^n + fv)·r / ((1+r·t)·((1+r)^n − 1))` ; à `r = 0` :
  `-(pv + fv)/n` ;
- `NPER = ln((pmt·(1+r·t) − fv·r) / (pmt·(1+r·t) + pv·r)) / ln(1+r)` ; à
  `r = 0` : `-(pv + fv)/pmt`.

Deux écritures de `(1+r)^n − 1` sont mesurées : la **naïve** et
`expm1(n·log1p(r))`.

**La simulation de contrôle**, écrite sans aucune des formules : un solde
`B₀ = −pv` ; à chaque période, si `t = 1` on ajoute `−pmt` puis on multiplie par
`(1+r)`, sinon on multiplie puis on ajoute. `FV` simulée = `Bₙ`. Pour `NPER`
(domaine de l'épargnant : `pv ≤ 0`, `pmt < 0`, `fv > 0`), l'objectif est atteint
à la première période `k` où `B_k ≥ fv`, cherchée jusqu'à 1 200 périodes.

**La grille** : taux annuel ∈ {−5 %, 0, 0,1 %, 3 %, 7 %, 15 %} (taux par
période = taux/12 pour la grille, la convention n'y joue pas) ; `n` ∈ {1, 12,
120, 480, 1 200} ; `pv` ∈ {0, −1 000, −50 000} ; `pmt` ∈ {0, −50, −500} ;
`fv` ∈ {0, 10 000, 1 000 000} ; `t` ∈ {0, 1}.

**Lectures** :

- **S1** — les trois pages Exceljet
  `https://exceljet.net/functions/fv-function`, `…/pmt-function`,
  `…/nper-function`, téléchargées, déposées dans `docs/sources/` avec URL,
  empreinte SHA-256, date de lecture et transcription des seuls exemples
  chiffrés utilisés.
- **S2** — le cas réel de Daoudi, lu par le MCP FinTerminal et figé dans le
  gel : `pv` = −(valeur actuelle du portefeuille en euros, `portfolio_summary`) ;
  `pmt` = −(versement mensuel : celui que sert `portfolio_dca` s'il en sert un,
  sinon la médiane des achats par mois civil sur les 12 derniers mois complets de
  `portfolio_transactions`).

## 3. Les critères

- **C1 — Exceljet.** Chaque exemple chiffré des trois pages est reproduit à
  0,005 près dans son unité (le centime affiché par Excel). Un écart désigne la
  formule ou la transcription, et se dit au §5.
- **C2 — Simulation.** Sur 100 % des cellules de la grille : `FV` et `PMT`
  (réinjecté dans la simulation, qui doit rendre `fv`) à
  `1e-6 × max(1, |valeur|)` près. Pour `NPER` dans le domaine de l'épargnant :
  toute valeur servie `x` doit voir la simulation atteindre l'objectif à la
  période `⌈x⌉` et pas à `⌈x⌉ − 1` (tolérance relative 1e-9 sur le solde) ;
  tout `null` doit voir la simulation ne jamais l'atteindre en 1 200 périodes.
- **C3 — Taux proche de zéro.** Taux par période de 1e-2 à 1e-16 par décade,
  `n` = 1 200, `pv` = −50 000, `pmt` = −500, `t` ∈ {0, 1} : écart relatif de
  `FV` à la simulation. **Règle** : le module retient l'écriture qui reste sous
  1e-9 à toutes les décades ; si les deux y restent, la naïve (celle
  d'Excel) ; si aucune, le lot s'arrête et le dit.
- **C4 — Convention de taux.** Sur le cas réel S2, taux annuels 3 %, 7 % et
  10 %, horizons 10, 20 et 30 ans : `FV` avec `taux/12` contre `FV` avec
  `(1+taux)^(1/12) − 1`. **Règle** : si l'écart relatif reste sous 0,5 % sur
  les neuf cas, la convention Exceljet (`taux/12`) est servie telle quelle, et
  nommée ; sinon le taux saisi se lit comme **annuel effectif**, converti en
  taux mensuel équivalent, et la valeur à la convention Exceljet est servie à
  côté comme témoin, l'écart chiffré.
- **C5 — Aucune réponse fabriquée.** Sur toute la grille, chaque cellule de
  chaque fonction est un nombre fini ou `null` avec une raison nommée ; aucune
  exception, aucun `NaN`, aucun infini. Les raisons et leur compte sont
  servis au §4.

## 4. Mesures

Lu le 2026-11-18 entre 11:24 et 11:27 UTC (Exceljet par `curl` depuis le
poste, cas réel par le MCP). Trace complète : `python -m
scripts.measure_simulateur_objectif --out <f>`, code de sortie 0.

**C1 — tient : 27 exemples sur 27.** 12 PMT, 11 NPER (dont le `#NUM!` d'un
départ et d'un versement nuls), 3 FV et le taux effectif de 5 %/12. Pire écart
au centime affiché : 0,0042 (PMT départ 0 : 882,274 pour 882,27). Les 15
exemples FV et PMT tiennent aussi dans l'écriture `expm1` (écart naïve −
`expm1` ≤ 5,8·10⁻¹⁰).

**C2 — tombe à la lettre sur 4 cellules sur 1 224, et la formule est juste.**

| fonction | cellules | hors tolérance | pire écart |
|---|---|---|---|
| FV contre simulation | 540 | 0 | 1,3·10⁻¹² relatif |
| PMT réinjecté dans la simulation | 540 | **4** | 8,7·10⁻⁴ € sur un objectif de 0 € |
| NPER (épargnant) | 144 | 0 | — |

Les 4 cellules PMT sont les mêmes dans les deux écritures : 15 % par an,
**1 200 mois**, objectif **0 €** (vider 1 000 € ou 50 000 € en cent ans, donc
retirer à peu près les seuls intérêts). Réinjecter la mensualité multiplie
l'erreur de son dernier bit par la somme des facteurs de croissance, ≈ 2,4·10⁸
ici. **Départagé en rationnels exacts** (`exact_pmt`, deux simulations en
`Fraction`, aucune formule) : les 4 mensualités servies sont à **2,2·10⁻¹⁶ au
plus** de la mensualité exacte, un bit. Ce n'est donc pas une erreur de
formule, c'est le conditionnement du contrôle choisi.

NPER : 108 durées servies, toutes atteintes à `⌈x⌉` et pas avant ; 36 `null`,
**24 `goal_already_reached`** (le départ dépasse déjà l'objectif) et
**12 `goal_unreachable`** (taux négatif ou nul, objectif au-dessus de ce que les
versements peuvent atteindre), tous confirmés par la simulation.

**C3 — tient, écriture `expm1` retenue.** FV à 1 200 mois, −50 000, −500 :

| taux par période | écart naïve | écart `expm1` |
|---|---|---|
| 1e-5 | 6,0·10⁻¹² | 4,2·10⁻¹⁴ |
| 1e-8 | **5,6·10⁻⁹** | 3,9·10⁻¹⁴ |
| 1e-12 | 8,2·10⁻⁵ | 5,7·10⁻¹⁴ |
| 1e-15 | 0,10 | 7,0·10⁻¹⁴ |
| 1e-16 | **0,92** | 6,4·10⁻¹⁴ |

L'écriture naïve d'Excel passe le seuil de 1e-9 dès 1e-8 par période (0,0012 %
par an) et perd 92 % de la valeur à 1e-16 : `(1+r)` y vaut 1 en double
précision, donc les versements disparaissent. `expm1(n·log1p(r))` reste sous
10⁻¹³ partout.

**C4 — la règle tombe : taux saisi = annuel effectif.** Cas réel : départ
**327,92 €** (`portfolio_summary.totals.current_value_eur`), versement
**150 €** par mois (`portfolio_dca.target.min_eur`), en fin de mois.

| taux annuel | 10 ans | 20 ans | 30 ans |
|---|---|---|---|
| 3 % | +0,21 % | +0,45 % | +0,70 % |
| 7 % | +1,21 % | +2,67 % | +4,35 % |
| 10 % | +2,54 % | +5,79 % | **+9,66 %** |

(écart de la valeur future `taux/12` sur la valeur future au taux mensuel
équivalent). À 7 % sur 20 ans : **79 463,37 €** contre **77 399,40 €**, soit
2 063,97 € promis de plus par la seule convention. Six cas sur neuf dépassent
0,5 %.

**C5 — tient.** 8 100 évaluations (FV et PMT dans les deux écritures, NPER
servi), aucune non finie, aucun `null` sans raison.

## 5. Écarts au protocole

1. **Pages Exceljet** : le protocole visait « les trois pages » de fonctions.
   Elles ne portent qu'un chiffre (« approximately 1647 ») et renvoient pour
   leur exemple d'épargne à deux pages de formules ; quatre pages de formules
   ont donc été lues en plus, toutes déposées avec leur empreinte. Pour un
   chiffre affiché avec moins de deux décimales, la tolérance est la moitié du
   dernier chiffre affiché (0,05 pour 129,6 ; 0,5 pour « 1647 »).
2. **Versement mensuel** : `portfolio_dca` ne sert pas un « versement
   mensuel » mais une **cible déclarée** (150 €, borne basse) et les versements
   réels par mois ; la cible a été prise. Les versements réels des neuf mois
   révolus (médiane **22,74 €**, trois mois à zéro) sont dans le gel comme
   témoin. C4 est un écart RELATIF : il ne dépend presque pas du montant.
3. **Premier passage de C2** : 8 cellules fausses, pas 4. Les 4 de plus
   étaient des NPER sous taux **négatif**, où la raison du `null` était lue
   sur le signe d'Excel (« négatif = déjà atteint ») et sortait inversée : un
   départ de 50 000 € au-dessus d'un objectif de 10 000 € nommé
   « inatteignable », et l'inverse pour 1 000 000 €. La valeur d'Excel était
   juste, sa lecture non. Corrigé dans la sonde (le départ se compare à
   l'objectif AVANT la formule), puis tout rejoué : 0 NPER faux.
4. **Le départage exact de C2** (`exact_pmt`, seuil 10⁻¹²) a été ajouté APRÈS
   le premier passage. Il ne réécrit pas C2, qui reste tombé à la lettre ; il
   dit seulement de quel côté est l'écart. Le code de sortie de la sonde suit
   la formule (0), et le tableau du §4 garde le verdict à la lettre.

## 6. Décision

Le lot se fait, découpé en **R64-1** (module pur, route et outil MCP) et
**R64-2** (formulaire dans le front). Ce que R64-1 reprend de cette mesure :

- **Trois résolutions, une seule forme** : valeur future, versement, durée,
  chacune à partir des trois autres grandeurs, versement en fin ou en début de
  mois. Formules d'Excel, `(1+r)^n − 1` écrit `expm1(n·log1p(r))` (C3), taux
  nul par sa branche linéaire.
- **Le taux saisi est un taux annuel EFFECTIF** (C4), converti en taux mensuel
  équivalent `(1+taux)^(1/12) − 1`. La valeur à la convention Exceljet
  (`taux/12`) est servie **à côté, comme témoin**, avec l'écart en euros et en
  pourcentage, et le nom de chaque convention. Aucun taux n'est proposé par
  défaut : sans taux saisi, 422.
- **Durée** : mois fractionnaires et **mois entiers arrondis au-dessus**
  (Exceljet : arrondir au plus proche laisse court). Jamais une durée négative :
  `null` avec `goal_already_reached` (départ ≥ objectif, comparé AVANT la
  formule) ou `goal_unreachable` (#NUM! d'Excel, ou durée non positive).
- **Versement négatif** (le départ seul dépasse l'objectif) : servi avec son
  signe et nommé, jamais ramené à zéro.
- **Bornes** : 1 à 1 200 mois ; taux annuel dans ]−99 % ; 100 %] comme le MIRR.
- **Tests** : FV contre la simulation ; **PMT contre le PMT exact en
  rationnels**, pas par réinjection (C2 : la réinjection rougit une formule
  juste) ; NPER contre la simulation ; les 27 exemples d'Exceljet.
- **Hors lot**, écrit dans le payload : ni impôt, ni frais, ni inflation ; le
  rendement est une hypothèse du lecteur, jamais une prévision.
