# Phase 0 — lot 8, fiche d'ordre et frais réels XTB

Mesuré le 2026-11-09 (réveil de 05h Paris), en session cloud. Rejouable :

```bash
python -m scripts.measure_fiche_ordre --json docs/phase0/fiche-ordre-mesures.json
# la couverture des calendriers demande exchange_calendars importable, hors du venv :
pip install --no-deps --target /tmp/xcals exchange_calendars==4.13.2 \
  korean_lunar_calendar==0.4.0 pyluach==2.3.0 toolz==1.2.0
PYTHONPATH=/tmp/xcals python -m scripts.measure_fiche_ordre calendars
```

Les entrées sont **figées** dans le dépôt, lues sur le MCP FinTerminal le même
jour, parce que l'API de production est hors du réseau de la session
(`finterminal-back-production.up.railway.app` refusé en `CONNECT 403`) :

- `fiche-ordre-transactions.json` : les 19 ordres et les 23 jambes de
  trésorerie de `portfolio_transactions`, champs de saisie omis ;
- `fiche-ordre-ohlc-3mo.json` : `ticker_ohlcv(period=3mo)` sur AIXA.DE et
  TTAN, aucun dividende ni split dans la fenêtre.

La cellule du lot dit : « `exchange_calendars` ; estimateur EDGE porté, pas
importé ; blocage "frais > 1 %" sur le coût complet ». Trois questions, plus
une qu'on ne savait pas poser.

---

## 1. Le frais d'ordre : un euro fixe, et il dépasse 1 % sur CHAQUE ordre payé

Les 19 ordres se rapprochent tous au centime (`quantité × prix ± frais =
net_cash_flow`, écart max 0,0078 USD). Aucun n'est écarté.

| | |
|---|---|
| ordres | **19** — 14 payés, 5 à frais nul |
| frais payé, converti en euros | **0,99 €, 1,00 € ou 1,01 €** — un euro fixe : 1 € sur Xetra, 1,15 à 1,17 USD sur New York |
| frais total | **13,99 €** pour 568,38 € échangés, soit **2,46 %** du volume |
| frais / montant, ordres payés | min **1,17 %**, médiane **3,61 %**, max **3 830 %** |
| ordres payés au-dessus de 1 % | **14 sur 14** |
| montant au-dessus duquel 1 € passe sous 1 % | **99,70 €** — aucun ordre du compte n'a dépassé 87 € ; **99,71 €** sur les frais exacts (corrigé au lot 8b-1 : le script arrondit chaque frais à quatre décimales avant la médiane, 0,99705 au lieu de 0,997063) |

Le maximum est l'ordre `#22` : la vente de 0,007 VOXR pour 0,03 € de titres,
qui a payé 0,995 € de frais pour solder un reliquat.

**Les cinq ordres à frais nul ne sont pas expliqués par la table.** Ce sont
cinq achats en dollars à montant rond (`net_cash_flow` = −25, −25, −25, −30,
−20 USD), mais trois achats en dollars à montant presque rond ont payé
(−24,98, −58,92, −41,04). La règle tarifaire qui les distingue n'est lisible
que dans la grille publiée de XTB — hors réseau, voir §4. Elle ne se devine
pas depuis cinq lignes.

**Conséquence pour le lot.** Un blocage « frais > 1 % » appliqué au seul
frais d'ordre aurait bloqué **tous** les ordres payés du compte réel. Ce n'est
pas un défaut du seuil : c'est la mesure de ce que coûte un ordre de 20 à 80 €
avec un frais fixe d'un euro. La fiche d'ordre doit donc servir le montant
d'équilibre (`1 € / 1 %` = 100 €) à côté du blocage, sinon le blocage dit
« non » sans dire à partir de combien ce serait « oui ».

## 2. La jambe de change : la table `transactions` ne la porte pas

Le « coût complet » de la cellule inclut la conversion euro → dollar. Aucun
champ de `transactions` ne la porte : `net_cash_flow` d'un ordre en dollars est
en dollars, et `fx_rate_to_eur` est un taux de référence (`fx_rate_source:
auto`), pas le taux obtenu.

Tentative de la lire en creux, sur les séances où l'euro sort et le dollar
entre (ou l'inverse) dans les jambes de trésorerie : **deux séances, deux
lectures impossibles** — **−68,3 %** le 2026-03-03 et **−45,2 %** le
2026-03-12. Un coût de conversion ne se mesure pas en dizaines de pourcents :
ces jambes décrivent des virements de saisie (50 € déposés et retirés le même
jour), pas des conversions. Le script les garde et les classe
`reads_as_conversion: false` au-delà de 5 % d'écart, plutôt que d'en tirer un
taux.

**Verdict : illisible.** Le frais de conversion ne peut venir que de la grille
tarifaire publiée par XTB, citée avec sa date. Il ne se fabrique pas.

## 3. EDGE : le portage retrouve l'écart, et ne sait pas descendre sous 0,5 % en quotidien

Portage de l'implémentation de référence (`eguidotti/bidask`,
`python/bidask/edge.py`, licence MIT, Ardia, Guidotti & Kroencke, JFE 2024),
même arithmétique, signe non retenu. Le code de référence **n'a pas été
exécuté** : le garde-fou de la session refuse de lancer du code téléchargé.
Le portage est donc jugé par simulation, graine `20261109` : prix efficace en
marche aléatoire (σ quotidien 2 %), chaque transaction au bid ou à l'ask,
390 transactions par séance.

