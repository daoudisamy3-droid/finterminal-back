# R116 / S10-1 — vérifier les clôtures du fonds par une SECONDE source

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la mesure. **Les critères ci-dessous sont écrits et poussés AVANT la première
requête à un second fournisseur.**

## Ce qui est à vérifier, et ce qui ne l'est pas

Le fonds fictif valorise ses lignes avec les clôtures de **yfinance seul**
(`FundBookService.series_for` → `self.yfinance.get_history`). Le test qui porte
le nom de S10 — `tests/test_fund_valuation_check.py` — recalcule hors base
l'arithmétique de `_append_valuation`
(`value_eur = quantity × close_native × fx_rate_to_eur`). Il contrôle donc le
**calcul**, pas la **source**. Recalculer sa propre arithmétique ne révèle
aucune erreur de fournisseur : c'est le faux vert que le dépôt proscrit
partout. S10 demande l'IPV d'un fonds, c'est-à-dire **deux fournisseurs
confrontés sur la même clôture**.

## Deux faits établis AVANT de commencer, et ils bornent le lot

**1. Le livre du fonds est VIDE.** Relu au MCP le 2026-12-21 : `fund_book` sert
`lines: []`, `fund_proposals` sert `proposals: []`, et `/health` donne
`fund_valuation.unavailable_reason: "no_rows"` avec
`rows_expected.count: 0`. Il n'y a donc **aucune clôture du fonds à vérifier
aujourd'hui**. Ce n'est pas une raison de reporter le lot, c'est la raison de
le faire maintenant : **un contrôle qui n'existe qu'une fois les positions
prises est un contrôle que personne n'a jamais vu fonctionner.** La
conséquence sur la méthode est en revanche stricte — le panel de mesure ne
peut pas être le livre, il sera fait de symboles que le fonds POURRAIT tenir.

