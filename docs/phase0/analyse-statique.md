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
