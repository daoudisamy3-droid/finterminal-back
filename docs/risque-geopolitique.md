# Risque géopolitique — décision (R69-1)

Mesures : `docs/phase0/risque-geopolitique.md`. Code : `app/services/gpr.py`,
`GET /api/v1/macro/geopolitical-risk`, outil MCP `macro_geopolitical_risk`.

## Ce qui est servi

L'indice GPR de Caldara et Iacoviello : des comptages d'articles de presse sur
les tensions géopolitiques, lus dans les deux fichiers Stata des auteurs.
Licence Creative Commons BY : la citation et le site voyagent dans chaque
réponse.

| fréquence | contenu | profondeur | défaut |
|---|---|---|---|
| `daily` | `gpr`, `gpr_acts`, `gpr_threats` | depuis 1985 | 90 jours |
| `monthly` | les mêmes, plus `gprh`, `gprh_acts`, `gprh_threats` | `gprh` depuis 1900 | 120 mois |

## Ce qui a été tranché

- **À la requête, sans ingestion.** Mesuré le 2026-12-12 : 1 601 520 et
  765 981 octets, 0,9 s à froid pour les deux (téléchargement et lecture), en
  cache 6 h. Aucun jeu planifié, donc ni seuil `/health` ni watchdog.
- **Un fichier par fréquence** : un mensuel en panne ne retire pas le quotidien.
- **Le mensuel ne se reconstruit jamais depuis le quotidien** (écart jusqu'à
  12,8 %).
- **Deux bases, nommées** : `gpr` sur 1985-2019 = 100, `gprh` sur 1900-2019
  = 100. Avant 1985, `gpr` est `null`.
- **Deux décimales et 1 600 points au plus** : le mensuel entier pèse 198 740
  octets à quatre décimales, contre un plafond MCP de 200 Ko. Le quotidien
  complet (15 316 jours) n'est pas servi d'un bloc.
- **Aucun seuil, aucun verdict** : ni « élevé » ni « calme ».

## Ce qui n'est pas servi

Les 44 séries par pays, les variantes du mensuel (mots exclus, critères larges
ou étroits), les moyennes mobiles des auteurs.

## Ce qui n'est pas mesuré

Les révisions d'un millésime à l'autre, et le temps de lecture depuis la
production.
