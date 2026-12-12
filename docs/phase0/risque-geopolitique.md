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
