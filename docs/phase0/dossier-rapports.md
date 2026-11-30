# Lot 24-0 — Phase 0 : le dossier figé des rapports, et son lien au journal

Lot 24 (texte entier donné par Daoudi sur `#749` le 2026-11-30, recopié dans
`docs/lots-14-29.md`) : un script qui assemble le `report_dossier`
(identifiant, type matin / hebdo / mensuel, version du gabarit, hachage du
prompt, modèle, **identifiants du journal du lot 23**), puis des gabarits
Markdown versionnés adaptés de la procédure `morning-note`
d'anthropics/financial-services. Hôte : **le pilote local** (`claude -p`),
sortie Telegram ou fichier. Découpé le 2026-11-30 : **24-0** (cette mesure),
24-1, 24-2, 24-3 (§5). Rien dans `app/` ici.

Rejouer : `python -m scripts.measure_dossier_rapports` (aucun réseau, aucune
base) → `docs/phase0/dossier-rapports.json`. Sonde et critères poussés
(`lot-24-0-dossier-rapports`, premier commit) **avant** la première exécution.

## 1. La source : ce qui est repris, et sous quelle licence

Fiche d'identité (`gh api`, le 2026-11-30 vers 22:15 UTC) : dépôt
`anthropics/financial-services`, **Apache-2.0**, non archivé, dernier commit
sur `main` le 2026-11-30 17:11 UTC (`18162e3`). Gitingest ciblé (`*morning*`) :
trois fichiers, 1,7 k jetons. GitDiagram : le schéma (généré par IA) ne montre
pas `morning-note` ; le code, lui, en fait une **compétence** (`SKILL.md`) du
greffon `equity-research`, appelée par une commande `/morning-note`, et
recopiée à l'octet près dans le greffon `earnings-reviewer` (même SHA-256).
Le schéma nomme aussi `extract_numbers.py` (extraction des chiffres d'une
présentation) : à lire au lot 25, pas ici.

Déposés dans `docs/sources/` (octets servis par GitHub au commit `18162e3`) :

| fichier | SHA-256 |
|---|---|
| `anthropics-fs-morning-note-SKILL.md` | `38f0b36c…2774c` |
| `anthropics-fs-LICENSE.txt` | `cfc7749b…3d30` |

**Pas de fichier `NOTICE` dans le dépôt** (racine listée). Apache-2.0 §4
impose alors, pour une œuvre dérivée : joindre la licence, et dire dans chaque
fichier modifié qu'il l'a été. Les gabarits de 24-2 portent donc en tête : la
source (dépôt, chemin, commit), « adapté et traduit, modifié », et le renvoi à
`docs/sources/anthropics-fs-LICENSE.txt`. C'est la « notice citée » du texte.

Ce que la procédure contient, et ce que le texte de Daoudi en fait :

| passage de la procédure (`SKILL.md`) | sort |
|---|---|
| Step 1 : résultats et guidance, actualités, contexte de marché, publications du jour | **gardé** : chaque rubrique se nourrit d'outils FinTerminal (§4) |
| Step 2 : « Top Call », développements de la nuit, événements du jour | **gardé**, sans « Stock impact: price target, rating » |
| Step 2 : « Trade Ideas — [Long/Short] [Company] » | **retiré** (texte du lot) |
| Step 3 : tableau consensus / réalisé | **gardé** comme tableau ; « Our Take » et « Action: Upgrade / Downgrade » **retirés** (aucun verdict) |
| Notes : « Be opinionated » | **retiré** (texte du lot) |
| Notes : « "No news" is a valid morning note » | **gardé** : c'est le bloc « rien de notable » |
| Notes : horodater, mener par l'essentiel, séparer l'actionnable du bruit | gardés |

**Point non tranché par la source** : le texte du lot dit « vetos recopiés
tels quels ». Le mot n'apparaît ni dans la procédure (recherche de code GitHub
sur le dépôt : 0 résultat), ni dans `app/`, ni dans `docs/`. Il vise donc un
texte de la page Équipe que le dépôt n'a pas. **24-2 le demande avant d'écrire
les gabarits** ; 24-1 n'en dépend pas.

## 2. Le rédacteur ne voit pas le journal — mesuré

Le pilote n'a pas de base (`DATABASE_URL` absente, voulu). Il ne connaît le
journal `mcp_call_log` (23-1) qu'à travers ce que le MCP lui rend.

- **Le numéro de ligne : invisible.** `relay_get` rend `{"http_status",
  "body"}` (seules clés vues sur 267 enveloppes) ; `mcp_call_log.record` ne
  rend rien. Aucun outil ne sert ce numéro.
- **L'empreinte : absente du texte reçu** (0 sur 267). Le SDK MCP réécrit le
  résultat (`pydantic_core.to_json(…, indent=2)`), donc les octets reçus ne
  sont pas ceux que le journal a hachés.
- **Mais elle se RECALCULE**, et c'est la mesure de ce lot : en relisant le
  texte reçu (`json.loads`), en prenant `body`, et en le réécrivant comme
  Starlette (`ensure_ascii=False`, `allow_nan=False`,
  `separators=(",", ":")`), le rédacteur retrouve l'empreinte du journal
  **octet pour octet sur 267 corps sur 267** (C1 passe).

