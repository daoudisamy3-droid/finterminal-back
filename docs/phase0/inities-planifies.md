# Phase 0 — D57 : les achats groupés d'initiés, planifiés seuls

Rejouable :

    python -m scripts.measure_inities_planifies

Résultats figés : `docs/phase0/inities-planifies.json`.

## Le défaut

`screener_insider_cluster_buys` sert `snapshot_date` 2026-09-18 et le jeu
`2026q1` (fenêtre 02/01 → 31/03). L'étape `insiders` ne tourne que dans
`quarterly_bulk`, manuel, qui télécharge 1,41 Go pour elle alors qu'elle seule
pèse quelques mégaoctets. `/health` n'en dit rien. Et `stage_insiders`
n'upserte que les émetteurs présents dans le jeu lu : un émetteur acheteur
dans l'ancien jeu et absent du nouveau garderait son ancien compte, sous
l'ancien `insider_dataset`, à côté des lignes du nouveau.

## Le protocole, fixé AVANT la lecture

Trois relevés, par les fonctions de l'étape (`fetch_form345`,
`read_form345`, `merge_predecessor_insiders`), jamais une copie :

1. **Coût** : téléchargement du jeu le plus récent (même ordre que l'étape,
   le trimestre civil courant d'abord) et `read_form345`, chronométrés.
2. **Les substitués de D28** (`docs/phase0/bulk-predecesseur.json`,
   `decision == "substitue"` : XOM, DMRC, XPRO) : dépôts et acheteurs sous le
   CIK de la table (T) et sous l'entité qui dépose (D) ; acheteurs servis
   sans archive (T seul) et avec (union de D29).
3. **Les lignes restantes** : émetteurs à au moins un acheteur dans `2026q1`
   (le jeu servi) et à aucun dans le jeu le plus récent, sur tout le marché.

**Règles de décision, écrites avant de lire :**

- R1 — si, pour les trois substitués, les acheteurs servis sans archive
  égalent ceux servis avec, le job planifié tourne **sans archive** et
  l'étape `insiders` **sort de `quarterly_bulk`** : un seul écrivain pour ces
  colonnes. Sinon, l'étape a besoin de D sans archive et D57 se redécoupe.
- R2 — si au moins un émetteur reste (relevé 3 > 0), l'étape doit effacer les
  colonnes d'initiés de toute ligne qui ne porte pas le jeu qu'elle vient
  d'écrire. Un émetteur sans achat dans le jeu lu n'a pas « 0 acheteur » :
  il n'a pas de mesure, donc `null`, comme aujourd'hui pour ceux qui n'ont
  jamais acheté.
- R3 — si téléchargement + lecture tiennent sous 60 s, une cadence
  hebdomadaire est acceptable (le jeu sort quelques jours après la clôture du
  trimestre, sans date garantie) ; sinon, mensuelle.

Réseau : `www.sec.gov` sous le User-Agent du poste, jamais imprimé. Erreur
réseau persistante après deux reprises : sortie 3, rien d'écrit.

## Résultats (lus le 2026-11-27 à 23:05 UTC, 13,8 s)

Jeu le plus récent : **`2026q3`** (`2026q4` en 404 aux deux adresses),
fenêtre de dépôt 2026-07-01 → 2026-09-30.

| relevé | valeur | règle |
|---|---|---|
| poids du jeu | 8,7 Mo | — |
| téléchargement | 3,4 s | R3 |
| `read_form345` | 3,2 s | R3 : 6,6 s < 60 s → **hebdomadaire** |
| émetteurs à ≥ 1 acheteur, `2026q1` / `2026q3` | 1 123 / 1 084 | — |
| acheteurs de `2026q1` sans achat dans `2026q3` | **738** (dont 238 à ≥ 2 initiés) | R2 : **effacer** |

Tout le marché, pas seulement le périmètre (sans base, le périmètre ne se lit
pas depuis le poste) ; le MCP sert 918 lignes à ≥ 1 acheteur sous `2026q1`.

| ticker | dépôts T / D | acheteurs T / D | servis sans archive / avec | règle |
|---|---|---|---|---|
| `DMRC` | 14 / 0 | 0 / 0 | 0 / 0 | R1 : égal |
| `XOM` | 0 / 3 | 0 / 0 | 0 / 0 | R1 : égal |
| `XPRO` | 0 / 2 | 0 / 0 | 0 / 0 | R1 : égal |

## Ce que ça décide

- R1 : le job tourne **sans archive**, et `insiders` sort de `quarterly_bulk`.
  Prix nommé : XOM et XPRO déposent encore sous l'ancienne entité dans
  `2026q3` ; un achat d'initié qui y serait déclaré ne serait pas compté. Il
  n'y en a aucun sur ce jeu, et la holding de XOM dépose à partir de `2026q4`.
- R2 : l'étape efface, dans la transaction de l'écriture, les colonnes
  d'initiés de toute ligne qui ne porte pas le jeu et la date qu'elle vient
  d'écrire. Un passage qui n'écrit aucune ligne n'efface rien.
- R3 : `0 5 * * 0` (dimanche 05:00 UTC), `min_interval_days` 5, seuil de
  `/health` 10 jours.
