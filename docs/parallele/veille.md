# Parallèle — la Veille, transcrite depuis l'artefact

Transcription du 2026-12-15 (ligne **R95**, ticket `#1096`) de l'onglet « Veille » de
l'artefact [« Parallèle »](https://claude.ai/artifact/JvMdW5PbKMEZmcdKnAy1GG).

## La mesure qui corrige le README de ce dossier

Le [`README.md`](README.md) affirme, depuis le 11/12, que l'extraction vidéo
« **A DEJA EU LIEU** », avec « 43 dossiers, dont 36 reels traités le 24/10/2026 ».
**C'est faux, et dans l'autre sens que la première erreur.** Mesuré le 2026-12-15 en
lisant `meta.source` de chaque dossier de `~/claude-watch/library/` et en le comparant
aux 116 liens de l'artefact :

| mesure | valeur |
| --- | ---: |
| liens de l'artefact | **116** (99 Instagram, 17 YouTube) |
| dossiers dans `~/claude-watch/library/` | **43** |
| **liens de l'artefact réellement traités** | **9** |
| liens jamais traités | **107** (90 IG, 17 YT) |
| dossiers de la bibliothèque **absents** de la liste de l'artefact | **27** |

Les 36 reels du 24/10 **sont un autre lot** : 27 d'entre eux ne figurent pas dans
l'artefact. La bibliothèque et la boîte de dépôt ne se recouvrent qu'à **7.8 %**.

**Ce que cette erreur enseigne, et c'est la troisième fois sur ce dossier** : le README
avait d'abord conclu à une impossibilité (« les reels restent non analysés »), puis s'était
corrigé en « c'était déjà fait », sans jamais compter. Les deux fois, la conclusion a précédé
la mesure. **Un dossier qui existe ne prouve pas que la liste est traitée ; seule la
comparaison clé par clé le prouve.** C'est la même famille que « un 200 ne prouve rien ».

## Statuts

**à analyser** → **trié** → **analysé** → décision **retenu**, **partie gratuite**,
**s'inspirer**, **notion** ou **écarté**, toujours avec la mesure ou la raison.

## V1 · Boîte de dépôt — les 116 liens

Lot du 10/12/2026 : 17 vidéos YouTube et 99 reels Instagram (116 liens reçus, doublons
retirés, paramètres de suivi supprimés). **Les colonnes « Contexte » et « Compte » ne disent
rien du contenu : c'est le tri qui le dira.**

La colonne **claude-watch** porte le dossier de la bibliothèque quand le lien y est déjà,
et `—` sinon. C'est la seule colonne mesurée de ce tableau.

### Liens Instagram · 99 reels et publications

