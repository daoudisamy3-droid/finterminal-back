# R49-0 — Expositions Fama-French du portefeuille : quelle fenêtre, quelle stabilité ?

Décision de Daoudi (`#416`, 2026-11-20) : **option B** — les expositions seules,
jamais d'alpha, les deux familles de facteurs (américaine et pays développés)
côte à côte, le retard de publication dit en clair. Cette Phase 0 tranche ce que
le ticket laissait ouvert : **sur quelle fenêtre** estimer, et **est-ce que les
chiffres tiennent d'un mois à l'autre**. Aucune ligne dans `app/` avant elle.

    python -m scripts.measure_fama_french_expositions --fetch   # relit les sources, écrit le gel
    python -m scripts.measure_fama_french_expositions           # rejoue sur le gel, sans réseau

Gel : `docs/phase0/fama-french-expositions-gel.json`. Sortie :
`docs/phase0/fama-french-expositions.json`. Codes : 0 mesure faite, 3 gel absent
ou source muette (rien d'écrit).

## Protocole, fixé AVANT la lecture des résultats

**Entrées.**

- Poids : ceux de `portfolio_risk` (MCP, `as_of` 2026-11-19, bloc USD, clôture),
  AIXA et AIXA.DE réunies (même sous-jacent) : TMDX 26,82 %, TTAN 25,39 %,
  AIXA.DE 20,01 %, EOG 16,20 %, RIO 11,57 %. **Poids du jour appliqués en
  arrière**, comme la VaR de `portfolio_risk` : la question est « à quoi le
  portefeuille d'AUJOURD'HUI est-il exposé », pas « comment a-t-il été tenu ».
- Rendements : clôtures ajustées (même règle `source_adj_close` que le dépôt),
  en USD — AIXA.DE convertie au cours EUR/USD de la même source. Séances
  communes aux cinq titres seulement.
- Facteurs : Kenneth R. French Data Library, fichiers quotidiens
  `F-F_Research_Data_5_Factors_2x3_daily`, `F-F_Momentum_Factor_daily`
  (famille **US**), `Developed_5_Factors_Daily`, `Developed_Mom_Factor_Daily`
  (famille **Développés**). Rendement excédentaire = rendement − `RF` du fichier
  de la famille.
- Modèle : moindres carrés, six expositions (marché, SMB, HML, RMW, CMA, Mom) +
  constante, erreurs-types robustes **HC1**. La constante est estimée (sinon les
  pentes sont biaisées) mais **jamais rapportée**.

**Fenêtres comparées** : `W126` (126 séances, ~6 mois), `W252` (252 séances,
~1 an), `TOUT` (toutes les séances communes depuis le 2024-12-13).

**Dates d'estimation** : chaque fin de mois où le fichier de facteurs a des
séances, de **2025-12-31 à la dernière fin de mois publiée** — dix points si la
bibliothèque s'arrête au 2026-09-30. Mêmes dates pour les trois fenêtres et les
deux familles.

**Critères, par fenêtre et par famille :**

- **C1 — précision** : à la dernière date, demi-largeur moyenne des IC à 95 %
  des six expositions **≤ 0,30**. Au-delà, l'intervalle couvre l'essentiel de
  l'échelle habituelle d'une exposition de style (−1 à +1).
- **C2 — stabilité** : sur tous les écarts d'un mois au suivant (6 expositions ×
  9 écarts), part des écarts **plus grands que la demi-largeur de l'IC du mois
  précédent ≤ 10 %**. Un chiffre qui sort de son propre intervalle plus d'une
  fois sur dix ne se lit pas comme un portrait.
- **C3 — pas de bascule** : aucune exposition significative (|t| > 1,96) un
  mois et significative de **signe opposé** le mois suivant. Zéro toléré.

**Règle de décision, écrite d'avance** : on retient la fenêtre **la plus courte**
qui passe C1, C2 et C3 **dans les deux familles** (plus courte = plus proche du
portefeuille d'aujourd'hui, dont les poids sont appliqués en arrière). Si aucune
ne passe, on ne sert rien : la ligne passe `BLOQUÉ` avec la mesure, et la
question revient à Daoudi.

