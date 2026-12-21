# R89-1 — la vue détaillée d'un indice boursier (Phase 0)

Sonde : `python -m scripts.measure_detail_indice` (`--fetch` relit Yahoo ; sans
option, rejoue le gel `detail-indice-gel.json`).

R89 porte le gabarit de la vue « secteurs » (R79, relu sans écart en production
par R88) sur les sept familles restantes. Les indices viennent en premier : ce
sont, comme les ETF sectoriels, des cotations quotidiennes lues sur Yahoo, donc
la seule famille où le gabarit peut passer **sans changer de nature**. Ce qui
change, et que cette Phase 0 doit trancher : des historiques bien plus longs
(`^GSPC` sert 24 811 séances depuis 1927, `portfolio_stress.py`), des cotations
hors des États-Unis, et des cours **hors dividendes**.

## Critères, posés le 2026-12-21 AVANT toute lecture

Panel : les douze indices de cours de `YAHOO_INDICES`
(`app/services/yfinance_service.py`). **`^VIX` est écarté d'avance, sans
mesure** : c'est une volatilité implicite, pas le prix d'un panier ; un
« rendement » mensuel ou une « baisse depuis le plus haut » n'y ont pas de sens.
Il relève de la famille des autres séries de marché, pas de celle-ci.

- **C0 — la base.** La clôture servie par Yahoo pour un indice est un cours,
  dividendes non réinvestis. Vérifié en comparant `auto_adjust=True` et
  `auto_adjust=False` : s'ils coïncident sur toutes les séances, la base servie
  sera « cours de l'indice, dividendes non réinvestis » et jamais celle des
  ETF (« distributions réinvesties »). Un seul écart, et l'indice est examiné.
- **C1 — d'où vient le mois.** Comme R79 : rendement d'un mois tiré des séances,
  comparé aux bougies `1mo` de Yahoo, sur les mois entiers. 99 % des mois à 0,01
  point près, sinon l'écart est écrit et les séances restent la source.
- **C2 — mois entiers et trous.** Pour chaque indice : premier mois entier, et
  aucun mois manquant ensuite. Un trou est nommé (indice, mois) ; un indice qui
  en porte un a sa courbe servie avec `missing_months` rempli, jamais comblé.
- **C3 — séances figées et sauts.** Deux défauts qu'un long historique Yahoo
  peut porter et qu'aucun test ne verrait :
  - une **série figée** : au moins 10 clôtures identiques consécutives. Si un
    indice en porte une, son historique servi commence APRÈS la dernière, et la
    coupure est écrite ;
  - un **saut** : une variation d'une séance de plus de 25 % en valeur absolue.
    Chacun est listé avec sa date et rapproché d'un événement daté (krach
    d'octobre 1987, par exemple). Un saut sans événement connu est écrit tel
    quel ; il ne se corrige pas.
- **C4 — la saisonnalité dépasse-t-elle le hasard ?** Même test que R79 : variance
  des douze moyennes par mois du calendrier, contre 2 000 mélanges (graine 89).
  Au plus deux indices sur douze sous 5 % : la note dira que ces écarts ne se
  distinguent pas du hasard ; au-delà, elle donnera le nombre d'indices.
- **C5 — le coût.** Lecture à froid de la série quotidienne complète : au plus
  5 s par indice. Réponse du module de R79 appliqué tel quel, en JSON compact :
  au plus la moitié du plafond MCP, **102 400 octets**, pour le plus lourd.
  Au-dessus, la courbe des baisses passe de la semaine au mois, et la taille est
  remesurée ; si elle dépasse encore, l'étape suivante ne s'ouvre pas avant
  qu'un autre découpage soit mesuré.

## Mesures du 2026-12-21 (10:47 UTC, depuis le poste, sans clé)

