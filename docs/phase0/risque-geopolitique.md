# Phase 0 — risque géopolitique (GPR, Caldara et Iacoviello) — R69

FRED ne le publie pas (`docs/incertitude-politique.md`, « Ce qui n'est pas
servi » : `count: 0`). La question est donc : la source des auteurs se lit-elle,
et avec le droit de la reprendre ?

## 1. Protocole, écrit et poussé AVANT toute lecture de la source

Sonde rejouable : `python -m scripts.measure_risque_geopolitique`. Lecture depuis
le poste, sans clé, sans compte, avec un `User-Agent` générique qui ne se fait
pas passer pour un navigateur et ne porte aucune adresse.

| n° | critère | passe si |
|---|---|---|
| C1 | adresse **lue**, jamais devinée | chaque fichier vient d'un lien `href` de la page des auteurs |
| C2 | le fichier est une donnée | HTTP 200, type de contenu autre que `text/html`, en-tête binaire du format annoncé, et au moins une série datée lue |
| C3 | sans contournement | les lectures de C2 passent au premier `GET`, sans imitation de navigateur ni cookie |
| C4 | droit de reprise | la page ou le fichier **publie** une condition qui autorise la réutilisation (citée mot pour mot) ; un simple copyright ou rien → arbitrage, rien n'est codé |
| C5 | fraîcheur | quotidien : dernière observation à 10 jours au plus de la lecture ; mensuel : dernier mois complet ou celui d'avant |
| C6 | lisible sans dépendance neuve | au moins un format se lit avec ce que `requirements.txt` installe déjà |

Relevés sans seuil : octets, profondeur (première observation), trous dans le
quotidien, colonnes, écart entre la moyenne du quotidien et le mensuel.

C1 à C6 tenus → le lot de code s'ajoute à la file (`R69-1`). Un seul tombe → rien
dans `app/`, et la cause est nommée ici.

## 2. Résultat, lu le 2026-12-12 à 18:03 UTC

**C1 à C6 tenus** ; gel : `docs/phase0/risque-geopolitique.json`.

Page des auteurs : <https://www.matteoiacoviello.com/gpr.htm> (200, 11,9 Mo).
Elle porte quatre liens de données, tous rendus en 200 au premier `GET` :

| fichier | contenu | octets | type |
|---|---|---:|---|
| `gpr_files/data_gpr_export.dta` | mensuel, 113 colonnes | 765 981 | `application/octet-stream` |
| `gpr_files/data_gpr_export.xls` | le même | 2 720 256 | `application/vnd.ms-excel` |
| `gpr_files/data_gpr_daily_recent.dta` | quotidien, 9 colonnes | 1 601 520 | `application/octet-stream` |
| `gpr_files/data_gpr_daily_recent.xls` | le même | 3 283 456 | `application/vnd.ms-excel` |

- **Droit de reprise**, mot pour mot : « License: All the material in this
  webpage, including interactive visualizations and code, are completely open
  access under the Creative Commons BY license . You have the permission to use,
  distribute, and reproduce these in any medium, provided the source and authors
  are credited. » Citation demandée : Caldara et Iacoviello (2022), *Measuring
  Geopolitical Risk*, American Economic Review 112(4), avec le site et la date
  du téléchargement. Gratuit, sans clé.
- **Profondeur** : quotidien du 1985-01-01 au 2026-12-07, **15 316 jours, aucun
  trou** ; mensuel `GPR` depuis 1985 (503 mois), **`GPRH` depuis 1900**
  (1 523 mois), et 44 séries par pays (`GPRC_*`) depuis 1985.
- **Cadence annoncée par la page** : mensuel au début du mois (dernière mise à
  jour le 01/12), quotidien chaque lundi (le 07/12). La dernière valeur
  quotidienne peut donc avoir **jusqu'à une semaine** en temps normal.
- **Le mensuel ne se reconstruit pas depuis le quotidien** : sur 12 mois
  complets, la moyenne des jours s'écarte du mensuel publié jusqu'à **12,8 %**.
  Les deux se servent tels quels.
- `.xls` demanderait `xlrd`, absent : le `.dta` se lit avec `pandas`, déjà là.

Coût à froid, relevé à R69-1 (2026-12-12, depuis le poste) : quotidien 0,52 s
de téléchargement et 0,05 s de lecture, mensuel 0,39 s et 0,03 s. À la requête
avec cache, sans jeu planifié.

Non mesuré : les révisions d'un millésime à l'autre (les auteurs publient les
anciens sur GitHub), et le temps de lecture depuis la production.
