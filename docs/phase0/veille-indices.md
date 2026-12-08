# D145-0 — après la séance, la veille d'un indice est-elle celle de son cours ?

Sonde : `scripts/measure_veille_indices.py`, critères écrits et poussés **avant**
toute lecture des vingt indices neufs. Gel : `docs/phase0/veille-indices.json`.
**Mesure en cours : un soir sur deux au moins, le lundi manque. Rien n'est codé.**

    python -m scripts.measure_veille_indices collecte --jusqua <instant ISO>   # ajoute au gel
    python -m scripts.measure_veille_indices                                   # verdict, hors réseau

## Ce qui était connu avant

Le mardi 2026-12-08 à 18:52 UTC, au MCP : `markets_indices` sert `ASX200` à
−0,285 % et `HANG_SENG` à +1,26 %, contre la clôture du 04/12. Contre celle du
07/12 : −0,069 % et +0,90 %. Les onze autres indices servis sont justes.

## Premier soir : mardi 2026-12-08, de 18:58 à 19:18 UTC

33 indices (les treize servis, vingt neufs), quatre tours (deux à 18:58, puis 19:08 et 19:18) : **132
lectures, 0 erreur**, état identique aux quatre tours.

| | indices | veille de la bonne séance | veille d'avant-hier |
|---|---|---|---|
| Asie-Pacifique, séance suivante annoncée | 16 | 3 (`^N225`, `^KS11`, `^STI`) | **13** |
| Europe, séance du jour finie | 9 | 9 | 0 |
| Amériques, en séance | 8 | 8 | 0 |

Le plus gros écart : `^TWII` (Taipei), 38 976,81 contre 40 963,50 donne
**−4,85 %** ; contre la clôture du 07/12 (38 886,28), **+0,23 %**.

| critère | mesuré | état |
|---|---|---|
| C1, le défaut est général | 11 indices neufs décrochés | passe |
| C2, c'est la clôture d'avant-hier | 52 / 52 lectures | passe |
| C3, le pourcentage publié s'accorde à la ligne précédente | 48 / 52 | **échoue** sur `^NZ50` seul |
| C4, la ligne précédente est juste hors du défaut | 80 / 80, 20 indices | passe |
| C5, deux soirs dont un lundi | 1 soir | **attend** |

`^NZ50` (Wellington, non servi par l'application) : veille 14 125,00, veille
déduite du pourcentage publié 14 024,28, ligne du 07/12 13 991,82. Trois valeurs,
aucun arbitre. Selon la règle écrite d'avance, ce cas-là devra sortir `null` avec
sa raison, pas une variation choisie.

## Ce que ça suggère, sans l'établir

Les treize veilles décrochées portent toutes un cours antérieur à la séance que
Yahoo annonce (`currentTradingPeriod.regular.start`), et aucun indice dont la
séance annoncée est celle du cours n'est décroché. Les places d'Europe seraient
donc touchées à leur tour quand Yahoo annoncera leur séance du lendemain : à
lire cette nuit. Cette heure ne suffit pas seule à reconnaître le défaut, trois
indices la partagent avec une veille juste.

## Les actions

Lues au MCP à la même heure, `ticker_quote` contre `ticker_ohlcv` : `6525.T`
(5 024), `BHP.AX` (57,85) et `0700.HK` (339,20) portent la clôture du 07/12.
Trois titres, pas un panel : rien n'y montre le défaut.

## Ce qu'il reste à lire

1. La nuit du 08 au 09/12 jusqu'à 03:50 UTC : fin de l'état à l'ouverture de
   chaque place, et début éventuel en Europe et en Amérique.
2. Le soir du 09/12.
3. Le lundi 14/12 de 18:00 UTC à l'ouverture de Sydney : la ligne précédente est
   alors celle d'un vendredi.
