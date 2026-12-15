# Trésor américain — Fiscal Data — RETENU

Mesuré le 2026-12-15.

## Ce qui a été appelé

| URL | code HTTP | octets reçus | content-type | commande exacte |
|---|---|---|---|---|
| `https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/debt_to_penny?sort=-record_date&page[size]=3` | **erreur curl 3** | 0 | — | `curl -sS ... 'URL avec crochets'` → `bad range in URL position 119`. **Les crochets de `page[size]` doivent être encodés ou `curl -g` utilisé.** |
| `.../debt_to_penny?sort=-record_date&page%5Bsize%5D=3` | 200 | 2 481 | `application/json` | `curl -g -sS -m 60 -o treasury_debt.json -w 'code=%{http_code} octets=%{size_download} type=%{content_type}\n' '<URL>'` |
| `.../debt_to_penny?sort=record_date&page%5Bsize%5D=2` | 200 | 2 084 | `application/json` | idem |
| `https://fiscaldata.treasury.gov/api-documentation/` | 200 | 555 581 | `text/html` | `curl -sSL -o fd_about.html -w '...'` |

Aucune clé, aucun en-tête d'authentification, aucune page de vérification.

## Ce que le fichier contient vraiment

**Série — dette publique totale des États-Unis au jour le jour (`debt_to_penny`)** :
- **Dernière observation lue dans le fichier : `record_date = 2026-12-11`**, `tot_pub_debt_out_amt = 40 808 018 192 972,59`, `debt_held_public_amt = 33 041 154 390 218,56`, `intragov_hold_amt = 7 766 863 802 754,03`.
- **Première observation lue dans le fichier : `record_date = 1993-04-01`**, `tot_pub_debt_out_amt = 4 225 873 987 843,44` ; `debt_held_public_amt` et `intragov_hold_amt` y valent la **chaîne `"null"`** (pas `null` JSON — piège de typage : les montants sont des chaînes, et les manquants aussi).
- Unité : dollars américains, au cent près.
- **Fraîcheur mesurée : 4 jours** (2026-12-11 contre 2026-12-15).
- Champs de calendrier fournis d'office : `record_fiscal_year`, `record_fiscal_quarter`, `record_calendar_year/quarter/month/day` — l'exercice budgétaire américain est déjà calculé (2026-12-11 → exercice 2027, T1).

Le « quotidien et mensuel » annoncé par l'artefact est **confirmé pour le quotidien** sur ce point d'accès.

## Conditions d'usage

Lues sur `https://fiscaldata.treasury.gov/api-documentation/`, section « License and Authorization » :

> « The U.S. Department of the Treasury, Bureau of the Fiscal Service is committed to providing open data as part of its mission… **The data is offered free, without restriction, and available to copy, adapt, redistribute, or otherwise use for non-commercial or commercial purposes.** »

**Condition à servir avec la donnée : aucune.** C'est la seule source du panel qui n'impose rien — ni attribution, ni partage à l'identique, ni demande écrite. (La bonne pratique reste de citer la source ; ce n'est pas une obligation publiée.)

## Les trois portes

- **Porte A — Accès : OUVERTE.** Aucune clé, aucune carte, aucun téléphone, aucune détection de robot.
- **Porte B — Utilité : OUVERTE.** La case « dette publique américaine au jour le jour » de P25, avec 33 ans de profondeur mesurée et 4 jours de latence.
- **Porte C — Licence : OUVERTE sans condition.** « free, without restriction… for non-commercial or **commercial** purposes ».

## La note sur 20

| critère | note | justification mesurée |
|---|---|---|
| Utilité /5 | 3 | La case est précise et bien remplie (1993-04-01 → 2026-12-11), mais **un seul pays** : marginale pour un atlas mondial |
| Licence /3 | 3 | Sans restriction, usage commercial explicitement autorisé |
| Poids des dépendances /3 | 3 | JSON sur HTTP nu, sans clé ; attention aux crochets d'URL (`curl -g` ou encodage) |
| Maintenance /2 | 2 | 4 jours de latence mesurés |
| Tests et CI /2 | 1 | Pas de client officiel Python ; documentation d'API très complète avec exemples `requests` + `pandas` |
| Provenance /2 | 2 | Bureau of the Fiscal Service, source primaire |
| Doublon /2 | 1 | Le terminal sert déjà la Macro américaine via FRED ; un recoupement sur la dette fédérale est probable mais **non mesuré** — note prudente, pas mesurée |
| Coût réseau /1 | 1 | 2,5 Ko pour 3 jours ; pagination native |
| **Total** | **16/20** | |

## Décision

**RETENU** (16/20, utilité 3/5 — au seuil exact de 3 en utilité). C'est la source la plus propre du panel côté conditions. À réserver à la fiche pays « États-Unis » de P25, pas à l'atlas : un seul pays. Deux pièges à coder : les crochets dans l'URL et les montants servis en chaînes de caractères, manquants compris (`"null"`).

## Ce que cette fiche ne prouve pas

- Un seul point d'accès mesuré (`debt_to_penny`) sur les dizaines du catalogue ; le « mensuel » annoncé (Monthly Treasury Statement, `mts/*`) n'a **pas** été appelé.
- Le recoupement avec les séries FRED déjà servies par le terminal **n'a pas été mesuré du tout** : je n'ai appelé aucune série FRED. La note de doublon (1/2) est une précaution, pas une mesure.
- Aucun quota sondé : pas de rafale, donc pas de borne de débit.
