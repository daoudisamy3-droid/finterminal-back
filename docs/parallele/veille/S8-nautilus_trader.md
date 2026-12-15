# S8 — nautechsystems/nautilus_trader

## Fiche d'identité (`gh api`, mesuré le 2026-12-15)

| Champ | Valeur mesurée |
|---|---|
| Dépôt | `nautechsystems/nautilus_trader` |
| Licence (`.license.spdx_id`) | **LGPL-3.0** — vérifié dans `LICENSE` (« GNU LESSER GENERAL PUBLIC LICENSE Version 3 ») et dans `python/pyproject.toml` (`license = "LGPL-3.0-only"`) |
| Archivé | non |
| Étoiles | 32 347 |
| Taille | 342 722 Ko (≈ 335 Mo) |
| Langage | **Rust** |
| Issues ouvertes | 119 |
| Branche par défaut | `develop` |
| **Dernier commit `develop`** | **2026-12-15T08:23:29Z** (le matin même) |
| CI | 2 500 exécutions ; dernière = `build` en cours au 2026-12-15T09:26:08Z |
| Version | `2.0.0rc12` |
| Python exigé | **`>=3.13,<3.16`** |

Gitingest ciblé : `-i "README.md" -i "pyproject.toml" -i "nautilus_trader/backtest/engine.pyx"` → 92 fichiers (tous les README de `crates/`), 114,4k tokens.

## Ce qu'il fait vraiment

Moteur de trading **événementiel à la nanoseconde**, noyau Rust, Python en couche de pilotage via PyO3. Le même code de stratégie tourne en backtest et en production. Son objet est la **qualité d'exécution** : carnet d'ordres (`crates/data/src/engine/book.rs`), types d'ordres avancés (IOC, FOK, GTD, OCO, OUO, OTO, icebergs, post-only, reduce-only), moteur d'appariement, réconciliation.

Les intégrations lues dans les 92 README disent pour quel métier il est fait : Binance, Bybit, OKX, Kraken, Coinbase, dYdX, Hyperliquid, Deribit, Polymarket, **Betfair (paris sportifs)**, blockchain/DeFi, plus Interactive Brokers, Databento et Tardis. C'est un moteur de marchés rapides, pas un moteur de charte longue.

Multi-devises : **oui**, mesuré — `crates/portfolio/README.md` l. 7016 « Multi-currency support: Currency conversion and cross-currency risk exposure analysis », et `crates/backtest/src/modules/fx_rollover.rs`.

## Schéma (GitDiagram, `https://gitdiagram.com/nautechsystems/nautilus_trader`)

Obtenu. Cinq groupes : *System runtime core* (`crates/system/src/trader.rs`, `controller.rs`, `crates/portfolio/src/manager.rs`, `crates/execution/src/order_manager/manager.rs`, `python/nautilus_trader/analysis/tearsheet.py`) — *Backtest simulation* (`crates/backtest/src/engine.rs`, `config.rs`, `node.rs`, `result.rs`, `modules/mod.rs`, **`modules/fx_rollover.rs`**) — *Data and persistence* (moteur de données, agrégation de barres, carnet, streaming, DeFi, catalogue Parquet, stockage objet) — *Network transport* (WebSocket, HTTP) — *Venue adapters* (Binance, blockchain, Derive, dYdX).
Recoupé : le groupe « Backtest simulation » existe bel et bien, mais il n'y a **aucun** nœud d'univers, d'actions d'entreprise ou de sélection de titres. Le seul module de simulation nommé est le report de change (`fx_rollover`), qui est une mécanique de FX, pas d'actions.
*Mesure HTTP non disponible.*

## Les trois portes

- **Porte A — Accès : OUVERTE.** Roues précompilées, aucun toolchain Rust exigé (« No Rust toolchain is required to install prebuilt wheels »). Les adaptateurs de place demandent des clés, mais aucun n'est imposé pour un backtest.
- **Porte B — Utilité : FERMÉE.** Mesure décisive : **0 occurrence du mot « dividend »** dans les 114,4k tokens ingérés (92 README de `crates/` + `python/pyproject.toml` + moteur de backtest). Aucun composant d'actions d'entreprise, aucune base d'actifs avec dates de vie, aucune sélection d'univers d'actions. S8 demande « données point-in-time sans biais du survivant, univers tel qu'il existait à chaque date » et « dividendes » : ces deux cases n'ont **aucun** composant en face. Ce que Nautilus calcule — comment un ordre se serait rempli dans un carnet, à la nanoseconde — n'est pas ce que la case demande pour une charte à vingt lignes rééquilibrée une fois par trimestre sur dix ans.
- **Porte C — Licence :** LGPL-3.0-only. Ni absente, ni AGPL, ni GPL pleine. L'usage comme bibliothèque non modifiée par un service est permis ; en revanche le noyau est une **roue Rust compilée**, donc tout correctif de notre part impliquerait de recompiler, c'est-à-dire de redistribuer une bibliothèque modifiée, avec l'obligation de publication qui va avec. Porte non fermée, mais à noter. *Sans objet ici : la porte B a déjà décidé.*

## Note sur 20

**Non totalisée.** Porte B fermée, et la grille interdit de noter ce qu'une porte a fermé. Ce serait d'ailleurs injuste au classement : c'est un excellent moteur, pour un autre métier.

## Décision

**ÉCARTÉ** — porte B. Raison écrite : 0 occurrence de « dividend » dans 114,4k tokens, aucun composant d'univers point-in-time, et une liste d'intégrations (Binance, Bybit, OKX, dYdX, Hyperliquid, Polymarket, Betfair) qui dit sans ambiguïté qu'il est bâti pour les places rapides et les dérivés, pas pour une charte actions à horizon 3 à 10 ans. Le réserver, s'il y a un jour un besoin de simulation d'exécution fine.

## Ce que la fiche ne prouve pas

- Non installé, non exécuté.
- L'absence de dividendes est une **mesure négative sur un échantillon ciblé** : tous les README de `crates/`, `python/pyproject.toml`, et le moteur de backtest. Je n'ai pas ingéré les 335 Mo de code Rust. Il est possible qu'un traitement d'actions d'entreprise existe sans être documenté dans un README — mais s'il n'est documenté nulle part, il n'est pas utilisable.
- `nautilus_trader/backtest/engine.pyx` demandé à Gitingest n'existe plus sous ce chemin en v2 (le moteur est passé en Rust, `crates/backtest/src/engine.rs`) : ce fichier précis n'a pas été lu.
- La lecture de la LGPL est littérale, pas juridique.
- Python `>=3.13,<3.16` est **compatible** avec le `3.13` du back : ce point ne lui est pas reproché.
