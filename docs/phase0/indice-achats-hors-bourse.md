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
