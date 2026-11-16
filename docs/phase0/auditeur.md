# Phase 0 de R12 — l'auditeur et l'attestation du contrôle interne

Feuille : *Auditeur et attestation du contrôle interne* (P2 · Fiche ticker ›
Qualité · source « edgartools AuditorInfo », note « Tiré du XBRL du dépôt »).

**Protocole écrit et commité AVANT toute lecture d'un dépôt** (2026-11-16,
pilote local, 17:40 UTC). Découpage : R12-0 (cette mesure), R12-1 (back),
R12-2 (front).

La sonde : `python -m scripts.measure_auditeur`. Deux temps, comme 13-1 :

- `--fetch` choisit les rapports annuels et lit leur XBRL sur la SEC par
  `edgartools` 5.49.0, puis **fige** dans `docs/phase0/auditeur-brut.json` les
  seuls faits du §2 — jamais l'instance entière ;
- sans option, elle relit ce fichier figé et écrit `docs/phase0/auditeur.json` :
  aucun réseau, aucune base, rejouable au bit près.

**Où elle tourne.** La SEC refuse un client sans contact déclaré : remesuré ce
jour, `curl https://data.sec.gov/submissions/CIK0000320193.json` sort en
**403**. Aucun outil MCP ne sert ces faits (`ticker_governance` écarte
`audit_fees`, nom d'auditeur vide 6 fois sur 7 ; `ticker_filings` ne porte que
l'index). Le pilote local ne lit pas `.env` et ne fabrique pas de contact :
`--fetch` se lance sur le poste de Daoudi. Sans `SEC_EDGAR_USER_AGENT`, ou si le
contrôle (le premier rapport) ne se lit pas, la sonde sort en **3** sans rien
écrire — jamais un « aucun auditeur » fabriqué par un refus réseau.

## 0. Ce que le code d'edgartools fait, relu avant la mesure

`edgar/company_reports/auditor.py` (5.49.0) construit `AuditorInfo` depuis
quatre faits `dei` de l'instance XBRL du rapport annuel :

| fait | champ | ce que fait `extract_auditor_info` quand il manque |
|---|---|---|
| `dei:AuditorName` | `name` | rend `None` pour tout le bloc |
| `dei:AuditorLocation` | `location` | **`""`** |
| `dei:AuditorFirmId` | `firm_id` | **`0`** (et `0` aussi si la valeur n'est pas un entier) |
| `dei:IcfrAuditorAttestationFlag` | `icfr_attestation` | **`False`** |

Trois absences deviennent donc des valeurs, dont la plus lourde : **« pas
d'attestation de l'auditeur sur le contrôle interne » quand le fait n'est
simplement pas déposé.** C'est la règle `null ≠ 0` à l'envers. Et le module ne
garde que le **premier** fait de chaque élément : un rapport qui nomme deux
auditeurs (audit conjoint, ou deux entités déclarantes) en perdrait un.

**Décision prise avant la lecture** : la sonde ne passe PAS par `AuditorInfo`.
Elle lit tous les faits des quatre éléments, tels que déposés, et mesure ce que
`AuditorInfo` en aurait fait (§3 A2, A5). R12-1 ne servira jamais un `False` ni
un `0` qui ne soit pas déposé.

## 1. Le panel et les rapports, fixés avant lecture

Les onze émetteurs couverts par la SEC de R7-0 (`docs/phase0/profil-sec.md` §1 ;
`AIXA.DE` et `6525.T` sont hors couverture, `null` nommé) :

| symbole | CIK de la table | CIK déclarant (`cik-cinq-familles.md` §2) | forme attendue |
|---|---|---|---|
| RIO | 863064 | — | 20-F |
| EOG | 821189 | — | 10-K |
| TMDX | 1756262 | — | 10-K |
| TTAN | 1638826 | — | 10-K |
| RS | 861884 | — | 10-K |
| MPWR | 1280452 | — | 10-K |
| KEX | 56047 | — | 10-K |
| ARDX | 1437402 | — | 10-K |
| XOM | 2115436 | **34088** | 10-K |
| CLBK | 2115119 | **1723596** | 10-K |
| DMRC | 2119322 | **1438231** | 10-K |

Le panel porte les deux cas qui comptent : un émetteur étranger (RIO, 20-F) et
un **non-accéléré** (DMRC, « Non-accelerated filer », que la loi dispense
d'attestation : son `false`, s'il est déposé, est une vraie valeur).

**Les rapports**, choisis par la sonde et figés avec leur numéro d'accession :
pour **chaque CIK** de la table ci-dessus (les deux quand il y en a deux),
`Company(cik).get_filings(form=["10-K", "20-F", "40-F"])`, puis les **trois
plus récents d'origine** (sans `/A`) déposés au plus tard le 2026-11-16. Les
`/A` de la même fenêtre sont comptés à part, non lus.

## 2. La lecture, fixée avant lecture

`edgar.set_identity(SEC_EDGAR_USER_AGENT)`, puis par rapport `filing.xbrl()`.
On parcourt **tous** les faits de l'instance (`xbrl.parser.facts`) et on garde
ceux dont l'élément est l'un des quatre du §0, chacun avec sa valeur **telle
que déposée** (chaîne), son contexte et la date de fin de ce contexte. Figés
aussi, par rapport : forme, date de dépôt, date de clôture, accession, durée de
la lecture en secondes, et `error` (classe et message) si la lecture échoue —
jamais avalée. Un rapport sans XBRL est `xbrl: null`, compté à part.

## 3. Les mesures, fixées avant lecture

- **A1 — la présence.** Par rapport : chacun des quatre éléments est-il
  déposé (au moins un fait non vide) ?
- **A2 — l'absence transformée.** Par rapport : ce que `AuditorInfo` aurait
  rendu, comparé aux faits. Compté : les rapports où il aurait servi `False`
  pour une attestation **non déposée**, `0` pour un identifiant non déposé ou
  non entier, `""` pour un lieu non déposé.
- **A3 — les deux CIK.** Pour XOM, CLBK, DMRC : nombre de rapports annuels sur
  le CIK de la table et sur le CIK déclarant, et lequel porte les faits.
- **A4 — la stabilité.** Sur les trois rapports d'un émetteur : le nom, le
  lieu et l'identifiant changent-ils ? Un changement est rapporté tel quel
  (c'est peut-être un vrai changement d'auditeur, que `ticker_filing_alerts`
  sait déjà dater par le 8-K 4.01) ; une simple variation d'écriture du même
  cabinet (même identifiant, nom différent) est comptée à part.
- **A5 — la pluralité.** Rapports portant **plus d'une valeur distincte** pour
  un même élément.
- **A6 — le coût.** Durée de `filing.xbrl()` par rapport : médiane et maximum.
  Poids du bloc relayé (les quatre valeurs, JSON compact) par rapport.

## 4. Les critères, fixés avant lecture

- **C1 — couverture.** Sur le rapport annuel le plus récent de chacun des onze
  émetteurs (CIK déclarant), `AuditorName`, `AuditorFirmId` et
  `IcfrAuditorAttestationFlag` sont déposés sur **au moins 10 sur 11**. Sinon
  R12-1 passe `BLOQUÉ`, élément et émetteurs nommés.
- **C2 — l'absence reste une absence.** Si A2 trouve au moins un rapport où
  `AuditorInfo` aurait fabriqué une valeur, R12-1 lit les faits lui-même (comme
  la sonde) et sert `null` avec sa raison. Si A2 n'en trouve aucun, R12-1 lit
  quand même les faits : un panel sain ne prouve pas l'absence du défaut sur
  les ~7 700 autres émetteurs, et le défaut est dans le code, pas dans les
  données.
- **C3 — le CIK.** Si le CIK de la table ne porte aucun rapport annuel là où le
  CIK déclarant en porte, R12-1 lit le CIK déclarant et sert `cik_basis`, comme
  `/insiders`.
- **C4 — la forme.** Si A5 trouve un rapport à plusieurs valeurs pour un
  élément, R12-1 sert une **liste** pour cet élément ; sinon une valeur.
- **C5 — synchrone ou différé.** Si la médiane de A6 dépasse **10 s** ou son
  maximum **18 s** (`OWNERSHIP_HARD_TIMEOUT_SECONDS`, plafond mural de la
  gouvernance, sous les 20 s du front : `app/services/edgar.py:54`), la
  lecture ne se fait pas à la requête : R12-1 la met en cache long (un rapport
  annuel ne change pas) ou en tâche de fond, choix écrit dans R12-1.

## 5. Résultats

**Pas encore de lecture** (2026-11-16, 17:40 UTC). Aucun dépôt n'a été ouvert :
le pilote local n'a pas de contact déclaré pour la SEC, et n'en fabrique pas.

La commande, depuis la racine du dépôt, sur le poste où `.env` porte
`SEC_EDGAR_USER_AGENT` :

```
.venv/Scripts/python -m scripts.measure_auditeur --fetch
```

Elle écrit `auditeur-brut.json` puis `auditeur.json`, à committer tels quels.
Code 3 : rien n'est écrit, la cause est imprimée. Environ 42 rapports, un
téléchargement d'instance XBRL chacun : la durée est justement ce que A6
mesure.
