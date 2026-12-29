# Phase 0 — l'indice DIX recalculé depuis les fichiers FINRA — R72

SqueezeMetrics publie un indice, le DIX (« Dark Index »), et en vend l'accès
complet. La question : la méthode publiée, appliquée aux fichiers gratuits de
FINRA, rend-elle le même chiffre ?

## 1. Ce qui a été lu AVANT d'écrire les critères

Seulement la méthode, les conditions et le dépôt de référence. **Aucune valeur
du DIX, aucune composition, aucun cours n'avait été lu à ce moment.**

**La formule, mot pour mot.** Livre blanc *Short is Long* (mars 2018, 8 pages,
336 914 octets, SHA-256 `bbc2908b7256ed8bf49502482332c082baac835c1308e526413845a16b211dbd`,
<https://squeezemetrics.com/monitor/download/pdf/short_is_long.pdf>, « All rights
reserved » : cité, pas déposé dans le dépôt) :

- p. 5 : « The Dark Index (DIX) has chronicled, in dollar-weighted terms, dark
  pool short volume across all components of the S&P 500 since 2011. Because the
  index is dollar-weighted, volume is multiplied by share value ».
- p. 7 : les fichiers des places « should be added together to generate total
  off-exchange short volume and total volume numbers. We ignore "short-exempt"
  volume for our analysis. »
- Page <https://squeezemetrics.com/monitor/dix>, lue le 2026-12-12 : « DIX is the
  dollar-weighted average of dark-pool short-sale ratios for S&P 500 stocks. »

Les deux phrases disent la même chose, d'où une seule formule, par séance :

```
indice = Σ (ShortVolume × cours) / Σ (TotalVolume × cours)   sur les titres du S&P 500
```

**Ce que le livre blanc ne dit pas** : quel cours (« share value »). Choix fixé
ici : la clôture du jour, non ajustée (le volume FINRA ne l'est pas non plus).

**Les conditions** (<https://squeezemetrics.com/monitor/terms>) interdisent de
« systematically retrieve data […] to create or compile […] a database » et de
« reverse engineer the algorithms used by the Platform ». Le livre blanc, lui,
invite (p. 1) « readers to replicate our results […] using the same data ». D'où
trois règles pour cette mesure :

1. leur fichier (bouton « CSV » de la page, sans compte) est lu **une fois** ;
   aucune de leurs valeurs n'est commitée, seulement des écarts agrégés ;
2. la formule est celle du texte, **fixée avant lecture et jamais ajustée** pour
   se rapprocher de leur courbe ;
3. rien de ce que le terminal servirait ne viendrait de chez eux, ni ne
   porterait leur marque.

## 2. Le dépôt `jensolson/Dark-Pool-Buying` : idée seulement, et ce n'est pas le DIX

| contrôle | résultat |
|---|---|
| licence | **absente** = tous droits réservés, rien n'est repris |
| dernier commit sur `master` | 2025-07-30, non archivé |
| contenu | 4 fichiers, dont un seul de code (`DIX.py`, 2 658 octets) |
| GitDiagram | pas de schéma (404) |
| Gitingest | non lancé (refusé au pilote local) ; les deux fichiers texte lus par `gh api` |

Lu dans le code, jamais lancé :

- il somme des **actions**, pas des dollars, et sur **tous les titres** du
  fichier, pas ceux du S&P 500 : ce n'est pas la formule du livre blanc ;
- la colonne qu'il appelle « ORF » (gré à gré) relit l'adresse de la place de
  New York (`FNYXshvol`) : New York est compté **deux fois**, le gré à gré zéro ;
- il dépend d'un `.pkl` (exécute du code à l'ouverture) et d'adresses `http://`
  de 2019.

L'annonce de `docs/parallele/P7.md` (« la seule voie gratuite vers l'indice »)
tombe donc : la voie, c'est le livre blanc.

## 3. Critères, écrits et poussés AVANT toute lecture des données

