# R161 (P22-11) — CFTC élargi : blé, maïs, soja, sucre, café, cacao, coton, bétail, platine, palladium

Rejouable : `python -m scripts.measure_p22_cftc --fetch` (Socrata, depuis le pilote) puis
`python -m scripts.measure_p22_cftc --freeze` → `docs/phase0/p22-cftc.json`. Critères C1 à C6
fixés dans l'en-tête du script avant la lecture du détail. Lecture du 2027-01-02, dernier
rapport du jeu `72hh-3qpy` : **2026-12-28**.

**Aucune source neuve** : le jeu Disaggregated (futures seuls, `managed money`) que
`cftc_positioning` lit déjà pour CL, NG, GC, SI et HG. Relu au MCP avant de coder :
`cftc_positioning` servait les **neuf** contrats d'avant (quatre financiers, cinq matières).

## Les douze contrats relevés

| matière | clé | code CFTC | nom publié | intérêt ouvert | net des gérants | rapports sur 3 ans | premier rapport lu |
|---|---|---|---|---|---|---|---|
| blé tendre (Chicago) | `ZW` | `001602` | WHEAT-SRW - CBOT | 555 824 | -78 995 | 158 | 2023-10-31 |
| blé dur d'hiver (Kansas) | `KE` | `001612` | WHEAT-HRW - CBOT | 298 057 | -49 401 | 158 | 2023-10-31 |
| maïs | `ZC` | `002602` | CORN - CBOT | 1 856 045 | -249 304 | 158 | 2023-10-31 |
| soja | `ZS` | `005602` | SOYBEANS - CBOT | 907 287 | 108 365 | 158 | 2023-10-31 |
| sucre | `SB` | `080732` | SUGAR NO. 11 - ICE US | 1 101 819 | 116 659 | 158 | 2023-10-31 |
| café | `KC` | `083731` | COFFEE C - ICE US | 139 288 | 6 610 | 158 | 2023-10-31 |
| cacao | `CC` | `073732` | COCOA - ICE US | 175 220 | -9 393 | 158 | 2023-10-31 |
| coton | `CT` | `033661` | COTTON NO. 2 - ICE US | 360 897 | 82 709 | 158 | 2023-10-31 |
| bovins à viande | `LE` | `057642` | LIVE CATTLE - CME | 291 660 | 34 344 | 158 | 2023-10-31 |
| bovins d'engraissement | `GF` | `061641` | FEEDER CATTLE - CME | 53 355 | 7 392 | 158 | 2023-10-31 |
| platine | `PL` | `076651` | PLATINUM - NYMEX | 86 805 | -9 282 | 158 | 2023-10-31 |
| palladium | `PA` | `075651` | PALLADIUM - NYMEX | 29 120 | -16 573 | 158 | 2023-10-31 |

(« premier rapport lu » = début de la fenêtre lue par le script, pas début du jeu.)

**Verdict : les douze sont servables** — code et nom confirmés (C1), dernier rapport = celui
du jeu (C4), trois champs lus en entier (C5), 158 rapports sur la fenêtre de trois ans
(≥ 150, donc un percentile 3 ans rendu, C2). Aucun code absent : aucune ligne « non servie ».

## Ce que la mesure a trouvé d'inattendu

1. **Un seul écart de continuité, le même pour les douze** : `2026-12-14 → 2026-12-16`
   (2 jours, hors de la règle 5 à 9 jours). Les rapports de décembre sont datés
   `12-08` (mar), `12-14` (lun), `12-16` (mer), `12-21` (lun), `12-28` (lun) : la CFTC a
   décalé ses dates de fin d'année. Ce n'est pas un rapport manquant mais le même
   pour tout le jeu (relu sur le WTI `067651`, mêmes six dates) ; la règle du module rend
   `net_change_1w: null` avec `previous_report_missing` sur le rapport du 12-16, jamais un
   chiffre inventé. Rien à corriger dans `app/`.
2. **La requête de l'historique prend TOUS les codes du rapport** (`get_history` partage la
   requête et le cache du positionnement complet). Avec 17 contrats Disaggregated, elle ne
   partage son cache qu'avec un positionnement demandé sur les 17 ; un positionnement sur
   cinq contrats a désormais sa propre clé. Le défaut du MCP (`contracts` absent) les prend
   tous : rien ne change pour lui. Un test le disait avec une liste de cinq, il dit
   maintenant « tous les contrats du rapport ».
3. **Taille (C6)** : le positionnement complet (21 contrats) pèse **14 299 octets** au
   format compact, contre 6 414 pour les neuf d'avant — très loin des 200 Ko du plafond MCP.
   L'historique d'un contrat : 30 733 octets pour 171 rapports (PA). Lignes lues par requête
   Disaggregated : 2 872 dans le gel, sous la limite de 5 000 ; à 17 contrats × ~165.

## Trouvés dans le même jeu, NON ajoutés

| code | nom | pourquoi pas |
|---|---|---|
| `007601` | SOYBEAN OIL | aucune case CFTC au catalogue ; huile de soja vue par R163 (FAOSTAT) |
| `026603` | SOYBEAN MEAL | aucune case au catalogue |
| `054642` | LEAN HOGS | aucune case CFTC au catalogue |
| `001626` | WHEAT-HRSpring (MIAX) | 68 537 contrats, pas de symbole Yahoo ; hors de la liste demandée |

Les ajouter plus tard est une ligne de `CONTRACTS` et un test, rien d'autre.

## Limites

- `yahoo_symbol` de `CC` et `CT` est un repère : Yahoo ne sert **aucun** historique continu
  de cacao ni de coton (R159). Le positionnement, lui, vient de la CFTC et est complet.
- Aucune lecture causale ni verdict : le percentile est une mesure (net actuel dans ses
  trois dernières années), comme pour les neuf contrats d'avant.
- Le front n'est pas touché : les badges « CFTC » de Matières premières sont une ligne F
  à part, après cette livraison.
