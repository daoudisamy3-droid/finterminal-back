# Porte de limites — avant chaque achat du portefeuille fictif

Fichier : `app/services/fund_limits.py` (logique pure), appelé par
`scripts/record_proposal.py`. Mesures : `docs/phase0/porte-limites.md`
(lot 15).

**Décision de Daoudi** (ticket `#714`, 2026-11-29) : les limites se calculent
sur la **valeur du fonds fictif**, lignes au marché plus liquidités, avec un
capital de départ de 10 000 €. Contrôle après l'achat, frais de 1 % compris :
ligne ≤ 20 %, secteur ≤ 40 %. La lecture littérale (20 % de la valeur du livre)
fermait le livre : 0 proposition admise sur 10 (§3).

- La **porte de conformité** (`docs/porte-de-conformite.md`) passe avant
  celle-ci : un titre qu'elle refuse n'arrive jamais ici.
- Les limites sont dans le code, pas dans les arguments du script : les changer
  est un commit.
- **La porte ne vend jamais.** Une ligne ou un secteur passé au-dessus par la
  hausse des cours met le fonds en `REDUCING` : plus d'achat dessus, c'est tout.
- Le **−15 %** est un stop par ligne depuis le prix d'entrée : il fait passer un
  achat sur cette ligne en `REVIEW`. L'état `HALTED` du résumé du lot n'a plus
  de déclencheur, il n'existe pas.
- Le fonds n'emprunte pas : liquidités insuffisantes, `BLOCK`.
- Frais observé au-dessus de 1 % du montant : `REVIEW`, jamais `BLOCK`.
- Secteur absent, fonds non valorisable, frais inconnu : `REVIEW` avec la
  raison, jamais un poids calculé sans la ligne manquante.
- Une sortie (`EXIT`) réduit l'exposition : toujours `PASS`.

Lever un `BLOCK` de limite : `docs/derogation-limites.md`.
