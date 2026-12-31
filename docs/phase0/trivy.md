# R145 (P2-2) — Trivy sur ce que le back installe

## Critères, écrits avant la première détection (2026-12-31)

Lecture seule. **Rien ne se corrige dans ce lot** ; aucun scan de la
production, aucun service lancé.

**Ce qu'est « l'image » ici.** Le dépôt n'a ni `Dockerfile`, ni `railway.json`,
ni `nixpacks.toml` : Railway construit l'image lui-même depuis le `Procfile`,
`.python-version` (3.13) et `requirements.txt`. Le pilote n'a pas Docker et
l'image de production ne se lit pas sans Railway. On scanne donc ce que **cette
construction installe**, reconstitué sans rien lancer :

- **A — la résolution du jour pour Linux** : `requirements.txt` résolu par `uv
  pip compile` pour `x86_64-manylinux_2_28`, CPython 3.13 (ce qu'un déploiement
  neuf installerait aujourd'hui ; les paquets non épinglés y prennent leur
  dernière version permise). Trivy `fs` sur ce fichier.
- **B — le `.venv` du poste**, celui que R141 a lu : Trivy `rootfs` sur
  `site-packages`. C'est la seconde lecture de R141, par un autre outil et une
  autre base (trivy-db).
- **C — la configuration** : Trivy `config` sur le dépôt (fichiers de
  déploiement, workflows). Aucune détection attendue faute de `Dockerfile` ;
  le compte se dit quand même.

**Hors périmètre, dit et non mesuré** : les paquets du système de l'image de
base de Railway (Debian/Ubuntu, `libssl`…) — invisibles sans l'image ; les
secrets (R138 a lu tout l'historique) ; le front.

**Rangement de chaque détection de A et B**, par le script :

1. **déjà vue** — même paquet, et l'identifiant de Trivy (CVE ou GHSA, alias
   compris) est un avis de R141 (`docs/phase0/analyse-statique.json`) : elle
   reprend la case de R141, sans relecture.
2. **neuve** — absente de R141 : relue une à une, rangée *non atteinte*,
   *atteignable* ou *non tranchée* selon la règle de R141 (ce que l'avis nomme,
   et si `app/` l'appelle), raison écrite dans le script.
3. **fausse** — Trivy nomme un paquet ou une version qui n'est pas dans le
   fichier lu.

Dans l'autre sens, **chaque avis de R141 que Trivy ne voit pas** se compte
(par paquet), sans conclure qu'il est réglé.

**Écart de versions** : chaque paquet dont la version diffère entre A et B se
liste. Une faille présente dans A et absente de B (ou l'inverse) se dit : c'est
la différence entre le poste et la production.

**Critère de fin** (celui du lot P2) : zéro faille **critique** dans A. Sinon
chacune nommée avec son paquet, sa version et sa version corrigée. Une faille
**neuve** rangée *atteignable* ouvre **un** ticket `arbitrage` ; une faille
déjà portée par `#1551` ne se re-signale pas. Chaque détection a une case :
une détection sans case est un défaut du script (sortie 1).

## La mesure (2026-12-31, back `ea6d24fe`)

Trivy 0.77.0 (base trivy-db du jour), rejouable par les commandes en tête de
`scripts/measure_trivy.py` ; le détail ligne par ligne dans
`docs/phase0/trivy.json`, la résolution gelée dans
`docs/phase0/trivy-resolution-linux.txt` (92 paquets). **0 détection sans
case, 0 fausse, 0 neuve atteignable : aucun ticket ouvert.**

| lecture | détections | déjà vues (R141) | neuves | critiques |
|---|---:|---:|---:|---:|
| A — construction neuve pour Linux | 21 | 21 | 0 | 1 (orjson) |
| B — `.venv` du poste | 61 | 52 | 9 | 2 (orjson, certifi de pip) |
| C — configuration du dépôt | 0 | — | — | — |

- **Trivy retrouve les 52 avis de R141, aucun de manqué**, par une autre base
  (trivy-db, identifiants CVE rapprochés par leur GHSA).
- **Les 9 neuves de B sont toutes la copie interne de pip** (`pip/_vendor/vendor.txt`
  de pip 26.2.1) : certifi 2026.6.17 (critique : confiance retirée à une
  autorité de certification), urllib3 2.7.0 ×3, msgpack 1.1.2 ×2,
  setuptools 70.3.0 ×3. Les paquets du back ont leur propre certifi
  (2026.10.23) et urllib3 (2.8.0), hors de ces avis ; `app/` n'importe jamais
  `pip`. Non atteintes.
- **Critère de fin, à la lettre : non rempli**, comme en R141 : la seule
  critique de A est `orjson` 3.13.0 (GHSA-x24x, `dumps` jamais appelé, aucun
  correctif publié).

### Ce que la construction neuve change par rapport au poste

**26 paquets** ont une version différente entre A et B (non épinglés dans
`requirements.txt`, ou absents du poste : `uvloop`, Linux seul). Deux comptent :

- **pypdf 7.4.2 au lieu de 7.1.0** : la faille GHSA-vxwm (cron des exclusions),
  l'une des trois de `#1551`, **n'existe pas dans une construction neuve**.
- **filelock 4.7.0 au lieu de 4.2.10** : ses 30 avis disparaissent aussi.

Restent dans A les deux atteignables de Starlette (GHSA-86qp, la porte `Host`,
et GHSA-2c2j), déjà portées par `#1551`.

## Ce que cette mesure ne fait pas

- **L'image de Railway n'est pas lue** : pas de Docker sur le pilote, pas
  d'accès à Railway. A est ce qu'une construction neuve installerait le
  2026-12-31 ; si Railway réutilise un cache de construction, la production
  peut garder pypdf 7.1.0. **Non mesuré.**
- Les paquets du système de l'image de base (Debian/Ubuntu) : invisibles sans
  l'image.
- Rien n'est corrigé ; aucune ligne ajoutée à `#1551`, qui porte déjà les deux
  failles restantes.

## La grille P0 des outils (lue le 2026-12-31)

| outil | licence | dernier commit | archivé |
|---|---|---|---|
| `aquasecurity/trivy` | Apache-2.0 | 2026-12-30 | non |
| `astral-sh/uv` | Apache-2.0 (déclarée ; MIT aussi dans le dépôt) | 2026-12-24 | non |

Trivy : l'archive Windows publiée, empreinte SHA-256 vérifiée contre la liste
de la version (`mesures/r145_telecharge.py`), rien dans le `.venv`. uv par
`pip install --target mesures/r145_uv`. Trivy télécharge sa base (150 Mo) de
son registre ; il n'envoie rien du dépôt.
