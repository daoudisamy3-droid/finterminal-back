# R124 (P9-2) — marimo, une première maquette : le carnet du livre fictif

Mesuré le 2026-12-28 sur le pilote local, branche `agent/r124-marimo-maquette`.
Décision d'origine : `docs/parallele/veille/P9-DECISION.md` (R99, marimo 18/20).
Lecture tranchée par Daoudi le 2026-12-27 : « suite Office » = les documents que
les agents écrivent.

## Ce qui est livré

- `requirements-research.txt` : `marimo==0.26.0`, seul, hors de `requirements.txt`.
- `recherche/note_livre.py` : la note en Markdown, **bibliothèque standard
  seulement**, testée par la suite du back sans marimo.
- `recherche/carnet_livre_fictif.py` : le carnet marimo. Il lit
  `GET /api/v1/fund/book` (ou un gel de sa réponse) et rend une note datée et
  sourcée ; `marimo edit` pour travailler, `python <carnet> -- …` pour rejouer.
- `docs/phase0/r124-fund-book-2026-12-28.json` : la réponse de l'outil MCP
  `fund_book`, relevée le 2026-12-28 vers 20:16 UTC, recopiée telle quelle.

## Les trois conditions de P9-DECISION, et ce qui les tient

| condition | ce qui la tient |
| --- | --- |
| 1. marimo à part, jamais dans l'image servie | `requirements-research.txt` ; le dépôt n'a pas de `Dockerfile` (un `Procfile` seul) : Railway construit par Nixpacks, qui installe `requirements.txt`. `tests/test_recherche_note_livre.py` refuse `marimo` dans `requirements.txt` et `requirements-dev.txt`, et refuse tout `import recherche` dans `app/`. |
| 2. épinglé à 0.26.0, dry-run à chaque montée | le même test exige la ligne exacte `marimo==0.26.0`. Dry-run refait ce jour (ci-dessous). |
| 3. un carnet ne devient pas une source de vérité | la seule requête est un `GET` (le test refuse `POST`/`PUT`/`PATCH`/`DELETE` dans les deux fichiers) ; la note est un brouillon local, rien n'entre au registre. |

## Mesure 1 — la résolution, remesurée après la montée de starlette (D245)

R99 avait résolu sous `starlette 0.38.6`. D245 a depuis monté `fastapi` à
0.115.14, donc `starlette` à **0.46.2**. Le dry-run de R99 ne valait plus que
pour l'ancienne pile : il est refait.

`.venv/Scripts/python -m pip install --dry-run marimo==0.26.0` (le `.venv` du back) :

> `Would install Markdown-3.11.5 docutils-0.23.2 itsdangerous-2.2.0 jedi-0.20.2 marimo-0.26.0
> msgspec-0.23.0 narwhals-2.31.0 parso-0.8.8 psutil-7.2.2 pymdown-extensions-11.0.2 pyzmq-27.3.0
> tomlkit-0.15.3`

**12 paquets, zéro épingle déplacée** : `starlette 0.46.2`, `uvicorn 0.32.0`,
`fastapi 0.115.14`, `pydantic 2.9.2` inchangés (relus par `pip show` après coup).

**Ce que l'isolement évite, mesuré aussi** : installé SEUL dans un dossier à part
(`pip install --target mesures/marimo-lib marimo==0.26.0`, sans les épingles du
back), le résolveur prend **`starlette 1.11.2`**, que `fastapi 0.115.14` refuse
(`<0.47.0`). Dans le venv de recherche c'est sans effet ; dans celui du back, c'est
l'application qui ne démarrerait plus. La condition 1 n'est donc pas de la prudence.

## Mesure 2 — le carnet tourne, et il refuse de mentir sur une panne

Exécuté avec marimo **0.26.0** (dossier à part, `mesures/lancer_carnet.py`, non
versionné : le pilote refuse un `pip install` dans un venv neuf et un préfixe
`PYTHONPATH=`).

- **Sur le gel** : la note sort (reproduite ci-dessous). Le livre est vide —
  0 ligne, totaux à `null` — et la note le dit : `| 0 | 0 | 0 | — | — | — |`,
  jamais `0,00`.
- **En direct sans clé** sur la production : `HTTP Error 401: Unauthorized` lève,
  et **aucune note n'est écrite**. Un carnet qui rendrait « aucune ligne » sur un
  refus d'accès se lirait comme un livre vide.
- **Défaut trouvé en relisant la sortie, corrigé avant la PR** : la première
  version écrivait « Lu le <heure du lancement> » sur un gel, donc un relevé
  ancien se serait lu comme une lecture du jour. La note dit maintenant
  « Rédigée le », et un gel exige `--fige-le <date du relevé>`.

## La note rendue sur le gel

```markdown
# Note — le livre fictif du fonds, au 28/12/2026

Rédigée le 28/12/2026 à 20:2x UTC · source : `GET /api/v1/fund/book` (outil MCP `fund_book`), champ `source` servi : `fund_book` · provenance : gel `docs/phase0/r124-fund-book-2026-12-28.json`, réponse relevée le 28/12/2026 20:16 UTC

> Livre **fictif** : aucun ordre n'a jamais été passé. Ces lignes ne s'additionnent pas au portefeuille réel, et cette note ne recommande rien.

## Totaux

| lignes | ouvertes | non valorisées | valeur (€) | coût (€) | résultat (€) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 0 | 0 | — | — | — |

## Lignes

Le livre ne porte **aucune ligne** : aucune proposition d'entrée n'y a été enregistrée à cette date.
```

## Ce que cette maquette ne fait pas

- **Rien n'est visible dans l'application** : c'est un carnet de l'équipe, pas
  une page du terminal.
- **L'interface `marimo edit` n'a pas été ouverte** : seul le mode script a été
  exécuté. Le comportement réactif (cellules qui se recalculent) n'est pas vérifié.
- **Un livre peuplé n'a été rendu que par les tests** (lignes construites par
  `build_book_payload`, le constructeur de la route) : le livre réel est vide ce
  jour, comme depuis sa création.
- **Pas de registre des notes** : la pièce 1 de P9-DECISION (« ce qu'il faut
  écrire nous-mêmes ») reste à faire, la note n'est pas citable.