**2. FMP ne sert pas les clôtures quotidiennes sur le plan souscrit.** Mesuré
en production le 2026-09-18 sur sept symboles à cache froid par construction
(`app/routing.py`, la table de l'ordre des chaînes) : **`ohlcv` (1day) servi
0 fois sur 7**, pendant que `analyst_estimates` en servait 2 — donc la clé est
valide et le quota n'est pas épuisé, c'est le plan qui n'ouvre pas ce couple.
Ce chiffre n'est pas re-mesuré ici, il est **repris**. La chaîne `ohlcv` étant
`yfinance → fmp → twelvedata` (US) et `yfinance → twelvedata` (international),
**il ne reste qu'un seul second fournisseur réel : TwelveData.** Le lot est
donc une confrontation à deux, pas à trois, et sa faisabilité tient
entièrement à ce fournisseur — d'où C1.

## Le panel

Les symboles que le fonds pourrait tenir, c'est-à-dire ceux dont le terminal
sert déjà une série : le **portefeuille** (`app/config_portfolio.py`) et la
**liste de suivi**. Treize lignes, trois places et deux devises au moins, ce
qui est le point : une IPV qui ne marche que sur les titres américains ne
couvre pas un livre qui porte `AIXA.DE` et `ISDW.L`.

Fenêtre : les **30 dernières séances closes**, bornées comme `series_for` les
borne (jamais la bougie en cours).

## Les critères, écrits avant

- **C1 — faisabilité, et elle se mesure par symbole.** TwelveData sert une
  clôture quotidienne exploitable pour **au moins 8 des 13 symboles** du
  panel. En dessous, l'IPV ne peut pas exister pour la majorité d'un livre
  réaliste, et le lot se clôt sur ce compte sans servir de contrôle. **Et
  quelle que soit l'issue, un symbole sans second fournisseur doit être
  NOMMÉ** : `ipv` sort alors un `unavailable_reason`, jamais un silence qui se
  lirait comme un accord.
- **C2 — la séparation existe.** Sur les symboles servis par les deux, la
  distribution des écarts en points de base doit permettre de poser un seuil
  qui sépare l'arrondi et l'effet de place de l'erreur de source. Le seuil
  n'est pas fixé ici — le fixer avant de voir la distribution serait inventer
  un chiffre — mais **le critère est qu'une séparation soit visible** :
  médiane et p95 sont rapportées, et si la distribution est continue sans
  palier, **aucun seuil n'est posé** et le contrôle sert l'écart mesuré au
  lieu d'un verdict.
- **C3 — le contrôle attrape ce pour quoi il existe.** Trois erreurs plantées
  dans la clôture de référence doivent être signalées : un **facteur 10**, un
  **facteur 100** (le piège de la sous-unité, déjà rencontré sur `Adj Close`),
  et un **prix figé** — la même clôture reportée d'une séance à l'autre. Un
  contrôle qui ne les attrape pas n'est pas un contrôle.
- **C4 — le budget tient.** Le panel est lu sous **300 s**, et le nombre
  d'appels à TwelveData est compté et rapporté, pour que le coût d'un passage
  quotidien soit connu avant d'être inscrit dans un job.

## Ce que ce lot NE fait pas

- **Aucun verdict, et aucune correction.** Un désaccord est une **mesure**, pas
  un arbitrage : on ne remplace jamais la clôture du fonds par celle du second
  fournisseur, et on ne « choisit » pas la bonne. Le fonds garde sa source,
  l'écart est servi à côté.
- **`null` n'est pas `0`.** Une séance qu'un seul fournisseur sert n'a pas un
  écart nul : elle n'a **pas d'écart**.
- **Aucun report.** Un prix figé se signale, il ne se lisse pas.
- **Pas de troisième fournisseur ajouté dans ce lot.** Si C1 échoue, le
  constat est servi tel quel ; aller chercher une source hors dépôt est un
  autre lot, et il devrait d'abord démontrer qu'elle est gratuite et sans clé.

Aucun critère ne se réécrit après lecture sans le dire.

## Résultat

**Lu le 2026-12-21. C1 et C4 passent, C2 passe d'une façon qui demande une
explication, C3 est tenu par des erreurs plantées.** La capacité est livrée.

### Ce qui a été lu

| | |
|---|---:|
| symboles du panel | **11** |
| servis par le second fournisseur | **10** |
| non servi | **`AIXA.DE`** — la seule ligne non américaine |
| clôtures comparées | **300** (30 séances par symbole) |
| appels TwelveData | 11 |
| durée | **109,2 s** |

**Onze et non treize.** Les critères, écrits avant de compter, annonçaient
treize symboles. Le portefeuille porte six lignes ouvertes et non sept, et
`AIXA` / `AIXA.DE` se replient sur la MÊME cotation. Le seuil absolu de C1
(huit) ne bouge pas : c'est lui qui portait le sens.

### C1 — faisabilité : dix sur onze, et le onzième est NOMMÉ

TwelveData sert les dix lignes américaines. **`AIXA.DE` n'a aucun second
fournisseur**, ce qui est le cas que le critère exigeait de nommer plutôt que
de taire : une ligne sans second avis sort en `unavailable` avec
`second_source_silent`, et son `ecart_bps` reste `null`. **Un silence ne se lit
jamais comme un accord.** La conséquence est dite franchement : un livre qui
porte des lignes européennes n'est vérifié qu'en partie, et la partie non
vérifiée est lisible ligne par ligne.

### C2 — la séparation : l'accord est EXACT, et il a fallu le vérifier

Sur les 300 clôtures : **médiane, p95 et p99 à 0,0 point de base, maximum
0,001 bp** — du bruit de flottant sur un prix servi à six décimales. La
distribution n'est pas étalée : c'est un pic sur zéro.

**Un accord aussi parfait a deux lectures opposées, et je ne pouvais pas
conclure sans trancher.** Soit les deux servent la clôture OFFICIELLE, qui est
un nombre canonique, et l'état sain vaut exactement zéro ; soit TwelveData
revend la même donnée, et le contrôle ne peut rien attraper.

Le test décisif est le **split**, parce que la docstring du client annonce une
série « sans dividendes ni splits » là où le fonds lit une série ajustée des
splits. Mesuré sur `NVDA`, qui s'est divisé 10:1 le 2024-06-10 :

| séance | yfinance | TwelveData | écart |
|---|---:|---:|---:|
| 2024-06-07 (avant) | 120,888 | 120,888 | **0,0 bp** |
| 2024-06-10 (le jour) | 121,790 | 121,790 | **0,0 bp** |
| 2024-06-11 (après) | 120,910 | 120,910 | **0,0 bp** |
| 2023-07-21 | 44,309 | 44,309 | **0,0 bp** |

**1 255 séances communes, zéro écart au-delà de 50 bp.** Donc **la série
TwelveData EST ajustée des splits** : la mention « ni dividendes ni splits »
porte sur les COLONNES du payload, pas sur l'ajustement des prix. Lire
l'inverse aurait fait attendre un désaccord systématique du ratio de split, et
tout seuil posé là-dessus aurait été faux. C'est inscrit dans
`parse_twelvedata_closes`.

**Ce que cette mesure ne peut PAS établir, et ce n'est pas masqué par un
verdict** : elle ne distingue pas « deux rapports fidèles d'un nombre
canonique » de « un nombre revendu deux fois ». Ce qu'elle établit est la
propriété qui sert : **l'état sain est l'égalité exacte**, donc le seuil est
d'une netteté rare et tout écart est actionnable. Que l'écart soit *détecté* le
jour venu suppose que les deux chaînes ne tombent pas en panne à l'identique —
et cela, aucun contrôle à deux sources ne peut le garantir. Le cas est épinglé
par un test : **deux séries également figées ne sont pas signalées**, et le
module ne prétend rien.

Le seuil retenu est **1 point de base**, soit mille fois le bruit mesuré, et il
reste à des ordres de grandeur sous toute erreur qui vaut d'être criée (un
facteur 10 vaut 90 000 bp). **Il qualifie le nombre, il ne le remplace pas** :
`ecart_bps` est servi brut quel que soit le verdict. Et la COMPARAISON arrondit
à six décimales là où la valeur servie, non — sans quoi un écart posé à
exactement un point de base sort du flottant à `1,0000000000287557` et tombe du
mauvais côté du seuil.

