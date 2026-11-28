# D60 — La carte du portefeuille contredit la page Marchés

Lu le **2026-11-28 vers 02:33 UTC**, après le déploiement de `#638` (D59), sur
les réponses servies à la même minute. Rejouable sur le gel
`macro-context-cotation.json` :

    python -m scripts.measure_macro_context_cotation

Critère : cours à plus de 0,05 % ou variation à plus de 0,05 point.

**6 symboles contredits sur 8.**

| | `/portfolio/macro-context` | pages Marchés |
|---|---|---|
| Brent `BZ=F` | −3,98 % | +0,22 % |
| Gaz naturel `NG=F` | +6,79 % | −4,57 % |
| DAX | 25 215,52 (+2,08 %) | 25 441,24 (+0,90 %) |
| FTSE 100 | 10 609,30 (+1,75 %) | 10 698,81 (+0,84 %) |
| Cuivre `HG=F` | +5,03 % | +3,30 % |
| Or `GC=F` | +3,75 % | +2,91 % |

`^GSPC` et `CL=F` s'accordaient.

Cause : `get_yahoo_quote` gardait le raccourci écarté par D59 (historique cinq
jours, `closes[-2]`). Règle : la route lit `get_yahoo_quote_enriched`, la
cotation des pages Marchés (R1 de `marches-variation.md`, retenue 32/32) ; le
second chemin est supprimé. Prix : un historique d'un an par symbole au lieu de
cinq jours, huit symboles au plus aujourd'hui, réponse cachée 5 min.