| indice | première séance | séances | C1 (mois à 0,01 pt) | C3 | C4 p | C5 semaine / mois (octets) |
|---|---|---|---|---|---|---|
| `^GSPC` | 1928-01-16 | 24 850 | 100 % | — | 0,028 | **265 790 / 172 922** |
| `^IXIC` | 1971-02-05 | 14 086 | 100 % | — | 0,342 | 149 774 / 97 328 |
| `^DJI` | 1992-01-02 | 8 804 | 100 % | — | 0,007 | 93 461 / 60 943 |
| `^RUT` | 1987-09-10 | 9 894 | 100 % | — | 0,354 | 105 252 / 68 509 |
| `^FCHI` | 1990-03-01 | 9 350 | **98,64 %** (pire 1,27 pt, 2010-12) | — | 0,002 | 99 208 / 64 278 |
| `^GDAXI` | 1987-12-30 | 9 858 | 100 % | — | 0,000 | 104 940 / 68 335 |
| `^FTSE` | 1984-01-03 | 10 856 | 100 % | — | 0,020 | 114 992 / 74 765 |
| `^STOXX50E` | 2007-03-30 | 4 947 | **90,68 %** (pire 0,59 pt, 2025-01) | — | 0,683 | 53 271 / 34 535 |
| `^N225` | 1965-01-05 | 15 231 | **97,01 %** (pire 2,41 pt, 1987-11) | figée 21 séances | 0,529 | 167 511 / **109 056** |
| `^HSI` | 1986-12-31 | 9 866 | 100 % | saut -33,33 % | 0,232 | 108 299 / 70 256 |
| `^KS11` | 1996-12-11 | 7 391 | **98,05 %** (pire 1,95 pt, 1998-01) | — | 0,370 | 80 944 / 52 567 |
| `^AXJO` | 1992-11-23 | 8 617 | 100 % | — | 0,012 | 91 076 / 59 184 |

- **C0 tenu** : `auto_adjust=True` et `False` coïncident sur **toutes** les
  séances des douze (0 écart sur 133 750). La base servie sera « cours de
  l'indice, dividendes non réinvestis ». Le gabarit de R79, qui écrit
  « distributions réinvesties » quand la clôture est ajustée, ne peut donc pas
  être repris tel quel sur ce point : ce libellé serait faux ici.
- **C1 tenu pour huit, manqué pour quatre** (`^FCHI`, `^STOXX50E`, `^N225`,
  `^KS11`). Les séances restent la source, comme le protocole le prévoit : elles
  seules portent des prix datés. La cause des écarts des bougies `1mo` n'est pas
  cherchée ici, elle ne change rien à ce qui sera servi.
- **C2 tenu** : aucun mois manquant sur les douze.
- **C3** : une série figée, **`^N225` du 1972-03-31 au 1972-04-28, 21 clôtures
  identiques** — l'historique servi du Nikkei commencera donc après le
  1972-04-28, et la coupure sera écrite dans la réponse. Un saut, **`^HSI` le
  1987-10-26, -33,33 %** : la bourse de Hong Kong, fermée quatre séances après
  le krach du 19 octobre 1987, rouvre ce jour-là. Événement daté, rien à
  corriger. Le krach lui-même (`^GSPC` -20,5 % le 1987-10-19) reste sous le
  seuil de 25 %.
- **C4** : **six indices sur douze** sous 5 % (`^GSPC`, `^DJI`, `^FCHI`,
  `^GDAXI`, `^FTSE`, `^AXJO`). La note servira ce nombre, et non la phrase « ne
  se distinguent pas du hasard ». Ces douze essais ne sont pas indépendants (les
  indices bougent ensemble), donc six sur douze ne vaut pas six preuves.
- **C5 manqué.** Lecture à froid tenue (3,97 s au pire, `^GSPC`, au premier
  appel ; 0,68 s ensuite). Mais la réponse du gabarit de R79 pèse **265 790
  octets** pour `^GSPC`, et encore **172 922** avec les baisses au mois ;
  `^N225` reste à 109 056. **Le protocole bloque donc la route** tant qu'un
  autre découpage n'est pas mesuré.

### Où pèse la réponse de `^GSPC` (baisses au mois, octets)

Décrit, rien n'est tranché ici : `rolling_returns` **89 757** (52 %), `level`
29 009, `drawdown` 28 421, `monthly_returns` 23 066, `seasonality` 1 597,
`distribution` 270. Les quatre rendements glissants mensuels sur 99 ans font la
moitié du poids. L'étape suivante (R89-1b) pose ses critères de découpage AVANT
de les mesurer, sur cette répartition.

Note : `portfolio_stress.py` annonce 24 811 séances depuis le 1927-12-30 (mesuré
le 2026-10-10). Yahoo sert ce jour 24 850 séances depuis le **1928-01-16** : le
début de la série a bougé chez la source. Rien ne dépend ici de cette date, mais
elle ne se recopie pas d'un document à l'autre.
