# EDINET API (Japon) — sources lues

Téléchargées le **2026-12-13** (UTC), sans compte ni clé. Les fichiers ne sont pas
commités.

| document | URL | SHA-256 | date que le document se donne |
|---|---|---|---|
| EDINET API 仕様書 (Version 2), 97 pages | `https://disclosure2dl.edinet-fsa.go.jp/guide/static/disclosure/download/ESE140206.pdf` | `20b20e00739edf3a04d3dbd93ad55c06b1fb6fbb30375b5f06faae1e18c899b7` | « à la date de juin 2026 » (p. 2) |
| EDINET 利用規約 (conditions d'utilisation) | `https://disclosure2dl.edinet-fsa.go.jp/guide/static/disclosure/WZEK0030.html` | `f34b961a1af93a2f431e08ecc7045bb500de4c1d860e0f7ba6981588458c5ad7` | version en vigueur le 11/12/2026 (令和8年12月11日) |

Copyright : Agence des services financiers du Japon (金融庁). Les pages citées sont
celles du fichier PDF. Les passages sont résumés en français, pas traduits mot à mot.

## Conditions d'utilisation

- **I** : le contenu du site est réutilisable par tous sous la « Public Data License »
  1.0 (PDL1.0). Source à citer ; une modification se signale, avec son auteur.
- **I 1.4** : hors licence, les logos, la taxonomie EDINET et le formulaire Excel des
  déclarations de grandes participations.
- **II 2.2** : l'extraction automatique des pages est **interdite** ; la machine passe
  par l'API.
- **II 2.1** : l'accès peut être limité selon la charge.
- **III 3.2** : interdits, les accès massifs en peu de temps ; suspension sans préavis.
- **III 3.3** : aucune garantie, arrêt possible sans préavis.

## Spécification

- **p. 10** : l'API ne sert que les documents encore consultables. Une période
  prolongée est écrite pour trois types de rapports (annuels et semestriels : 5 + 5 ans ;
  trimestriels : 3 + 7 ans). **La durée des déclarations de grandes participations
  n'y est pas écrite.**
- **p. 18 à 26** : la clé demande un compte (adresse e-mail et mot de passe), une
  authentification à deux facteurs par **SMS ou appel vocal**, puis des coordonnées
  dont un numéro de téléphone. Le numéro accepte un indicatif étranger.
- **p. 44-45** : la liste des dépôts se demande **par date** (`documents.json?date=…`),
  sur 10 ans au plus. Aucun paramètre de société.
- **p. 52** : chaque dépôt porte `secCode` (code boursier du déposant) et, pour les
  grandes participations, `issuerEdinetCode` (la société détenue).
- **p. 75-76** : appels depuis un navigateur refusés (pas de CORS) : lecture côté
  serveur seulement.
- **p. 81** : un document se télécharge en ZIP XBRL (`type=1`), PDF (2), pièces jointes
  (3), anglais (4) ou **CSV** (5).
- **p. 88** : `429` si trop de requêtes. **Aucun quota chiffré** n'a été trouvé dans la
  spécification.
