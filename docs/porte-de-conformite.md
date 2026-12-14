# Porte de conformité — avant chaque achat du portefeuille fictif

Règle pure : `app/services/fund_compliance.py`. Appelée par
`scripts/record_proposal.py` avant la porte de limites
(`docs/porte-de-limites.md`).

**Décision de Daoudi** (ticket `#1091`, 2026-12-14) : « Refuse tout achat sur un
titre exclu ou sans statut charia saisi, et logue chaque refus avec le motif
(exclu ou statut_absent) et la date. » Elle complète `#716` (2026-11-29) : une
exclusion et un statut absent, non conforme ou périmé ne sont jamais
dérogeables.

| Motif | Quand |
|---|---|
| `exclu` | le titre est sur une liste publiée ; la liste et son motif sont gardés |
| `statut_absent` | aucun statut charia saisi |
| `statut_non_conforme` | statut saisi `NON_COMPLIANT` |
| `statut_perime` | statut au-delà de sa durée de validité |
| `statut_douteux` | statut saisi `QUESTIONABLE` |
| `exclusion_non_verifiable` | une liste jamais lue, ou titre absent de l'univers |
| `statut_illisible` | la base n'a pas rendu le statut |

Les trois derniers ne sont cités ni par `#1091` ni par `#716` : choix de ce lot.
Ne pas savoir ne vaut pas feu vert, et le motif dit que ce n'est pas une
accusation. Une liste lue mais non revérifiée depuis plus de dix jours (`ohchr`,
36 jours le 2026-12-14) **ne bloque pas** : sa dernière version sert encore.

- Un refus s'inscrit dans `fund_refusal` (date de la base, motifs, preuve) et
  n'ouvre aucune proposition : la notation ne le voit pas.
- Les refus se lisent dans `GET /api/v1/fund/proposals`, bloc `refusals`, et
  dans l'outil MCP `fund_proposals`.
- Vendre (`EXIT`) ne passe pas par cette porte : sortir d'un titre devenu exclu
  doit rester possible.
- `fund_refusal` n'est pas dans la chaîne infalsifiable (`audit_chain`) : il
  faudrait un nouveau DDL à la main, et une ligne écrite avant lui resterait hors
  chaîne. Un accès direct à la base peut donc la modifier.
- `--dry-run` n'ouvre pas la base : il ne vérifie pas cette porte.
