# Filtre sectoriel charia — la fiche de décision du lot 3

Le lot 3 de `docs/chantiers.md` sert les filtres de deux méthodologies publiées,
**côte à côte et jamais mêlées** : MSCI Islamic Index Series (décembre 2025,
`docs/sources/msci-islamic-index-series-methodology-2025-12.md`) et S&P
Shariah Indices (décembre 2026,
`docs/sources/sp-shariah-indices-methodology-2026-12.md`). Ce n'est pas un
avis : chaque seuil est une citation, page donnée. Daoudi vérifie lui-même le
statut Musaffa au moment de décider (doctrine, règle 7).

Découpage : 3-0 (mesure, `docs/phase0/filtre-sectoriel.md`), 3-1a (le calcul
des ratios), 3-1b (route et outil MCP), 3-2 (les activités exclues), 3-3 (les
deux screeners).

## 3-1a — les ratios financiers, module pur

`app/services/shariah_ratios.py`. Ce que la mesure de 3-0 et la relecture des
deux PDF (2026-12-28) ont tranché :

- **Deux dénominateurs, deux lectures.** MSCI divise par l'actif total (p. 6),
  S&P par la capitalisation moyenne de 36 mois (p. 7). Sur `TMDX`, la même dette
  pèse 48,60 % de l'actif (au-delà de la zone de sortie MSCI, 35 %) et 14,84 %
  de la capitalisation (sous le maximum S&P, 30 %).
- **Seuils servis tels que publiés** : MSCI p. 7 — marge d'entrée 30 / 30 / 46 %,
  seuil 33,33 / 33,33 / 70 %, zone de sortie 35 / 35 % / aucune ; « do not
  exceed » met la borne du côté conforme. S&P p. 7 — maximum strict de 30 %
  (« < 30 % ») et tampon de deux points.
- **Une position par ratio, aucun statut d'ensemble.** Le statut exige l'état à
  la revue précédente, trois revues consécutives et, chez MSCI, la moyenne des
  quatre derniers rapports ; il exige aussi le filtre d'activité (3-2). Rien de
  cela n'est servi, et la réponse le dit (`not_served`).
- **La capitalisation se dérive chez nous** : clôture de fin de mois non ajustée
  des dividendes × dernier nombre d'actions connu, à l'échelle des divisions.
  Les pointes de `get_shares_full` s'écartent (règle `spikes` de la sonde, que
  la sonde importe désormais) : la moyenne de RIO baisse de 0,78 %, sa dette
  passe de 19,31 % à 19,46 % de la capitalisation.
- **Moins de 36 mois de cotation : dénominateur S&P `null`**, raison
  `fewer_than_36_months_listed`, premier mois et nombre de mois servis (TTAN 24,
  NAVN 14). Le texte S&P n'en dit rien ; MSCI M-Series moyenne les mois
  disponibles (p. 6), mais ce n'est pas la série servie.
- **Devises** : un ratio S&P divise une ligne de bilan par une capitalisation
  cotée. Comptes et cours dans deux devises (un ADR) : `null` nommé, aucune
  conversion. MSCI divise deux lignes du même bilan et n'est pas touché.
- **Les loyers dans la dette** : `Total Debt` de Yahoo les compte (EOG, 589 M
  sur 8 408 M) ; ni MSCI (p. 6) ni S&P (p. 7) ne disent s'ils entrent. Écrit
  dans la réponse, pas tranché.
- **Information manquante = `null` avec la ligne nommée**, jamais « non
  conforme ». MSCI (p. 4 §2) la compte comme une exclusion : la réponse le dit.
- **Part des produits d'intérêts** servie sous ce nom, minorant de la tolérance
  de 5 % qui, elle, ne se calcule pas (aucune source ne sert le revenu des
  activités interdites).

Vérifié : les onze titres du panel redonnent le tableau §2.1 de la Phase 0 à
deux décimales (RIO à part, pointe écartée), environ 4,2 Ko par titre en JSON
compact.
