# D145-0 — après la séance, la veille d'un indice est-elle celle de son cours ?

Sonde : `scripts/measure_veille_indices.py`, critères écrits et poussés **avant**
toute lecture des vingt indices neufs. Gel : `docs/phase0/veille-indices.json`.
**Verdict le 2026-12-16 : E1, E2 et E3 tenus sur la soirée du 15/12, la règle R2
est codée (section « Soirée du mardi 15/12 »). Les paragraphes ci-dessous gardent
l'ordre où les choses ont été sues.**
**Depuis 21:21 UTC le 08/12, C2 et C3 échouent sur `^NZ50` à son ouverture :
la règle « ligne précédente » n'est plus acquise (section « Suite du premier soir »).**
**La nuit du 08 au 09/12, Sydney fait de même à 23:00 UTC : la règle R2 (deux
témoins sur trois) est écrite, et ne se juge que sur les lectures d'après le
2026-12-09 14:00 UTC (section « Nuit du 08 au 09/12 »).**
**La nuit du 10 au 11/12, c'est la référence de la sonde qui tombe, pas R2 : la
ligne quotidienne du 10/12 n'est jamais servie aux places d'Asie. Référence
corrigée après lecture, donc R2 se juge le lundi 14/12 (section « Nuit du 10 au
11/12 »).**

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

## Suite du premier soir : de 19:38 à 21:21 UTC

