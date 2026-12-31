# R141 (P2-1) — l'analyse statique et les dépendances

## Critères, écrits avant la première détection (2026-12-31)

Lecture seule. **Rien ne se corrige dans ce lot** : une faille atteignable se
signale à Daoudi par un ticket `arbitrage`. Aucun scan d'une URL de production,
aucun test d'intrusion.

**Périmètre.**

- *Dépendances du back* : les paquets du `.venv` du dépôt, chacun rangé
  **dans l'image** (déclaré par `requirements.txt` ou tiré par un paquet
  déclaré, d'après les métadonnées du `.venv`) ou **hors image** (développement,
  outils). Une version du `.venv` qui diffère de l'épingle de `requirements.txt`
  se dit à côté de la faille. Outil : `pip-audit`, interrogé sur ses deux bases
  (PyPI et OSV) ; une faille vue par une seule base se compte à part.
- *Dépendances du front* : `npm audit` sur `../depot-front` (lu sans y
  écrire), chaque faille rangée **livrée au navigateur** (dépendance de
  `dependencies`) ou **outil de construction** (`devDependencies`, jamais dans
  le paquet servi). Seconde lecture : la base OSV interrogée sur le même
  `package-lock.json` (c'est ce que fait `osv-scanner`).
- *Code du back* : `app/` et `scripts/` par `bandit` et `semgrep` (règles
  publiques Python, aucune règle maison). `tests/` hors périmètre.

**Ce qui se compte, par outil** : le nombre de détections par sévérité et par
règle. Les faux positifs se comptent, ils ne se taisent pas.

**Rangement d'une faille de dépendance**, par une règle appliquée par le
script :

1. **hors image** — le paquet n'est pas dans l'image (back) ou n'est qu'un
   outil de construction (front) : comptée, jamais servie.
2. **dans l'image, non atteinte** — l'avis nomme une fonction ou un module que
   le code servi (`app/`) n'appelle pas.
3. **dans l'image, atteignable** — le code servi appelle ce que l'avis nomme,
   ou l'avis ne nomme rien de plus précis que le paquet et `app/` l'importe
   directement.
4. **non tranchée** — dans l'image, l'avis ne nomme rien de précis, et le
   paquet n'arrive que par un autre.

**Rangement d'une détection de code** (bandit, semgrep) : les détections de
sévérité **haute** se relisent une à une et se rangent en *vraie* (un appelant
peut la déclencher) ou *fausse* (avec la raison écrite) ; les sévérités moyenne
et basse se comptent par règle, sans relecture une à une (limite dite).

**Critère de fin** (celui du lot P2) : **zéro faille critique ouverte dans ce
qui est servi** (image du back, paquet du navigateur). Sinon, chaque faille
nommée avec son paquet, sa version installée, sa version corrigée et sa case.
Une faille rangée *atteignable* ouvre **un** ticket `arbitrage` ; elle ne se
corrige pas ici.

## La mesure (2026-12-31, back `74f068f8`, front `96285b9`)

Rejouable : les commandes sont en tête de `scripts/measure_analyse_statique.py`
(outils installés dans `mesures/r141_pkg`, jamais dans le `.venv`), le détail
ligne par ligne dans `docs/phase0/analyse-statique.json`. **Chaque détection a
une case : 0 sans case**, sur 52 avis du back, 45 du front et 13 détections
hautes du code.

### Le critère de fin, à la lettre : non rempli

**Deux failles critiques sont présentes dans ce qui est servi**, aucune n'est
atteinte :

- `orjson` 3.13.0 (tiré par edgartools), GHSA-x24x-6cph-g679 : débordement dans
  `orjson.dumps`. Personne ne l'appelle dans l'image : edgartools et curl_cffi
  n'emploient que `loads`, et FastAPI ne l'importe que pour `ORJSONResponse`,
  jamais employée. **Aucun correctif publié** : elle reste ouverte tant que
  l'auteur n'en sort pas.
- `vite` 5.4.21, GHSA-p4f5-76q4-ffq7 : exécution de code par le **serveur de
  développement** exposé au réseau. Voir plus bas : Vite sert la production,
  mais par `vite preview`, que l'avis ne vise pas.

### Back : 52 avis sur 7 paquets, tous dans l'image

`pip-audit` 2.10.1 sur le `.venv`, bases PyPI et OSV : **les mêmes 68 lignes**,
52 failles une fois les doubles identifiants (PYSEC et CVE) fusionnés.

| paquet | version | avis | sévérités | case |
|---|---|---:|---|---|
| filelock (par edgartools) | 4.2.10 | 30 | 25 basses, 5 moyennes | non atteinte : `app/` ne l'importe pas, chaque avis exige un second compte sur la machine |
| mcp | 1.12.4 | 8 | 4 hautes, 4 moyennes | non atteinte : serveur sans état (`stateless_http=True`), protégé sur `Host` (D254), sans WebSocket ni client |
| starlette (par FastAPI) | 0.46.2 | 7 | 3 hautes, 3 moyennes, 1 basse | **2 atteignables** (moyennes), 5 non atteintes |
| orjson (par edgartools) | 3.13.0 | 4 | 1 critique, 2 hautes, 1 moyenne | non atteinte (ci-dessus), aucun correctif |
| curl_cffi | 0.7.4 | 1 | haute | non atteinte : l'avis vise une URL fournie par un tiers, `app/` n'appelle que ses propres sources |
| pypdf | 7.1.0 | 1 | haute | **atteignable** : le PDF de l'ONU du cron des exclusions |
| python-dotenv | 1.0.1 | 1 | moyenne | non atteinte : `set_key` jamais appelé |

**Les trois atteignables** (ticket `arbitrage` **#1551**) :

1. **GHSA-86qp-5c8j-p5mr (Starlette)** — `request.url.path` se reconstruit
   depuis l'en-tête `Host`, et les deux gardes du dépôt (`middleware.py`,
   `owner_access.py`) décident dessus. **Rejoué hors réseau, clé factice**
   (`garde_host()` du script) : la même route protégée rend **401** avec
   `Host: api.example` et **200** avec `Host: api.example/health?`. Gain
   aujourd'hui faible (la clé est publique, D244 ne fait que journaliser), mais
   la trace D244 est contournée aussi. Ce que le relais de Railway fait d'un tel
   en-tête **n'est pas mesuré** : aucun essai sur la production.
2. **GHSA-2c2j-9gv5-cj73 (Starlette)** — l'import de transactions
   (`UploadFile`, `routes/portfolio.py`) : un gros fichier bloque la boucle.
3. **GHSA-vxwm-8m4v-3m2w (pypdf)** — un PDF piégé gonfle la mémoire du cron
   des exclusions, qui ne lit que le rapport de l'ONU.

### Front : 45 avis sur 15 paquets, 0 atteint

`npm audit` (npm 11.17.0) et la base OSV interrogée sur les 713 paquets du
`package-lock.json` désignent **les mêmes 15 paquets**.

| rôle | paquets | avis | case |
|---|---|---:|---|
| livré au navigateur | axios 1.19.0, follow-redirects 1.16.0 | 17 | non atteinte |
| serveur du front en production | vite 5.4.21 | 9 | non atteinte |
| outil de construction ou de test | vitest, tinypool, cross-spawn, playwright… (12) | 19 | hors image |

- **axios** : au navigateur il passe par `XMLHttpRequest` ; les 14 avis visent
  l'adaptateur Node, HTTP/2 ou `fetch` (aucun `adapter` dans `src/`), un
  `baseURL` réduit à « / » (`src/lib/api.js` porte l'adresse complète), ou un
  prototype déjà pollué.
- **follow-redirects** n'entre pas dans le paquet du navigateur : axios y
  remplace son adaptateur Node par un module vide (champ `browser`).
- Les 3 avis critiques hors production (`tinypool` ×2, par `vitest` ;
  `cross-spawn`) ne tournent que pendant les tests et la construction.

### Code : bandit et semgrep

- **bandit** 1.9.4 : 294 détections (2 hautes, 140 moyennes, 152 basses). Les 2
  hautes sont des SHA-1 d'empreinte de dédoublonnage dans deux scripts de
  mesure : **fausses**. Moyennes et basses comptées par règle dans le JSON, non
  relues une à une ; à noter, dans `app/` : 10 SQL composés (constantes et
  chemins du serveur), 5 lectures XML de la SEC et de la Fed.
- **semgrep** 1.190.0, règles publiques `p/python`, métriques coupées : 13
  détections, dont 11 « ERROR » (SQL brut) relues une à une : **toutes
  fausses**, du SQL composé de constantes du dépôt. 9 erreurs de l'outil
  (8 dépassements de temps d'une règle sur 5 fichiers, 1 fichier temporaire
  refusé) : ces couples règle-fichier ne sont pas lus.

## Ce que la vérification a trouvé (sans erreur levée)

**Le critère se trompait sur Vite.** Il rangeait les `devDependencies` en
« outil de construction, jamais dans le paquet servi ». Or `npm start`, que
Railway lance par défaut (le dépôt du front n'a aucun fichier de déploiement),
est `vite preview --host 0.0.0.0` : **Vite est le serveur du front en ligne.** Ses 9 avis ont donc été relus comme ceux d'un serveur :
aucun ne cite `preview`, tous visent le serveur de développement. Le script
range désormais Vite par la commande `start`, et un avis qui citerait
`preview` reste sans case (sortie 1) jusqu'à relecture.
`tests/test_analyse_statique.py` épingle les deux.

À savoir pour le poste : `vite.config.js` ouvre aussi le serveur de
**développement** au réseau local (`server.host: true`). Pendant un
`npm run dev`, la critique GHSA-p4f5 vaut pour toute machine du même réseau.
Le test de fumée du pilote lance `vite preview`, pas ce serveur.

## La grille P0 des outils

Gitingest est refusé au pilote (doctrine) : outils lancés, pas repris ; la
fiche d'identité `gh api` suffit. Lu le 2026-12-31.

| outil | licence | dernier commit | archivé |
|---|---|---|---|
| `pypa/pip-audit` | Apache-2.0 | 2026-12-30 | non |
| `PyCQA/bandit` | Apache-2.0 | 2026-12-13 | non |
| `semgrep/semgrep` | LGPL-2.1 | 2026-12-17 | non |
| `google/osv-scanner` | Apache-2.0 | 2026-12-30 | non |
| `npm/cli` (`npm audit`) | non déclarée | 2026-12-17 | non |

Rien n'entre dans l'image : tout vit dans `mesures/r141_pkg`. `osv-scanner` est
un exécutable Go : sa base (OSV) est interrogée directement par son API
publique, ce que l'outil fait lui-même. Semgrep n'envoie rien
(`--metrics=off`) ; ses règles publiques sont téléchargées depuis son registre.

## Ce que cette mesure ne fait pas

- **Rien n'est corrigé** : les trois atteignables attendent la réponse à #1551.
- Le back est lu dans le `.venv` du poste, pas dans l'image de Railway : les
  paquets non épinglés (`pypdf>=6.0`, les transitifs) peuvent y être plus
  récents. Trivy sur l'image demande Docker et l'image elle-même : non fait.
- « non atteinte » repose sur la lecture de chaque avis et la ligne du dépôt
  citée dans le script ; un appel construit dynamiquement lui échappe.
- Aucun scan d'API (OWASP ZAP, dernier candidat du lot P2) ni test
  d'intrusion : ni sur la production, ni ailleurs.