| # | Compte | Lien | claude-watch | Statut |
| --- | --- | --- | --- | --- |
| IG-1 | `rick_knd` | [DgSh0zfhO2m](https://www.instagram.com/rick_knd/reel/DgSh0zfhO2m/) | — | à analyser |
| IG-2 | `rick_knd` | [DgPhkbXxwuF](https://www.instagram.com/rick_knd/reel/DgPhkbXxwuF/) | — | à analyser |
| IG-3 | `sebastien_heilig` | [DgMiPadhdvD](https://www.instagram.com/sebastien_heilig/reel/DgMiPadhdvD/) | — | à analyser |
| IG-4 | `trygapodox` | [DgvgYXiMUwY](https://www.instagram.com/trygapodox/reel/DgvgYXiMUwY/) | — | à analyser |
| IG-5 | `trygapodox` | [DgvFyVJMqd0](https://www.instagram.com/trygapodox/reel/DgvFyVJMqd0/) | — | à analyser |
| IG-6 | `kara_trading_tools` | [DgX7EsnRRto](https://www.instagram.com/kara_trading_tools/reel/DgX7EsnRRto/) | — | à analyser |
| IG-7 | `trygapodox` | [DgvdRIJsVzn](https://www.instagram.com/trygapodox/reel/DgvdRIJsVzn/) | — | à analyser |
| IG-8 | `trygapodox` | [DgvlMNVseQT](https://www.instagram.com/trygapodox/reel/DgvlMNVseQT/) | — | à analyser |
| IG-9 | `kokabuildsf` | [Dgs7opMOLlf](https://www.instagram.com/kokabuildsf/reel/Dgs7opMOLlf/) | — | à analyser |
| IG-10 | `trygapodox` | [DgvdJelsnMB](https://www.instagram.com/trygapodox/reel/DgvdJelsnMB/) | — | à analyser |
| IG-11 | `trygapodox` | [DgvFdoJM7nm](https://www.instagram.com/trygapodox/reel/DgvFdoJM7nm/) | — | à analyser |
| IG-12 | `corentin_macrotrader` | [DgubPQTAxfb](https://www.instagram.com/corentin_macrotrader/reel/DgubPQTAxfb/) | — | à analyser |
| IG-13 | `quantbryan` | [Dgt3k3IBLsi](https://www.instagram.com/quantbryan/reel/Dgt3k3IBLsi/) | — | à analyser |
| IG-14 | `corentin_macrotrader` | [Dgp8DHnhqcy](https://www.instagram.com/corentin_macrotrader/reel/Dgp8DHnhqcy/) | — | à analyser |
| IG-15 | `letradersuisse` | [Dgr0fTnI2gt](https://www.instagram.com/letradersuisse/reel/Dgr0fTnI2gt/) | — | à analyser |
| IG-16 | `letradersuisse` | [Dgo4WjKxMw1](https://www.instagram.com/letradersuisse/reel/Dgo4WjKxMw1/) | — | à analyser |
| IG-17 | `marc.kaz` | [DbEK3bustQ7](https://www.instagram.com/marc.kaz/reel/DbEK3bustQ7/) | — | à analyser |
| IG-18 | `its.aimall` | [Dgdub1LMt3U](https://www.instagram.com/its.aimall/reel/Dgdub1LMt3U/) | — | à analyser |
| IG-19 | `madamet3ch` | [DeFLWnWt0IZ](https://www.instagram.com/madamet3ch/reel/DeFLWnWt0IZ/) | — | à analyser |
| IG-20 | `automatise_avec_igor` | [DgaekXzQH6X](https://www.instagram.com/automatise_avec_igor/reel/DgaekXzQH6X/) | — | à analyser |
| IG-21 | `club.automatise` | [Dgb-MFwt6ND](https://www.instagram.com/club.automatise/reel/Dgb-MFwt6ND/) | — | à analyser |
| IG-22 | `finovaterminal` | [DgafYHlME6K](https://www.instagram.com/finovaterminal/reel/DgafYHlME6K/) | — | à analyser |
| IG-23 | `maxjohnscn` | [DgX-yokoFx7](https://www.instagram.com/maxjohnscn/reel/DgX-yokoFx7/) | — | à analyser |
| IG-24 | `one.good.click` | [DgVYUpfP3BO](https://www.instagram.com/one.good.click/reel/DgVYUpfP3BO/) | — | à analyser |
| IG-25 | `startscalr_sohum` | [DgRI77st1xo](https://www.instagram.com/startscalr_sohum/reel/DgRI77st1xo/) | — | à analyser |
| IG-26 | `anana.fx` | [DgVpDjxJGF0](https://www.instagram.com/anana.fx/reel/DgVpDjxJGF0/) | — | à analyser |
| IG-27 | `club.automatise` | [DgUg_CtAO98](https://www.instagram.com/club.automatise/reel/DgUg_CtAO98/) | — | à analyser |
| IG-28 | `quentin.iai` | [DgVRknUCSMO](https://www.instagram.com/quentin.iai/reel/DgVRknUCSMO/) | — | à analyser |
| IG-29 | `arun.caio` | [DgVa683IahR](https://www.instagram.com/arun.caio/reel/DgVa683IahR/) | `2026-12-06-video-by-arun-caio-b379` | **trié** (notes présentes) |
| IG-30 | `sebastien_heilig` | [DgUleZDu3fz](https://www.instagram.com/sebastien_heilig/reel/DgUleZDu3fz/) | — | à analyser |
| IG-31 | `setuprush` | [DgTY-ZVSdO4](https://www.instagram.com/setuprush/reel/DgTY-ZVSdO4/) | — | à analyser |
| IG-32 | `byswergiu` | [DgDKHPdtxb0](https://www.instagram.com/byswergiu/reel/DgDKHPdtxb0/) | — | à analyser |
| IG-33 | `0xloucash` | [DgTJkbFomT-](https://www.instagram.com/0xloucash/reel/DgTJkbFomT-/) | — | à analyser |
| IG-34 | `quantafalcon` | [DgF7ympRung](https://www.instagram.com/quantafalcon/reel/DgF7ympRung/) | — | à analyser |
| IG-35 | `consti.in.tech` | [DgIiEHfx5cH](https://www.instagram.com/consti.in.tech/reel/DgIiEHfx5cH/) | — | à analyser |
| IG-36 | `consti.in.tech` | [DgSzBPJxCoz](https://www.instagram.com/consti.in.tech/reel/DgSzBPJxCoz/) | — | à analyser |
| IG-37 | `deltatrendtrading` | [DgTZ4esRJim](https://www.instagram.com/deltatrendtrading/reel/DgTZ4esRJim/) | — | à analyser |
| IG-38 | `sebastien_heilig` | [DgPHnYRsS1s](https://www.instagram.com/sebastien_heilig/reel/DgPHnYRsS1s/) | — | à analyser |
| IG-39 | `matteocourquin` | [DgNilBtJtaM](https://www.instagram.com/matteocourquin/reel/DgNilBtJtaM/) | — | à analyser |
| IG-40 | `localhostvicky` | [DgH0E7AuCTV](https://www.instagram.com/localhostvicky/reel/DgH0E7AuCTV/) | — | à analyser |
| IG-41 | `localhostvicky` | [DgKVwBtO9AY](https://www.instagram.com/localhostvicky/reel/DgKVwBtO9AY/) | — | à analyser |
| IG-42 | `kemet.capital` | [DgKN_20sMMW](https://www.instagram.com/kemet.capital/reel/DgKN_20sMMW/) | — | à analyser |
| IG-43 | `atizia.fr` | [DgAZlPOAb9I](https://www.instagram.com/atizia.fr/reel/DgAZlPOAb9I/) | — | à analyser |
| IG-44 | `abyane_nb` | [Df2Zi4AhaEW](https://www.instagram.com/abyane_nb/reel/Df2Zi4AhaEW/) | — | à analyser |
| IG-45 | `melvynxdev` | [Df_pn9nCQ1z](https://www.instagram.com/melvynxdev/reel/Df_pn9nCQ1z/) | — | à analyser |
| IG-46 | `matieregriseai` | [DgCv9F1mQKg](https://www.instagram.com/matieregriseai/reel/DgCv9F1mQKg/) | — | à analyser |
| IG-47 | `0xloucash` | [Df77hVHoII2](https://www.instagram.com/0xloucash/reel/Df77hVHoII2/) | — | à analyser |
| IG-48 | `darshcoded` | [Df7jPVGPf8U](https://www.instagram.com/darshcoded/reel/Df7jPVGPf8U/) | — | à analyser |
| IG-49 | `lowcodepedro` | [DfbQvRvuGjg](https://www.instagram.com/lowcodepedro/reel/DfbQvRvuGjg/) | — | à analyser |
| IG-50 | `abyane_nb` | [DfurKZGtxDg](https://www.instagram.com/abyane_nb/reel/DfurKZGtxDg/) | — | à analyser |
| IG-51 | `guilhermemorais.ia` | [DfIN-0vhmh2](https://www.instagram.com/guilhermemorais.ia/reel/DfIN-0vhmh2/) | — | à analyser |
| IG-52 | `chrome._.knight` | [DfuzRILxQoB](https://www.instagram.com/chrome._.knight/reel/DfuzRILxQoB/) | — | à analyser |
| IG-53 | `abyane_nb` | [DfwLSi6h0OY](https://www.instagram.com/abyane_nb/reel/DfwLSi6h0OY/) | — | à analyser |
| IG-54 | `camicam.fx` | [Dfu_avlTavU](https://www.instagram.com/camicam.fx/reel/Dfu_avlTavU/) | — | à analyser |
| IG-55 | `ghiles.drb` | [DfKIC1blIot](https://www.instagram.com/ghiles.drb/reel/DfKIC1blIot/) | — | à analyser |
| IG-56 | `mario.ships` | [Dfsex1dxcb7](https://www.instagram.com/mario.ships/reel/Dfsex1dxcb7/) | — | à analyser |
| IG-57 | `sebastien_heilig` | [Dfoey33jHDz](https://www.instagram.com/sebastien_heilig/reel/Dfoey33jHDz/) | — | à analyser |
| IG-58 | `sebastien_heilig` | [DfrDI6aDFjt](https://www.instagram.com/sebastien_heilig/reel/DfrDI6aDFjt/) | — | à analyser |
| IG-59 | `de.code.dev` | [Dfl1rrXg3rw](https://www.instagram.com/de.code.dev/reel/Dfl1rrXg3rw/) | — | à analyser |
| IG-60 | `it_connect.fr` | [DfFmeTEJ2T_](https://www.instagram.com/it_connect.fr/reel/DfFmeTEJ2T_/) | — | à analyser |
| IG-61 | `ericdjav.ai` | [DfX83t1jXHT](https://www.instagram.com/ericdjav.ai/reel/DfX83t1jXHT/) | — | à analyser |
| IG-62 | `iaexploreria` | [DdrZ1MeuPmw](https://www.instagram.com/iaexploreria/reel/DdrZ1MeuPmw/) | — | à analyser |
| IG-63 | `bridgiportfolio` | [DfgRwbpICOB](https://www.instagram.com/bridgiportfolio/reel/DfgRwbpICOB/) | — | à analyser |
| IG-64 | `paul.automatise` | [DfejCn9gan7](https://www.instagram.com/paul.automatise/reel/DfejCn9gan7/) | — | à analyser |
| IG-65 | `club.automatise` | [DffXN7GCb6K](https://www.instagram.com/club.automatise/reel/DffXN7GCb6K/) | — | à analyser |
| IG-66 | `lafinancethique` | [DfHmNWAIUpn](https://www.instagram.com/lafinancethique/reel/DfHmNWAIUpn/) | — | à analyser |
| IG-67 | `_indialogue` | [DcY7QYWMXZz](https://www.instagram.com/_indialogue/reel/DcY7QYWMXZz/) | — | à analyser |
| IG-68 | `rational_edge` | [DfXFtTfh9LB](https://www.instagram.com/rational_edge/reel/DfXFtTfh9LB/) | — | à analyser |
| IG-69 | `chrispathway` | [DaF-8qhkQLA](https://www.instagram.com/chrispathway/reel/DaF-8qhkQLA/) | — | à analyser |
| IG-70 | `melvynxdev` | [DfenY1zmdfb](https://www.instagram.com/melvynxdev/reel/DfenY1zmdfb/) | — | à analyser |
| IG-71 | `club.automatise` | [DffCB_EChx_](https://www.instagram.com/club.automatise/reel/DffCB_EChx_/) | — | à analyser |
| IG-72 | `dryxio.us` | [DezC0QbOHEC](https://www.instagram.com/dryxio.us/reel/DezC0QbOHEC/) | — | à analyser |
| IG-73 | `protos_quant` | [DfcT64YIY7s](https://www.instagram.com/protos_quant/reel/DfcT64YIY7s/) | — | à analyser |
| IG-74 | `kara_trading_tools` | [Dey1PInOBoi](https://www.instagram.com/kara_trading_tools/reel/Dey1PInOBoi/) | — | à analyser |
| IG-75 | `club.automatise` | [DfaNEObGdKk](https://www.instagram.com/club.automatise/reel/DfaNEObGdKk/) | — | à analyser |
| IG-76 | `aupatraders` | [Db_Hj4GBRnl](https://www.instagram.com/aupatraders/reel/Db_Hj4GBRnl/) | — | à analyser |
| IG-77 | `_fluxmedia` | [DfZQP-GAbjz](https://www.instagram.com/_fluxmedia/reel/DfZQP-GAbjz/) | — | à analyser |
| IG-78 | `bridgiportfolio` | [DfYE71rI8Zu](https://www.instagram.com/bridgiportfolio/reel/DfYE71rI8Zu/) | — | à analyser |
| IG-79 | `nishantaqc` | [DfZSFS9BVJo](https://www.instagram.com/nishantaqc/reel/DfZSFS9BVJo/) | — | à analyser |
| IG-80 | `kara_trading_tools` | [DfFWCH0Rs1C](https://www.instagram.com/kara_trading_tools/reel/DfFWCH0Rs1C/) | — | à analyser |
| IG-81 | `evolving.ai` | [DfM0PZdgLr0](https://www.instagram.com/evolving.ai/reel/DfM0PZdgLr0/) | — | à analyser |
| IG-82 | `quantfinancetogo` | [DfIZiJGRrGI](https://www.instagram.com/quantfinancetogo/reel/DfIZiJGRrGI/) | — | à analyser |
| IG-83 | `arya.ip_` | [DfHhEOylUlo](https://www.instagram.com/arya.ip_/reel/DfHhEOylUlo/) | — | à analyser |
| IG-84 | `tradingstraty` | [DdRl-yRR_1h](https://www.instagram.com/tradingstraty/reel/DdRl-yRR_1h/) | — | à analyser |
| IG-85 | `chrisfrp_` | [DebkOCzNyGH](https://www.instagram.com/chrisfrp_/reel/DebkOCzNyGH/) | — | à analyser |
| IG-86 | `kara_trading_tools` | [Der6OE5pPtH](https://www.instagram.com/kara_trading_tools/reel/Der6OE5pPtH/) | — | à analyser |
| IG-87 | `italian_founder` | [De4wpL0RlhS](https://www.instagram.com/italian_founder/reel/De4wpL0RlhS/) | — | à analyser |
| IG-88 | `protos_quant` | [De4wIk1oRyg](https://www.instagram.com/protos_quant/reel/De4wIk1oRyg/) | — | à analyser |
| IG-89 | `quant_grad` | [DeG0mSRE2oc](https://www.instagram.com/quant_grad/reel/DeG0mSRE2oc/) | — | à analyser |
| IG-90 | `kara_trading_tools` | [De4QVl1PBhH](https://www.instagram.com/kara_trading_tools/reel/De4QVl1PBhH/) | — | à analyser |
| IG-91 | `ai.nxtlvl` | [De1nLc9yo1R](https://www.instagram.com/ai.nxtlvl/reel/De1nLc9yo1R/) | `2026-10-24-video-by-ai-nxtlvl-8df5` | **trié** (notes présentes) |
| IG-92 | `quantchics` | [DeCXBP_tyPg](https://www.instagram.com/quantchics/reel/DeCXBP_tyPg/) | `2026-10-24-video-by-quantchics-3073` | **trié** (notes présentes) |
| IG-93 | `cookin.code` | [DexAJOpiRrB](https://www.instagram.com/cookin.code/reel/DexAJOpiRrB/) | `2026-10-24-video-by-cookin-code-9062` | **trié** (notes présentes) |
| IG-94 | `neuron.machinelearning` | [DeljvbKIhQ-](https://www.instagram.com/neuron.machinelearning/reel/DeljvbKIhQ-/) | `2026-10-24-video-by-neuron-machinelearning-664b` | **trié** (notes présentes) |
| IG-95 | `quantfinancetogo` | [DeCw2yPRF6M](https://www.instagram.com/quantfinancetogo/reel/DeCw2yPRF6M/) | — | à analyser |
| IG-96 | `datasciencefoundry` | [DakfeihoYm0](https://www.instagram.com/datasciencefoundry/reel/DakfeihoYm0/) | `2026-10-24-video-by-datasciencefoundry-61c0` | **trié** (notes présentes) |
| IG-97 | `italian_founder` | [DewydSUIACH](https://www.instagram.com/italian_founder/reel/DewydSUIACH/) | `2026-10-24-video-by-italian-founder-bb96` | **trié** (notes présentes) |
| IG-98 | `paul.automatise` | [De08iXcDGyP](https://www.instagram.com/paul.automatise/reel/De08iXcDGyP/) | `2026-10-24-video-by-paul-automatise-8171` | **trié** (notes présentes) |
| IG-99 | `maxjohnscn` | [DezSD_iNcG7](https://www.instagram.com/maxjohnscn/reel/DezSD_iNcG7/) | `2026-10-24-video-by-maxjohnscn-bc64` | **trié** (notes présentes) |

### Liens YouTube · 17 vidéos

| # | Lien | Contexte | claude-watch | Statut |
| --- | --- | --- | --- | --- |
| YT-1 | [ZAYiEyaUk2M](https://www.youtube.com/watch?v=ZAYiEyaUk2M) | Lien partagé | — | à analyser |
| YT-2 | [h0hYYIGryJ4](https://www.youtube.com/watch?v=h0hYYIGryJ4) | Liste « À regarder plus tard » | — | à analyser |
| YT-3 | [TFn7Kr-xF8w](https://www.youtube.com/watch?v=TFn7Kr-xF8w) | Liste « À regarder plus tard » | — | à analyser |
| YT-4 | [cOT1TuPHaGY](https://www.youtube.com/watch?v=cOT1TuPHaGY) | Liste « À regarder plus tard » | — | à analyser |
| YT-5 | [gPsUvLen-Bs](https://www.youtube.com/watch?v=gPsUvLen-Bs) | Liste « À regarder plus tard » | — | à analyser |
| YT-6 | [fb3ajjr4-54](https://www.youtube.com/watch?v=fb3ajjr4-54) | Liste « À regarder plus tard » | — | à analyser |
| YT-7 | [B7u5269Hl6A](https://www.youtube.com/watch?v=B7u5269Hl6A) | Recherche « bloomberg via claude » | — | à analyser |
| YT-8 | [kHjqSmGRLTU](https://www.youtube.com/watch?v=kHjqSmGRLTU) | Recherche « bloomberg via claude » | — | à analyser |
| YT-9 | [t5hNoATc2Zo](https://www.youtube.com/watch?v=t5hNoATc2Zo) | Recherche « bloomberg via claude » | — | à analyser |
| YT-10 | [9szaHG5K7fY](https://www.youtube.com/watch?v=9szaHG5K7fY) | Recherche « bloomberg via claude » | — | à analyser |
| YT-11 | [sLmUHb4WloQ](https://www.youtube.com/watch?v=sLmUHb4WloQ) | Recherche « bloomberg via claude » | — | à analyser |
| YT-12 | [5zd7m3Rh5B0](https://www.youtube.com/watch?v=5zd7m3Rh5B0) | Recherche « bloomberg via claude » | — | à analyser |
| YT-13 | [BFtHDcP-nK8](https://www.youtube.com/watch?v=BFtHDcP-nK8) | Vidéo d'une playlist | — | à analyser |
| YT-14 | [FdqvAuHOQeE](https://www.youtube.com/watch?v=FdqvAuHOQeE) | Recherche « vibe code it quant » | — | à analyser |
| YT-15 | [i2X2IfXuOLQ](https://www.youtube.com/watch?v=i2X2IfXuOLQ) | Recherche « vibe code it quant » | — | à analyser |
| YT-16 | [eSP7PLTXNy8](https://www.youtube.com/watch?v=eSP7PLTXNy8) | Recherche « backlog finance claude code » | — | à analyser |
| YT-17 | [tBymRcoS2Fs](https://www.youtube.com/watch?v=tBymRcoS2Fs) | Recherche « backlog finance claude code » | — | à analyser |

### Messages privés transmis

**Vide.** Chaque message transmis sera ajouté ici, une ligne par message.

### Dépôts et sites directs

**Vide.** Cette table est vide **à bon droit** : le protocole V2 prévoit que les dépôts
soient extraits *depuis* les vidéos (étape 2), et l'extraction n'a eu lieu que pour
9 liens sur 116.

### Dépôts, sujets GitHub et services du 12/12/2026

> Première lecture faite dans la conversation le 12/12 (**page du dépôt seulement, sans
> GitDiagram ni Gitingest**) : elle oriente le tri, **elle ne remplace pas la grille P0**.
> Les pages « topics » sont des listes de dépôts : y retenir **au plus les cinq dépôts les plus
> utiles de chacune**, quel que soit leur nombre d'étoiles.

| # | Lien | Première lecture | Statut |
| --- | --- | --- | --- |
| GH-1 | `charlescol/real-time-market-data-system` | Reconstitue des carnets d'ordres en temps réel et calcule des indicateurs de microstructure. **Flux crypto uniquement** (KuCoin, Binance), pile lourde (Kubernetes, Kafka, Flink, Druid, Terraform), **0 étoile, licence non indiquée**. À lire pour son architecture et ses deux notes techniques, **pas à installer**. Rattaché au lot **P21**. | s'inspirer |
| GH-2 | `Robinson664/bemu` | Émulateur de l'API Bloomberg pour développer sans abonnement. **Les données sont fabriquées (un prix est un nombre aléatoire)**, aucune licence indiquée. N'apporte **aucune donnée réelle**. | écarté |
| GH-3 | `jurabek/BloombergTrader` | Interface .NET bâtie sur bemu, **deux commits**, sans licence, prix probablement récupérés par scraping. | écarté |
| GH-4 | `finmath/finmath-lib` | Bibliothèque Java **Apache 2.0** : Monte Carlo, modèles de taux, calibration de courbes (dont Nelson-Siegel), valorisation de dérivés. **Centrée sur les dérivés, hors périmètre** ; utile comme référence de formules de courbes. Maintenance à mesurer. | notion |
| GH-5 | `Boiler-Quant/finmath` | Bibliothèque C++ avec liaison Python : intérêts composés, options, volatilité glissante. **Licence AGPL-3.0**, 7 étoiles, gains de vitesse annoncés **sans mesure publiée**. Doublon de ce que le terminal calcule déjà. | écarté |
| GH-6 | `cosminchirita/sql-stock-market-data-warehouse` | **Non lu** (limite de lecture). Intérêt présumé : un modèle d'entrepôt de données boursières, à comparer au référentiel **S16** et à l'architecture **P16**. | à analyser |
| GH-7 | `jainil20/SQL---Finance-and-Market-Analysis` | **Non lu.** Probablement des requêtes d'analyse en SQL : utile seulement s'il apporte des requêtes réutilisables. | à analyser |
| GH-8 | `hong1yuan/market` (`data.sql`) | Un fichier SQL isolé : vérifier son schéma, **faible probabilité d'intérêt**. | à analyser |
| GH-9 | `wanghemath/Book-MathFinance` | Livre ou cours de mathématiques financières : matière de formation. | notion |
| GH-10 | `formal-applied-math/formal-mathfin` | Mathématiques financières formalisées : probablement de la recherche, pas un outil. À confirmer. | à analyser |

**GH-11 à GH-31 — pages de sujets à trier.** Chacune est une liste de dépôts ; **au plus cinq
retenus par page**.

`market-data` (filtres R et Java) · `market-data-analysis` · `real-time-analytics` ·
`sp500-real-time-data` · `real-time-data` · `stocks-data` · `stockmarketanalysis` ·
`realtimedatabase` · `forex-dashboard` · `forex-api` · `real-time-forex-data` (lien reçu avec
une coquille, corrigé) · `forex-data` · `data-analysis-sql` · `sql-analysis` · `sql-analytics` ·
`sql-data-analysis` · `financial-mathematics` (filtre Go).

Les sujets `marketing-analysis` et `marketing-analytics` portent sur **le marketing, pas sur les
marchés** : à confirmer puis probablement écartés.

### Services payants relevés

| Service | Ce qu'il propose | Gratuit ? | Décision |
| --- | --- | --- | --- |
| Quincy Data | Flux de données de marché ultra-rapides pour professionnels : hébergement à proximité des bourses, temps de précision, couverture mondiale annoncée. | **Aucune offre gratuite, aucun prix public**, contact commercial. | **écarté** : infrastructure de trading haute fréquence, sans intérêt pour un horizon de 3 à 10 ans. |
| Databento | Données de plus de 45 places, historiques et temps réel, **carnets d'ordres compris**. | **Non** pour le temps réel : abonnement obligatoire. Historique facturé au volume. **125 $ de crédits offerts, valables 6 mois, mais une carte bancaire est demandée à l'inscription.** | **à arbitrer** : **hors règle « sans carte »**. Le temps réel n'apporte rien à un investissement long terme. Seul usage défendable : un achat ponctuel d'historique profond, **décidé par Daoudi**, avec les crédits. |

---

## V2 · Protocole d'analyse

1. **Tri rapide d'abord**, vu le volume : pour chaque lien, **légende et transcription
   seulement**, puis une étiquette parmi **dépôt ou outil**, **notion ou cours**, **doublon**
   (même dépôt déjà vu ailleurs) ou **sans intérêt**. Statut « trié ». **Seuls les deux premiers
   passent à l'analyse complète.**
2. **Vidéo** : claude-watch télécharge le reel, transcrit l'audio, lit les images (texte à
   l'écran, captures de code, URL affichées) et la légende. Sortie : **résumé en cinq lignes,
   liste de tous les dépôts, outils, sites et noms cités, avec l'instant de la vidéo où ils
   apparaissent**.
3. **Message privé** : extraire tous les liens ; suivre les raccourcisseurs ; **ignorer tout lien
   qui demande une connexion, un paiement ou un téléchargement d'exécutable hors GitHub**.
4. **Dépôt** : GitDiagram (version Markdown) et Gitingest lancé **hors de l'environnement du
   back**, puis la grille [P0](P0.md) sur 20.
5. **Contrôle commercial, obligatoire** : licence du dépôt (MIT, Apache, BSD, GPL, AGPL, licence
   source disponible, propriétaire) ; parties gratuites et parties payantes ; clé API ou
   abonnement requis ; **données qui viennent d'un fournisseur payant** ; télémétrie ou appel
   vers un serveur du vendeur.
6. **Classement** :
   - **Retenu** : libre, utile, licence compatible ; on l'intègre ou on en reprend du code en
     respectant sa licence.
   - **Partie gratuite** : open-core ; **on n'utilise que la partie libre, sans dépendre de la
     partie payante**.
   - **S'inspirer** : commercial ou fermé ; on décrit la fonction, l'écran ou la méthode, et on la
     **réimplémente nous-mêmes sur nos données**, sans reprendre son code, ses textes ni ses
     visuels. On cherche aussi un équivalent libre.
   - **Notion** : cours, méthode ou concept sans dépôt ; une fiche courte dans
     `docs/parallele/veille/notions/` (idée, source, minute de la vidéo, lien avec un poste ou une
     spécification).
   - **Écarté** : hors sujet, doublon de l'existant, ou mesure défavorable.
7. **Sortie** : une ligne mise à jour dans V1, une fiche dans `docs/parallele/veille/`, et si
   retenu ou s'inspirer, **une feuille proposée pour l'Arborescence ou un lot du Parallèle**.

> **La ligne à ne pas franchir.** S'inspirer d'une idée, d'une méthode ou d'une fonctionnalité est
> libre ; **recopier du code sous licence propriétaire ou source disponible, contourner une limite
> payante, réutiliser une clé ou un compte d'un tiers, ou extraire les données d'un service payant
> ne l'est pas.** Une licence **AGPL impose de publier le code du terminal s'il est servi en
> ligne** : la signaler avant toute reprise de code.

---

## V3 · Skills financiers à évaluer

Relevé le 03/12/2026 dans le catalogue de plugins de Claude et sur GitHub. **Un skill est un
fichier d'instructions, gratuit et lisible ; ce sont les connecteurs de données qui sont
payants.** Règle : **on garde la méthode du skill et on remplace sa source de données par les
outils MCP du FinTerminal.**

### `anthropics/financial-services` — **RETENU, 16/20**

Mesuré le 12/12 et noté le 13/12. Fiche : [`veille/anthropic-financial-services.md`](veille/anthropic-financial-services.md).

| Plugin | Skills | Poste ou lot | Point d'attention |
| --- | --- | --- | --- |
| equity-research | catalyst-calendar, earnings-analysis, earnings-preview, idea-generation, initiating-coverage, model-update, **morning-note**, sector-overview, **thesis-tracker** | Analyste actions, screening, stratégiste, reporting | S'appuie sur les estimations de consensus d'un fournisseur payant via MCP : **remplacer par les outils d'estimations du FinTerminal**. **Mesuré : ce plugin n'a AUCUN manifeste de connecteur.** |
| financial-analysis (base) | Modèles partagés dont un modèle en trois états ; dcf-model, comps-analysis, competitive-analysis, macro-rates-monitor | Quant, analyste, stratégiste macro | **Contient les connecteurs de données : ne pas les installer, lire seulement les skills.** |
| earnings-reviewer (agent) | audit-xls, earnings-analysis, earnings-preview, model-update, morning-note, xlsx-author | Analyste au moment des résultats | Produit des notes et des classeurs Excel : adapter la sortie aux rapports de l'équipe. |
| private-equity | ai-readiness, dd-checklist, dd-meeting-prep, deal-screening, deal-sourcing, **ic-memo**, **portfolio-monitoring**, **returns-analysis**, unit-economics, value-creation-plan | `ic-memo` pour la fiche du comité ; `portfolio-monitoring` et `returns-analysis` pour le contrôleur de performance | Pensé pour des sociétés non cotées : **ne garder que la structure**. |
| investment-banking | buyer-list, cim-builder, datapack-builder, deal-tracker, fsi-strip-profile, merger-model, pitch-deck, process-letter, teaser | Peu utile ; `fsi-strip-profile` (fiche d'une page) peut nourrir la fiche synthèse | Métier de fusions-acquisitions, **hors périmètre**. |
| Gestion de fortune | Annoncé dans le README | Reporting client, préparateur fiscal | **Contenu à relever.** |
| Autres agents | `plugins/agent-plugins` | À relever | À relever |

### `anthropics/knowledge-work-plugins` (plugin Finance)

`audit-support`, `close-management`, `financial-statements`, `journal-entry`,
`journal-entry-prep`, **`reconciliation`**, `sox-testing`, **`variance-analysis`**.

`reconciliation` pour **S2**, `close-management` pour **S11**, `variance-analysis` pour expliquer
un écart à ISDW. Le plugin déclare des connecteurs (BigQuery, Snowflake, Databricks, Slack,
Gmail) : **inutiles ici**.

### Consigne du 10/12 : toute la catégorie Finances

Prendre **tous** les skills de la page du catalogue Plugins › Finances (filtre « skills
seulement »), les lister et les passer au même tri. Relevé complémentaire du 10/12 :

| Plugin | Ce qu'il fait | Accès | Première lecture |
| --- | --- | --- | --- |
| **pyvar-portfolio-analytics** | Une cinquantaine de fonctions d'analyse de portefeuille : Sharpe, Sortino, attribution de Brinson, cinq facteurs de Fama-French, analyse en composantes principales, modèles de Markov, optimisations. | Skill autonome, dépôt public `fibtecltd/pyvar` | **À examiner en premier** : recoupe **S17** et les ratios de l'Arborescence. **Les optimiseurs restent refusés par la doctrine.** |
| TradingCalc | Calculs exacts : Black-Scholes, taille de position, VaR, Sharpe. | **Passe par leur serveur** | S'inspirer : formules publiques, à coder chez nous. |
| QuanterLab | Backtest de règles, contrôle en fenêtres glissantes, études publiées. | **Compte requis** | S'inspirer pour **S8**. |
| StockPortfolio.pro | Fondamentaux tirés des dépôts SEC, chaque valeur avec sa période et son dépôt. | **Compte requis** | Même principe que le terminal : **point de comparaison seulement**. |
| Countz Accounting | Contrôles comptables (rapprochements, rapprochement de trésorerie, qualité des résultats). | **Plateforme payante** | **Écarté** ; la structure de ses contrôles peut inspirer **S2**. |

### Communauté, à passer en P0

- `tradermonty/claude-trading-skills`, `himself65/finance-skills`,
  `quant-sentiment-ai/claude-equity-research` : collections citées dans les annuaires de skills.
- **Plusieurs copies du dépôt d'Anthropic existent sous d'autres comptes : toujours partir de
  l'original `anthropics/financial-services`.**

### Écartés pour l'instant

- Plugins de partenaires liés à une plateforme payante (comptabilité, pilotage financier,
  agrégation bancaire) : **sans compte chez eux, leurs skills n'ont pas de données**.
- Connecteurs de données des fournisseurs financiers (S&P, LSEG et équivalents) : payants.
  **À réexaminer seulement si le terminal devient rentable.**

> **Mode d'emploi** : cloner `anthropics/financial-services` **à part**, lire chaque `SKILL.md`,
> et pour chacun remplir : méthode utile, données requises, outil FinTerminal qui les remplace,
> poste de l'équipe, décision. **Ne rien installer dans l'environnement du back.**
