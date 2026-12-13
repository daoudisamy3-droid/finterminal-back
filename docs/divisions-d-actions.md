# Divisions d'actions : ce qu'on refuse quand Yahoo n'est pas à jour

Autour d'une division, Yahoo met à jour ses séries, sa veille et son calendrier
à des moments différents. La règle commune : **refuser la valeur en le disant,
ne jamais la recalculer.**

| Fichier | Décision | Mesures |
|---|---|---|
| `app/services/split_previous_close.py` | La veille restée à l'ancienne échelle (défaut propre à une cotation) sort à `null` avec sa variation et sa raison (`previous_close_check`). Règle : veille servie / dernière clôture quotidienne d'avant le jour du dernier échange = rapport de la division, à 2 % près. La variation « corrigée » s'écartait encore de 1,41 point. | `docs/phase0/division-veille.md` (D143) |
| `app/services/split_series.py` | Le prix lu par les ratios est refusé quand la série est déjà divisée sans porter sa division. Une division annoncée n'a pas toujours divisé la série, et l'inverse existe : on ne corrige pas. | `docs/phase0/division-serie.md` (D144) |
| `app/services/truncated_history.py` | La veille et le jour d'une division, Yahoo peut ne rendre qu'une à sept lignes d'un titre américain. Le mensuel, resté entier, le prouve : réponse 503 `history_truncated`, pas « introuvable ». La règle ne regarde que les bougies ; le calendrier ne sert qu'à nommer la cause. | `docs/phase0/division-historique.md` (D134) |
| `app/services/yahoo_splits.py` | Divisions à venir dans le monde (`GET /api/v1/markets/splits-calendar`), sur un point d'accès Yahoo **non documenté**. Un rapport 0 ou 1 pour 1 sort à `null` avec sa raison ; une ligne par cotation, jamais fusionnée ; une réponse vide n'est jamais lue « aucune division ». | `docs/phase0/splits-a-venir.md` (R57-0) |