| écart vrai | médiane sur 21 séances (200 tirages) | p10 – p90 | sur 2 520 séances |
|---|---|---|---|
| 0,10 % | **0,22 %** | 0,09 – 0,36 % | 0,12 % |
| 0,50 % | 0,51 % | 0,24 – 0,75 % | 0,53 % |
| 1,00 % | 0,94 % | 0,55 – 1,22 % | 1,02 % |
| 2,00 % | 1,92 % | 1,53 – 2,27 % | 2,03 % |

Sur une longue série l'estimateur retrouve l'écart à 6 % près de 0,5 à 2 % (0,53 % pour 0,50 %, 2,03 % pour 2,00 %).
Sur **une fenêtre d'un mois**, la bande p10–p90 fait ±50 % de l'écart à
0,5 %, et **à 0,10 % la médiane le double** : sous 0,5 %, l'estimation
quotidienne d'un mois ne distingue plus l'écart de son bruit.

Sur les deux lignes du portefeuille, fenêtres de 21 séances :

| | 3 mois | fenêtre 1 | fenêtre 2 | fenêtre 3 |
|---|---|---|---|---|
| AIXA.DE | **0,96 %** | 0,70 % | 0,94 % | 0,83 % |
| TTAN | **3,01 %** | 1,03 % | **5,00 %** | 1,32 % |

La fenêtre 2 de TTAN contient la séance du 2026-09-09 (ouverture à 67,13 après
une clôture à 81,58, −30 % en une séance) : un saut d'information, pas un
écart, et EDGE le lit comme un écart. **Aucun écart coté ne permet de
recouper** : `ticker_quote` ne sert ni bid ni ask (vérifié sur les deux
titres le 2026-11-09). Ces nombres sont donc des estimations sans témoin.

**Conséquence pour le lot.** Servir EDGE comme « l'écart » d'un titre serait
servir 0,96 % pour une valeur du MDAX, ce qu'aucune mesure du dépôt ne permet
de confirmer. S'il est servi, c'est avec sa fenêtre, son nombre de séances, et
la bande de la simulation ; et une fenêtre qui contient un saut de plus de
N σ doit le dire. Le seuil N reste à fixer au lot 8b, sur mesure.

## 4. `exchange_calendars` : quatre paquets, rien de déplacé, cinq places couvertes

Installation à blanc contre nos épingles : **+4 paquets, aucun déplacé**
(numpy, pandas et tzdata restent ceux de `requirements.txt`), 3,0 Mo.

| paquet | version | licence |
|---|---|---|
| `exchange_calendars` | 4.13.2 | Apache-2.0 |
| `korean_lunar_calendar` | 0.4.0 | MIT |
| `pyluach` | 2.3.0 | non déclarée dans les métadonnées |
| `toolz` | 1.2.0 | BSD-3-Clause |

Les cinq places du portefeuille et de la référence répondent, avec deux
séances témoins :

| | Thanksgiving 2026-11-26 | 2026-11-27, clôture UTC | 24 décembre | clôtures anticipées 2026 |
|---|---|---|---|---|
| XETR | ouverte | 16:30 | **fermée** | 30/12 |
| XNYS | **fermée** | **18:00** (anticipée) | ouverte | 27/11, 24/12 |
| XNAS | **fermée** | **18:00** (anticipée) | ouverte | 27/11, 24/12 |
| XLON | ouverte | 16:30 | ouverte | 24/12, 31/12 |
| XTSE | ouverte | 21:00 | ouverte | 24/12 |

Réserve : chaque calendrier s'arrête par défaut **un an après aujourd'hui**
(`last_session` = 2027-11-09). Une fiche d'ordre n'en a pas besoin de plus,
mais une question posée au-delà sort en erreur, pas en « fermé ».

## 5. Ce que le lot 8b peut écrire, et ce qui le bloque

Peut s'écrire, sur mesure : la fiche d'ordre avec la séance (place, ouverture,
clôture, anticipée ou non), le frais d'ordre lu sur l'historique réel (1 € fixe
**observé**, pas tarifé), le montant d'équilibre, et EDGE avec sa fenêtre et
sa bande.

Bloqué : **le coût complet**, parce que sa jambe de change n'est dans aucune
table et que sa jambe tarifaire n'est lisible nulle part dans la session.
`www.xtb.com` est refusé en `CONNECT 403` (mesuré le 2026-11-09 à 04:10 UTC).
Débloquer, au choix : autoriser `www.xtb.com` dans l'environnement de la
routine, ou déposer la grille tarifaire publiée de XTB (frais d'ordre actions
et ETF, frais de conversion) dans `docs/sources/` d'un commit, avec sa date.
