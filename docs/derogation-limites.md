# Dérogation à la porte de limites — demandée par l'un, approuvée par Daoudi seul

Fichier : `app/services/compliance_override.py` (logique pure, lots 16-2a et
16-2b), appelé par `scripts/request_override.py`,
`scripts/approve_override.py` et `scripts/record_proposal.py`.
Mesures : `docs/phase0/equipe-fonds.md`, `docs/phase0/piste-audit.md`,
`docs/phase0/porte-limites.md`.

**Décision de Daoudi** (ticket `#716`, 2026-11-29) : une dérogation lève
uniquement un refus de la porte de limites. L'exclusion publiée et le statut
halal ne sont jamais dérogeables. L'agent peut demander, jamais approuver. Une
demande de Samy attend 24 h de réflexion [À CALIBRER] avec reconfirmation.

- Un titre, un montant maximal, une justification et une expiration, toujours.
- **Deux insertions, deux tables** (demande, approbation) : compléter une ligne
  exigerait un UPDATE, que la piste d'audit refuse.
- L'heure est celle de la **base**, jamais du poste.
- Se lèvent les limites par ligne et par secteur, à l'achat ou par dérive.
  `insufficient_cash` n'en est pas une : on n'achète pas avec de l'argent
  absent.
- Le plafond porte sur le cumul des montants levés, frais hors.

**Limite** : le script d'approbation ne sait pas qui le lance. « L'agent
n'approuve jamais » tient au seul approbateur admis par la base (`samy`), à la
reconfirmation retapée et à l'approbation chaînée, pas à une authentification.
