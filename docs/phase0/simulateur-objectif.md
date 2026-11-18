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

*(à remplir après la lecture)*

## 5. Écarts au protocole

*(à remplir après la lecture)*

## 6. Décision

*(à remplir après la lecture)*
