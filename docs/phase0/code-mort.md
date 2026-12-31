# R140 (P3-1) — le code mort : `vulture`, `deptry`, `knip`

## Critères, écrits avant la première détection (2026-12-31)

Lecture seule. **Rien ne se supprime dans ce lot** : une suppression est une
décision de Daoudi.

**Périmètre.** Back : `app/` et `scripts/` (le code qui tourne), `tests/` lu
seulement pour savoir qui appelle quoi. Front : `../depot-front`, lu sans y
écrire. Dépendances : `requirements.txt` (l'image) contre les imports de `app/`
et `scripts/`.

**Chaque détection est rangée dans une seule des trois cases**, par une règle
appliquée par le script, jamais à la main :

1. **fausse** — quelque chose l'appelle que l'outil ne voit pas :
   - *route* : la fonction porte un décorateur FastAPI (`@router.…`, `@app.…`) ;
   - *outil MCP* : décorateur ou enregistrement de l'outil MCP ;
   - *réflexion* : le nom apparaît **entre guillemets** ailleurs dans le code
     (`getattr`, `__all__`, une table de répartition, un nom de colonne) ;
   - *cadre* : un champ de modèle (Pydantic, SQLAlchemy, dataclass) lu par le
     cadre, une méthode spéciale (`__x__`), un argument imposé par une signature ;
   - *test* : le nom n'est utilisé que dans `tests/` (compté à part : un code
     appelé **seulement** par un test est une question, pas un mort) ;
   - *dépendance* (deptry) : le paquet est lancé en ligne de commande, chargé
     par un autre paquet ou par le serveur (`uvicorn`, un pilote de base).
2. **vraie** — le nom n'apparaît **nulle part ailleurs** que sur sa propre
   définition, dans tout le code du dépôt (`app/`, `scripts/`, `tests/`), ni en
   clair ni entre guillemets.
3. **non tranchée** — le nom apparaît ailleurs, mais rien ne prouve que c'est
   le même objet (un nom courant comme `get` ou `data`).

**Ce qui se compte** : par outil, le nombre de détections de chaque case et de
chaque raison. **Critère de lecture** : chaque détection a une case ; une
détection sans case est un défaut du script, pas un résultat.

**Seuil de confiance de `vulture`** : son défaut (60 %), dit tel quel. Les
détections à 100 % (code après un `return`, import inutilisé) se comptent à
part : ce sont les seules que l'outil affirme.
