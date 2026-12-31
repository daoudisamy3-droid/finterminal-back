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