**Mesures annexes, sans critère** : date de la dernière séance de chaque fichier
et retard en jours à la lecture ; écart US contre Développés à la dernière date
(expositions dont la significativité diffère) ; R².

## Résultats — lecture du 2026-11-20 (gel `fetched_at` dans le fichier)

**Sources.** Les quatre fichiers s'arrêtent au **2026-09-30** : **51 jours** de
retard à la lecture. Portefeuille : 474 rendements communs (2024-12-13 →
2026-11-18), dont **439** couverts par les facteurs. Dix dates d'estimation, du
2025-12-30 au 2026-09-30 (Francfort est fermée le 31 décembre : la dernière
séance commune de 2025 est le 30 — le premier passage du script l'avait perdue,
corrigé en comparant au mois).

**Alignement des périodes.** Un rendement du portefeuille va d'une séance
commune aux cinq titres à la suivante ; il enjambe donc les jours où une seule
des deux places est ouverte. Le facteur est cumulé sur la MÊME période : 8
rendements sur 439 couvrent plusieurs jours de facteurs US, 22 plusieurs jours
de facteurs Développés. Le premier passage (et la mesure du ticket `#416`)
appariait un rendement de deux jours à un facteur d'un jour ; corrigé, les
expositions bougent au plus de 0,02 et aucun critère ne change de sens.

| famille | fenêtre | C1 (≤ 0,30) | C2 (≤ 10 %) | C3 (0) | passe |
|---|---|---|---|---|---|
| US | W126 | 0,478 | 1,9 % | 0 | non (C1) |
| US | W252 | 0,343 | 0 % | 0 | non (C1) |
| US | TOUT (439) | **0,234** | 0 % | 0 | **oui** |
| Développés | W126 | 0,775 | 0 % | 0 | non (C1) |
| Développés | W252 | 0,495 | 0 % | 0 | non (C1) |
| Développés | TOUT (439) | **0,353** | 0 % | 0 | **non (C1)** |

**Décision, par la règle écrite d'avance : aucune fenêtre ne passe dans les deux
familles, donc rien n'est servi.** La famille US passe sur `TOUT` ; la famille
Développés, que l'option B exige à côté, est trop imprécise sur toutes les
fenêtres. Servir la seule famille US reviendrait à choisir la famille, ce que
l'option B exclut (le ticket `#416` avait mesuré que ce choix déplace la
réponse).

**À la dernière date, fenêtre `TOUT`** (exposition ± demi-IC 95 %, HC1) :

| exposition | US | Développés |
|---|---|---|
| marché | 0,68 ± 0,16 | 0,93 ± 0,23 |
| SMB | **+0,42** ± 0,29 | +0,18 ± 0,38 (non sign.) |
| HML | −0,40 ± 0,26 | −0,69 ± 0,40 |
| RMW | −0,28 ± 0,25 | −0,61 ± 0,49 |
| CMA | −0,05 ± 0,31 (non sign.) | −0,09 ± 0,44 (non sign.) |
| Mom | −0,22 ± 0,14 | −0,36 ± 0,17 |
| R² | 0,33 | 0,32 |

**Ce que C2 ne dit pas** : sur des fenêtres qui se recouvrent à plus de 80 %
d'un mois au suivant, un écart mensuel plus grand que l'IC est presque
impossible ; C2 à 0 % ne prouve donc qu'une absence de saut, pas une stabilité
de fond. Le glissement lent se lit dans la série `TOUT` : marché Développés de
1,05 (fin 2025) à 0,93 (septembre 2026), HML US de −0,18 à −0,40. C3 (aucune
bascule de signe significative) est, lui, informatif.

**Quand la famille Développés passerait-elle C1 ?** Projection, pas mesure (la
demi-largeur supposée en 1/√n) : **608 séances** sur `TOUT`, soit 169 de plus
que les 439 actuelles, environ **huit mois de facteurs publiés** au rythme de
20 séances communes par mois — des facteurs couvrant jusqu'à juin 2027, publiés
vers l'été 2027. Les fenêtres glissantes ne passeraient jamais (W252 en
exigerait 687). D'où la commande de déblocage : relancer `--fetch` puis la
mesure après chaque publication mensuelle de la bibliothèque, et ne coder R49-1
que le jour où `fenetre_retenue` n'est plus `null`.
