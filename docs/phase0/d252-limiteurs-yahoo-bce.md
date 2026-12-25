# D252 (F36, F64) — ce que notre code émet vers la BCE et vers Yahoo

Mesures du 2026-12-25, rejouables **sans toucher ni la BCE ni Yahoo** :

```
PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe \
    -m scripts.measure_d252_limiteurs_yahoo_bce
```

La sortie HTTP est remplacée par un compteur. **On ne mesure pas un fournisseur
en le martelant** — c'est la règle du dépôt pour la SEC, et elle vaut ici même
si aucune sanction n'est documentée.

## 0. Ce que le constat disait, et ce que le dépôt disait

L'audit range F36 et F64 sous « Yahoo et la BCE n'ont aucun limiteur ». C'est
**vrai**, et `app/config.py` l'écrivait déjà :

> « La BCE, elle, n'a pas de limiteur du tout (gratuite, illimitée, sans clé) »

**Ce n'est donc pas un oubli : c'est une décision écrite.** Un constat d'audit
qui contredit une décision oblige à vérifier la décision, pas à la renverser
d'office.

## 1. Qui a un budget, et qui n'en a pas

**Dix-sept** services déclarent un limiteur : `bundesbank`, `cboe`, `cftc`,
`edgar`, `eia`, `finra`, `fomc`, `fred`, `gpr`, `industry_recessions`,
`multpl`, `nyfed`, `portwatch`, `research_signals`, `short_positions_intl`,
`twelvedata`, `worldbank`.

| service | sorties HTTP | `acquire()` |
|---|---:|---:|
| `ecb` | 2 | **0** |
| `yfinance_service` | 0 (yfinance émet lui-même) | **0** |

Deux fournisseurs sur dix-neuf, et ce sont les deux les plus lus.

## 2. « Illimitée » n'a jamais été établi — et le dépôt a tranché l'inverse à côté

Relevé le 2026-12-25 : **la BCE ne publie aucune limite** pour son portail de
données. Gratuite et sans clé sont vérifiables ; **illimitée ne l'est pas**.

« Aucune limite publiée » et « aucune limite » ne sont pas la même phrase, et
**le dépôt le savait déjà** : il a tranché l'INVERSE pour la Bundesbank, sur la
MÊME preuve.

| | Bundesbank | BCE (avant ce lot) |
|---|---|---|
| nature | API SDMX d'une banque centrale, sans clé | **la même** |
| limite documentée | aucune | aucune |
| décision du dépôt | `RateLimiter(2.0, capacity=5)`, « d'où la prudence » | **aucun limiteur** |

Deux sources de même nature, une seule preuve, deux décisions opposées. **C'est
cette incohérence que le lot referme**, et non un risque nouvellement découvert.

Deux clients tiers publics pacent à 1 et à 4 req/s. Cela **encadre** le choix
sans l'autoriser : ce sont des choix d'auteurs, pas une politique de la BCE, et
on ne cite pas un tiers comme une autorité. Le portail est par ailleurs derrière
un pare-feu applicatif qui peut réagir à une rafale — une raison de plus de ne
pas supposer que rien ne borne.

## 3. La rafale que notre code émet vers la BCE, mesurée

| chemin | appels sortants |
|---|---:|
| tableau de bord zone euro | 7 |
| courbe euro, une variante (11 maturités) | 11 |
| **courbe euro, LES DEUX variantes** | **22** |
| taux de référence EUR/USD | 1 |
| une série (`latest`, servie par le cache) | 0 |

Les 7 du tableau de bord recoupent exactement ce que le dépôt documente déjà
dans `CLAUDE.md`, re-dérivé ici depuis le code et non recopié.

**La rafale la plus lourde est 22.** Reprendre la rafale de 5 de la Bundesbank
aurait fait attendre la courbe **(22 − 5) / 2 = 8,5 s**, pour protéger de rien :
la rafale du trafic légitime est bornée par le code lui-même. D'où le choix
`ECB_RATE_BURST = 22` — **aucune page réellement servie n'attend**, et le rôle
du limiteur est de borner la boucle pathologique, pas de ralentir la page.

Le débit, lui, est **repris de la Bundesbank** (2 req/s) : seul précédent du
dépôt pour cette classe de source. **Un seul des deux nombres est mesuré ici, et
on dit lequel.**

## 4. Yahoo : pourquoi le correctif n'est PAS le même, et pourquoi il n'est pas livré

`yfinance_service.py` ne porte **aucune** sortie `httpx` : la bibliothèque
`yfinance` est synchrone et **émet ses requêtes elle-même**, par sa propre
session `curl_cffi`.

**C'est la leçon d'edgartools, rencontrée une seconde fois.** Un `acquire()`
posé avant `asyncio.to_thread` compterait **nos appels**, pas les requêtes HTTP
réellement émises — et un seul appel peut en émettre plusieurs. Le dépôt a déjà
payé ce défaut une fois : `SEC_LIMITER` a dû passer par `_run_metered`, qui
porte le limiteur **dans** le thread, l'appelant synchrone faisant
`acquire_sync()` avant chaque requête.

Le même dispositif est le seul honnête ici. **Mais le poser sans avoir mesuré
combien de requêtes chaque point d'entrée émet donnerait un budget qui porte sur
la mauvaise grandeur** — et un budget faux est pire qu'un budget absent, parce
qu'il se croit tenu.

**Cette mesure-là n'est pas faite, et c'est dit plutôt que deviné.** Elle est le
contenu du lot suivant.

## 5. Ce que ce lot livre, et ce qu'il n'invente pas

| | |
|---|---|
| **livré** | `ECB_LIMITER` sur l'unique point de sortie du client BCE, débit repris d'un précédent nommé, **rafale mesurée**, cinq tests dont un qui prouve que le limiteur mord |
| **pas livré, et dit** | le budget Yahoo — il demande le dispositif d'edgartools et, avant lui, la mesure des requêtes émises par point d'entrée |

**Aucun chiffre de cette page n'a été écrit avant sa mesure**, et le seul que je
n'ai pas mesuré (le débit) est annoncé comme repris, pas comme établi.
