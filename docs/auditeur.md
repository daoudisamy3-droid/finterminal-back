# L'auditeur et l'attestation du contrôle interne — tels que déposés

Fichier : `app/services/auditor.py` (bloc `auditor` de `/quality`). Mesures :
`docs/phase0/auditeur.md` (R12).

- Lu dans les faits `dei` du dernier rapport annuel d'origine. Pas
  `AuditorInfo` d'edgartools, qui change trois absences en valeurs (`False`,
  `0`, `""`) ; ce qui n'est pas déposé sort `null` avec sa raison.
- `auditors` est toujours une liste : RIO en nomme deux.
- Le rapport se choisit dans l'index résolu et se lit avec le CIK de sa ligne
  (XOM, CLBK, DMRC) ; `cik_basis` le dit.
- Un cabinet se compare par son identifiant PCAOB, jamais par son nom.
- Lu à la requête (0,64 s en médiane), caché par accession : un dépôt publié ne
  change plus.
