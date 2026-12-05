# D103 — Devises : une cotation datée du samedi

Mesuré le **samedi 2026-12-05 à 19:12 UTC**, depuis le pilote local, sur les 32
symboles des trois instantanés (10 paires, 9 matières premières, 13 indices ;
aucun crypto-actif). Rejouable :

    python -m scripts.measure_devises_weekend --fetch   # relit Yahoo, fige le JSON
    python -m scripts.measure_devises_weekend           # relit le gel

Gel : `docs/phase0/devises-weekend.json` (historique quotidien d'un an,
`history_metadata`, barres d'une heure sur cinq jours). Les critères sont dans
l'en-tête du script, commités avant la première lecture ; l'amendement qui les
suit a été écrit **après**, et c'est dit.

## Ce qui est mesuré

| | résultat |
|---|---|
| W1 symboles portant une barre datée d'un week-end | **5 / 32**, cinq paires, une barre chacun, toutes du samedi 05/12 |
| W2 forme de ces barres | un point unique (O = H = L = C) sur 5 sur 5 |
| cotations officielles datées du samedi | `USDCAD`, `AUDUSD`, `NZDUSD`, `EURJPY`, `EURCHF` |
| cotations datées d'un dimanche | aucune (non observable un samedi) |
| matières premières, indices | aucune barre ni cotation de week-end (0 / 22) |

Aucune barre de week-end plus ancienne dans l'année : le défaut ne porte que sur
la cotation du samedi en cours.

## Critères d'origine : aucun candidat ne passe

A (dernière barre quotidienne de semaine) et B (`previousClose` de la cotation de
samedi) échouaient contre le témoin T. Deux raisons trouvées en lisant :

- T prenait la dernière barre d'une heure avant le samedi, or Yahoo pose encore
  des points à 22:00 et 23:00 UTC, **après** la clôture hebdomadaire ;
- la barre quotidienne du change n'est pas une clôture : celle d'`AUDUSD` du 04
  vaut 0,66204, son ouverture 0,66200, et le dernier échange 0,65859. Sur un an,
  182 à 246 barres sur 260 ont |clôture − ouverture| < 0,02 % (ligne D105).

## Amendement

| critère | résultat |
|---|---|
| K1 : T' (barre d'une heure commencée avant le vendredi 17:00 à New York) contre la cotation, paires datées du vendredi | **5 / 5** à 0,05 % près (écart max 0,007 %) : retenu |
| K2 : `previousClose` contre la même lecture du jeudi, 10 paires | **8 / 10** : `USDCHF` −0,124 % (témoin daté du vendredi), `EURCHF` −0,065 % : **non retenu** |

Cotation de samedi contre T' : `USDCAD` +0,021 %, `AUDUSD` +0,002 %, `NZDUSD`
+0,001 %, `EURCHF` +0,033 %, **`EURJPY` −0,403 %**. Le point du samedi n'est donc
faux que sur une paire sur cinq ce jour-là, mais sa date l'est sur les cinq, et
rien ne dit d'avance laquelle déraille.

Les croisements le confirment : `EUR/JPY` construit depuis `EUR/USD` et `USD/JPY`
vaut 174,045 ; la cotation de samedi s'en écarte de −0,457 %.

## Règle appliquée

- cotation officielle datée d'un samedi (hors instrument coté en continu) :
  écartée, nommée dans `discarded_quote` ; les barres du samedi aussi ;
- cours = T', `price_time` = début de la barre ; barres illisibles : dernière
  barre quotidienne de semaine, `price_time` nul (le cours est alors approché,
  voir plus haut) ;
- variation `null`, `change_unavailable_reason: "weekend_quote_discarded"` (K2) ;
- le dimanche n'est pas touché : le change y rouvre le soir ;
- coût : une requête de plus par symbole daté d'un samedi ; caches `markets`
  `v3` et `portfolio/macro_context` `v4`.

Vérifié en direct par le service après le code (samedi, vers 19:30 UTC) : les
cinq paires datées du 04/12, `EUR/JPY` 173,951 (plus haut / bas d'un an à 3,6 %
au lieu de 0), les cinq autres paires et les 9 matières premières inchangées.

`AUD/USD` et `NZD/USD` restent à 0 % de leur intervalle d'un an : leur dernier
échange du vendredi est bien sous toutes les « clôtures » quotidiennes de
l'année, qui ne sont pas des clôtures (D105).

## Ce que ça ne fait pas

- 5 jours, 1 mois, depuis janvier, 52 semaines et courbe des paires reposent
  toujours sur les barres quotidiennes de Yahoo (D105) ;
- aucune variation le samedi sur les paires touchées ;
- le repli TwelveData n'est pas visé ;
- `ticker_ohlcv("EURJPY=X")` sert toujours la barre du samedi (autre route).