Huit tours de plus (19:38 à 20:18, puis 21:02 et 21:21 : le poste s'est mis en
veille entre 20:18 et 21:02, aucun tour perdu n'est remplacé). **363 lectures,
0 erreur.** Les treize indices décrochés le restent jusqu'au dernier tour, sauf
`^NZ50` ; Europe et Amériques restent justes (C4 : 220 / 220, 20 indices).

`^NZ50` ouvre sa séance du 09/12 à 21:00 UTC, et c'est **la règle candidate qui
se trompe** :

| lecture | cours | `previousClose` | dernières lignes quotidiennes |
|---|---|---|---|
| 20:18 | 14 045,18 (08/12) | 14 125,00 | …, 04/12, 07/12, **08/12** |
| 21:02 | 14 045,18 (08/12) | 14 125,00 | …, 04/12, 07/12 — **le 08/12 a disparu** |
| 21:21 | 14 072,80 (09/12) | **14 045,18**, la clôture du 08/12 | …, 04/12, 07/12, 09/12 — **toujours sans le 08/12** |

À 21:21, la veille annoncée est juste et le pourcentage publié (+0,197 %) aussi
(veille déduite 14 045,13, écart 0,000 4 %). C'est la ligne quotidienne qui ment :
sur elle, la variation serait **+0,58 %** (contre 13 991,82, le 07/12). La sonde
classe donc cette lecture « décrochée », C2 tombe à 142 / 143 et C3 à 132 / 143.

| critère | mesuré à 21:21 | état |
|---|---|---|
| C1 | 11 indices neufs décrochés | passe |
| C2 | 142 / 143 | **échoue** : `^NZ50` à l'ouverture, la ligne 1 manque |
| C3 | 132 / 143 | **échoue** : `^NZ50` (11 lectures) |
| C4 | 220 / 220, 20 indices | passe |
| C5 | 1 soir (le 09/12 compté est le même soir, à Wellington) | **attend** |

Conséquence, selon la règle écrite d'avance (« si C2 échoue, la cause n'est pas
celle qu'on croit ; la chercher avant de coder ») : **la ligne quotidienne
précédente ne peut pas être prise seule pour arbitre.** Elle peut perdre la
séance de la veille au moment où la place ouvre. Le relevé de cette nuit doit
dire si les autres places font de même à leur ouverture (Sydney 23:00 UTC, Tokyo
et Séoul 00:00, Hong Kong 01:30), et si un trou dans les lignes (date de la
ligne 1 ≠ séance précédente du calendrier) suffit à reconnaître ce cas.

## Nuit du 08 au 09/12 : de 21:48 à 23:21 UTC

Dix tours (21:48, 21:58, puis toutes les dix minutes jusqu'à 23:21), **330
lectures, 0 erreur**. La collecte devait tenir jusqu'à 03:50 ; elle s'arrête
après 23:21 sans rien écrire de plus (poste en veille, le réveil qui la portait
n'a laissé ni commit ni journal, ses lectures étaient restées dans l'arbre de
travail et sont reprises ici telles quelles). Tokyo, Séoul et Hong Kong n'ont
donc **pas** été lus à leur ouverture.

**Sydney (`^AXJO`, `^AORD`) reproduit exactement le cas de Wellington :**

| lecture | cours | `previousClose` | publiée | dernières lignes quotidiennes |
|---|---|---|---|---|
| 22:51 | 9 135,80 (08/12) | 9 161,90 (04/12) | 9 142,11 | …, 04/12, 07/12, **08/12** |
| 23:01 | 9 135,80 (08/12) | 9 161,90 (04/12) | 9 142,11 | …, 04/12, 07/12 — **le 08/12 a disparu** |
| 23:21 | 9 100,30 (09/12) | **9 135,80**, la clôture du 08/12 | 9 135,75 | …, 07/12, 09/12 — **toujours sans le 08/12** |

`^AORD` pareil (9 209,40 contre 9 240,70, la ligne du 08/12 absente à 23:01 et
23:21). À 23:21, veille et pourcentage publié sont justes (−0,39 % et −0,34 %),
la ligne précédente donnerait −0,46 % et −0,44 %. Les onze autres indices
décrochés le restent jusqu'au dernier tour ; Europe et Amériques restent justes
(C4 : 420 / 420, 20 indices), **aucune place d'Europe ne décroche** quand Yahoo
annonce sa séance du lendemain.

| critère | mesuré à 23:21 | état |
|---|---|---|
| C1 | 11 indices neufs décrochés | passe |
| C2 | 260 / 273 | **échoue** : les 13 lectures « ligne 1 manquante » (`^NZ50` 11, `^AXJO` 1, `^AORD` 1) |
| C3 | 250 / 273 | **échoue** : les mêmes, plus `^NZ50` le premier soir (10) |
| C4 | 420 / 420, 20 indices | passe |
| C5 | jours du 08 et du 09/12, aucun lundi | **attend** |

**Ce que ça tranche** : la ligne quotidienne perd la séance de la veille à
l'**ouverture** de la place suivante, sur deux places sur deux lues à cet
instant. La règle écrite d'avance (variation sur la ligne 1) est donc
**refusée** : elle serait fausse à chaque ouverture jusqu'au retour de la ligne.

### La règle R2, écrite après cette lecture

Deux témoins sur trois : veille annoncée, veille publiée (déduite du
pourcentage), ligne 1. La valeur sur laquelle deux s'accordent est retenue ;
aucun accord, `null` nommé. La vraie veille d'une lecture se lit dans l'union
des lignes vues sur tout le gel (la ligne disparue à 23:01 a été vue à 22:51).
Critères dans la sonde : **R2a**, 0 lecture fausse ; **R2b**, la ligne de la
veille manquante vue sur au moins deux indices. Les deux se jugent **seulement
sur les lectures d'après le 2026-12-09 14:00 UTC** : la règle est née sur ce gel.

Pour mémoire, sur ce gel (non jugeant) : 683 lectures justes, 10 `null`
(`^NZ50` le premier soir, trois valeurs sans accord), 0 fausse.

## Nuit du 10 au 11/12 : de 23:05 à 01:45 UTC

Dix-huit tours (toutes les dix minutes de 23:05 à 01:45, plus un tour à 00:05
juste après celui de 00:04), **594 lectures, 0 erreur**. Pas de soirée du 09/12 :
aucune collecte ce soir-là. La collecte du 10/12 a été lancée par un réveil mort
à 00:05 sans commit ni journal ; ses lectures sont reprises telles quelles.

**Le défaut se reproduit à l'identique.** À 23:05, douze indices d'Asie-Pacifique
portent la clôture d'avant-hier (le treizième, `^NZ50`, a déjà rouvert) (`^HSI` 14 lectures jusqu'à 01:05, `^JKSE`,
`^BSESN`, `^NSEI` jusqu'au dernier tour). Europe et Amériques restent justes
(C4 : 755 / 755, 20 indices).

**À chaque ouverture, la ligne quotidienne du 10/12 manque — et elle n'a été
servie à aucune lecture de la nuit**, ni avant ni après l'ouverture : Sydney
(23:24), Tokyo (00:15), Séoul (00:25), Singapour (01:15), Taipei et Kuala Lumpur
(01:25), Hong Kong, Shanghai et Shenzhen (01:45). Exemple, `^N225` :

| lecture | cours | `previousClose` | publiée | dernières lignes quotidiennes |
|---|---|---|---|---|
| 23:05 | 59 814,04 (10/12) | 59 354,99 (09/12) | 59 355,22 | …, 08/12, **09/12** |
| 00:25 | 57 863,67 (11/12) | **59 814,04**, la clôture du 10/12 | 59 813,59 | …, 09/12, 11/12 — **jamais de 10/12** |

Veille annoncée et veille publiée s'accordent (−3,26 % contre la clôture du
10/12) ; la ligne 1 est celle du 09/12.

### La référence de la sonde était fausse, pas R2

La sonde prenait pour « vraie veille » la dernière ligne quotidienne vue dans tout
le gel. Ici la ligne du 10/12 n'a jamais été vue : la référence retombait sur le
09/12, et **R2 sortait 90 lectures « fausses »** sur douze indices, toutes de ce
type (R2a et R2b échouent). Ce n'est pas une faute de la règle : elle retenait la
clôture du 10/12, que le cours lu à 23:05 donne lui-même.

Deux défauts de plus, vus en corrigeant :

- **des lignes changent après leur séance** : `^NZ50` au 08/12, 14 045,18 vu
  séance close (veille et publiée d'accord à 21:21 le 08/12), puis 14 091,78 le
  10/12 ; `^BSESN` au 08/12, 84 539,02 puis 84 406,94 (0,16 %). Le dernier cours
  et la ligne de clôture ne sont donc pas toujours la même valeur ;
- **un cours lu en séance n'est pas une clôture** : `^AXJO` lu à 9 100,30 le
  09/12 à 23:21 UTC le 08/12 ; sa ligne du 09/12 vaut 9 084,40.

Référence corrigée (`r2_cours`, écrite le 2026-12-11 vers 02:00 UTC, **après**
lecture) : la clôture d'un jour est la valeur la plus récente vue **séance
close**, ligne ou cours ; une lecture dont le jour ouvré précédent n'a jamais été
vu clos sort « sans référence », jamais jugée. L'ancienne (`r2`) reste calculée.

| sur les lectures d'après le 2026-12-09 14:00 UTC | `r2` (référence d'origine) | `r2_cours` (corrigée) |
|---|---|---|
| justes | 495 | **566** |
| `null` | 1 (`^N225`) | 1 |
| fausses | 90, douze indices | **1** (`000001.SS` à 01:45) |
| sans référence | — | 18 (`^NZ50`, sa clôture du 10/12 jamais vue : Wellington ouvre à 21:00) |
| ligne de la veille manquante (R2b) | 0 indice | **12 indices** |

La seule fausse : Shanghai à sa première lecture d'ouverture, cours encore égal à
la clôture du 10/12 (3 652,71) mais horodaté du 11/12, pourcentage publié de la
veille (+0,485 %). R2 y suit veille publiée et ligne 1 (09/12) ; l'écran
montrerait +0,49 % au lieu de 0 % pendant dix minutes au plus.

Sur les lectures d'avant la règle, `r2_cours` rend 11 fausses sur `^NZ50` le
08/12 au soir, contre 0 au premier calcul : c'est la ligne du 08/12 récrite deux
jours plus tard (14 091,78) qui sert maintenant de référence. Laquelle des deux
valeurs est « la » clôture n'est pas tranché ici : Yahoo lui-même servait
14 045,18 comme veille.

| critère | mesuré à 01:45 le 11/12 | état |
|---|---|---|
| C1 | indices neufs décrochés | passe |
| C2 | 420 / 524 | échoue (connu : ligne 1 manquante aux ouvertures) |
| C3 | 410 / 524 | échoue (idem) |
| C4 | 755 / 755, 20 indices | passe |
| C5 | jours des 08, 09, 10 et 11/12, aucun lundi | **attend** |
| R2a, référence d'origine | 90 fausses | non jugeant : référence fausse |
| R2a, `r2_cours` | 1 fausse | non jugeant : référence écrite après lecture |
| R2b, `r2_cours` | 12 indices | passe |

**Ce que ça tranche** : la ligne quotidienne n'est pas un arbitre fiable même
comme référence de mesure (absente toute une nuit, récrite après coup). R2 n'est
pas réfutée ; elle se juge sur le lundi 14/12 avec `r2_cours`, référence figée
avant cette lecture. Le cas « cours de la veille horodaté du jour » à
l'ouverture est à regarder ce soir-là aussi : s'il revient, R2 devra comparer le
cours à la veille avant de suivre le pourcentage publié.

## Nuit du lundi 14 au mardi 15/12 : de 15:59 à 01:50 UTC

Le gel porte désormais **2 673 lectures, 0 erreur**. Sur les 1 386 du lundi :

| | mesuré |
|---|---|
| veille d'avant-hier sur un cours daté du lundi | **aucune** (C5 non tenu : jours décrochés 08, 09, 10, 11 et 15/12) |
| ligne de la veille disparue aux ouvertures | oui, douze indices et plus (R2b passe) |
| lectures où R2 servirait autre chose qu'aujourd'hui | **0** |
| R2a, `r2_cours` | **1 fausse** : `000001.SS` à 01:40 |

La fausse est le cas annoncé : à l'ouverture de Shanghai, le cours est encore la
clôture du 14 (3 632,585) mais horodaté du 15, et les trois témoins désignent
tous la clôture du 11 (3 629,10). R2 y sert exactement ce qui est servi
aujourd'hui ; comparer le cours à la veille n'y suffirait pas, la ligne du 14
ayant disparu.

**Rien n'est codé dans `main`** : R2a échoue telle qu'écrite, C5 aussi, et la
nuit de lundi n'a rien donné à corriger. Le défaut, lui, est réel (nuits du 08
au 11/12). La règle est prête sur la branche `fix/d145-veille-indices`
(`build_enriched_quote`, indices seulement, cinq tests).

