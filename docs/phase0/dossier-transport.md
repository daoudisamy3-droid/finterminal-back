# Lot 24-1 — le texte reçu par le pilote n'est pas celui du SDK

24-0 (`dossier-rapports.md` §2) a établi que l'empreinte du journal
(`mcp_call_log.sha256`, octets servis par l'API) se recalcule depuis le texte
que **le SDK MCP** écrit : 267 corps sur 267. Il laissait un point « non
mesuré » : que la transcription de `claude -p` porte ce texte à l'identique.
24-1 l'a vérifié avant d'écrire l'assembleur, et **il ne l'est pas**.

Rejouer : `python -m scripts.measure_dossier_transport` (relit le gel ;
`--freeze` le refait depuis les transcriptions du poste ; Node exigé pour
simuler le connecteur, sortie 3 sans lui) → `dossier-transport.json`.

## 1. Le relevé du poste : le connecteur réécrit tout

Chaque réponse d'outil FinTerminal des transcriptions du poste, relue
littéralement (`dossier-transport-gel.json`, des comptes, aucun corps) :
**1 373 transcriptions, 3 121 réponses JSON** (2 936 en ligne, 185 relues dans
leur fichier `tool-results/…` ; 1 fichier disparu, 30 textes non JSON, nommés).

- **100 % passent par le connecteur claude.ai** (`mcp__claude_ai_FinTerminal__…`),
  y compris celles du pilote : il n'y a pas d'autre chemin sur ce poste.
- **100 % sont compactes**, alors que le SDK écrit avec `indent=2`.
- **339 401 nombres décimaux reçus, 0 écrit `N.0`.** Python écrit toujours un
  flottant avec son point (`2200.0`) ; `JSON.stringify` écrit `2200`. Le texte
  a donc été relu puis réécrit à la manière d'ECMAScript.
- 228 objets à clés entières reçus, 228 avec ces clés en tête et en ordre
  croissant : la règle d'ordre des objets JavaScript.
- 481 377 entiers, **0 au-delà de 2⁵³** (là où un double perdrait des chiffres).

## 2. Le témoin réel

`goal_simulator(fv, 0 %, 12 mois, 100 €/mois, départ 1 000 €)` — calcul pur,
aucune donnée du portefeuille — reçu par le connecteur le 2026-11-30 vers
22:40 UTC (`dossier-transport-temoin.json`), puis rejoué par la vraie route du
dépôt :

| | |
|---|---|
| octets servis (route) | 801, `"future_value_eur":2200.0` |
| octets reçus (connecteur) | 806, `"future_value_eur":2200` |
| mêmes valeurs | oui |
| règle de 24-0 → empreinte du journal | **non** |
| empreinte canonique (RFC 8785) servi = reçu | **oui** |
| Node (`JSON.parse` puis `JSON.stringify`) sur le texte du SDK = texte reçu | **oui, à l'octet** (C4) |

Ce témoin a été vu AVANT que les critères soient écrits : C3 et C4 ont été
fixés après lui, avant le panel.

## 3. Le panel de 24-0, par le connecteur simulé

Même règle que 24-0 (chaque `docs/phase0/*.json`, 293 ; 26 au-dessus du
plafond, exclus et nommés), passé par `relay_get`, le SDK, puis Node :

- **règle de 24-0 : 131 empreintes retrouvées sur 267** — elle ne tient que
  pour les corps sans flottant à partie entière ni clé entière déplacée ;
- **forme canonique : 267 sur 267** (C3 passe).

## 4. Ce que ça tranche

- Le dossier porte **`body_canonical_sha256`** : SHA-256 de la forme canonique
  RFC 8785 (JCS) du corps reçu — nombres écrits comme ECMAScript, clés triées
  par unités UTF-16. `app/services/canonical_json.py`, testé sur les vecteurs
  de la RFC (annexe B et §3.2.3). Aucune dépendance ajoutée.
- L'empreinte des octets servis **n'est plus citée** par le dossier : elle
  serait fausse une fois sur deux, sans erreur.
- **Le journal ne garde pas cette empreinte** : `mcp_call_log.sha256` reste
  celle des octets (23-1). **24-1b a tranché contre la colonne** : le corps est
  déjà gardé en texte exact, et l'empreinte canonique se recalcule à la
  relecture (`python -m scripts.find_dossier_calls <dossier.json>`, avec
  `DATABASE_URL`, lecture seule). Une colonne déclarée au modèle avant son
  `ALTER TABLE` passé à la main ferait échouer chaque insertion du journal, sans
  bruit côté client (`record` ne lève jamais). Prix : pas de recherche en `psql`
  seul. L'essai sur la base de production reste à faire.
- Le lot 25 (rappel d'un appel et comparaison au corps du dossier) compare les
  empreintes canoniques ; il n'a pas besoin du journal pour cela.

Limites, dites : un entier au-delà de 2⁵³ est écrit comme le double le plus
proche (0 vu) ; la simulation par Node reproduit un témoin, pas le code du
connecteur, qui n'est pas lisible — un changement de son côté se verrait au
prochain `--freeze` (`decimals_dot0` ≠ 0 ou forme indentée).
