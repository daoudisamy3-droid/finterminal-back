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
