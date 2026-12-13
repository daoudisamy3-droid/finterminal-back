# Taille selon la volatilité — 1/σ sous deux plafonds

Fichier : `app/services/volatility_sizing.py`, derrière
`GET /api/v1/portfolio/sizing` et l'outil MCP `portfolio_sizing`. Mesures :
`docs/phase0/taille-volatilite.md`, `docs/phase0/taille-volatilite-mesure.md`.

**Décision** : de l'arithmétique, jamais un conseil. Des poids cibles, et le
montant sous lequel ils ne s'expriment pas en actions entières.

- **Ni optimiseur moyenne-variance ni corrélation** : le poids d'une ligne ne
  dépend que de sa volatilité et des plafonds.
- La volatilité est celle **propre à chaque ligne** : calculée sur les séances
  communes, elle dépendrait de la ligne la plus courte.
- Plafonds de **20 % par sous-jacent** et **40 % par secteur**, non réglables ;
  les relever serait un arbitrage de fond. Lus par ligne, deux cotations d'un
  même titre les contournent.
- Les plafonds peuvent renforcer la ligne la plus volatile : les plafonds qui
  mordent et les poids avant sont servis, rien n'est corrigé en douce.
- Secteur inconnu : aucun plafond de secteur, et le poids concerné est nommé.
- Le panier en actions entières est un bloc à part, avec le non-investi, la
  dérive et le **montant plancher**.
