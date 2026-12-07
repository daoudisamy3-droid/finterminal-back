# D116 — Devises : la ligne du jour, de 17:00 à New York à minuit à Londres

Mesuré le **lundi 2026-12-07 à 22:06 UTC** (17:06 à New York), depuis le pilote
local, sur les dix paires de `YAHOO_FOREX` (cotation officielle et barres d'une
heure sur un mois). Rejouable :

    python -m scripts.measure_devises_ligne_du_jour --fetch   # du lundi au jeudi, 22:00-24:00 UTC en hiver
    python -m scripts.measure_devises_ligne_du_jour           # relit le gel

Gel : `docs/phase0/devises-ligne-du-jour.json`. Les critères sont dans l'en-tête
du script, commités et poussés (`30ca8b0`) la veille de la lecture ; aucun
amendement. Après la lecture, seule la colonne informative `perf_5d_served` a
changé d'écriture : elle appelait la fonction que D116 corrige, la règle
d'avant y est désormais écrite en clair (valeurs rendues identiques).

## Ce qui est mesuré

| critère | résultat | verdict |
|---|---|---|
| E cotations datées du lundi, horodatées à partir de 17:00 à New York | **10 / 10** (22:06:02 à 22:06:15 UTC) | passe (5 exigées) |
| R `previousClose` a déjà roulé sur la clôture de 17:00 du jour | **0 / 10** | **option B** |

`previousClose` est à 0,000 à 0,026 % de la clôture de 17:00 du vendredi, et à
0,034 à 0,464 % de celle du lundi sur neuf paires. `AUDUSD` ne départage rien :
ses deux clôtures sont égales (0,658588).

| paire | cours du soir contre 17:00 | 5 jours servi avant | 5 jours à 17:00 |
|---|---|---|---|
| EUR/USD | −0,0211 % | −0,1298 % | −0,1087 % |
| GBP/USD | −0,0205 % | −0,3532 % | −0,3328 % |
| USD/JPY | +0,0112 % | +0,4643 % | +0,4530 % |
| USD/CHF | −0,0692 % | +1,3877 % | +1,4579 % |
| USD/CAD | −0,0056 % | −0,1989 % | −0,1933 % |
| AUD/USD | +0,0170 % | −0,4573 % | −0,4742 % |
| NZD/USD | −0,0560 % | −0,6012 % | −0,5455 % |
| EUR/GBP | −0,0395 % | +0,2086 % | +0,2482 % |
| EUR/JPY | −0,0115 % | +0,3495 % | +0,3610 % |
| EUR/CHF | −0,0971 % | +1,1944 % | +1,2928 % |

Recoupé au MCP `markets_forex` (réponse en cache, cotations de 22:04 et 22:05
UTC) : EUR/USD y sert `perf_5d_pct` −0,1298, la valeur rejouée sur le gel.

**Un extrême effacé** : `USDCHF` a clôturé le lundi à 17:00 à **0,85249**, son
plus haut d'un an en clôture. La cotation du soir (0,8519) remplaçait cette
ligne, et la production servait encore `high_52w` 0,85226, celui du 03/12.

## Règle appliquée (option B)

- change seulement, du lundi au jeudi, cotation horodatée à partir de 17:00 à
  New York et lignes prises à 17:00 : la clôture du jour n'est plus remplacée ;
- cours, heure et variation restent ceux du moment, contre la veille officielle ;
- performances, plus haut / bas d'un an, position et courbe s'arrêtent à la
  clôture de 17:00 ;
- `last_row` (`date`, `value`, `is_price`) nomme la dernière ligne. La date
  seule, prévue au critère, n'aurait rien dit : le soir, elle est la même que
  celle du cours. C'est `is_price: false` qui porte l'information ;
- clôture du jour absente des barres d'une heure : les lignes s'arrêtent à la
  précédente, datée, et le cours du soir n'est pas pris pour une clôture ;
- cache `markets` `v11`.

Vérifié en direct par le service après le code (22:08 UTC, sans cache) : dix
paires sur dix en `is_price: false`, courbe finissant à la clôture de 17:00,
USD/CHF à 100 % de sa plage, cours et variation du moment inchangés.

## Ce que ça ne fait pas

- un seul soir a été lu, en heure d'hiver ;
- barres d'une heure illisibles (`fx_daily_bar_near_open`) : la règle d'avant
  reste, il n'y a pas de clôture de 17:00 à garder ;
- matières premières et indices ne sont pas visés, non mesurés ;
- l'écran n'annonce pas encore que ces colonnes s'arrêtent à 17:00, et sa note
  sur la plage d'un an dit « cours du moment compris » : ligne F105 de la file.
