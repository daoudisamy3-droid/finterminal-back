# Lot 25-2 — quels champs changent d'une lecture à l'autre

Rejouer : `python -m scripts.measure_rappel_volatils` →
`docs/phase0/rappel-volatils.json` (comptes et noms de clés, aucune valeur).

## 1. Protocole, écrit avant la première lecture

- **Panel** : les transcriptions du poste ; chaque appel FinTerminal en HTTP 200 ;
  deux lectures consécutives du même (outil, paramètres) font une paire.
- **Trois écarts** : ≤ 10 minutes, ≤ 24 heures, plus. À 10 minutes presque rien
  ne se publie : ce qui change est surtout le bruit de lecture.
- **Règle du masque** : une clé n'est ajoutée aux trois que le lot nomme (cours
  `price`, `as_of`, `fetched_at`) que si elle change dans des paires ≤ 10 minutes
  ET qu'elle est soit l'heure ou l'état de la lecture (horodatage, cache, âge),
  soit le cours coté lui-même. Un montant **dérivé** du cours (valeur de ligne,
  poids, capitalisation, ratio) n'est pas masqué : il a bougé, c'est à dire.
- **C1** : avec le masque retenu, au moins **90 %** des paires ≤ 10 minutes
  sortent sans aucun écart. Passe → un « a bougé » est rare et mérite d'être lu.
  Échoue → les outils restants sont nommés ci-dessous, et le masque n'est pas
  élargi pour atteindre le chiffre.

## 2. Résultats — lus le 2026-12-01 vers 00:25 UTC

2 995 lectures, 2 228 paires. Écarts ≤ 10 min : 1 077 paires.

| paires sans aucun écart | ≤ 10 min (1 077) | ≤ 24 h (926) | plus (225) |
|---|---|---|---|
| sans masque | 1 053 | 448 | 51 |
| les trois champs du lot (`price`, `as_of`, `fetched_at`) | 1 054 | 462 | 53 |
| **masque retenu** | **1 063 (98,7 %)** | **619 (66,8 %)** | **55** |

**C1 passe.** Les trois champs du lot ne suffisaient presque à rien : une paire
de plus à 10 minutes. Par la règle du §1, s'ajoutent les clés d'heure ou d'état
de lecture qui changent à ≤ 10 minutes : `timestamp`, `cached`, `computed_at`,
`age_days`, `price_time`. `priced_at`, mis d'avance dans une première écriture,
n'y change jamais : retiré. Restent non masqués, à dessein : `percent_change`,
`value`, `change`, `previous_close`, les performances, l'état du planificateur
de `health`. Les 14 paires restantes à 10 minutes se répartissent sur 11 outils,
2 au plus chacun.

## 3. L'essai réel

`ticker_quote NVO` lu le 2026-11-15, relu le 2026-12-01 (deux transcriptions du
poste, mode `--transcript`) : « a bougé », 11 champs listés avec avant et après
(variation 2,41 % → 0,17 %, date du cours 13/11 → 30/11, volume, capitalisation).

## 4. Limites

- **`price` est masqué parce que le lot le demande** : sur deux semaines, le
  cours lui-même ne paraît pas dans la liste (il est compté dans `masked`) ; la
  variation, la capitalisation et `priced_at`, eux, y paraissent.
- **La relance par `claude -p` n'a pas été essayée en vrai** : le mode du pilote
  refuse la commande `claude` sans approbation. La commande construite est
  testée, son lancement ne l'est pas. À essayer sur le poste :
  `python -m scripts.replay_dossier mesures/dossiers/<id>.json`.
- La relance dépend d'un modèle : un appel qu'il oublie ou dont il change un
  paramètre sort « non relancé », jamais « stable » (code de sortie 4).
- Un portefeuille relu un autre jour bouge presque partout (valeurs en euros,
  poids) : ce sont des montants dérivés du cours, non masqués.
- Une liste qui gagne une ligne (actualités) est dite par sa longueur seule.

## 5. La source de l'idée

`shriramkv/mcp-replay`, **MIT**, non archivé, dernier commit sur `main` le
2026-08-23 (`db75b44`). Gitingest demandait une approbation que le réveil n'a
pas, et GitDiagram répond 404 : les trois modules utiles (`normalize.py`,
`replay.py`, `grade.py`) ont été lus par l'API GitHub, sans rien exécuter. Il
masque des chemins donnés à la main et des motifs de date et d'UUID, puis note
la stabilité de A à F. Repris : l'idée (normaliser, masquer, nommer la nature de
chaque écart). Aucun code, aucune note.
