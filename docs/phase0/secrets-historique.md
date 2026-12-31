# R138 (P2-0) — des clés oubliées dans l'historique git, back et front

Mesure du 2026-12-31, rejouable :

```
.venv/Scripts/python -m scripts.measure_secrets_historique \
    --paquet mesures/detect_secrets_pkg --depot back=. --depot front=../depot-front \
    --sortie docs/phase0/secrets-historique.json
```

Outil : `detect-secrets` 1.5.0 (Yelp, Apache-2.0), installé hors du `.venv`
(`pip install --target mesures/detect_secrets_pkg detect-secrets`). Il lit des
lignes : l'historique complet passe par `git log --all -p -U0`, et chaque ligne
**ajoutée** par un commit est jugée. Environ 20 minutes pour les deux dépôts.

**Aucune valeur n'est écrite**, ni ici ni dans le JSON : fichier, commit court,
détecteur, nom de variable (quand la ligne en porte un), longueur.

## Ce qui a été lu

| dépôt | commits | lignes ajoutées | détections | bruit | candidats |
|---|---|---|---|---|---|
| back | 8 505 | 4 096 974 | 946 483 | 931 502 | 14 981 |
| front | 805 | 1 053 279 | 279 560 | 272 273 | 7 287 |

Le bruit = les empreintes de `package-lock.json` et les détections d'entropie
dont la ligne ne porte aucun nom de clé, de jeton ou de secret.

## Le tri des candidats (sur la valeur de CHAQUE ligne)

| dépôt | factice | court (< 16 signes) | à vérifier |
|---|---|---|---|
| back | 7 211 | 7 464 | **306** |
| front | 3 199 | 3 989 | **99** |

- *factice* : la valeur porte un mot de bouchon (`test`, `fake`, `example`…) ou
  n'a que deux signes distincts.
- *court* : moins de 16 signes. Les clés des services du dépôt en font de 20
  (Finnhub) à 32 (FRED, FMP, TwelveData) ; un « secret » de 3 à 15 signes relevé
  par l'entropie est un mot entre guillemets.

## Ce que les 405 détections « à vérifier » sont

- **401 sont des détections d'entropie Base64 sur des lignes sans aucun nom de
  variable** (`nom: —`), dans du code, des tests, des documents de mesure et des
  fixtures. Aucune n'est affectée à un nom du type `…_API_KEY`. Elles n'ont
  **pas** été relues une à une : ce sont des chaînes de 16 à 45 signes
  (chemins, identifiants, phrases) que l'entropie confond avec une clé.
- **Les quatre autres, relues une par une** :
  - `tests/test_never_a_500.py` (back, commit `e1b6264b8f`), « Secret Keyword » :
    un message d'erreur de test (« edgartools : poser `EDGAR_IDENTITY`… »), pas
    une clé.
  - `docs/sources/impots-brochure-ir-2026-rcm.pdf` (back, `0433d813d3`),
    « Twilio API Key » : du flux binaire d'un PDF.
  - `scripts/fixtures/market_news_2026_10_04.json` (front, `dce4462fec`),
    « JSON Web Token » : le paramètre `accessToken` d'un lien d'article de presse.
    Sa charge porte `articleId`, `source`, `iat`, `exp` ; **`exp` = 2026-10-07,
    donc périmé**. Ce n'est pas une clé du projet.
  - `docs/parallele/veille/S8-bt.md` (back, `d770262787`), hexadécimal de 40
    signes : un identifiant de commit cité dans le texte.

## Verdict de la mesure

**Aucune clé du projet n'est lisible dans l'historique** au sens de ce que
l'outil sait voir : aucune ligne n'affecte une valeur de 16 signes ou plus, non
factice, à un nom de variable de secret. Donc **aucune clé à révoquer, aucun
ticket `arbitrage` ouvert**.

## Limites (à lire avant de s'y fier)

1. `detect-secrets` ne voit que des formes : un secret qui n'a pas la forme d'une
   clé (un mot de passe en prose) lui échappe, et une clé écrite sur plusieurs
   lignes aussi.
2. Les 401 détections d'entropie sans nom n'ont pas été relues une à une.
   Elles se relisent par `docs/phase0/secrets-historique.json` (fichier,
   commits, longueurs), jamais par la valeur.
3. Seul le contenu **ajouté** est lu ; une clé retirée plus tard reste lue (elle
   a été ajoutée un jour), c'est voulu.
4. Les fichiers non suivis par git (`.env`) ne sont pas dans l'historique et
   n'ont pas été lus : ce poste ne lit pas `.env`.
5. Une clé qui aurait été **validée comme encore active** n'a été testée contre
   aucun service : aucun appel externe n'a été fait.
6. Première version du tri (abandonnée) : elle relisait le commit entier de
   chaque candidat et annonçait 1,95 million de « à vérifier » (le même fichier
   rejugé ligne à ligne). Le verdict se prend maintenant à la ligne trouvée.