### Critères du prochain passage, écrits avant de le lire

Bloc `effet` de la sonde, lectures d'après le 2026-12-15 06:00 UTC seulement :
E1, aucune veille juste remplacée par une fausse ; E2, au moins 50 lectures
corrigées sur 5 indices ; E3, `null` à la place d'une veille juste sur 0,5 % des
lectures au plus. Ils remplacent R2a et C5, qui jugeaient la référence et non ce
que le code change.

À faire : le mardi 15/12 au soir, `collecte --jusqua 2026-12-16T01:00:00Z`
lancée avant 21:00 UTC si un réveil le permet (sinon à toute heure avant
01:00), puis le verdict. E1 à E3 tenus : livrer la branche.

Pour mémoire, **non jugeant** (lectures d'après le 09/12 14:00 UTC, avant les
critères) : 159 corrigées, 0 dégradée, 1 `null` à la place d'une juste.

## Soirée du mardi 15/12 : de 20:01 à 00:55 UTC, le verdict

**3 729 lectures au total, 0 erreur**, dont 1 056 ce soir-là (33 indices, 32
tours). Bloc `effet`, critères écrits la veille :

| critère | mesuré | état |
|---|---|---|
| E1, aucune veille juste remplacée par une fausse | 0 sur 1 056 | **passe** |
| E2, au moins 50 lectures corrigées sur 5 indices | 326, sur 11 indices | **passe** |
| E3, `null` à la place d'une juste, 0,5 % au plus | 0 | **passe** |