Sonde rejouable : `python -m scripts.measure_indice_hors_bourse`. Fenêtre : les
**250 dernières séances** que leur fichier et FINRA portent toutes les deux.

| n° | critère | passe si |
|---|---|---|
| C1 | composition | une source gratuite donne de 500 à 506 symboles, rétablie à chaque séance par ses entrées et sorties datées |
| C2 | couverture | à **chaque** séance, au moins 98 % des titres de la composition ont à la fois une ligne FINRA et une clôture |
| C3 | niveau | écart moyen signé de 0,5 point au plus (en valeur absolue) |
| C4 | forme | corrélation des niveaux d'au moins 0,95 |
| C5 | mouvement | corrélation des variations d'un jour à l'autre d'au moins 0,90 |

C3 à C5 ensemble, parce qu'un seul ne suffit pas : deux courbes peuvent monter
ensemble à deux points d'écart, ou avoir le même niveau moyen et des jours
contraires.

Relevés sans seuil : écart absolu médian et maximal, variation quotidienne
médiane de l'indice publié (l'échelle à laquelle lire l'écart), la même mesure
pour la somme d'actions de tous les titres (celle du dépôt), octets et temps par
séance, dernière date de leur fichier.

**Décision.** Les cinq tenus → une ligne de code s'ajoute à la file (`R72-1`),
sous un nom à nous et sans verdict. Un seul tombe → rien dans `app/`, la cause est
nommée ici, et **aucune deuxième formule n'est essayée** sur ces mêmes séances.

## 4. Résultat, lu le 2026-12-12 (séances du 2025-12-15 au 2026-12-11)

Gel : `docs/phase0/indice-achats-hors-bourse.json` (nos valeurs et les écarts
agrégés, aucune valeur de SqueezeMetrics).

| n° | mesuré | verdict |
|---|---|---|
| C1 | 503 ou 504 titres à chaque séance, 27 changements datés défaits un à un | **tenu** |
| C2 | de 97,4 % à 100 % ; **98 séances sur 250 sous 98 %**, du 15/12/2025 au 06/05/2026 | **tombe** |
| C3 | écart moyen signé +0,049 point | **tenu** |
| C4 | corrélation des niveaux 0,9989 | **tenu** |
| C5 | corrélation des variations 0,9982 | **tenu** |

Écart absolu médian **0,04 point**, maximum 0,86 (06/04/2026), pour un indice
publié qui bouge de 1,27 point un jour médian. **La formule du livre blanc, à la
clôture du jour, est donc bien celle du chiffre publié**, au bruit des titres
manquants près.

**La formule du dépôt `jensolson` ne l'est pas.** La somme d'actions sur tous les
titres (son principe, sans son double compte) s'écarte de 3,87 points en médiane
et jusqu'à 8,5, avec une corrélation de 0,59.

### Pourquoi C2 tombe : on rejoue le passé, et le passé a perdu des titres

Quatorze symboles expliquent tous les trous, de deux façons :

- **neuf titres rachetés ou sortis de cote** (`TECH`, `AES`, `KVUE`, `WBD`,
  `AVB`, `EA`, `CTRA`, `HOLX`, `DAY`) : FINRA a la ligne, Yahoo ne rend plus
  aucun cours, même pour les jours où le titre cotait ;
- **cinq changements de symbole** (`SKYD`, `VMRK`, `ECHO`, `BNY`, `MRSH`) : le
  cours est là sous le nouveau symbole, FINRA garde l'ancien avant la date.

Les deux se voient en arrière, pas au jour le jour : **depuis le 04/12/2026, les
six séances lues ont 503 titres sur 503.** Six séances ne suffisent pas à le
conclure ; c'est une autre question que C2, et elle demande d'autres séances.

**Décision, telle qu'écrite au § 3 : rien dans `app/`.** Aucune deuxième formule
n'a été essayée, et le seuil de C2 n'est pas déplacé. La suite est une mesure
neuve, sur des séances que personne n'a encore lues (`R72-1`) :

- dix séances consécutives à partir du **lundi 14/12/2026**, rééquilibrage
  trimestriel de l'indice compris, lues **une fois** après le 28/12 ;
