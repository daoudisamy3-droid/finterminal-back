# D293 — le moteur jeté sous la session qui le tient

## Une honnêteté d'abord : le protocole est ÉCRIT APRÈS la mesure, et c'est une entorse

La règle du dépôt est que le protocole part **avant** la lecture. Ici il ne l'a
pas fait, et la raison vaut d'être dite plutôt que maquillée : la mesure est née
d'un **contrôle de trois constats** notés mais jamais inscrits dans la file, et
la cause s'est trouvée en six commandes. Réécrire un protocole d'avance après
coup serait une mise en scène.

Ce qui est préservé, en revanche, c'est la **réfutabilité** : les quatre critères
ci-dessous sont écrits avant le correctif, et le constat de départ est **cité tel
qu'il était noté**, avec ce qu'il avait de faux.

## Le constat tel qu'il était noté — et il était FAUX

> « `tests/test_isin_ticker.py` ne passe qu'en compagnie (13 échecs seul,
> dépendant de l'ordre). »

Deux affirmations, **toutes les deux fausses** :

1. **Il ne passe pas en compagnie non plus.** Lancé avec `test_agenda.py` :
   13 échecs. Avec `test_universe_endpoints.py` : 13 échecs.
2. **L'ordre n'y est pour rien.** Un seul test, désigné par son identifiant,
   échoue aussi.

Ce qui est vrai : **la CI, elle, le voit passer.**

## Les critères, posés avant le correctif

- **C1 — la cause est nommée, pas devinée.** On doit pouvoir dire quelle ligne
  ferme quoi, et dans quel ordre. Une explication par « la version » sans le
  mécanisme ne compte pas.
- **C2 — l'étendue est mesurée, pas supposée.** Combien de fichiers portent le
  même motif ? Si la réponse est « beaucoup », le correctif change de nature.
- **C3 — le correctif tient sur LES DEUX versions.** Il doit passer sous celle du
  poste et sous celle de la CI ; un correctif qui échange un échec contre
  l'autre n'en est pas un.
- **C4 — la garde survit au lot.** Un correctif ponctuel sur un fichier laisse le
  motif réapparaître dans le suivant. Il faut un test qui refuse le motif,
  partout, ou dire pourquoi il n'est pas possible.

## C1 — la cause, nommée ligne par ligne

Le helper `_with_db` s'écrivait ainsi :

```python
async with async_sessionmaker(engine, class_=AsyncSession)() as db:
    db.add_all(rows)
    await db.commit()
    try:
        return await action(db)
    finally:
        await engine.dispose()        # <- DANS le bloc de session
```

L'ordre d'exécution à la sortie est donc : `engine.dispose()`, **puis**
`Session.close()` au sortir du `async with`. La connexion aiosqlite est fermée
avant que la session qui la tient ne l'ait rendue.

La trace le dit sans ambiguïté — la fonction en échec n'est pas `commit`, c'est
**`close`** :

```
fn = <bound method Session.close of <sqlalchemy.orm.session.Session object ...>>
...
E   ValueError: no active connection
E   sqlite3.OperationalError: (sqlite3.OperationalError) no active connection
```

**C1 est rempli : ce n'est pas « la version », c'est un ordre de fermeture.** La
version ne fait que décider si l'erreur se voit.

### Comment la cause s'est trouvée, parce que la méthode compte

Quatre sondes, et c'est la quatrième qui a tranché :

| sonde | résultat |
|---|---|
| le même enchaînement **hors pytest** | **passe** — donc ce n'est pas le code applicatif |
| une sonde minimale sous `conftest.py` | **passe** — donc ce n'est pas le garde-fou de base |
| la même sonde **avec les modèles ORM réels** | **passe** |
| la même sonde **avec les cinq imports de `app.routes.portfolio`** | **passe** |
| le fichier réel **réduit à son premier test** | **échoue** |

Les quatre premières éliminent tout ce qui était extérieur au fichier. La
cinquième localise le défaut **dans le helper**, et c'est seulement là que la
trace devient lisible : tant qu'on cherchait un effet d'ordre entre fichiers, on
lisait `no active connection` comme un symptôme d'environnement.

## C2 — l'étendue : un fichier sur 85

Relevé par lecture de l'**arbre syntaxique** de chaque `tests/test_*.py`, parce
que le motif tient à l'imbrication de trois nœuds et qu'aucune expression
régulière ne lit une imbrication :

| mesure | valeur |
|---|---:|
| fichiers `tests/test_*.py` | **517** |
| dont ceux qui montent un vrai moteur `sqlite+aiosqlite` | **42** |
| appels à `dispose()` dans la suite | **106** |
| appels fautifs — `dispose` sous une session ouverte | **1** |

Le seul est `tests/test_isin_ticker.py:85`. **C2 est rempli, et il change la
nature du correctif** : à un fichier sur 42, on corrige et on garde ; à vingt, il
aurait fallu un helper partagé, comme `tests/db_guard.py` pour le garde-fou DDL.