| indice | variation servie | contre la bonne veille |
|---|---|---|
| `^HSI` (servi) | −0,455 % | **−0,922 %** |
| `^AXJO` (servi) | −0,411 % | **−0,309 %** |
| `^TWII` | −1,935 % | −2,501 % |
| `^KQ11` | +4,611 % | +0,865 % |
| `^HSCE` | +0,029 % | **−0,687 %**, le signe change |

Sydney sert la mauvaise veille jusqu'à son ouverture (dernière lecture à 23:11),
Hong Kong encore à 00:55. À l'ouverture de Tokyo et de Séoul, la ligne de la
veille manque et la règle garde la veille annoncée, juste.

**Vu sur la vraie route** à 23:46 UTC : la production sert le Hang Seng à
−0,4546 % contre 22 227,40 ; la branche, −0,9225 % contre 22 332,37
(`previous_daily_row`). Les douze autres indices servis sont identiques.

Ce que la règle ne corrige pas : `^MXX` (non servi), 32 lectures où veille et
publié s'accordent à 0,03 % de la ligne quotidienne, servies comme aujourd'hui ;
`^NZ50` (non servi), huit lectures sans accord, `null` là où la veille servie
était fausse ; et la première lecture d'ouverture de Shanghai (non servi), vue
les 11 et 15/12. Les critères d'origine R2a et C5 restent non tenus : ils ont été
remplacés le 15/12 avant cette lecture, pour la raison écrite plus haut.

Vu au passage, non traité : à l'ouverture, la ligne manquante décale aussi les
performances (dette D209).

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

Rien : le verdict est rendu (soirée du 15/12).
