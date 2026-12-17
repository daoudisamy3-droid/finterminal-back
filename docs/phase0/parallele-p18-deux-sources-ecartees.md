# Lot P18 — les deux autres sources, mesurées et tranchées

Mesures du 11/12/2026. Lectures HTTP réelles, `User-Agent` générique, aucun
compte créé, aucune clé.

La Phase 0 du lot P18 proposait **trois** feuilles. La première est livrée
(`docs/research-signals.md`, back #997). Ce document tranche les deux autres, et
dans les deux cas **la mesure a changé la raison** que P18 avait écrite.

---

## 1. Global Factor Data — ÉCARTÉ, et pas pour la raison annoncée

P18 écrivait : « Données sous **CC BY-NC 4.0** : attribution obligatoire, et
usage interdit si le terminal devient commercial. La condition est servie avec
la donnée. »

**La licence est bien celle-là** — vérifiée sur la page du projet :
`creativecommons.org/licenses/by-nc/4.0/`, le code du site étant en MIT à côté.
Et pour un terminal personnel, non commercial, cette clause ne mordrait pas.

**Ce n'est pas la licence qui écarte cette source, c'est l'accès.** Mesuré sur
la page des données :

| Ce que le chemin public offre | |
| --- | --- |
| `public/other/nyse_cutoffs.csv` | seuils NYSE |
| `public/other/return_cutoffs.csv` | seuils de rendement |
| `public/other/return_cutoffs_daily.csv` | idem, quotidiens |
| `documents/Documentation.pdf` | la documentation |

**Et c'est tout.** Les facteurs eux-mêmes ne sont pas sur ce chemin : les trois
boutons de la page pointent vers

```
https://wrds-www.wharton.upenn.edu/login/?next=/pages/get-data/
    contributed-data-forms/global-factor-data/
```

c'est-à-dire un **login WRDS**. La page d'accès au jeu le dit elle-même : le jeu
vit « dans la base WRDS », elle explique comment « stocker son mot de passe WRDS
en sécurité », et elle renvoie à **CRSP** et **Compustat** pour les données
sous-jacentes.

**Trois services payants en enfilade.** WRDS est un abonnement institutionnel ;
CRSP et Compustat sont des bases commerciales. Cela tombe sous le point le plus
net du contrôle commercial du protocole V2 — « clé ou abonnement requis ;
données qui viennent d'un fournisseur payant » — et sous la règle du poste :
**rien de payant, aucune clé qui demande une carte.**

**Décision : ÉCARTÉ.** Pas « à mesurer plus tard », pas « sous condition » : la
donnée n'est pas accessible sans payer, et aucune mesure future ne changera
cela tant que l'accès passe par WRDS.

Ce que cela corrige dans l'Arborescence : la feuille proposée par P18 ne doit
pas rester **à faire**, elle doit devenir **écartée avec sa raison**. Une feuille
à faire qu'on ne peut pas faire fausse le compte du chantier.

---

## 2. Damodaran (NYU Stern) — à ARBITRER, et c'est à Daoudi

P18 écrivait : « Quatre classeurs, mise à jour annuelle », en les marquant
**RETENU**. Les quatre fichiers répondent bien : `wacc.xls` (77 312 o),
`ctryprem.xlsx` (379 527 o), `histimpl.xls` (113 152 o), `margin.xls`
(78 336 o), tous en HTTP 200, sans clé.

> **Corrigé le 2026-12-17 (R87)** : sa page « About Data » existe et dit « there are no
> strings attached ». Elle n'avait pas été lue ici. `docs/phase0/references-damodaran.md`.

**Mais aucune condition d'utilisation n'est publiée.** Mesuré sur la page des
données (59 212 o) et sur la page d'accueil réelle du site (17 241 o, derrière
un jeu de cadres) : **ni licence, ni mention de copyright, ni conditions**. Rien
à lire, donc rien à invoquer.

C'est exactement le **précédent de la bibliothèque Bodleian** (feuille R62, back
#384, arbitrage #385) : une source qui ne publie aucune condition se cite avec
sa provenance, et **ne se présente jamais comme licenciée**. La règle du poste va
dans le même sens pour les dépôts : licence absente = tous droits réservés =
idée seulement.

**Pourquoi je ne tranche pas moi-même.** Servir ces quatre classeurs dans une
API, c'est redistribuer le travail d'un auteur qui n'a pas dit ce qu'il
autorisait. Le précédent R62 a été arbitré par Daoudi, pas déduit par moi, et
l'enjeu est le même. Deux voies possibles, à son choix :

1. **Ne pas servir la donnée, servir le renvoi** — l'API nomme la source, sa
   date et son URL, et le chiffre se lit chez l'auteur. Aucune redistribution,
   donc aucune question. C'est la voie que je recommande.
2. **Servir la donnée avec sa source et son copyright cités**, comme la table de
   la Bodleian — ce qui suppose d'assumer la redistribution d'un fichier dont
   l'auteur n'a rien dit.

**Ce que cela débloquerait, et c'est réel.** `CLAUDE.md` écrit, au sujet du
ROIC : « l'absence de WACC : la prime de risque est une hypothèse, pas une
mesure ». Damodaran publie précisément une prime de risque actions **arbitrée,
datée et sourcée**, plus des primes par pays et des marges par secteur. C'est la
source que la spécification **S7** nomme. Le gain n'est pas décoratif : il
transformerait une hypothèse que le dépôt refuse de poser en une mesure citée.

Mais le gain ne décide pas de la licence.

---

## 3. Ce que P18 devient

| Feuille proposée par P18 | État mesuré |
| --- | --- |
| Signaux de la littérature (Open Source Asset Pricing) | **LIVRÉE** — back #997, CC BY-4.0 |
| Facteurs mondiaux (Global Factor Data) | **ÉCARTÉE** — derrière WRDS, payant |
| Coût du capital et primes par pays (Damodaran) | **À ARBITRER** — aucune condition publiée |

Et la leçon commune aux trois, mesurée trois fois le même jour : **la licence et
l'accès se lisent là où vit ce qu'on prend.** Sur OSAP, les données sont en
CC BY-4.0 quand le code est en GPL-2.0. Sur TimescaleDB, la licence dépend du
répertoire. Ici, la licence est libre et c'est **le chemin d'accès** qui ferme la
porte.