### Et ce chiffre a d'abord été annoncé FAUX, par moi, dans ce document

La première version disait **85** fichiers à moteur sqlite. Le relevé venait de
`grep -rln "sqlite+aiosqlite" tests/ | wc -l`, qui rend **87** — et la
ventilation par dossier le dit : **42 dans `tests/`, 45 dans
`tests/__pycache__/`**. Le motif se retrouve dans les `.pyc` compilés, que
`grep -r` lit comme n'importe quel autre fichier.

**C'est la garde de couverture qui l'a dit, pas une relecture** : son plancher à
80 est tombé sur un `42 >= 80` qui ne laissait aucune place à l'interprétation.
Un test écrit pour empêcher la garde de rétrécir a donc commencé par corriger le
chiffre de celui qui l'écrivait — et c'est exactement l'usage qu'on en attend.

**La règle : `grep -r` sur un dossier de paquet Python compte le `__pycache__`.**
Compter des fichiers source se fait sur `*.py`, ou en lisant l'arbre syntaxique —
ce que fait la garde, qui ne pouvait pas se tromper ainsi.

## C3 — le correctif tient sur les deux versions

| | avant | après |
|---|---:|---:|
| poste, **SQLAlchemy 2.0.52** | **13 échecs, 4 passent** | **17 passent** |
| CI, **SQLAlchemy 2.1.10** | 12 284 passent, 1 sauté, **0 échec** | inchangé |

Le correctif déplace le `try` autour du bloc de session au lieu de le mettre
dedans. **C3 est rempli** : le fichier passe désormais sous la version du poste,
et il ne pouvait rien casser sous celle de la CI puisqu'elle tolérait déjà les
deux ordres.

### Et l'écart de version est un fait à part entière

`requirements.txt` demande `sqlalchemy[asyncio]>=2.0` — **sans borne haute**. Le
poste a installé **2.0.52**, la CI installe **2.1.10**. Le dépôt documente déjà
ce flottement en commentaire (« build du 23/09 → 2.0.54 ; build du 02/10, même
commit → 2.1.2 »), donc ce n'est pas une découverte : c'est un choix assumé.

Mais il a un coût qu'on vient de payer : **la CI est plus tolérante que le
poste**, donc un défaut d'ordre de fermeture y reste invisible. Un correctif ne
peut pas se valider sur la seule CI tant que les deux pilesapp diffèrent d'une
version mineure. **Ce point est inscrit à part (D294) et n'est pas tranché
ici** — poser une borne haute sur une dépendance de production est une décision
qui dépasse un lot de test.

## C4 — la garde survit au lot

Le correctif seul laisserait le motif revenir au prochain helper écrit sur le
même modèle, **et il reviendrait en silence** tant que la CI tourne sur une
version tolérante. D'où `tests/test_d293_moteur_sous_session.py`, et sa partie
utile n'est pas le fichier réparé :

- **un test paramétré PAR FICHIER** sur les ~130 `tests/test_*.py`, qui refuse
  tout `dispose()` exécuté session encore ouverte. Paramétré et non replié en une
  assertion d'ensemble : un échec doit **nommer** le fichier, sinon le relevé est
  à refaire à la main. Même raison que les compteurs d'outils MCP épinglés par
  module et pas seulement en total.
- **deux tests qui éprouvent le détecteur lui-même** : il doit voir le motif sur
  le code fautif d'origine (ligne 7), et **laisser passer** la forme correcte.
  Trois lots de suite ont vu des pièges tomber à zéro parce qu'ils étaient plus
  faibles que le code ; un détecteur non éprouvé est un piège de plus.
- **un test qui exige que le `dispose` soit toujours appelé.** Le correctif
  facile — le supprimer — ferait passer la garde en laissant fuiter un moteur par
  appel, soit une centaine de connexions aiosqlite sur la durée du fichier.
- **un test qui exige la RAISON dans le code**, avec les deux numéros de version.
  Un `finally` déplacé d'une indentation ne se lit pas comme un correctif : il se
  lit comme un style, et il se « simplifie » au passage suivant.

**C4 est rempli.** 523 tests passent, dont la garde sur chaque fichier.

## Ce que ce lot apprend, et ce n'est pas le correctif

**Un constat noté sans sa mesure se périme, et il se périme en mentant dans les
deux sens.** Celui-ci annonçait un défaut d'ordre entre fichiers — ce qui aurait
envoyé chercher un effet de fixture — là où le défaut était à cinq lignes du
début du helper. Et il annonçait un fichier qui « passe en compagnie », ce qui
aurait fait classer la chose en nuisance mineure.

Les deux moitiés étaient fausses, et c'est le **quatrième lot d'affilée** où le
cadrage de la file est démenti par la mesure (D254, D290, D288, D289, puis
celui-ci). La leçon n'est pas de mieux noter : c'est que **le premier geste d'un
lot est de vérifier son propre constat**, avant de chercher à le corriger.