Panel fixé par une règle : chaque `docs/phase0/*.json` du dépôt (293), servi
par une route FastAPI de test, passé par le vrai `relay_get` puis par la vraie
conversion du SDK. Exclus et nommés (C2) : **26** au-dessus du plafond de
200 Ko — le journal en garde l'empreinte, mais ils ne sont jamais transportés,
donc jamais cités. Aucun exclu pour NaN. Plus gros corps mesuré : 184 805 o.

**Le test n'est pas trivialement vrai** : le témoin (réécriture avec les
séparateurs par défaut de `json.dumps`) échoue sur **267 sur 267** ; 80 corps
portent des caractères non ASCII (le piège `ensure_ascii`).

**Ce que ça tranche** : le dossier cite le journal par **(chemin d'outil,
paramètres, SHA-256 du corps servi, heure d'appel)**, recalculés côté pilote.
C'est exactement une ligne de `mcp_call_log` (`sha256` y est la colonne), sans
changer le contrat d'aucun outil ni la réponse de `relay_get`. Le « numéro du
journal » demandé par le texte devient l'empreinte ; le numéro de ligne, lui,
se retrouve par `WHERE sha256 = …` là où la base existe (rappel du lot 25).

Limites, dites :

- `tickers_batch` rend une liste d'enveloppes INCHANGÉES (`results`) : la
  règle s'applique à chaque élément, une ligne de journal par symbole (23-1).
- Une réponse en erreur (404, 422, 503) n'a pas de `body` : le dossier la
  garde telle quelle, sans empreinte recalculable — le journal, lui, a celle
  des octets d'erreur. Le rappel du lot 25 les compare par statut.
- **Démenti en 24-1** (`dossier-transport.md`) : le connecteur claude.ai
  réécrit le texte (`2200.0` servi, `2200` reçu) ; par ce chemin, la règle
  ci-dessus ne retrouve que 131 empreintes sur 267. Le dossier porte donc
  l'empreinte canonique RFC 8785 (267 sur 267). Énoncé d'origine : « non
  mesuré ici : que la transcription de `claude -p` porte le texte de
  l'outil à l'identique. » La Phase 0 du lot 23 a lu ces transcriptions
  (`~/.claude/projects/*/*.jsonl`, 2 058 appels) et y a trouvé le texte reçu,
  ou le chemin d'un fichier `tool-results/…` au-dessus du plafond du client.
  24-1 le vérifie sur une vraie session avant d'écrire l'assembleur.
- **Non mesuré ici** : la même égalité sur la production (il faudrait lire
  `mcp_call_log`, que le pilote ne lit pas). Commande pour Daoudi, une fois le
  dossier 24-1 produit : `SELECT id FROM mcp_call_log WHERE sha256 = '<empreinte du dossier>';`
  → une ligne attendue par appel cité.

## 3. Ce que le dossier contient — forme retenue pour 24-1

Un fichier JSON par rapport, écrit **sur le poste** (le pilote n'écrit que dans
son dépôt, et aucune donnée du portefeuille ne va dans un commit) :

- `dossier_id` (UUID), `report_type` (`morning` | `weekly` | `monthly`),
  `template_version` (empreinte du gabarit 24-2), `prompt_sha256`, `model`,
  `assembled_at` ;
- `calls` : par appel d'outil FinTerminal, `tool`, `arguments`,
  `http_status`, `body_sha256` (recalculé, §2), `called_at`, et le `body`
  reçu — c'est le « dossier figé » : le rédacteur n'écrit qu'à partir de lui,
  et le vérificateur du lot 25 n'a besoin de rien d'autre.

Ni table ni DDL : **aucune écriture en production**. Un `report_dossier` en
base exigerait que le pilote écrive, ou un outil MCP d'écriture (interdit,
doctrine règle 6).

## 4. Les rubriques et les outils qui les servent

| rubrique (procédure) | outils FinTerminal |
|---|---|
| résultats et guidance des titres suivis | `watchlist_calendar`, `ticker_earnings_calendar`, `ticker_earnings_surprises` |
| actualités, changements d'avis d'analystes | `ticker_news`, `ticker_analyst_actions`, `watchlist_filings` |
| contexte de marché (indices, matières, change) | `markets_indices`, `markets_commodities`, `markets_forex`, `markets_sectors` |
| publications macro du jour | `macro_calendar` |
| le portefeuille (absent de la procédure, propre au fonds) | `portfolio_summary`, `portfolio_performance`, `portfolio_risk` |

La taille d'un dossier n'est pas un plafond : il est sur le disque du poste,
pas transporté d'un bloc. Chaque appel reste sous les 200 Ko du transport.

## 5. Découpage

- **24-0** — cette mesure.
- **24-1** — l'assembleur : `scripts/report_dossier.py` lit une transcription
  `claude -p`, garde chaque appel FinTerminal, recalcule l'empreinte (règle du
  §2, testée sur le panel de ce lot), écrit le dossier (§3). Vérifier d'abord
  sur une vraie session que la transcription porte le texte à l'identique.
- **24-2** — les gabarits matin / hebdo / mensuel (§1), versionnés, notice
  Apache en tête ; « vetos » demandés d'abord.
- **24-3** — la sortie : fichier d'abord (gratuit) ; Telegram par le canal que
  le pilote utilise déjà pour ses messages à Daoudi, donc **sans jeton dans
  Railway**. Le lancement planifié (matin, semaine, mois) appartient au code du
  pilote, hors de ce dépôt.

Refusés en v1 (texte du lot) : PDF (WeasyPrint demande Pango, Quarto demande
Deno et pandoc), quantstats comme générateur de pages.