- passe si **chacune** a au moins 98 % de ses titres avec une ligne FINRA et une
  clôture ; tous les trous sont nommés ;
- **aucune nouvelle lecture chez SqueezeMetrics** : la formule est jugée (C3 à C5).

Si elle passe, l'indice se sert à partir de séances récentes, calculé le soir et
gardé, sous un nom à nous, **sans lire un « achat » là où FINRA publie une vente à
découvert déclarée** : c'est l'interprétation du livre blanc, pas une mesure.

### Coût relevé

Un fichier FINRA de 518 Ko par séance (médiane), et les clôtures d'environ 503
titres. Trop pour un calcul à la requête : un jeu planifié, donc avec son seuil
d'âge et son surveillant.

## 5. Trouvé en mesurant : Berkshire classe B n'est pas absent de FINRA

Le 11/12, `docs/phase0/parallele-regsho-daily.md` concluait que Berkshire B était
absent du volume quotidien « sous ses quatre formes ». Une cinquième n'avait pas
été essayée : **`BRK/B`**. Le fichier la porte (séance du 11/12 : 501 280,886804
sur 1 384 470,411321), l'API aussi (9 lignes du 09 au 11/12), et `BF/B` de même.
`ticker_short_volume("BRK-B")` répond donc à tort que le titre n'est pas couvert :
dette D155.

## 6. R72-1 : dix séances neuves, lues le 2026-12-29

Critère de § 4, inchangé : dix séances consécutives à partir du lundi 14/12/2026,
**chacune** à 98 % au moins de ses titres avec une ligne FINRA et une clôture.
Sonde : `python -m scripts.measure_indice_couverture` (gel :
`docs/phase0/indice-hors-bourse-couverture.json`, lu **une fois**, composition et
clôtures relues à neuf). Aucune lecture chez SqueezeMetrics.

| séances | titres par séance | couverture | titres manquants |
|---|---|---|---|
| 14, 15, 16, 17, 18, 21, 22, 23, 24 et 28/12/2026 (le 25 est férié) | 503 | **100 % à chacune** | aucun |

Le rééquilibrage trimestriel est dans la fenêtre : `LNG` remplace `ARE` et `ROIV`
remplace `MOS` au 21/12, la composition reste à 503 titres et la couverture à
100 % de part et d'autre. **Le critère est tenu** : les trous de § 4 venaient bien
des titres sortis ou renommés lus en arrière, pas du jour le jour.

Suite : `R72-2`, le jeu calculé le soir (planification, seuil d'âge dans
`/health`, surveillant), sous un nom à nous et sans le mot « achat ».

## 7. R72-2a : le jeu calculé le soir, vérifié le 2026-12-29

Seconde étape du job `discovery_market` (`0 23 * * 1-5`, 42 minutes après la
publication FINRA mesurée à 22:18 UTC) : **aucun service Railway neuf**. Formule
et seuil dans `app/services/offexchange_short_share.py`, passage dans
`scripts/refresh_offexchange_short_share.py`, table `offexchange_short_share`.

| vérification | résultat |
|---|---|
| le module rejoue le gel de § 4, sur la copie des fichiers lus le 12/12 (dans `mesures/`, hors dépôt) | **250 séances sur 250 identiques au millionième, mêmes titres manquants à chacune** |
| passage à blanc sur les vraies sources, `--date 2026-12-28` | 9 séances (15 au 28/12), **503/503 titres à chacune**, part de 41,3 % à 47,1 %, 15 s |
| séance fériée (25/12) | 403 FINRA, rien écrit |

Ce que le jeu ne fait pas : il ne remonte pas avant le 14/12/2026 (la fenêtre
mesurée par R72-1 ; avant, R72 a vu 98 séances sous 98 %) ; il ne réécrit jamais
une séance tenue ; il ne lit rien chez SqueezeMetrics. Sous 98 % de couverture,
la part sort `null` avec `coverage_below_98_percent`, titres manquants nommés.
