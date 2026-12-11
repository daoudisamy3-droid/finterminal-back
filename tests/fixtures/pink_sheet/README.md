# Fixtures du Pink Sheet (Banque mondiale) — chantier Parallèle P14

- **`CMO-Monthly-2026-12-02.xlsx`** — le classeur RÉEL, millésime du
  **2 décembre 2026** (`Updated on December 02, 2026`, `Last-Modified: Wed, 02
  Dec 2026 20:08:47 GMT`), 588 632 octets, lu depuis
  `thedocs.worldbank.org/.../74e8be41…-0050012026/`. Il porte **71 séries
  nommées sur 89 colonnes**, **803 périodes de 1960M01 à 2026M11**, les **trois
  marqueurs d'absence** (`…` 6 338 fois, `...` 84, `#VALUE!` 4), **quatre
  cellules exactement nulles** et **107 notes de définition dont 45 étoilées**.

  Le classeur est gardé BRUT : un `.xlsx` est déjà un zip, le compresser ne
  gagne que 5 %. Il est figé — c'est un millésime, pas un flux — donc les
  nombres épinglés par les tests ne bougeront pas tant qu'on ne le remplace pas
  exprès. Le remplacer change les nombres attendus : c'est voulu.

- **`commodity-markets-page.html.gz`** — la page d'atterrissage réelle
  (56 195 octets, HTTP 200), qui porte le lien courant. Elle sert à vérifier la
  DÉCOUVERTE d'URL, qui est la décision centrale du lot : trois identifiants de
  document répondent 200 et deux sont périmés de 12 et 24 mois.

Mesures : `docs/phase0/parallele-pink-sheet.md`.