### C3 — le contrôle attrape ce pour quoi il existe

Trois erreurs plantées, trois fois signalées (`tests/test_close_verification.py`) :

- **facteur 10** → `disagree`, 90 000 bp ;
- **facteur 100** → `disagree`, 990 000 bp — le piège de la sous-unité déjà
  rencontré sur `Adj Close`, un chiffre plausible pour une autre place ;
- **prix figé** → signalé, et c'est le plus instructif : **la première séance du
  gel CONCORDE au centime**, donc un contrôle séance par séance ne voit rien.
  Il faut deux séances consécutives, d'où `frozen_reference_sessions`.

### Ce qui est livré

- `app/services/close_verification.py` — logique pure, sans réseau ni base.
- `scripts/check_fund_closes.py` — **troisième étape** du job du soir, après la
  valorisation : elle confronte la clôture RÉELLEMENT retenue par le fonds
  (`fund_valuation.close_native`), jamais une relecture à elle. Un contrôle qui
  relirait yfinance de son côté vérifierait sa propre lecture.
- `fund_close_check` — les deux clôtures stockées à côté du verdict, l'écart se
  recalcule sans refaire les appels.
- `/health` et le planificateur — **même seuil d'âge que la valorisation qu'il
  contrôle**, et c'est voulu : si les deux âges divergent, l'étape de contrôle
  est morte pendant que la valorisation tourne, ce qu'un contrôle silencieux
  rend invisible.

**La clôture du fonds n'est jamais corrigée**, et rien ne choisit la « bonne »
des deux : trancher demanderait un troisième avis que le dépôt n'a pas.

Lancé contre la production le 2026-12-21 : `aucune valorisation a verifier
(livre vide)`, code 0 — **un livre vide n'est pas une panne**, et le contrôle
existe avant les positions plutôt qu'après.

### Rejouer

```bash
railway run python -m scripts.measure_ipv_cloture --fetch   # ~110 s
python -m scripts.measure_ipv_cloture                       # relit le gel
python -m scripts.check_fund_closes --dry-run
```

Gels : `ipv-cloture-brut.json` (les 11 symboles), `ipv-cloture.json` (le
jugement).

**Un piège de méthode, à mon compte.** La sonde lisait d'abord le portefeuille
dans Postgres. Sous `railway run`, la variable injectée porte l'hôte INTERNE de
Railway, qui ne résout que depuis son réseau (`socket.gaierror [Errno 11001]`),
et mélanger une base locale avec des clés de production fabriquerait un
environnement que personne ne peut reproduire. Le panel est donc une **liste
datée**, lue dans la production par les outils du terminal et citée de sa
source.
