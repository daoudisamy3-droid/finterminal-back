# Phase 0 — facteurs AQR — R70

`docs/parallele/P18.md` les laisse « à vérifier » : la page des jeux répond, mais
les conditions d'utilisation n'ont pas été lues.

## 1. Protocole, écrit et poussé AVANT toute lecture des conditions

Sonde rejouable : `python -m scripts.measure_facteurs_aqr`. Lecture depuis le
poste, sans clé, sans compte, avec un `User-Agent` générique qui ne se fait pas
passer pour un navigateur et ne porte aucune adresse.

| n° | critère | passe si |
|---|---|---|
| C1 | adresse **lue**, jamais devinée | chaque page et chaque fichier vient d'un lien `href` d'une page d'AQR, depuis `aqr.com/Insights/Datasets` |
| C2 | le fichier est une donnée | HTTP 200, type de contenu autre que `text/html`, en-tête binaire d'un classeur |
| C3 | sans contournement | les lectures passent au premier `GET`, sans imitation de navigateur, cookie, case à cocher ni compte |
| C4 | droit de reprise | AQR **publie** une condition qui autorise à copier les séries ET à les réafficher dans un autre outil (citée mot pour mot) ; « usage personnel » ou « information seulement » sans droit de redistribution, un simple copyright, une interdiction ou rien → tombe |
| C5 | fraîcheur | dernière observation à 6 mois au plus de la lecture |
| C6 | lisible sans dépendance neuve | le classeur se lit avec ce que `requirements.txt` installe déjà |

Relevés sans seuil : octets, profondeur (première observation) et fréquence,
fichier par fichier.

C1 à C6 tenus → un lot de code s'ajoute à la file. Un seul tombe → rien dans
`app/`, et la cause est nommée ici. Si C4 tombe, la décision est « écarté » :
on ne demande pas d'autorisation écrite au nom de Daoudi.
