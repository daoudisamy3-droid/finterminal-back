# V-Dem (Varieties of Democracy) — RETENU SOUS CONDITION (CC BY-SA : partage à l'identique)

Mesuré le 2026-12-15.

## Ce qui a été appelé

| URL | code HTTP | octets reçus | content-type | commande exacte |
|---|---|---|---|---|
| `https://v-dem.net/data/the-v-dem-dataset/` (en-têtes seuls) | 200 | 0 | `text/html; charset=utf-8` | `curl -sSI -m 90 -o vdem_head.txt -w 'code=%{http_code} octets=%{size_download} type=%{content_type}\n' '<URL>'` — **0 octet parce que c'est un `HEAD`, pas parce que la page est vide** |
| `https://v-dem.net/data/the-v-dem-dataset/` (corps) | 200 | **42 515** | `text/html; charset=utf-8` | `curl -sSL -m 120 -o vdem_page.html -w '...' '<URL>'` |
| `gh api repos/vdeminstitute/vdemdata` | — | — | — | `gh api repos/vdeminstitute/vdemdata -q '{name:.full_name, license:.license.spdx_id, archived:.archived, stars:.stargazers_count}'` |

**Note de méthode** : la première ligne illustre pourquoi « octets reçus » ne se lit pas sans la commande qui l'a produite — un `HEAD` rend toujours 0 octet de corps, ce qui n'a rien à voir avec une page vide servie en 200.

**Les données elles-mêmes n'ont pas été téléchargées.** Le fichier complet du jeu V-Dem passe par un formulaire de téléchargement sur `v-dem.net` que je n'ai pas rempli. La profondeur de la série est donc **non mesurée**.

## Ce que le fichier contient vraiment

**Page `the-v-dem-dataset/` (42 515 octets de vrai HTML)** : elle contient la FAQ de licence et la citation du jeu **v16**.

**Dépôt `vdeminstitute/vdemdata` (paquet R officiel de l'institut)**, via `gh api` :
- `license.spdx_id` : **`null`** → **aucune licence déclarée sur le dépôt de code**
- `archived` : `false`
- `stargazers_count` : 177
- dernier commit sur la branche principale : **2026-03-17T07:20:18Z** (273 jours)

**Aucune observation n'a été lue.** Ni première, ni dernière, ni nombre de séries, ni unités.

## Conditions d'usage

Lues sur `https://v-dem.net/data/the-v-dem-dataset/` :

> « The V-Dem Dataset is publicly available and published under a **Creative Commons Attribution-ShareAlike (CC BY-SA) 4.0 license**. This means that anyone is free to use, adapt, and share the data, **including for commercial purposes**, provided that appropriate attribution is given **and that any derivative products are distributed under the same license terms**. »

La page donne aussi la citation exacte à reprendre pour la version **v16** (Coppedge, Gerring, Knutsen, Lindberg, Teorell, Altman, Angiolillo, Bernhard, Cornell, Fish, Fox, et al.).

**Condition à servir avec la donnée, et elle est lourde** : CC BY-SA impose le **partage à l'identique**. Tout produit dérivé redistribué doit l'être sous CC BY-SA 4.0. Pour un terminal, cela veut dire : servir V-Dem telle quelle avec sa citation est sans danger ; **en revanche, un indice maison calculé à partir de V-Dem et redistribué tombe sous le partage à l'identique**. C'est le même genre de piège que le CC BY-NC de Global Factor Data, sauf qu'il mord à la sortie et non à la vente.

Le paquet R `vdemdata`, lui, **n'a pas de licence** : au mieux « s'en inspirer », jamais le réutiliser.

## Les trois portes

- **Porte A — Accès : NON MESURÉE pour les données.** Un formulaire de téléchargement existe ; je ne l'ai pas rempli, donc je ne sais pas s'il demande une adresse, un téléphone, ou rien. Aucune détection de robot rencontrée sur la page publique.
- **Porte B — NON MESURÉE.** Aucune observation lue : je ne peux pas dire que la donnée est celle que la case demande.
- **Porte C — OUVERTE SOUS CONDITION FORTE.** CC BY-SA 4.0, usage commercial autorisé, **partage à l'identique obligatoire** sur les dérivés.

## La note sur 20

| critère | note | justification |
|---|---|---|
| Utilité /5 | **non mesuré** | aucune observation lue |
| Licence /3 | 2 | CC BY-SA 4.0 : commercial autorisé, mais partage à l'identique sur les dérivés |
| Poids des dépendances /3 | **non mesuré** | format du fichier de données non mesuré |
| Maintenance /2 | 2 | Version v16 annoncée sur la page ; dépôt du paquet R vivant (commit du 2026-03-17, non archivé) |
| Tests et CI /2 | 0 | Paquet R officiel **sans licence** (`spdx_id: null`), donc inutilisable ; aucun client Python officiel |
| Provenance /2 | 2 | V-Dem Institute, université de Göteborg, source primaire de référence |
| Doublon /2 | 2 | Aucun : le terminal n'a rien de politique ni d'institutionnel |
| Coût réseau /1 | **non mesuré** | — |
| **Total** | **la note ne se totalise pas** | trois critères **non mesurés** (Utilité, Dépendances, Coût réseau) ; sous-total des critères mesurés : **8 sur 11** |

## Décision

**RETENU SOUS CONDITION, mais la mesure reste à faire.** La licence est connue et acceptable (CC BY-SA 4.0, commercial autorisé) ; c'est le seul point acquis. Avant toute décision ferme il faut : (1) télécharger réellement le jeu v16 et lire sa première et sa dernière observation, (2) constater ce que le formulaire de téléchargement demande. **Et il faut écrire la condition dès maintenant, parce qu'elle contraint l'architecture** : tout indice composite dérivé de V-Dem et redistribué devra l'être sous CC BY-SA 4.0.

## Ce que cette fiche ne prouve pas

- **Elle ne prouve rien sur la donnée** : pas une observation lue, pas un pays, pas une année, pas une unité. Tout ce qui est écrit ici porte sur la licence, le dépôt de code et la page publique.
- Elle ne prouve pas que le téléchargement soit libre d'accès : le formulaire n'a pas été ouvert.
- Les 177 étoiles et la date de commit portent sur le **paquet R**, pas sur le jeu de données.
